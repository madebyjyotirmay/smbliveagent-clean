"""Start the local voice demo with existing ADC and the selected gcloud project."""
import os
import subprocess
import argparse
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--demo', action='store_true', help='Use the prepared Weeks 1–3 history and staged Week 4 inbox')
args = parser.parse_args()
if args.demo:
    runtime = Path(__file__).resolve().parents[1] / 'demo-data/week-on-week-growth-story/runtime'
    if not (runtime / 'salon_growth.sqlite3').is_file():
        raise SystemExit('Prepare the demo first: .venv/bin/python tools/prepare_hackathon_demo.py')
    os.environ['SMB_LIVE_DATA_DIR'] = str(runtime)

if not os.getenv('GOOGLE_CLOUD_PROJECT'):
    project=subprocess.check_output(['gcloud','config','get-value','project'],stderr=subprocess.DEVNULL,text=True).strip()
    if not project or project=='(unset)': raise SystemExit('Select a gcloud project or set GOOGLE_CLOUD_PROJECT first.')
    os.environ['GOOGLE_CLOUD_PROJECT']=project
os.environ['LIVE_ENABLED']='1'
# Enable on-request strategy reviews for the local voice demo. Explicit opt-out
# remains available, and this flag never starts a review by itself.
os.environ.setdefault('PROACTIVE_PLANNER_ENABLED','1')
from growth_agent.config import PlanningConfig
print(f"Gemini strategy planner: {'enabled' if PlanningConfig.from_env().enabled else 'disabled'} (on request only)",flush=True)
import uvicorn
uvicorn.run('live_agent.app:app',host='127.0.0.1',port=8787,ws_max_size=32768)
