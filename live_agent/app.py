"""Single localhost origin for the inherited dashboard, actions and voice."""
import asyncio
from contextlib import asynccontextmanager
import json
import re
import secrets
import time
from pathlib import Path
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, FileResponse
import agent_runtime as runtime
from . import actions, context, events, maintenance
from .session import bridge
from .config import Config

jobs={}; background=set(); voice_sessions=set()

@asynccontextmanager
async def lifespan(app):
    with runtime.connect(): pass
    yield
    for task in background: task.cancel()
    await asyncio.gather(*background,return_exceptions=True)

app=FastAPI(lifespan=lifespan)


def local(scope):
    host=scope.headers.get('host','')
    return host in {'127.0.0.1:8787','localhost:8787','testserver'} and (not scope.headers.get('origin') or scope.headers['origin']==f'http://{host}')

@app.middleware('http')
async def boundary(request, next_call):
    if maintenance.resetting() and request.url.path != '/api/demo/reset':
        return JSONResponse({'error':'Demo reset is in progress; wait for it to finish'},503)
    if request.headers.get('content-length','0').isdigit() and int(request.headers.get('content-length','0'))>8_000_000:
        return JSONResponse({'error':'Request too large'},413)
    if not local(request): return JSONResponse({'error':'Unexpected Host or Origin'},403)
    if request.method=='POST' and request.headers.get('origin')!=f"http://{request.headers['host']}": return JSONResponse({'error':'Same-origin request required'},403)
    if request.url.path=='/':
        try: ctx=context.get(request.cookies.get('smb_session',''))
        except ValueError: ctx=context.create()
        response=await next_call(request)
        response.set_cookie('smb_session',ctx['id'],httponly=True,samesite='strict',max_age=43200)
        return response
    if request.url.path.startswith('/api/'):
        try: request.state.ctx=context.get(request.cookies.get('smb_session',''))
        except ValueError as exc: return JSONResponse({'error':str(exc)},401)
    if request.method=='POST' and request.url.path != '/api/demo/reset':
        with maintenance.operation():
            return await next_call(request)
    return await next_call(request)

@app.exception_handler(ValueError)
async def invalid(request, exc): return JSONResponse({'error':str(exc)},400)

@app.get('/api/latest')
def latest(): return runtime.latest_dashboard() or {}

@app.get('/api/campaigns')
def campaigns(status:str='reviewable'): return {'campaigns':runtime.list_campaigns(status)}

@app.get('/api/inbox')
def inbox(): return runtime.latest_inbox()

@app.post('/api/demo/reset')
async def reset(request:Request):
    data=await payload(request)
    if data.get('confirm') is not True:
        raise ValueError('Confirm the demo reset first')
    if voice_sessions or any(job['status']=='running' for job in jobs.values()):
        raise ValueError('End voice sessions and wait for analysis or planning before resetting')
    from .demo import reset_demo
    maintenance.begin_reset()
    worker=asyncio.create_task(asyncio.to_thread(reset_demo))
    try:
        try:
            result=await asyncio.shield(worker)
        except asyncio.CancelledError:
            await worker
            raise
        jobs.clear()
        return result
    finally:
        maintenance.end_reset()

@app.get('/api/plans/latest')
def latest_plan(snapshot_id:int|None=None):
    from growth_agent.runtime import latest_plan
    return latest_plan(runtime.DB_PATH,snapshot_id)

@app.get('/api/plans')
def plans(limit:int=20):
    from growth_agent.runtime import list_plans
    return list_plans(runtime.DB_PATH,min(max(limit,1),100))

@app.get('/api/plans/{plan_id}')
def plan(plan_id:int):
    from growth_agent.runtime import get_plan
    return get_plan(runtime.DB_PATH,plan_id)

async def payload(request):
    body=await request.body()
    if len(body)>8_000_000: raise ValueError('Request too large')
    data=json.loads(body or b'{}')
    if not isinstance(data,dict): raise ValueError('Expected JSON object')
    return data

@app.post('/api/live/sessions')
async def session(request:Request):
    # A new explicit voice session binds to the latest displayed run.
    ctx=request.state.ctx
    if ctx['id'] in voice_sessions: raise ValueError('Voice already active in another tab')
    with runtime.connect() as con:
        run=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
        con.execute('UPDATE live_sessions SET run_id=? WHERE id=?',(run,ctx['id']))
    return {'enabled':Config().enabled,'run_id':run}

@app.post('/api/campaigns/{campaign_id}/decision')
async def decide(campaign_id:int, request:Request):
    data=await payload(request); sid=request.state.ctx['id']
    if sid not in voice_sessions:
        with runtime.connect() as con:
            latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
            con.execute('UPDATE live_sessions SET run_id=? WHERE id=?',(latest,sid))
    proposal=actions.propose(sid,campaign_id,data.get('action'),data)
    if type(data.get('expected_version')) is not int or data['expected_version']!=proposal['expected_version']:
        actions.cancel(sid,proposal['action_id'])
        raise ValueError('Campaign changed; refresh and review the latest version')
    actions.confirm(sid,proposal['action_id'],ui=True)
    return runtime.campaign_detail(campaign_id)

@app.post('/api/live/actions/{aid}/{operation}')
async def action(aid:str,operation:str,request:Request):
    sid=request.state.ctx['id']
    if operation=='confirm': return actions.confirm(sid,aid,ui=True)
    if operation=='cancel': return actions.cancel(sid,aid)
    raise ValueError('Unsupported action operation')

@app.get('/api/live/actions/{aid}')
def receipt(aid:str, request:Request): return actions.status(request.state.ctx['id'],aid)

@app.post('/api/gemini-draft')
async def refine(request:Request):
    from planning_files.server import gemini_draft
    data=await payload(request); ctx=request.state.ctx
    with runtime.connect() as con: row=context.campaign(con,ctx,int(data['campaign_id']))
    with runtime.connect() as con:
        dashboard=runtime.dashboard_for_run(con,ctx['run_id']) or {}
    result=await asyncio.to_thread(gemini_draft,{**dashboard,'recommended_campaign':row})
    proposal=actions.propose(ctx['id'],row['id'],'edit',result)
    # Refinement must match the revision sent for generation.
    if proposal['expected_version']!=row['version']: raise ValueError('Campaign changed while generating; review again')
    actions.confirm(ctx['id'],proposal['action_id'],ui=True)
    return runtime.campaign_detail(row['id'])

@app.post('/api/run-agent')
@app.post('/api/analyse')
async def analyse(request:Request):
    data=await payload(request)
    result=await asyncio.to_thread(maintenance.run_sync,runtime.run_agent,data.get('customers_csv',''),data.get('appointments_csv',''),trigger='manual_upload')
    if request.state.ctx['id'] not in voice_sessions:
        with runtime.connect() as con: con.execute('UPDATE live_sessions SET run_id=? WHERE id=?',(result['run_id'],request.state.ctx['id']))
    return result

@app.post('/api/run-proactive')
async def proactive(request:Request):
    from .analysis import analyse_change
    return await analyse_change(
        request.state.ctx['id'],
        advance_context=request.state.ctx['id'] not in voice_sessions,
    )

async def start_planning(run_id):
    from growth_agent.config import PlanningConfig
    if not PlanningConfig.from_env().enabled: raise ValueError('Gemini strategy planning is disabled; enable PROACTIVE_PLANNER_ENABLED and restart the server')
    running=next((job for job in jobs.values() if job['status']=='running'),None)
    if running:
        if running['run_id']==run_id: return running
        raise ValueError('Planning already running on a different snapshot')
    if not run_id: raise ValueError('Upload a snapshot first')
    jid=secrets.token_urlsafe(18); jobs[jid]={'job_id':jid,'status':'running','run_id':run_id}
    with runtime.connect() as con: events.append(con,'planning.started',run_id)
    async def run():
        from growth_agent.runtime import run_proactive_planning
        try:
            result=await asyncio.to_thread(maintenance.run_sync,run_proactive_planning,runtime.DB_PATH,{'snapshot_id':run_id,'force_review':True})
            jobs[jid].update(status='failed' if result.get('status')=='failed' else 'completed',result=result)
            with runtime.connect() as con: events.append(con,'planning.failed' if result.get('status')=='failed' else 'planning.completed',run_id)
        except Exception:
            jobs[jid].update(status='failed',error='Planning failed safely; check planner configuration and logs.')
            with runtime.connect() as con: events.append(con,'planning.failed',run_id)
    task=asyncio.create_task(run()); background.add(task); task.add_done_callback(background.discard)
    # Retain only a bounded set of terminal jobs.
    for key in list(jobs)[:-100]:
        if jobs[key]['status']!='running': jobs.pop(key,None)
    return jobs[jid]

@app.post('/api/planning-runs')
async def planning(request:Request): return await start_planning(request.state.ctx['run_id'])

@app.get('/api/jobs/{jid}')
def job(jid:str):
    if jid not in jobs: raise ValueError('Job unavailable; refresh planning evidence')
    return jobs[jid]

async def authorized(ws):
    if maintenance.resetting():
        await ws.close(code=1013); return None
    if not local(ws) or ws.headers.get('origin')!=f"http://{ws.headers.get('host')}":
        await ws.close(code=1008); return None
    try: ctx=context.get(ws.cookies.get('smb_session',''))
    except ValueError: await ws.close(code=1008); return None
    await ws.accept(); return ctx

@app.websocket('/ws/dashboard')
async def dashboard(ws:WebSocket):
    ctx=await authorized(ws)
    if not ctx: return
    try:
        first=await asyncio.wait_for(ws.receive_json(),10)
        cursor=first.get('cursor',0)
        if type(cursor) is not int or cursor<0: raise ValueError('Invalid cursor')
        with runtime.connect() as con:
            replay_cursor=con.execute('SELECT coalesce(max(cursor),0) FROM dashboard_event_outbox').fetchone()[0]
        await ws.send_json({'type':'dashboard.resync'})
        deadline=time.monotonic()+43200
        while time.monotonic()<deadline:
            if maintenance.resetting():
                await asyncio.sleep(.1)
                continue
            context.get(ctx['id'])
            with runtime.connect() as con: batch=events.since(con,cursor)
            for event in batch:
                cursor=event['cursor']
                await ws.send_json({**event,'replayed':cursor<=replay_cursor,'protocol_version':1,'event_id':f'evt_{cursor}','session_id':ctx['id'],'payload':{'campaign_id':event['campaign_id'],'campaign_version':event['version']}})
            if not batch: await ws.send_json({'type':'dashboard.heartbeat'})
            await asyncio.sleep(.5)
    except (WebSocketDisconnect,ValueError,RuntimeError): pass

@app.websocket('/ws/live')
async def live(ws:WebSocket):
    ctx=await authorized(ws)
    if not ctx: return
    sid=ctx['id']
    if sid in voice_sessions or len(voice_sessions)>=Config().max_sessions:
        await ws.send_json({'type':'session.error','payload':{'message':'Voice session limit reached'}}); await ws.close(); return
    voice_sessions.add(sid)
    async def send(kind, data): await ws.send_json({'type':kind,'payload':data})
    try:
        with maintenance.operation():
            await bridge(ws,sid,send,start_planning)
    finally:
        voice_sessions.discard(sid)
        try: await ws.close()
        except RuntimeError: pass

@app.get('/{path:path}')
def static(path:str):
    path=path or 'index.html'
    root=Path(__file__).resolve().parents[1]/'static'
    target=(root/path).resolve()
    if target.parent!=root or not target.is_file(): return JSONResponse({'error':'Not found'},404)
    return FileResponse(target)
