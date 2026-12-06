"""Aggregate-only tools; session identity is never a model argument."""
import asyncio
import agent_runtime as runtime
from . import actions
from .context import get, campaign

SCHEMAS={
 'get_planning_evidence': {}, 'get_business_summary': {}, 'get_weekly_snapshot': {}, 'list_review_campaigns': {}, 'list_growth_opportunities': {},
 'get_campaign_details': {'campaign_id':{'type':'INTEGER'}},
 'focus_campaign': {'campaign_id':{'type':'INTEGER'}},
 'start_planning': {},
 'analyse_change': {},
 'explain_steps': {},
 'edit_campaign_message': {'campaign_id':{'type':'INTEGER'}, 'message':{'type':'STRING'}},
 'propose_campaign_action': {'campaign_id':{'type':'INTEGER'}, 'action':{'type':'STRING','enum':['create','premium','approve','reject']}},
 'confirm_campaign_action': {'action_id':{'type':'STRING'}},
 'cancel_campaign_action': {'action_id':{'type':'STRING'}},
 'get_action_status': {'action_id':{'type':'STRING'}},
}

def declarations():
    descriptions = {
        'get_planning_evidence': 'Open the Gemini planning trace and read the saved review for detailed questions about strategy, investigation tool calls/results, observations, hypotheses, rejected options, critique, validation, initiatives and owner questions. Use FIRST when asked "why these campaigns?", "explain these ideas", "why are you suggesting this?", "yeh campaign kyun?", show/open the Gemini planning trace or justify the strategy. Explain the saved facts in everyday salon-owner language. Never starts a new review; explicitly report when no trace exists.',
        'start_planning': 'Run a NEW Gemini strategy review on the already loaded CRM snapshot. Call FIRST when asked run strategy review, run Gemini review, plan campaigns, or prepare campaign suggestions from current data. Does not import the staged Week 4 inbox. Waits asynchronously for the saved review result; do not claim completion until it returns completed. Existing campaign draft creation uses propose_campaign_action instead.',
        'list_review_campaigns': 'Show the campaign section and return its saved reviewable campaigns. Use for show me the campaigns, campaign dikhao, or review my campaigns. Does not start analysis or change campaigns.',
        'analyse_change': 'Analyse changes in the staged CRM inbox, exactly like the dashboard Analyse change button. Wait for the result, then use the returned run as active evidence. Do not call merely to read existing results.',
        'edit_campaign_message': 'Edit the copy of a suggested campaign or created draft when the owner asks to change, shorten or rewrite it. Supply your full revised message, retaining {{first_name}} and the approved offer. The campaign status stays unchanged. This returns a readback proposal; it does not save until explicitly confirmed.',
        'explain_steps': 'When asked explain your steps, show your work, how did you decide, or what did you investigate: open the dashboard planning trace and campaign analysis bulletin, then explain the returned observable steps and evidence. Does not run new analysis or planning.',
        'get_business_summary': 'For salon health or business summary questions, including how is my salon doing, revenue, customer counts and customers at risk: show the dashboard business-summary metrics and return authoritative aggregate facts for narration. Does not run analysis.',
    }
    return [{'name':name,'description':descriptions.get(name,name.replace('_',' ')), 'behavior':'NON_BLOCKING' if name in {'get_planning_evidence','get_business_summary','get_weekly_snapshot','list_review_campaigns','list_growth_opportunities','get_campaign_details','get_action_status','start_planning','explain_steps'} else 'BLOCKING', 'parameters':{'type':'OBJECT','properties':props,'required':list(props)}} for name,props in SCHEMAS.items()]

def public_campaign(row):
    return {k:row[k] for k in ('id','status','version','cohort','objective','offer','channel','message','service_family','eligible_count','suppressed_count','delivery_readiness') if k in row}

async def execute(sid, name, args, send, planning):
    if name not in SCHEMAS or not isinstance(args,dict) or set(args)!=set(SCHEMAS[name]): raise ValueError('Unknown tool or invalid arguments')
    for key,schema in SCHEMAS[name].items():
        expected=int if schema['type']=='INTEGER' else str
        if type(args[key]) is not expected: raise ValueError('Invalid argument type')
    ctx=get(sid)
    if name=='analyse_change':
        from .analysis import analyse_change
        result=await analyse_change(sid)
        await send('context.changed',{'run_id':result['run_id']})
        await send('dashboard.focus',{'section':'campaigns','run_id':result['run_id']})
        return {
            'run_id':result['run_id'],
            'summary':result['summary'],
            'seasonal_events':result.get('seasonal_events',[]),
            'weekly_snapshot':result['weekly_snapshot'],
            'campaigns':[public_campaign(c) for c in result['campaigns']],
            'idempotent_replay':bool(result.get('idempotent_replay')),
        }
    if name=='edit_campaign_message':
        result=actions.propose(sid,args['campaign_id'],'edit',{'message':args['message']})
        await send('dashboard.focus',{'campaign_id':args['campaign_id'],'run_id':ctx['run_id']})
        await send('action.proposed',result)
        return result
    if name=='propose_campaign_action':
        result=actions.propose(sid,**args)
        await send('action.proposed',result)
        return result
    if name=='confirm_campaign_action': return actions.confirm(sid,args['action_id'])
    if name=='cancel_campaign_action': return actions.cancel(sid,args['action_id'])
    if name=='get_action_status': return actions.status(sid,args['action_id'])
    if name=='start_planning':
        with runtime.connect() as con:
            latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
        if not ctx['run_id']: raise ValueError('Load a CRM snapshot before running a strategy review')
        if latest != ctx['run_id']: raise ValueError('The dashboard has newer data; restart voice before reviewing its strategy')
        job=await planning(ctx['run_id'])
        await send('dashboard.focus',{'section':'steps','run_id':ctx['run_id']})
        await send('planning.started',{'job_id':job['job_id'],'run_id':ctx['run_id']})
        while job['status']=='running':
            await asyncio.sleep(.25)
        if job['status']=='failed':
            return {'job_id':job['job_id'],'run_id':ctx['run_id'],'status':'failed','error':job.get('error','Strategy review failed; check the saved planning trace.')}
        result=job['result']
        if result['status']=='failed':
            return {'job_id':job['job_id'],'run_id':ctx['run_id'],'status':'failed','error':'Strategy review failed; check the saved planning trace.'}
        await send('dashboard.focus',{'section':'campaigns' if result.get('campaign_ids') else 'steps','run_id':ctx['run_id']})
        return {'job_id':job['job_id'],'run_id':ctx['run_id'],'status':'completed',
                'planning_status':result['status'],'plan_id':result.get('plan_id'),
                'campaign_ids':result.get('campaign_ids',[]),'summary':result.get('summary','')}

    with runtime.connect() as con:
        dashboard=runtime.dashboard_for_run(con,ctx['run_id']) if ctx['run_id'] else None
        if not dashboard: raise ValueError('Upload a CRM snapshot first')
        if name=='explain_steps':
            latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
            if latest != ctx['run_id']:
                raise ValueError('The dashboard has newer data; analyse change or restart voice before explaining its steps')
            from growth_agent.repositories import PlanningRepository
            plan=PlanningRepository(runtime.DB_PATH).latest_plan(ctx['run_id']) or {}
            await send('dashboard.focus',{'section':'steps','run_id':ctx['run_id']})
            return {
                'run_id':ctx['run_id'],
                'analysis_steps':[{key:event[key] for key in ('event_type','title','detail','created_at')} for event in dashboard['growth_pulse']],
                'planning_trace_available':bool(plan),
                'planning_status':plan.get('status'),
                'planning_summary':plan.get('executive_summary'),
                'note':'These are recorded analysis actions and evidence, not private model reasoning. No new review was started.',
            }
        if name=='get_planning_evidence':
            latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
            if latest != ctx['run_id']: raise ValueError('The dashboard has newer data; restart voice before explaining its planning trace')
            from growth_agent.repositories import PlanningRepository
            plan=PlanningRepository(runtime.DB_PATH).latest_plan(ctx['run_id'])
            await send('dashboard.focus',{'section':'planning_trace','run_id':ctx['run_id']})
            if not plan:
                return {'run_id':ctx['run_id'],'available':False,'status':'not_run',
                        'note':'No Gemini strategy review is saved for this snapshot. Do not invent a strategy or start a review unless requested.'}
            draft=plan.get('plan') or {}
            payload={key:plan.get(key) for key in (
                'id','snapshot_run_id','status','decision','trigger_type','model_version',
                'policy_version','started_at','completed_at','error_category','validation',
                'tool_calls','initiatives','rejected_opportunities')}
            payload.update(run_id=ctx['run_id'],available=True,
                summary=plan.get('executive_summary'),critique=plan.get('critique'),
                observations=draft.get('observations',[]),hypotheses=draft.get('hypotheses',[]),
                next_review_trigger=draft.get('next_review_trigger'),
                owner_questions=[{key:q.get(key) for key in ('question','required_field','status')} for q in plan.get('owner_questions',[])],
                note='Recorded investigation and evidence, not private reasoning. A running or failed review is not a completed strategy.')
            from growth_agent.tools.privacy import assert_model_safe
            from growth_agent.errors import PrivacyBoundaryError
            try: assert_model_safe(payload)
            except PrivacyBoundaryError as exc: raise ValueError('Saved evidence withheld because it contains personal identifiers') from exc
            return payload
        if name in {'get_business_summary','get_weekly_snapshot'}:
            latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
            if latest != ctx['run_id']:
                raise ValueError('The dashboard has newer data; analyse change or restart voice before summarizing it')
            await send('dashboard.focus',{'section':'summary','run_id':ctx['run_id']})
            return {'run_id':ctx['run_id'],'summary':dashboard['summary'],'decisions_waiting':sum(c['status'] in {'suggested','awaiting_approval'} for c in dashboard['campaigns']),'seasonal_events':dashboard.get('seasonal_events',[]),'cohorts':[{'cohort':c['name'],'count':c['count']} for c in dashboard['cohorts']],'weekly_snapshot':runtime.weekly_snapshot_for_run(con,ctx['run_id'])}
        if name=='list_growth_opportunities': return {'opportunities':dashboard.get('opportunities',[])}
        if name=='list_review_campaigns':
            latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
            if latest != ctx['run_id']:
                raise ValueError('The dashboard has newer data; analyse change or restart voice before showing its campaigns')
            await send('dashboard.focus',{'section':'campaigns','run_id':ctx['run_id']})
            return {'run_id':ctx['run_id'],'campaigns':[public_campaign(c) for c in dashboard['campaigns']]}

        row=campaign(con,ctx,args['campaign_id'])
        if name=='focus_campaign':
            con.execute('UPDATE live_sessions SET selected_campaign_id=? WHERE id=?',(row['id'],sid))
            await send('dashboard.focus',{'campaign_id':row['id'],'run_id':ctx['run_id']})
        return public_campaign(row)
