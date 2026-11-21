#!/usr/bin/env python3
"""Build or preview the standalone documentation site."""
import argparse
from html.parser import HTMLParser
import os
from pathlib import Path
import subprocess
import sys
import threading
import yaml
from urllib.parse import unquote,urlsplit
from docs_stage import ROOT,SOURCE,stage

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[];self.ids=set()
    def handle_starttag(self,tag,attrs):
        data=dict(attrs)
        if data.get('id'):self.ids.add(data['id'])
        for key in ('href','src'):
            if data.get(key):self.links.append(data[key])


def check_links(site):
    pages={}
    for path in site.rglob('*.html'):
        parser=Links();parser.feed(path.read_text());pages[path.resolve()]=parser
    failures=[]
    for page,parser in pages.items():
        for link in parser.links:
            parsed=urlsplit(link)
            if parsed.scheme or parsed.netloc:continue
            path=unquote(parsed.path)
            if path.startswith('/'):
                prefix=urlsplit(os.environ.get('DOCS_SITE_URL','https://daniellmorris.github.io/declarack/')).path
                if not path.startswith(prefix):failures.append(f'{page.relative_to(site)}: outside deployment prefix {link}');continue
                path=path[len(prefix):];target=(site/path).resolve()
            else:target=(page.parent/path).resolve() if path else page
            if target.is_dir():target=target/'index.html'
            if not target.is_relative_to(site):failures.append(f'{page.relative_to(site)}: outside site {link}');continue
            if not target.is_file():failures.append(f'{page.relative_to(site)}: missing {link}')
            elif parsed.fragment and target in pages and unquote(parsed.fragment) not in pages[target].ids:failures.append(f'{page.relative_to(site)}: missing anchor {link}')
    if failures:raise SystemExit('\n'.join(failures))
    print(f'Checked local links and anchors in {len(pages)} HTML pages.')


def configuration(source,output,environment,mode):
    class Loader(yaml.SafeLoader):pass
    def variable(loader,node):
        values=loader.construct_sequence(node)
        return environment.get(values[0],values[1] if len(values)>1 else '')
    Loader.add_constructor('!ENV',variable)
    config=yaml.load((ROOT/'mkdocs.yml').read_text(),Loader=Loader)
    config.update(docs_dir=str(source),site_dir=str(output))
    config.pop('watch',None) # The source stager watches original paths independently.
    target=ROOT/'.docs-build/serve/mkdocs.yml' if mode=='serve' else ROOT/'.docs-build/build.yml'
    target.parent.mkdir(parents=True,exist_ok=True)
    config.update(docs_dir=os.path.relpath(source,target.parent),site_dir=os.path.relpath(output,target.parent))
    content=yaml.safe_dump(config,sort_keys=False)
    if not target.exists() or target.read_text()!=content:target.write_text(content)
    return target


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['build','serve','check'],nargs='?',default='build')
    parser.add_argument('--port',type=int,default=9100)
    args=parser.parse_args()
    mode='serve' if args.command=='serve' else 'build'
    # A clean build must never remove the live server's output or cache.
    source=ROOT/'.docs-build/serve/source' if mode=='serve' else SOURCE
    output=ROOT/'.docs-build/serve/site' if mode=='serve' else ROOT/'.docs-build/site'
    stage(source);environment=dict(os.environ)
    if mode=='serve':environment['DOCS_SITE_URL']=f'http://127.0.0.1:{args.port}/'
    config=configuration(source,output,environment,mode)
    command=[sys.executable,'-m','zensical','serve','-f',str(config),'--dev-addr',f'127.0.0.1:{args.port}'] if mode=='serve' else [sys.executable,'-m','zensical','build','-f',str(config),'--strict','--clean']
    if mode=='serve':
        stop=threading.Event()
        def refresh_sources():
            previous_error=None
            while not stop.wait(.75):
                try:stage(source);configuration(source,output,environment,mode);previous_error=None
                except Exception as error:
                    if str(error)!=previous_error:print('Source staging: '+str(error),file=sys.stderr,flush=True)
                    previous_error=str(error)
        watcher=threading.Thread(target=refresh_sources,daemon=True);watcher.start()
        process=subprocess.Popen(command,cwd=ROOT,env=environment)
        try:process.wait()
        except KeyboardInterrupt:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait()
        finally:stop.set();watcher.join()
        if process.returncode not in (0,-15,-2,130):raise SystemExit(process.returncode)
    else:
        subprocess.run(command,cwd=ROOT,env=environment,check=True)
        check_links(output.resolve())

if __name__=='__main__':main()
