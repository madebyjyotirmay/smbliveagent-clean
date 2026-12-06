"""Version checks, mutation, receipt and event commit atomically."""
import json
import secrets
import time
from datetime import datetime, timezone
import agent_runtime as runtime
from .context import campaign, get

KINDS={'create','approve','reject','premium','edit'}

def propose(sid, campaign_id, action, values=None):
    if action not in KINDS: raise ValueError('Unsupported action')
    ctx=get(sid)
    with runtime.connect() as con:
        con.execute('BEGIN IMMEDIATE')
        row=campaign(con,ctx,campaign_id)
        if row['status'] not in {'suggested','awaiting_approval'}: raise ValueError('Campaign is no longer reviewable')
        after={}
        if action=='premium':
            service=row['service_family'] or 'this service'
            after={'offer':f'Priority booking and a complimentary finishing touch for {service}', 'message':f'Hi {{{{first_name}}}}, plan your {service} visit with priority booking and a complimentary finishing touch. Reply to reserve a preferred time.'}
        if action=='edit':
            from planning_files.server import validate_message_against_offer
            after={'message':validate_message_against_offer((values or {}).get('message'),row['offer'])}
        summary=f"{action.title()} campaign #{campaign_id}, version {row['version']}. Audience: {row['eligible_count'] or 0}. Channel: {row['channel']}. Offer: {after.get('offer',row['offer'])}. Message: {after.get('message',row['message'])}. Approval does not send messages."
        aid=secrets.token_urlsafe(24)
        con.execute('UPDATE live_action_proposals SET canceled=1 WHERE session_id=?',(sid,))
        con.execute('INSERT INTO live_action_proposals(id,session_id,run_id,campaign_id,expected_version,action,values_json,summary,expires) VALUES(?,?,?,?,?,?,?,?,?)',(aid,sid,ctx['run_id'],campaign_id,row['version'],action,json.dumps(after),summary,time.time()+600))
    return {'action_id':aid,'summary':summary,'expected_version':row['version']}

def readback(sid, ready):
    with runtime.connect() as con:
        con.execute('UPDATE live_action_proposals SET ready=? WHERE session_id=? AND canceled=0',(int(ready),sid))

def cancel(sid, aid):
    with runtime.connect() as con:
        con.execute('UPDATE live_action_proposals SET canceled=1 WHERE id=? AND session_id=?',(aid,sid))
    return {'canceled':True}

def status(sid, aid):
    with runtime.connect() as con:
        row=con.execute('SELECT result_json FROM action_receipts WHERE action_id=? AND session_id=?',(aid,sid)).fetchone()
        if row: return json.loads(row[0])
        row=con.execute('SELECT id,summary,action,campaign_id,ready,canceled FROM live_action_proposals WHERE id=? AND session_id=?',(aid,sid)).fetchone()
        if not row: raise ValueError('Action not found')
        return dict(row)

def confirm(sid, aid, *, ui=False):
    ctx=get(sid)
    con=runtime.connect()
    try:
        con.execute('BEGIN IMMEDIATE')
        old=con.execute('SELECT result_json FROM action_receipts WHERE action_id=? AND session_id=?',(aid,sid)).fetchone()
        if old: return json.loads(old[0])
        p=con.execute('SELECT * FROM live_action_proposals WHERE id=? AND session_id=?',(aid,sid)).fetchone()
        if not p or p['canceled'] or p['expires']<time.time(): raise ValueError('Proposal canceled or expired; review again')
        if not ui and not p['ready']: raise ValueError('Complete a fresh readback before confirming')
        latest=con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
        if latest!=p['run_id'] or ctx['run_id']!=p['run_id']: raise ValueError('New analysis available; reload and review again')
        row=campaign(con,ctx,p['campaign_id'])
        if row['version']!=p['expected_version']: raise ValueError('Campaign changed; review the new version')
        if row['stale_after'] and datetime.fromisoformat(row['stale_after'])<=datetime.now(timezone.utc): raise ValueError('Campaign expired')
        after=json.loads(p['values_json'])
        if p['action']=='premium':
            if row['status'] not in {'suggested','awaiting_approval'}: raise ValueError('Campaign no longer reviewable')
            con.execute("UPDATE campaigns SET offer=?,message=?,fixed_discount_pct=0,source='Owner-confirmed premium revision',updated_at=? WHERE id=?",(after['offer'],after['message'],runtime.now(),row['id']))
            runtime.record_event(con,'campaign_revised','action','Campaign revised','Owner confirmed premium revision',run_id=p['run_id'],campaign_id=row['id'])
        else:
            runtime.record_owner_decision(row['id'],p['action'],after.get('message'),transaction=con)
        updated=con.execute('SELECT status,version FROM campaigns WHERE id=?',(row['id'],)).fetchone()
        receipt={'action_id':aid,'campaign_id':row['id'],'status':updated['status'],'version':updated['version'],'committed':True,'delivered':False}
        con.execute('INSERT INTO action_receipts VALUES(?,?,?)',(aid,sid,json.dumps(receipt)))
        con.execute('UPDATE live_action_proposals SET canceled=1 WHERE id=?',(aid,))
        con.commit()
        return receipt
    except Exception:
        con.rollback(); raise
    finally: con.close()
