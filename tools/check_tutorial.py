"""Exercise the documentation's API, mappings, action and merged configurations."""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from http.cookiejar import CookieJar
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from urllib.request import HTTPCookieProcessor, Request, build_opener

import yaml

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from backend.adapter_registry import discover
from backend.configuration_loader import merge_config
from backend.configuration_types import load_yaml
from backend.dashboard_core import Dashboard


def exercise_controller(config):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix='declarack-docs-test-') as directory, tempfile.TemporaryFile() as logs:
        path=Path(directory)/'config.yaml';path.write_text(json.dumps(config))
        password=secrets.token_urlsafe(24)
        env={**{key:value for key,value in os.environ.items() if not key.startswith(('DECLARACK_','SWARMDECK_'))},'DECLARACK_CONFIG':str(path),'DECLARACK_DATA':str(Path(directory)/'data'),'DECLARACK_PASSWORD':password,'PORT':str(port),'HOST':'127.0.0.1'}
        env.pop('DECLARACK_MODE',None);env.pop('SWARMDECK_MODE',None)
        process=subprocess.Popen([sys.executable,'-m','backend.server'],cwd=ROOT,env=env,stdout=logs,stderr=logs)
        headers={'Content-Type':'application/json','X-Declarack-Action':'1'}
        client=build_opener(HTTPCookieProcessor(CookieJar()))
        def request(path,body=None):
            data=json.dumps(body).encode() if body is not None else None
            with client.open(Request(f'http://127.0.0.1:{port}/api/v1/'+path,headers=headers,data=data),timeout=3) as response:return json.load(response)
        try:
            deadline=time.monotonic()+15
            while True:
                try:request('auth/session');break
                except OSError:
                    if process.poll() is not None or time.monotonic()>deadline:
                        logs.seek(0);raise AssertionError('Tutorial controller did not start: '+logs.read().decode())
                    time.sleep(.1)
            session=request('auth/login',{'username':'admin','password':password})
            headers['X-Declarack-CSRF']=session['csrf_token']
            targets=request('targets')
            assert len(targets['targets'])==2
            rows=request('targets/training/operations/tutorial.team-apps.list/run',{'team':'product'})['result']['items']
            assert [item['id'] for item in rows]==['portal']
            previous=request('targets/training/operations/tutorial.apps.inspect/run',{'id':'api'})['result']['restarts']
            changed=request('targets/training/operations/tutorial.apps.restart/run',{'id':'api'})['result']
            assert changed['restarts']==previous+1
            result=request('checks/tutorial-readiness/run',{})
            assert result['check']['state']=='healthy' and result['history']
            print('Tutorial controller verified: authenticated startup, dependent lookup, confirmed-action endpoint and persisted healthy check.')
        finally:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait()


def main():
    spec=spec_from_file_location('training_api',ROOT/'examples/tutorial-api/server.py');module=module_from_spec(spec);spec.loader.exec_module(module)
    os.environ['NO_PROXY']='127.0.0.1,localhost,'+os.environ.get('NO_PROXY','')
    servers=[module.create_server(port=0,label=label) for label in ('Training','Staging')]
    threads=[threading.Thread(target=server.serve_forever,daemon=True) for server in servers]
    for thread in threads:thread.start()
    try:
        registry=discover([ROOT/'backend/adapters'],{})
        base=load_yaml(ROOT/'examples/tutorial-api/declarack.yaml')
        base['targets']['training']['base_url']=f'http://127.0.0.1:{servers[0].server_port}'
        model=(ROOT/'docs/site/start/configuration-model.md').read_text()
        example=yaml.safe_load(re.search(r'```yaml\n(.*?)\n```',model,re.S).group(1))
        Dashboard(example,registry)  # Validate the complete published configuration example without connecting.
        first=Dashboard(base,registry);first.probe('training')
        apps=first.run('training','tutorial.apps.list',{})['items'];assert len(apps)==3
        teams=first.run('training','tutorial.teams.list',{})['items'];assert len(teams)==2
        platform=first.run('training','tutorial.team-apps.list',{'team':'platform'})['items'];assert len(platform)==2
        changed=first.run('training','tutorial.apps.restart',{'id':'api'});assert changed['restarts']==1
        assert first.run('training','tutorial.apps.inspect',{'id':'api'})['restarts']==1
        merged=merge_config(base,load_yaml(ROOT/'examples/tutorial-api/dashboard.yaml'))
        merged['targets']['staging']['base_url']=f'http://127.0.0.1:{servers[1].server_port}'
        merged=merge_config(merged,load_yaml(ROOT/'examples/tutorial-api/checks.yaml'))
        dashboard=Dashboard(merged,registry);dashboard.probe('staging')
        assert dashboard.run('staging','tutorial.apps.inspect',{'id':'api'})['restarts']==0
        from backend.bulk_actions import evaluate
        data={'data':{name:dashboard.run(name,'tutorial.apps.list',{}) for name in ('training','staging')}}
        page=next(page for page in dashboard.public()['pages'] if page['id']=='tutorial-overview')
        blocks={block['id']:block for block in page['blocks']}
        assert evaluate(blocks['metric-1']['value'],data)==6
        chart=blocks['chart-1'];rows=evaluate(chart['rows'],data)
        tutorial=(ROOT/'docs/site/tutorials/dashboard.md').read_text()
        chart_example=next(yaml.safe_load(text) for text in re.findall(r'```yaml\n(.*?)\n```',tutorial,re.S) if 'id: chart-1' in text)
        assert chart_example['type']=='chart' and chart_example['chart']=='bar'
        assert evaluate(chart_example['rows'],data)==rows
        documented=merge_config(merged,{'pages':{'tutorial-overview':{'blocks':[chart_example]}}})
        Dashboard(documented,registry)
        assert [row['running'] for row in rows]==[2,2]
        assert evaluate('status="ok"',{'status':'ok'}) is True
        assert len(dashboard.checks)==1
        exercise_controller(merged)
        print('Tutorial verified: inventory, detail, action, dependent reads, independent targets, chart mappings and check configuration.')
    finally:
        for server in servers:server.shutdown();server.server_close()
        for thread in threads:thread.join()

if __name__=='__main__':main()
