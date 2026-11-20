import React, { useEffect, useRef, useState } from 'react';
import { Terminal } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import '@xterm/xterm/css/xterm.css';
import { Alert, Button, Card, Input, Select } from './components/ui/primitives';

export default function ContainerTerminal({ action, entry, run, back, backLabel = 'Back to containers' }) {
  const host = useRef(null);
  const mounted = useRef(true);
  const session = useRef(null);
  const [shell, setShell] = useState('/bin/sh');
  const [user, setUser] = useState('');
  const [connected, setConnected] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState('Choose a shell installed in the container. Leave user blank to use its configured user.');
  const client = useRef(null);
  async function disconnect() {
    const token = session.current;
    session.current = null;
    setConnected(false);
    if (token) await run(action.terminal.close, {session: token}).catch(() => {});
    setStatus('Disconnected.');
  }
  useEffect(() => {
    mounted.current = true;
    const terminal = new Terminal({cursorBlink:true, screenReaderMode:true, fontSize:14, scrollback:2000, theme:{background:'#10141c'}});
    const fit = new FitAddon();
    terminal.loadAddon(fit);
    terminal.open(host.current);
    fit.fit();
    client.current = {terminal, fit};
    let queue = Promise.resolve();
    const input = terminal.onData(data => {
      const token = session.current;
      if (!token) return;
      const characters = Array.from(data);
      for (let offset=0; offset<characters.length; offset+=1024) {
        const part = characters.slice(offset, offset+1024).join('');
        queue = queue.then(() => session.current === token && run(action.terminal.write,{session:token,data:part}))
          .catch(err => setError(err.message));
      }
    });
    const observer = new ResizeObserver(() => {
      fit.fit();
      const token = session.current;
      if (token) run(action.terminal.resize,{session:token,cols:Math.min(300,Math.max(20,terminal.cols)),rows:Math.min(100,Math.max(5,terminal.rows))}).catch(err=>setError(err.message));
    });
    observer.observe(host.current);
    return () => { mounted.current=false; observer.disconnect(); input.dispose(); terminal.dispose(); const token=session.current; session.current=null; if(token) run(action.terminal.close,{session:token}).catch(()=>{}); };
  }, []);
  useEffect(() => {
    if (!connected) return;
    let cancelled=false;
    let timer;
    async function poll() {
      const token=session.current;
      if (!token || cancelled) return;
      try {
        const result=await run(action.terminal.read,{session:token});
        if(cancelled) return;
        if(result.data) client.current.terminal.write(Uint8Array.from(atob(result.data), c=>c.charCodeAt(0)));
        if(result.closed) { session.current=null; setConnected(false); setStatus('Shell exited.'); return; }
        timer=setTimeout(poll,150);
      } catch(err) { if(!cancelled) {setError(err.message); disconnect();} }
    }
    poll();
    return ()=> {cancelled=true;clearTimeout(timer);};
  },[connected]);
  async function connect(event) {
    event.preventDefault(); setError(''); setConnecting(true);
    const {terminal,fit}=client.current;
    fit.fit(); terminal.clear();
    try {
      const inputs=Object.fromEntries(Object.entries(action.row).map(([key,path])=>[key,entry[path]]));
      const result=await run(action.operation,{...inputs,shell,user,cols:Math.min(300,Math.max(20,terminal.cols)),rows:Math.min(100,Math.max(5,terminal.rows))});
      if (!mounted.current) {await run(action.terminal.close,{session:result.session}).catch(()=>{});return;}
      session.current=result.session; setConnected(true);setStatus((result.context ? 'Connected to ' + result.context + ' · ' : 'Connected · ') + (action.terminal.limits || 'idle sessions expire after five minutes.'));terminal.focus();
    } catch(err) {setError(err.message);} finally {setConnecting(false);}
  }
  return <>
    <Button variant="outline" onClick={back}>{backLabel}</Button>
    <div className="page-head"><h1>{action.terminal.title || 'Container terminal'}</h1></div>
    <Card className="space-y-4 p-5">
      <p className="text-sm text-muted-foreground">{entry.Name || entry.Names?.join(', ') || entry.Id || entry.ID}</p>
      <form className="row-actions" onSubmit={connect}>
        <label>Shell <Select value={shell} disabled={connected||connecting} onChange={event=>setShell(event.target.value)}>{action.inputs.shell.choices.map(value=><option key={value}>{value}</option>)}</Select></label>
        <label>User <Input value={user} disabled={connected||connecting} placeholder="Container default" onChange={event=>setUser(event.target.value)}/></label>
        <Button disabled={connected||connecting}>{connecting?'Connecting…':'Connect'}</Button>
        <Button type="button" variant="outline" disabled={!connected} onClick={disconnect}>Disconnect</Button>
      </form>
      <p role="status">{status}</p>
      {error&&<Alert variant="destructive">{error}</Alert>}
      <div ref={host} className="h-[28rem] min-w-0 overflow-hidden rounded-lg p-2 bg-[#10141c]" aria-label="Interactive container terminal"/>
    </Card>
  </>;
}
