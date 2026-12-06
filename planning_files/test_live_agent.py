import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
import agent_runtime as runtime
from live_agent import actions, context, events, protocol, tools
from live_agent.app import app
from live_agent.config import Config
from live_agent.session import bridge
from test_agent_workflow import CUSTOMERS, APPOINTMENTS

class LiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.patch=patch.multiple(runtime,DATA_DIR=Path(self.tmp.name),DB_PATH=Path(self.tmp.name)/'test.sqlite3')
        self.patch.start()
        with patch.dict('os.environ',{},clear=True): self.result=runtime.run_agent(CUSTOMERS,APPOINTMENTS)
        self.sid=context.create()['id']; self.cid=self.result['campaigns'][0]['id']
    def tearDown(self): self.patch.stop(); self.tmp.cleanup()
    def propose(self,kind='create'): return actions.propose(self.sid,self.cid,kind)['action_id']
    def test_concurrent_confirmation_has_one_receipt_and_event(self):
        aid=self.propose()
        with ThreadPoolExecutor(2) as pool: results=list(pool.map(lambda _:actions.confirm(self.sid,aid,ui=True),range(2)))
        self.assertEqual(results[0],results[1])
        with runtime.connect() as con:
            self.assertEqual(con.execute('SELECT count(*) FROM action_receipts').fetchone()[0],1)
            self.assertEqual(con.execute("SELECT count(*) FROM dashboard_event_outbox WHERE version=2 AND campaign_id=?",(self.cid,)).fetchone()[0],1)
    def test_stale_version_does_not_commit(self):
        aid=self.propose()
        with runtime.connect() as con: con.execute('UPDATE campaigns SET message=message WHERE id=?',(self.cid,))
        with self.assertRaisesRegex(ValueError,'changed'): actions.confirm(self.sid,aid,ui=True)
    def test_dashboard_and_voice_share_version(self):
        aid=self.propose(); actions.confirm(self.sid,aid,ui=True)
        runtime.record_owner_decision(self.cid,'edit','Hi {{first_name}}, we would love to welcome you back. Reply to book.')
        self.assertEqual(runtime.campaign_detail(self.cid)['version'],3)
    def test_interrupted_readback_cannot_confirm(self):
        aid=self.propose(); actions.readback(self.sid,True); actions.readback(self.sid,False)
        with self.assertRaisesRegex(ValueError,'readback'): actions.confirm(self.sid,aid)
    def test_other_session_cannot_confirm(self):
        aid=self.propose(); other=context.create()['id']
        with self.assertRaises(ValueError): actions.confirm(other,aid,ui=True)
    def test_cancel_prevents_write(self):
        aid=self.propose(); actions.cancel(self.sid,aid)
        with self.assertRaises(ValueError): actions.confirm(self.sid,aid,ui=True)
    def test_expired_proposal(self):
        aid=self.propose()
        with runtime.connect() as con: con.execute('UPDATE live_action_proposals SET expires=0')
        with self.assertRaises(ValueError): actions.confirm(self.sid,aid,ui=True)
    def test_new_run_invalidates_action(self):
        aid=self.propose()
        with patch.dict('os.environ',{},clear=True): runtime.run_agent(CUSTOMERS,APPOINTMENTS+'4,1,2026-03-15,Haircut,1000\n')
        with self.assertRaises(ValueError): actions.confirm(self.sid,aid,ui=True)
    def test_premium_revision_is_not_approval(self):
        receipt=actions.confirm(self.sid,self.propose('premium'),ui=True)
        self.assertEqual(receipt['status'],'suggested'); self.assertFalse(receipt['delivered'])
        self.assertEqual(runtime.campaign_detail(self.cid)['fixed_discount_pct'],0)
    def test_invalid_transition_rolls_back_receipt(self):
        aid=self.propose('approve')
        with self.assertRaises(ValueError): actions.confirm(self.sid,aid,ui=True)
        with runtime.connect() as con: self.assertEqual(con.execute('SELECT count(*) FROM action_receipts').fetchone()[0],0)
    def test_outbox_cursor(self):
        with runtime.connect() as con: old=events.since(con,0)[-1]['cursor']
        actions.confirm(self.sid,self.propose(),ui=True)
        with runtime.connect() as con: fresh=events.since(con,old)
        self.assertEqual(len(fresh),1); self.assertEqual(fresh[0]['type'],'campaign.changed')
    def test_protocol_rejects_bad_frames(self):
        for data in (b'',b'a',b'aa'*9000):
            with self.assertRaises(ValueError): protocol.pcm(data)
        for text in ('[]','{"type":"sql"}','a'*5000):
            with self.assertRaises(ValueError): protocol.control(text)
    def test_read_tool_scopes_run_and_privacy(self):
        async def run():
            result=await tools.execute(self.sid,'get_weekly_snapshot',{},AsyncMock(),AsyncMock())
            from growth_agent.tools.privacy import assert_model_safe
            assert_model_safe(result)
            self.assertEqual(result['weekly_snapshot']['run_id'],self.result['run_id'])
            self.assertNotIn('Aarav',json.dumps(result))
            with self.assertRaises(ValueError): await tools.execute(self.sid,'get_campaign_details',{'campaign_id':99999},AsyncMock(),AsyncMock())
            with self.assertRaises(ValueError): await tools.execute(self.sid,'sql',{},AsyncMock(),AsyncMock())
        asyncio.run(run())
    def test_planning_trace_returns_the_dashboard_review_details(self):
        plan={'id':7,'snapshot_run_id':self.result['run_id'],'status':'awaiting_owner',
              'executive_summary':'Prioritize timely rebooking.','decision':'act',
              'plan':{'observations':[{'claim':'Customers are due.','evidence_refs':['e1']}],
                      'hypotheses':[{'statement':'A reminder may help.','test':'Count bookings.'}]},
              'critique':{'issues':[{'message':'Avoid overpromising.'}]},
              'validation':{'valid':True,'violations':[]},
              'tool_calls':[{'tool_name':'inspect_opportunity','result_id':'e1','result':{'audience_count':12}}],
              'initiatives':[{'objective':'Rebook','rationale':'Service-cycle evidence.'}],
              'rejected_opportunities':[{'reason':'Insufficient evidence.'}],
              'owner_questions':[{'question':'Preferred tone?','required_field':'tone','status':'open','answer':'Do not share this answer'}]}
        async def run():
            send=AsyncMock(); planning=AsyncMock()
            with patch('growth_agent.repositories.PlanningRepository.latest_plan',return_value=plan):
                result=await tools.execute(self.sid,'get_planning_evidence',{},send,planning)
            self.assertEqual(result['summary'],plan['executive_summary'])
            for key in ['critique','validation','tool_calls','initiatives','rejected_opportunities']:
                self.assertEqual(result[key],plan[key])
            self.assertEqual(result['observations'],plan['plan']['observations'])
            self.assertEqual(result['hypotheses'],plan['plan']['hypotheses'])
            self.assertNotIn('answer',result['owner_questions'][0])
            send.assert_awaited_once_with('dashboard.focus',{'section':'planning_trace','run_id':self.result['run_id']})
            planning.assert_not_awaited()
        asyncio.run(run())

    def test_missing_trace_is_explicit_and_never_starts_a_review(self):
        async def run():
            planning=AsyncMock()
            result=await tools.execute(self.sid,'get_planning_evidence',{},AsyncMock(),planning)
            self.assertFalse(result['available']); self.assertEqual(result['status'],'not_run')
            planning.assert_not_awaited()
        asyncio.run(run())

    def test_trace_refuses_stale_or_private_evidence(self):
        with patch('growth_agent.repositories.PlanningRepository.latest_plan',return_value={'plan':{},'executive_summary':'Email customer@example.test'}):
            with self.assertRaisesRegex(ValueError,'personal identifiers'):
                asyncio.run(tools.execute(self.sid,'get_planning_evidence',{},AsyncMock(),AsyncMock()))
        with patch.dict('os.environ',{},clear=True): runtime.run_agent(CUSTOMERS,APPOINTMENTS+'4,1,2026-03-15,Haircut,1000\n')
        send=AsyncMock()
        with self.assertRaisesRegex(ValueError,'newer data'):
            asyncio.run(tools.execute(self.sid,'get_planning_evidence',{},send,AsyncMock()))
        send.assert_not_awaited()

    def test_voice_review_waits_for_the_saved_result_without_importing(self):
        async def run():
            job={'job_id':'test-job','status':'running'}
            planning=AsyncMock(return_value=job); send=AsyncMock()
            with patch('live_agent.analysis.analyse_change',new_callable=AsyncMock) as analyse:
                task=asyncio.create_task(tools.execute(self.sid,'start_planning',{},send,planning))
                await asyncio.sleep(.01)
                self.assertFalse(task.done())
                send.assert_any_await('planning.started',{'job_id':'test-job','run_id':self.result['run_id']})
                job.update(status='completed',result={'status':'awaiting_owner','plan_id':3,'campaign_ids':[self.cid],'summary':'Saved review.'})
                result=await task
                self.assertEqual(result['status'],'completed')
                self.assertEqual(result['summary'],'Saved review.')
                self.assertEqual(result['run_id'],self.result['run_id'])
                analyse.assert_not_awaited()
        asyncio.run(run())

    def test_voice_review_reports_failed_and_blocked_outcomes(self):
        async def run():
            for job,result_status in [
                ({'job_id':'f','status':'failed','error':'Review failed.'},'failed'),
                ({'job_id':'b','status':'completed','result':{'status':'blocked','plan_id':4,'campaign_ids':[],'summary':'Policy blocked this plan.'}},'completed')]:
                result=await tools.execute(self.sid,'start_planning',{},AsyncMock(),AsyncMock(return_value=job))
                self.assertEqual(result['status'],result_status)
                if result_status=='completed':
                    self.assertEqual(result['planning_status'],'blocked')
                    self.assertEqual(result['campaign_ids'],[])
        asyncio.run(run())

    def test_disabled_planner_reports_error_before_starting_work(self):
        with TestClient(app) as client, patch.dict('os.environ',{'PROACTIVE_PLANNER_ENABLED':'0'}), patch('growth_agent.runtime.run_proactive_planning') as planner:
            client.get('/')
            response=client.post('/api/planning-runs',json={},headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code,400)
            self.assertIn('disabled',response.json()['error'])
            planner.assert_not_called()

    def test_show_campaigns_navigates_to_saved_campaigns_without_new_analysis(self):
        async def run():
            send=AsyncMock(); planning=AsyncMock()
            with patch('live_agent.analysis.analyse_change',new_callable=AsyncMock) as analyse:
                result=await tools.execute(self.sid,'list_review_campaigns',{},send,planning)
                analyse.assert_not_awaited()
            self.assertEqual(result['run_id'],self.result['run_id'])
            self.assertEqual([c['id'] for c in result['campaigns']],[c['id'] for c in self.result['campaigns']])
            send.assert_awaited_once_with('dashboard.focus',{'section':'campaigns','run_id':self.result['run_id']})
            planning.assert_not_awaited()
            from growth_agent.tools.privacy import assert_model_safe
            assert_model_safe(result)
        asyncio.run(run())

    def test_show_campaigns_refuses_stale_evidence_without_navigation(self):
        with patch.dict('os.environ',{},clear=True): runtime.run_agent(CUSTOMERS,APPOINTMENTS+'4,1,2026-03-15,Haircut,1000\n')
        send=AsyncMock()
        with self.assertRaisesRegex(ValueError,'newer data'):
            asyncio.run(tools.execute(self.sid,'list_review_campaigns',{},send,AsyncMock()))
        send.assert_not_awaited()

    def test_business_summary_focuses_metrics_with_authoritative_private_safe_facts(self):
        async def run():
            send=AsyncMock()
            result=await tools.execute(self.sid,'get_business_summary',{},send,AsyncMock())
            self.assertEqual(result['summary'],self.result['summary'])
            self.assertEqual(result['decisions_waiting'],sum(c['status'] in {'suggested','awaiting_approval'} for c in self.result['campaigns']))
            send.assert_awaited_once_with('dashboard.focus',{'section':'summary','run_id':self.result['run_id']})
            from growth_agent.tools.privacy import assert_model_safe
            assert_model_safe(result)
            self.assertNotIn('Aarav',json.dumps(result))
        asyncio.run(run())

    def test_business_summary_refuses_stale_session_without_navigation(self):
        with patch.dict('os.environ',{},clear=True): runtime.run_agent(CUSTOMERS,APPOINTMENTS+'4,1,2026-03-15,Haircut,1000\n')
        send=AsyncMock()
        with self.assertRaisesRegex(ValueError,'newer data'):
            asyncio.run(tools.execute(self.sid,'get_business_summary',{},send,AsyncMock()))
        send.assert_not_awaited()

    def test_origin_cookie_and_disabled_voice(self):
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/latest').status_code,401)
            self.assertEqual(client.get('/',headers={'host':'evil.test'}).status_code,403)
            client.get('/')
            self.assertEqual(client.post('/api/run-agent',json={}).status_code,403)
            with client.websocket_connect('/ws/live',headers={'Origin':'http://testserver'}) as ws:
                self.assertEqual(ws.receive_json()['type'],'session.error')
    def test_dashboard_replays_while_voice_off(self):
        with TestClient(app) as client:
            client.get('/')
            with client.websocket_connect('/ws/dashboard',headers={'Origin':'http://testserver'}) as ws:
                ws.send_json({'cursor':0}); self.assertEqual(ws.receive_json()['type'],'dashboard.resync')
                event=ws.receive_json()
                self.assertIn(event['type'],{'campaign.changed','analysis.completed'})
                self.assertTrue(event['replayed'])
                with runtime.connect() as con:
                    cursor=con.execute('SELECT max(cursor) FROM dashboard_event_outbox').fetchone()[0]
                    events.append(con,'planning.completed',self.result['run_id'])
                while True:
                    fresh=ws.receive_json()
                    if fresh.get('cursor',0)>cursor: break
                self.assertEqual(fresh['type'],'planning.completed')
                self.assertFalse(fresh['replayed'])
    def test_confirmation_requires_matching_action_and_campaign(self):
        proposal={'campaign_id':1,'action':'approve'}
        for text in ['yes','reject campaign 1','do not approve campaign 1','approve campaign 12']:
            self.assertFalse(protocol.explicit_confirmation(text,proposal),text)
        self.assertTrue(protocol.explicit_confirmation('Confirm campaign one',proposal))
        self.assertTrue(protocol.explicit_confirmation('Approve campaign 1',proposal))
    def test_dashboard_rejects_version_the_owner_did_not_see(self):
        with TestClient(app) as client:
            client.get('/')
            with runtime.connect() as con: con.execute('UPDATE campaigns SET message=message WHERE id=?',(self.cid,))
            response=client.post(f'/api/campaigns/{self.cid}/decision',json={'action':'create','expected_version':1},headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code,400)
            self.assertEqual(runtime.campaign_detail(self.cid)['status'],'suggested')
    def test_fake_cloud_audio_tool_and_stop(self):
        class FakeLive:
            def __init__(self): self.sent=[]; self.response=asyncio.Event()
            async def send_client_content(self,**kwargs): self.welcome=kwargs
            async def send_realtime_input(self,**kwargs): self.sent.append(kwargs)
            async def send_tool_response(self,**kwargs): self.response.set()
            async def receive(self):
                fc=NS(id='read1',name='get_weekly_snapshot',args={})
                yield NS(usage_metadata=None,server_content=None,tool_call=NS(function_calls=[fc]),tool_call_cancellation=None)
                await self.response.wait()
                yield NS(usage_metadata=None,server_content=NS(interrupted=False,input_transcription=None,output_transcription=NS(text='Ready'),model_turn=NS(parts=[NS(inline_data=NS(data=b'\0\0'))]),turn_complete=True),tool_call=None,tool_call_cancellation=None)
                await asyncio.Event().wait()
        async def run():
            live=FakeLive()
            class Connect:
                async def __aenter__(self): return live
                async def __aexit__(self,*args): pass
            client=NS(aio=NS(live=NS(connect=lambda **kwargs:Connect()),aclose=AsyncMock()))
            done=asyncio.Event()
            class WS:
                count=0
                async def receive(self):
                    self.count+=1
                    if self.count==1: return {'type':'websocket.receive','bytes':b'\0\0'}
                    await done.wait(); return {'type':'websocket.receive','text':'{"type":"session.stop"}'}
                async def send_bytes(self,data): done.set()
            sent=[]
            async def send(kind,data): sent.append(kind)
            await bridge(WS(),self.sid,send,AsyncMock(),Config(enabled=True,project='fake-project'),client)
            self.assertIn('SESSION_START',json.dumps(live.welcome)); self.assertIn('Do not give business facts, recommendations, or call any tools',json.dumps(live.welcome)); self.assertIn('tool.finished',sent); self.assertIn('transcript.partial',sent); self.assertTrue(live.sent)
            client.aio.aclose.assert_awaited_once()
        asyncio.run(run())

    def stage_next_snapshot(self):
        inbox = runtime.DATA_DIR / 'inbox'
        inbox.mkdir()
        (inbox / 'customers.csv').write_text(CUSTOMERS)
        (inbox / 'appointments.csv').write_text(
            APPOINTMENTS + '4,1,2026-03-15,Haircut,1000\n'
        )

    def test_explain_steps_opens_evidence_and_returns_recorded_actions(self):
        async def run():
            send, planning = AsyncMock(), AsyncMock()
            result = await tools.execute(self.sid, 'explain_steps', {}, send, planning)
            send.assert_awaited_once_with('dashboard.focus', {'section':'steps','run_id':self.result['run_id']})
            self.assertTrue(result['analysis_steps'])
            self.assertFalse(result['planning_trace_available'])
            self.assertIn('run_completed', {step['event_type'] for step in result['analysis_steps']})
            from growth_agent.tools.privacy import assert_model_safe
            assert_model_safe(result)
            planning.assert_not_awaited()
        asyncio.run(run())

    def test_explain_steps_does_not_navigate_to_mismatched_evidence(self):
        with patch.dict('os.environ',{},clear=True):
            runtime.run_agent(CUSTOMERS,APPOINTMENTS+'4,1,2026-03-15,Haircut,1000\n')
        send = AsyncMock()
        with self.assertRaisesRegex(ValueError, 'newer data'):
            asyncio.run(tools.execute(self.sid,'explain_steps',{},send,AsyncMock()))
        send.assert_not_awaited()

    def test_reset_restores_history_archives_actions_and_preserves_session(self):
        import sqlite3
        (runtime.DATA_DIR/'demo-runtime.json').write_text(json.dumps({'fixture':'week-on-week-growth-story'}))
        aid = self.propose()
        actions.confirm(self.sid, aid, ui=True)
        with runtime.connect() as con:
            old_cursor = con.execute('SELECT max(cursor) FROM dashboard_event_outbox').fetchone()[0]
        with TestClient(app) as client:
            client.get('/')
            browser_sid = client.cookies.get('smb_session')
            response=client.post('/api/demo/reset',json={'confirm':True},headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()['run_id'],3)
            latest = client.get('/api/latest').json()
            self.assertEqual(latest['run_id'],3)
            self.assertEqual(latest['summary']['customers'],75)
            self.assertEqual(latest['campaigns'],[])
            self.assertEqual(context.get(browser_sid)['run_id'],3)
            with runtime.connect() as con:
                reset_events = events.since(con,old_cursor)
                self.assertEqual([e['type'] for e in reset_events],['demo.reset'])
                self.assertEqual(con.execute('SELECT count(*) FROM action_receipts').fetchone()[0],0)
            archives=list((runtime.DATA_DIR/'backups').glob('*.sqlite3'))
            self.assertEqual(len(archives),1)
            with sqlite3.connect(archives[0]) as archived:
                self.assertEqual(archived.execute('SELECT count(*) FROM action_receipts').fetchone()[0],1)
            self.assertTrue((runtime.DATA_DIR/'inbox/appointments.csv').is_file())
            with patch.dict('os.environ',{},clear=True): result=runtime.run_scheduled()
            self.assertEqual(result['run_id'],4)
            self.assertEqual(result['summary']['customers'],87)
            self.assertEqual(result['campaigns'][2]['service_family'],'New Year')

    def test_reset_requires_explicit_confirmation_and_demo_runtime(self):
        with TestClient(app) as client:
            client.get('/')
            for data in ({}, {'confirm':True}):
                response=client.post('/api/demo/reset',json=data,headers={'Origin':'http://testserver'})
                self.assertEqual(response.status_code,400)
            self.assertEqual(runtime.latest_dashboard()['run_id'],self.result['run_id'])

    def test_reset_refuses_active_voice_or_mutations(self):
        from live_agent import maintenance
        from live_agent.app import voice_sessions
        with TestClient(app) as client:
            client.get('/')
            with maintenance.operation():
                response=client.post('/api/demo/reset',json={'confirm':True},headers={'Origin':'http://testserver'})
                self.assertEqual(response.status_code,400)
            voice_sessions.add(self.sid)
            try:
                response=client.post('/api/demo/reset',json={'confirm':True},headers={'Origin':'http://testserver'})
                self.assertEqual(response.status_code,400)
            finally: voice_sessions.discard(self.sid)

    def test_failed_reset_preserves_current_demo_and_releases_admission(self):
        from live_agent import maintenance
        (runtime.DATA_DIR/'demo-runtime.json').write_text(json.dumps({'fixture':'week-on-week-growth-story'}))
        with TestClient(app) as client, patch('live_agent.demo.subprocess.run',return_value=NS(returncode=1)):
            client.get('/')
            response=client.post('/api/demo/reset',json={'confirm':True},headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code,400)
            self.assertFalse(maintenance.resetting())
            self.assertEqual(runtime.latest_dashboard()['run_id'],self.result['run_id'])

    def test_analysis_tool_advances_context_and_invalidates_old_proposal(self):
        aid = self.propose()
        self.stage_next_snapshot()
        async def run():
            send = AsyncMock()
            with patch.dict('os.environ', {}, clear=True):
                result = await tools.execute(self.sid, 'analyse_change', {}, send, AsyncMock())
                repeated = await tools.execute(self.sid, 'analyse_change', {}, send, AsyncMock())
            self.assertGreater(result['run_id'], self.result['run_id'])
            self.assertEqual(context.get(self.sid)['run_id'], result['run_id'])
            self.assertTrue(actions.status(self.sid, aid)['canceled'])
            self.assertEqual(repeated['run_id'], result['run_id'])
            self.assertTrue(repeated['idempotent_replay'])
            self.assertNotIn('Aarav', json.dumps(result))
            from growth_agent.tools.privacy import assert_model_safe
            assert_model_safe(result)
            send.assert_any_await('context.changed', {'run_id':result['run_id']})
            send.assert_any_await('dashboard.focus', {'section':'campaigns','run_id':result['run_id']})
            snapshot = await tools.execute(self.sid, 'get_weekly_snapshot', {}, send, AsyncMock())
            self.assertEqual(snapshot['weekly_snapshot']['run_id'], result['run_id'])
        asyncio.run(run())

    def test_analysis_tool_reports_missing_inbox_without_advancing(self):
        async def run():
            send=AsyncMock()
            with self.assertRaisesRegex(ValueError, 'customers.csv'):
                await tools.execute(self.sid, 'analyse_change', {}, send, AsyncMock())
            send.assert_not_awaited()
            self.assertEqual(context.get(self.sid)['run_id'], self.result['run_id'])
        asyncio.run(run())

    def test_polling_connection_can_read_while_analysis_has_a_writer_lock(self):
        with runtime.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            writer.execute("UPDATE agent_runs SET trigger=trigger WHERE id=?",(self.result['run_id'],))
            # Opening a dashboard/voice connection must not rebuild an index.
            reader=runtime.connect()
            try:
                self.assertIsNotNone(runtime.dashboard_for_run(reader,self.result['run_id']))
            finally:
                reader.close()

    def test_slow_cloud_draft_does_not_block_dashboard_or_voice_writes(self):
        import threading
        from planning_files import server
        self.stage_next_snapshot()
        entered=threading.Event(); release=threading.Event()
        original=server.gemini_draft
        def slow_draft(payload):
            entered.set()
            if not release.wait(10): raise RuntimeError('Test draft was not released')
            return original(payload)
        with patch.dict('os.environ',{},clear=True), patch('planning_files.server.gemini_draft',side_effect=slow_draft), ThreadPoolExecutor(1) as pool:
            future=pool.submit(runtime.run_scheduled)
            try:
                self.assertTrue(entered.wait(2))
                self.assertEqual(runtime.latest_dashboard()['run_id'],self.result['run_id'])
                actions.readback(self.sid,False)
                # Admission/session reads and interruption invalidation remain available.
                self.assertEqual(context.get(self.sid)['run_id'],self.result['run_id'])
            finally:
                release.set()
            self.assertGreater(future.result(timeout=5)['run_id'],self.result['run_id'])

    def test_analysis_runs_off_audio_event_loop(self):
        import threading
        from live_agent.analysis import analyse_change
        started, release = threading.Event(), threading.Event()
        def slow_analysis():
            started.set()
            if not release.wait(2): raise AssertionError('Event loop did not release analysis')
            return self.result
        async def run():
            with patch.object(runtime, 'run_scheduled', side_effect=slow_analysis):
                task = asyncio.create_task(analyse_change(self.sid))
                try:
                    for _ in range(100):
                        if started.is_set(): break
                        await asyncio.sleep(.005)
                    self.assertTrue(started.is_set())
                    self.assertFalse(task.done())
                finally:
                    release.set()
                self.assertEqual((await task)['run_id'], self.result['run_id'])
        asyncio.run(run())

    def test_dashboard_cta_uses_shared_analysis_service(self):
        with TestClient(app) as client, patch(
            'live_agent.analysis.analyse_change', new_callable=AsyncMock,
            return_value=self.result,
        ) as analyse:
            client.get('/')
            response = client.post('/api/run-proactive', json={}, headers={'Origin':'http://testserver'})
            self.assertEqual(response.status_code, 200)
            analyse.assert_awaited_once_with(client.cookies.get('smb_session'), advance_context=True)

    def test_message_edit_tool_only_saves_after_confirmation(self):
        actions.confirm(self.sid, self.propose(), ui=True)
        before = runtime.campaign_detail(self.cid)
        message = 'Hi {{first_name}}, make time for your next visit. Reply to reserve a preferred time.'
        async def run():
            send = AsyncMock()
            result = await tools.execute(self.sid, 'edit_campaign_message', {
                'campaign_id':self.cid, 'message':message,
            }, send, AsyncMock())
            send.assert_any_await('action.proposed', result)
            send.assert_any_await('dashboard.focus',{'campaign_id':self.cid,'run_id':self.result['run_id']})
            self.assertEqual(runtime.campaign_detail(self.cid)['message'], before['message'])
            with self.assertRaisesRegex(ValueError, 'readback'):
                actions.confirm(self.sid, result['action_id'])
            actions.readback(self.sid, True)
            receipt = actions.confirm(self.sid, result['action_id'])
            self.assertTrue(receipt['committed'])
            updated = runtime.campaign_detail(self.cid)
            self.assertEqual(updated['message'], message)
            self.assertEqual(updated['offer'], before['offer'])
            self.assertEqual(updated['status'], 'awaiting_approval')
            self.assertEqual(updated['version'], before['version'] + 1)
            self.assertEqual(actions.confirm(self.sid, result['action_id']), receipt)
            self.assertTrue(protocol.explicit_confirmation('Edit campaign 1', {'campaign_id':1,'action':'edit'}))
            self.assertFalse(protocol.explicit_confirmation('Approve campaign 1', {'campaign_id':1,'action':'edit'}))
        asyncio.run(run())

    def test_live_agent_can_edit_suggested_copy_without_creating_or_approving(self):
        before=runtime.campaign_detail(self.cid)
        message='Hi {{first_name}}, reply to book your next visit.'
        result=asyncio.run(tools.execute(self.sid,'edit_campaign_message',{
            'campaign_id':self.cid,'message':message,
        },AsyncMock(),AsyncMock()))
        self.assertEqual(runtime.campaign_detail(self.cid),before)
        with self.assertRaisesRegex(ValueError,'readback'):
            actions.confirm(self.sid,result['action_id'])
        actions.readback(self.sid,True)
        receipt=actions.confirm(self.sid,result['action_id'])
        updated=runtime.campaign_detail(self.cid)
        self.assertEqual(updated['message'],message)
        self.assertEqual(updated['status'],'suggested')
        self.assertEqual(updated['offer'],before['offer'])
        self.assertFalse(updated['draft_created_at'])
        self.assertFalse(receipt['delivered'])
        self.assertEqual(updated['version'],before['version']+1)

    def test_proactive_layer_is_removed_from_dashboard_and_tools(self):
        self.assertNotIn('get_proactive_briefing',tools.SCHEMAS)
        with TestClient(app) as client:
            client.get('/')
            result=client.get('/api/latest').json()
        self.assertNotIn('next_action',result)
        self.assertNotIn('recommendation',result)
        summary=asyncio.run(tools.execute(self.sid,'get_business_summary',{},AsyncMock(),AsyncMock()))
        self.assertNotIn('recommendation',summary)

    def test_message_edit_rejects_invalid_claims(self):
        async def edit(message):
            return await tools.execute(self.sid, 'edit_campaign_message', {
                'campaign_id':self.cid, 'message':message,
            }, AsyncMock(), AsyncMock())
        actions.confirm(self.sid, self.propose(), ui=True)
        before = runtime.campaign_detail(self.cid)
        with self.assertRaisesRegex(ValueError, 'unsupported price or discount'):
            asyncio.run(edit('Hi {{first_name}}, enjoy 50% off. Reply to book.'))
        self.assertEqual(runtime.campaign_detail(self.cid), before)

    def test_message_edit_rejects_concurrent_dashboard_changes(self):
        actions.confirm(self.sid, self.propose(), ui=True)
        result = asyncio.run(tools.execute(self.sid, 'edit_campaign_message', {
            'campaign_id':self.cid,
            'message':'Hi {{first_name}}, your next visit is waiting. Reply to book.',
        }, AsyncMock(), AsyncMock()))
        with runtime.connect() as con:
            con.execute('UPDATE campaigns SET message=message WHERE id=?', (self.cid,))
        with self.assertRaisesRegex(ValueError, 'changed'):
            actions.confirm(self.sid, result['action_id'], ui=True)

if __name__=='__main__': unittest.main()
