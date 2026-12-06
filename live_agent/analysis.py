"""Shared inbox analysis for the dashboard and the Live assistant."""
import asyncio

import agent_runtime as runtime

from .context import get
from .maintenance import run_sync


async def analyse_change(sid, *, advance_context=True):
    # Analysis can draft campaigns and call the text model. Keep audio reception
    # on the event loop while the existing, idempotent business service runs.
    get(sid)
    result = await asyncio.to_thread(run_sync, runtime.run_scheduled)
    if advance_context:
        with runtime.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            latest = con.execute(
                "SELECT max(id) FROM agent_runs WHERE status='completed'"
            ).fetchone()[0]
            if latest != result['run_id']:
                raise ValueError('A newer analysis completed; analyse change again before acting')
            current = con.execute(
                'SELECT run_id FROM live_sessions WHERE id=?', (sid,)
            ).fetchone()
            if current['run_id'] != result['run_id']:
                con.execute(
                    'UPDATE live_action_proposals SET canceled=1 WHERE session_id=?', (sid,)
                )
                con.execute(
                    'UPDATE live_sessions SET run_id=?,selected_campaign_id=NULL WHERE id=?',
                    (result['run_id'], sid),
                )
    return result
