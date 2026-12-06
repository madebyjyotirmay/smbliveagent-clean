"""SQLite triggers keep campaign changes and the outbox in one transaction."""
import json

def install(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS dashboard_event_outbox (
      cursor INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL,
      run_id INTEGER, campaign_id INTEGER, version INTEGER,
      occurred_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
    CREATE TRIGGER IF NOT EXISTS live_campaign_update AFTER UPDATE ON campaigns
    WHEN NEW.version = OLD.version BEGIN
      UPDATE campaigns SET version=OLD.version+1 WHERE id=NEW.id;
      INSERT INTO dashboard_event_outbox(type,run_id,campaign_id,version)
        VALUES('campaign.changed',NEW.run_id,NEW.id,OLD.version+1);
    END;
    CREATE TRIGGER IF NOT EXISTS live_campaign_insert AFTER INSERT ON campaigns BEGIN
      INSERT INTO dashboard_event_outbox(type,run_id,campaign_id,version)
        VALUES('campaign.changed',NEW.run_id,NEW.id,NEW.version);
    END;
    CREATE TRIGGER IF NOT EXISTS live_analysis_complete AFTER UPDATE ON agent_runs
    WHEN NEW.status='completed' AND OLD.status!='completed' BEGIN
      INSERT INTO dashboard_event_outbox(type,run_id) VALUES('analysis.completed',NEW.id);
    END;
    CREATE TABLE IF NOT EXISTS live_sessions (
      id TEXT PRIMARY KEY, run_id INTEGER, selected_campaign_id INTEGER,
      expires REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS live_action_proposals (
      id TEXT PRIMARY KEY, session_id TEXT NOT NULL, run_id INTEGER NOT NULL,
      campaign_id INTEGER NOT NULL, expected_version INTEGER NOT NULL,
      action TEXT NOT NULL, values_json TEXT NOT NULL, summary TEXT NOT NULL,
      expires REAL NOT NULL, ready INTEGER DEFAULT 0, canceled INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS action_receipts (
      action_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, result_json TEXT NOT NULL);
    """)

def append(con, kind, run_id):
    con.execute('INSERT INTO dashboard_event_outbox(type,run_id) VALUES(?,?)', (kind,run_id))

def since(con, cursor):
    return [dict(row) for row in con.execute(
        'SELECT * FROM dashboard_event_outbox WHERE cursor>? ORDER BY cursor LIMIT 100', (cursor,))]
