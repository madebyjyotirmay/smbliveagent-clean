import secrets
import time
import agent_runtime as runtime

def create():
    with runtime.connect() as con:
        run = con.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
        sid = secrets.token_urlsafe(32)
        con.execute('INSERT INTO live_sessions(id,run_id,expires) VALUES(?,?,?)',(sid,run,time.time()+43200))
    return get(sid)

def get(sid):
    with runtime.connect() as con:
        row=con.execute('SELECT * FROM live_sessions WHERE id=? AND expires>?',(sid,time.time())).fetchone()
    if not row: raise ValueError('Session expired; reload the dashboard')
    return dict(row)

def campaign(con, ctx, campaign_id):
    row=con.execute("SELECT * FROM campaigns WHERE id=? AND (run_id=? OR id IN (SELECT campaign_id FROM run_campaigns WHERE run_id=?))",(campaign_id,ctx['run_id'],ctx['run_id'])).fetchone()
    if not row: raise ValueError('Campaign is outside this session run')
    return dict(row)
