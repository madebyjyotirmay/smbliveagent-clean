"""Restore a prepared synthetic demo, retaining a complete database archive."""
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time

import agent_runtime as runtime

FIXTURE = 'week-on-week-growth-story'


def reset_demo():
    marker = runtime.DATA_DIR / 'demo-runtime.json'
    try:
        metadata = json.loads(marker.read_text())
    except (OSError, ValueError):
        raise ValueError('Reset is available only in a prepared synthetic demo runtime') from None
    if metadata.get('fixture') != FIXTURE:
        raise ValueError('This data directory is not a recognized demo runtime')
    root = Path(__file__).resolve().parents[1]
    # Prepare in another process: never swap global DB configuration underneath
    # the running web server or use cloud credentials to bootstrap fixture data.
    with tempfile.TemporaryDirectory(prefix='smb-demo-reset-') as tmp:
        prepared = Path(tmp) / 'runtime'
        try:
            result = subprocess.run(
                [sys.executable, str(root/'tools/prepare_hackathon_demo.py'), '--runtime', str(prepared)],
                capture_output=True, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise ValueError('Demo preparation failed; the existing database was preserved') from None
        if result.returncode:
            raise ValueError('Demo preparation failed; the existing database was preserved')
        archive_dir = runtime.DATA_DIR / 'backups'
        archive_dir.mkdir(exist_ok=True)
        archive = archive_dir / f'demo-{secrets.token_hex(12)}.sqlite3'
        with closing(sqlite3.connect(runtime.DB_PATH)) as current:
            sessions = current.execute(
                'SELECT id,expires FROM live_sessions WHERE expires>?', (time.time(),)
            ).fetchall()
            cursor = current.execute('SELECT coalesce(max(cursor),0) FROM dashboard_event_outbox').fetchone()[0]
            with closing(sqlite3.connect(archive)) as saved:
                current.backup(saved)
            with closing(sqlite3.connect(prepared/'salon_growth.sqlite3')) as fresh:
                run_id = fresh.execute("SELECT max(id) FROM agent_runs WHERE status='completed'").fetchone()[0]
                # Insert valid browser sessions and a monotonic reset event BEFORE
                # restoring. Readers see the complete old or complete new state.
                fresh.executemany('INSERT INTO live_sessions(id,run_id,expires) VALUES(?,?,?)',
                                  [(sid,run_id,expires) for sid,expires in sessions])
                fresh.execute('DELETE FROM dashboard_event_outbox')
                fresh.execute('INSERT INTO dashboard_event_outbox(cursor,type,run_id) VALUES(?,?,?)',
                              (cursor+1,'demo.reset',run_id))
                fresh.commit()
                # Ensure the next analysis uses the same known Week 4 and calendar.
                for name in ('customers.csv','appointments.csv'):
                    inbox = runtime.DATA_DIR/'inbox'
                    inbox.mkdir(exist_ok=True)
                    target = inbox/name
                    staged = target.with_suffix('.reset.tmp')
                    staged.write_bytes((prepared/'inbox'/name).read_bytes())
                    staged.replace(target)
                calendar = runtime.DATA_DIR/'seasonal_calendar.json'
                staged_calendar = calendar.with_suffix('.reset.tmp')
                staged_calendar.write_bytes((prepared/'seasonal_calendar.json').read_bytes())
                staged_calendar.replace(calendar)
                fresh.backup(current)
        return {'reset':True,'run_id':run_id,'backup_created':True}
