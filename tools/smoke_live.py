"""Opt-in cloud smoke: synthetic PCM in, audio/transcript and a read tool out.
Run with .venv/bin/python -m tools.smoke_live --run. No CRM or microphone data sent.
"""
import argparse
import asyncio
import json
import os
import subprocess
from google import genai
from google.genai import types
from live_agent.config import Config
from live_agent.tools import declarations
from live_agent.session import error_category

async def smoke():
    cfg=Config()
    project=cfg.project or subprocess.check_output(['gcloud','config','get-value','project'],stderr=subprocess.DEVNULL,text=True).strip()
    client=genai.Client(vertexai=True,project=project,location=cfg.location,http_options={'api_version':cfg.api_version})
    result={'sdk':'2.20.0','model':cfg.model,'region':cfg.location,'api_version':cfg.api_version,'audio_input':False,'audio_output':False,'transcript':False,'read_tool':False}
    try:
        async with client.aio.live.connect(model=cfg.model,config={
            'response_modalities':['AUDIO'],'input_audio_transcription':{},'output_audio_transcription':{},
            'system_instruction':'Call get_weekly_snapshot, then briefly say the customer count. This is a synthetic test.',
            'tools':[{'function_declarations':declarations()}],
        }) as live:
            await live.send_realtime_input(audio=types.Blob(data=b'\0\0'*1600,mime_type='audio/pcm;rate=16000'))
            result['audio_input']=True
            await live.send_realtime_input(audio_stream_end=True)
            await live.send_client_content(turns={'role':'user','parts':[{'text':'Use get_weekly_snapshot to check how many customers we have and tell me aloud.'}]},turn_complete=True)
            async def receive():
                while not all(result[k] for k in ('audio_output','transcript','read_tool')):
                    async for msg in live.receive():
                        if msg.data: result['audio_output']=True
                        if msg.server_content and msg.server_content.output_transcription: result['transcript']=True
                        if msg.tool_call:
                            responses=[]
                            for call in msg.tool_call.function_calls:
                                if call.name!='get_weekly_snapshot': raise ValueError('Unexpected tool')
                                result['read_tool']=True
                                responses.append(types.FunctionResponse(id=call.id,name=call.name,response={'customer_count':24}))
                            await live.send_tool_response(function_responses=responses)
            await asyncio.wait_for(receive(),35)
        result['status']='passed'
    except Exception as exc:
        result.update(status='failed',category=error_category(exc))
    finally: await client.aio.aclose()
    print(json.dumps(result,indent=2))
    return result['status']=='passed'

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--run',action='store_true',required=True); parser.parse_args()
    raise SystemExit(0 if asyncio.run(smoke()) else 1)
