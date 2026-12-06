"""Bounded, cancellable Live SDK transport; tools never block audio reception."""
import asyncio
from contextlib import suppress
import agent_runtime as runtime
from google import genai
from google.genai import types
from starlette.websockets import WebSocketDisconnect
from . import actions, tools
from .config import Config
from .protocol import control, pcm, normalized_speech, explicit_confirmation
from .prompts import SYSTEM


def error_category(exc):
    text=str(exc).lower()
    if any(x in text for x in ('credential','unauthenticated','401','invalid_grant')): return 'Cloud authentication failed; renew Application Default Credentials.'
    if any(x in text for x in ('403','permission','denied')): return 'Cloud IAM or API access denied.'
    if any(x in text for x in ('429','quota','resource_exhausted')): return 'Cloud quota exceeded; try later.'
    if any(x in text for x in ('404','model','location','not found')): return 'Live model or region unavailable; check configuration.'
    return 'Live connection failed; check cloud configuration or network and restart voice.'

async def bridge(ws, sid, send, planning, config=None, client=None):
    cfg=config or Config()
    if not cfg.enabled or not cfg.project:
        await send('session.error',{'message':'Voice is disabled. Set LIVE_ENABLED=1 and GOOGLE_CLOUD_PROJECT on the backend.'})
        return
    tasks=set(); failures=[]; generation=0; calls=0; turn=0; ready_turn=-1; usage={}; transcript=""; completed=False; spoken=""; input_active=False
    setup={'response_modalities':['AUDIO'], 'input_audio_transcription':{},'output_audio_transcription':{},'system_instruction':SYSTEM, 'tools':[{'function_declarations':tools.declarations()}]}
    try:
        client=client or genai.Client(vertexai=True,project=cfg.project,location=cfg.location,http_options={'api_version':cfg.api_version})
        async with client.aio.live.connect(model=cfg.model, config=setup) as live:
            # Start with a greeting before accepting microphone frames. This
            # application event is never treated as owner confirmation.
            await live.send_client_content(turns={'role':'user','parts':[{'text':
                'SESSION_START application event, not owner speech or confirmation. '
                'Greet the owner briefly and ask how you can help. Then wait. '
                'Do not give business facts, recommendations, or call any tools.'}]},turn_complete=True)
            await send('session.ready',{'input_rate':16000,'output_rate':24000,'generation':generation})
            async def browser():
                nonlocal ready_turn,completed
                while True:
                    message=await asyncio.wait_for(ws.receive(),cfg.idle_timeout)
                    if message['type']=='websocket.disconnect': return
                    if message.get('bytes') is not None:
                        await live.send_realtime_input(audio=types.Blob(data=pcm(message['bytes']),mime_type='audio/pcm;rate=16000'))
                    elif message.get('text'):
                        event=control(message['text'])
                        if event['type']=='session.stop': return
                        if event['type']=='readback.completed' and completed:
                            import re
                            with runtime.connect() as con:
                                proposal=con.execute('SELECT summary FROM live_action_proposals WHERE session_id=? AND canceled=0 ORDER BY rowid DESC LIMIT 1',(sid,)).fetchone()
                            normalize=normalized_speech
                            if proposal and normalize(proposal['summary']) in normalize(spoken):
                                actions.readback(sid,True); ready_turn=turn
                        if event['type']=='mic.mute': await live.send_realtime_input(audio_stream_end=True)
                        if event['type']=='context.select':
                            await tools.execute(sid,'focus_campaign',{'campaign_id':event.get('campaign_id')},send,planning)
            async def tool_call(fc, call_turn):
                try:
                    if fc.name in {'propose_campaign_action','edit_campaign_message','analyse_change'}:
                        nonlocal spoken,completed,ready_turn
                        spoken=''; completed=False; ready_turn=-1
                    if fc.name=='confirm_campaign_action':
                        if ready_turn<0 or call_turn<=ready_turn: raise ValueError('A subsequent explicit owner turn is required')
                        receipt=actions.status(sid,(fc.args or {}).get('action_id',''))
                        if not receipt.get('committed') and not explicit_confirmation(transcript,receipt):
                            raise ValueError('Please explicitly confirm the action and campaign number; a bare yes is insufficient')
                    await send('tool.started',{'name':fc.name})
                    # Analysis and strategy review own background work. Keep
                    # audio reception alive while waiting for the actual result;
                    # the generic 30-second read timeout does not apply.
                    if fc.name in {'analyse_change','start_planning'}:
                        result=await tools.execute(sid,fc.name,fc.args or {},send,planning)
                    else:
                        result=await asyncio.wait_for(tools.execute(sid,fc.name,fc.args or {},send,planning),30)
                except (ValueError,TimeoutError) as exc: result={'error':str(exc)}
                from growth_agent.tools.privacy import assert_model_safe
                try: assert_model_safe(result)
                except Exception: result={'error':'Tool result withheld by privacy policy'}
                await live.send_tool_response(function_responses=[types.FunctionResponse(id=fc.id,name=fc.name,response=result)])
                await send('tool.finished',{'name':fc.name,'result':result})
            async def model():
                nonlocal generation,calls,turn,ready_turn,usage,transcript,completed,spoken,input_active
                while True:
                    async for msg in live.receive():
                        if failures: raise failures.pop()
                        if msg.usage_metadata: usage=msg.usage_metadata.model_dump(exclude_none=True)
                        content=msg.server_content
                        if content:
                            if content.interrupted:
                                generation+=1; ready_turn=-1; completed=False; transcript=""; spoken=""; input_active=False
                                actions.readback(sid,False)
                                for task in list(tasks): task.cancel()
                                await send('audio.interrupted',{'generation':generation})
                            if content.input_transcription:
                                if not input_active:
                                    turn+=1; transcript=''; input_active=True
                                transcript+=content.input_transcription.text or ''
                                await send('transcript.partial',{'speaker':'owner','text':content.input_transcription.text})
                            if content.output_transcription:
                                input_active=False
                                spoken+=content.output_transcription.text or ''
                                await send('transcript.partial',{'speaker':'agent','text':content.output_transcription.text})
                            if content.model_turn:
                                for part in content.model_turn.parts or []:
                                    if part.inline_data and part.inline_data.data:
                                        await ws.send_bytes(part.inline_data.data)
                            if content.turn_complete:
                                input_active=False; completed=True
                                await send('transcript.final',{'speaker':'agent','text':''})
                        if msg.tool_call_cancellation:
                            for task in list(tasks):
                                if task.get_name() in msg.tool_call_cancellation.ids: task.cancel()
                            actions.readback(sid,False); ready_turn=-1
                        if msg.tool_call:
                            for fc in msg.tool_call.function_calls:
                                calls+=1
                                if calls>cfg.max_tool_calls: raise ValueError('Session tool limit reached')
                                task=asyncio.create_task(tool_call(fc,turn),name=fc.id)
                                tasks.add(task); task.add_done_callback(tasks.discard)
                                def observe(done):
                                    if not done.cancelled() and done.exception(): failures.append(done.exception())
                                task.add_done_callback(observe)
            running=[asyncio.create_task(browser()),asyncio.create_task(model())]
            try:
                done,_=await asyncio.wait(running,timeout=cfg.duration,return_when=asyncio.FIRST_COMPLETED)
                for task in done: task.result()
            finally:
                for task in running+list(tasks): task.cancel()
                await asyncio.gather(*running,*tasks,return_exceptions=True)
    except WebSocketDisconnect: pass
    except Exception as exc:
        await send('session.error',{'message':error_category(exc)})
    finally:
        actions.readback(sid,False)
        if client is not None: await client.aio.aclose()
        with suppress(Exception): await send('session.closed',{'usage':usage})
