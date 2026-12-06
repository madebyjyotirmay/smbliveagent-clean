"""Opt-in synthetic Live tool-selection check; never executes backend tools."""
import argparse
import asyncio
import json
import subprocess
from google import genai
from live_agent.config import Config
from live_agent.prompts import SYSTEM
from live_agent.tools import declarations


async def run():
    cfg=Config()
    project=cfg.project or subprocess.check_output(['gcloud','config','get-value','project'],stderr=subprocess.DEVNULL,text=True).strip()
    client=genai.Client(vertexai=True,project=project,location=cfg.location,http_options={'api_version':cfg.api_version})
    checks=[]
    try:
        for request,expected in [
            ('Run a Gemini strategy review on the current Week 3 snapshot. Do not analyse new data.','start_planning'),
            ('Why these campaigns? Explain these ideas to me.','get_planning_evidence'),
            ('Yeh campaign kyun? Yeh ideas samjhao.','get_planning_evidence'),
        ]:
            async with client.aio.live.connect(model=cfg.model,config={
                'response_modalities':['AUDIO'],'system_instruction':SYSTEM,
                'tools':[{'function_declarations':declarations()}],
            }) as live:
                await live.send_client_content(turns={'role':'user','parts':[{'text':request}]},turn_complete=True)
                async def first_tool():
                    while True:
                        async for message in live.receive():
                            if message.tool_call:
                                return message.tool_call.function_calls[0].name
                actual=await asyncio.wait_for(first_tool(),30)
                checks.append({'expected':expected,'actual':actual,'passed':actual==expected})
        print(json.dumps({'status':'passed' if all(c['passed'] for c in checks) else 'failed','executed_backend_tools':False,'checks':checks},indent=2))
        return all(c['passed'] for c in checks)
    finally:
        await client.aio.aclose()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true',required=True)
    parser.parse_args()
    raise SystemExit(0 if asyncio.run(run()) else 1)
