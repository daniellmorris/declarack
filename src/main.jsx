import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { normalize, paths } from './model';
import './style.css';
import ConfiguredDashboard from './configured';

const titles = { overview: 'Overview', services: 'Services', nodes: 'Nodes', stacks: 'Stacks', tasks: 'Tasks', configs: 'Configs', secrets: 'Secrets', volumes: 'Volumes', networks: 'Networks', containers: 'Containers' };
const descriptions = {
  overview: 'Monitor the health and workloads of your cluster.',
  services: 'Inspect workloads, replicas, and logs.',
  nodes: 'Manage scheduling availability on cluster members.',
  stacks: 'Manage stack sources and deploy workloads.',
  tasks: 'Inspect scheduling history and task status.',
  configs: 'Create versioned configs and inspect service references.',
  secrets: 'Create versioned secrets and inspect service references.',
  volumes: 'Inspect and manage named volumes on individual Swarm nodes.',
  networks: 'Inspect Swarm overlays and networks on the connected engine.',
  containers: 'Inspect containers on the connected Docker engine.'
};

function Icon({ name }) {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" dangerouslySetInnerHTML={{ __html: paths[name] || paths.stacks }} />;
}
async function api(path, method = 'GET', body) {
  const response = await fetch('/api/' + path, {
    method, headers: method === 'GET' ? {} : { 'Content-Type': 'application/json', 'X-SwarmDeck-Action': '1' },
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error([data.error || 'Request failed (' + response.status + ').', data.output].filter(Boolean).join('\n'));
  return data;
}
const segment = value => encodeURIComponent(value);
function currentRoute() {
  const [section, action, value] = location.hash.slice(1).split('/');
  try {
    return { page: Object.hasOwn(titles, section) ? section : 'overview',
      action, value: value === undefined ? undefined : decodeURIComponent(value) };
  } catch { return { page: 'overview' }; }
}
const routeTo = (page, action, value) => '#' + page + (action ? '/' + action : '') + (value === undefined ? '' : '/' + segment(value));
const stackNames = state => [...new Set(state.services.map(service => service.stack).filter(Boolean))];
const recent = state => [...state.tasks].sort((a, b) => new Date(b.time) - new Date(a.time));

function Badge({ text, color }) {
  const type = color || (['ready', 'running', 'active', 'complete'].includes(text) ? 'good' :
    ['failed', 'rejected', 'down', 'dead'].includes(text) ? 'bad' : 'warn');
  return <span className={'badge ' + type}><i />{text}</span>;
}
function Identity({ icon, title, description }) {
  return <div className="identity"><span className="resource-icon"><Icon name={icon} /></span><div><strong>{title}</strong>{description && <small>{description}</small>}</div></div>;
}
function Panel({ title, description, action, children }) {
  return <section className="panel"><div className="panel-head"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>{children}</section>;
}
function Table({ headers, rows }) {
  if (!rows.length) return <div className="empty">No matching resources.</div>;
  return <div className="table-scroll"><table><thead><tr>{headers.map((name, index) => <th scope="col" key={index}>{name || <span className="sr">Actions</span>}</th>)}</tr></thead>
    <tbody>{rows.map(({ id, cells }) => <tr key={id}>{cells.map((cell, index) => <td key={index}>{cell}</td>)}</tr>)}</tbody></table></div>;
}
const viewLink = kind => <a className="view-link" href={'#' + kind}>All {kind}<Icon name="arrow" /></a>;

function Inventory({ kind, entries, onDetails }) {
  const headers = {
    services: ['Service', 'Stack', 'Replicas', 'Status', ''],
    nodes: ['Node', 'Role', 'Status', 'Availability', ''],
    tasks: ['Task', 'Node', 'State', 'Desired', ''],
    containers: ['Container', 'State', 'Details', '']
  }[kind];
  const rows = entries.map(item => {
    const action = <button className="row-button" onClick={() => onDetails(kind, item)} aria-label={'Open ' + item.name}><Icon name="chevron" /></button>;
    const identity = description => <Identity icon={kind} title={item.name} description={description} />;
    let cells;
    if (kind === 'services') {
      const healthy = item.running === item.desired;
      cells = [identity(item.image), item.stack ? <span className="tag">{item.stack}</span> : '—',
        <span className="mono replicas">{item.running}<span> / {item.desired}</span></span>,
        <Badge text={healthy ? (item.desired === 0 ? 'Scaled to zero' : 'Healthy') : 'Reconciling'} color={healthy ? (item.desired === 0 ? 'neutral' : 'good') : 'warn'} />];
    } else if (kind === 'nodes') {
      cells = [identity(item.addr), <span className="capitalize">{item.leader ? 'Manager · Leader' : item.role}</span>,
        <Badge text={item.status} />, <span className="capitalize">{item.availability}</span>];
    } else if (kind === 'tasks') {
      cells = [identity(item.id.slice(0, 12)), item.node, <Badge text={item.status} />, item.desired];
    } else {
      cells = [identity(item.image), <Badge text={item.status} />, item.detail];
    }
    return { id: item.id, cells: [...cells, action] };
  });
  return <Table headers={headers} rows={rows} />;
}

function Overview({ state, open }) {
  if (state.mode === 'docker') return <>
    <div className="notice">{state.swarmState === 'active' ? 'Connect to a Swarm manager for cluster resources.' : 'Swarm mode is inactive on this engine.'}</div>
    <Panel title="Local containers" description="Containers on the connected Docker engine" action={viewLink('containers')}>
      <Inventory kind="containers" entries={state.containers.slice(0, 5)} onDetails={open} />
    </Panel></>;
  const metrics = [
    ['nodes', state.nodes.length, state.nodes.filter(n => n.status === 'ready').length + ' ready', 'mint'],
    ['services', state.services.length, state.services.filter(s => s.running === s.desired).length + ' at desired replicas', 'blue'],
    ['stacks', stackNames(state).length, 'Deployed stack namespaces', 'violet'],
    ['tasks', state.tasks.filter(t => t.status === 'running').length, 'Running across the cluster', 'amber']
  ];
  return <>
    <div className="metrics">{metrics.map(([key, count, detail, color]) => <a key={key} className="metric" href={'#' + key}>
      <div><span className={'metric-icon ' + color}><Icon name={key} /></span><span className="metric-arrow"><Icon name="arrow" /></span></div>
      <span className="metric-label">{titles[key]}</span><strong>{count}</strong><small>{detail}</small>
    </a>)}</div>
    <div className="dashboard-grid">
      <Panel title="Services" description="Workloads running across your swarm" action={viewLink('services')}><Inventory kind="services" entries={state.services.slice(0, 5)} onDetails={open} /></Panel>
      <Panel title="Nodes" description="Cluster members and health" action={viewLink('nodes')}>
        <div className="node-list">{state.nodes.slice(0, 5).map(node => <button key={node.id} className="node-line" onClick={() => open('nodes', node)}>
          <Identity icon="nodes" title={node.name} description={node.leader ? 'Manager · Leader' : node.role} /><Badge text={node.status} />
        </button>)}</div>
      </Panel>
    </div>
    <Panel title="Recent tasks" description="Latest task status updates" action={viewLink('tasks')}><Inventory kind="tasks" entries={recent(state).slice(0, 5)} onDetails={open} /></Panel>
  </>;
}

function DetailPage({ title, section, children }) {
  return <div className="detail-page">
    <a className="view-link back-link" href={routeTo(section)}>← Back to {titles[section].toLowerCase()}</a>
    <div className="page-head"><h1>{title}</h1></div>
    <section className="panel detail-body">{children}</section>
  </div>;
}

function Confirmation({ text, confirm, cancel, disabled }) {
  return <div className="notice confirmation"><p>{text}</p><div className="row-actions">
    <button type="button" className="primary" onClick={confirm} disabled={disabled}>Confirm</button>
    <button type="button" className="secondary" onClick={cancel}>Cancel</button>
  </div></div>;
}

function Details({ kind, item, demo, stale, changed, action }) {
  const [error, setError] = useState('');
  const [logs, setLogs] = useState(null);
  const tab = kind === 'nodes' && action === 'metrics' ? 'metrics' : 'details';
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null);
  const [success, setSuccess] = useState('');
  const options = {
    services: [['Image', item.image], ['Stack', item.stack], ['Mode', item.mode], ['Replicas', item.running + ' / ' + item.desired]],
    nodes: [['Role', item.role], ['State', item.status], ['Availability', item.availability], ['Address', item.addr]],
    tasks: [['Task ID', item.id], ['Node', item.node], ['State', item.status], ['Desired state', item.desired], ['Updated', item.time], ['Error', item.error]],
    containers: [['Container ID', item.id], ['Image', item.image], ['State', item.status], ['Details', item.detail]]
  };
  const service = kind === 'services';
  async function apply(event) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const value = service ? Number(data.get('replicas')) : data.get('availability');
    if (value === 0 || value === 'drain') setPending(value);
    else mutate(value);
  }
  async function mutate(value) {
    setPending(null);
    setBusy(true);
    setSuccess('');
    setError('');
    try {
      if (demo) {
        if (service) {
          const stackTasks = demo.tasks.filter(task => !task.id.startsWith(item.id + '-'));
          const tasks = Array.from({ length: value }, (_, slot) => ({
            id: item.id + '-' + (slot + 1), name: item.name + '.' + (slot + 1), node: demo.nodes[slot % demo.nodes.length].name,
            status: 'running', desired: 'running', time: new Date().toISOString()
          }));
          changed({ ...demo, services: demo.services.map(s => s.id === item.id ? { ...s, running: value, desired: value } : s), tasks: [...stackTasks, ...tasks] });
        } else changed({ ...demo, nodes: demo.nodes.map(n => n.id === item.id ? { ...n, availability: value } : n) });
      } else {
        await api(kind + '/' + segment(item.id) + '/' + (service ? 'scale' : 'availability'), 'POST', service ? { replicas: value } : { availability: value });
        await changed();
      }
      setSuccess(service ? 'Service scale updated.' : 'Node availability updated.');
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  async function loadLogs() {
    setLogs('Loading logs…');
    try { setLogs(demo ? 'Logs are available on a live Docker engine.' : (await api(kind + '/' + segment(item.id) + '/logs')).logs || 'No logs returned.'); }
    catch (err) { setLogs(err.message); }
  }
  return <DetailPage title={item.name} section={kind}>
    {kind === 'nodes' && <div className="row-actions node-tabs" aria-label="Node views">
      {['details', 'metrics'].map(view => <a key={view} className="secondary capitalize" aria-current={tab === view ? 'page' : undefined}
        href={routeTo('nodes', view === 'details' ? 'view' : 'metrics', item.id)}>{view}</a>)}
    </div>}
    {tab === 'metrics' ? <NodeMetrics node={item} stale={stale} /> : <>
    <dl>{options[kind].filter(([,value]) => value !== undefined && value !== '').map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value ?? '—'}</dd></div>)}</dl>
    {(kind === 'nodes' || (service && item.mode === 'replicated')) && <form className="action" onSubmit={apply}>
      {service ? <label>Desired replicas <input name="replicas" type="number" min="0" max="1000" required defaultValue={item.desired} /></label> :
        <label>Scheduling availability <select name="availability" defaultValue={item.availability}>{['active','pause','drain'].map(value => <option key={value}>{value}</option>)}</select></label>}
      <button className="primary" disabled={busy || stale}>{service ? 'Scale service' : 'Apply availability'}</button>
    </form>}
    {pending !== null && <Confirmation text={service ? 'Scale this service to zero?' : 'Drain this node?'} confirm={() => mutate(pending)} cancel={() => setPending(null)} disabled={busy || stale} />}
    {success && <p role="status">{success}</p>}
    {(service || kind === 'containers') && <button className="secondary" onClick={loadLogs}>Load recent logs</button>}
    {logs !== null && <pre>{logs}</pre>}
    {error && <pre className="form-error" role="alert">{error}</pre>}
    </>}
  </DetailPage>;
}

function Resources({ kind, action, value, stale }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState('');
  const [contents, setContents] = useState(null);
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const isSecret = kind === 'secrets';
  const singular = isSecret ? 'secret' : 'config';
  const path = 'resources/' + kind;
  async function load() { setItems((await api(path)).items); }
  useEffect(() => {
    load().catch(err => setError(err.message));
    if (action === 'view' && !isSecret) api(path + '/' + segment(value)).then(setContents).catch(err => setError(err.message));
  }, [path, action, value]);
  async function create(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError('');
    try {
      const file = form.get('file');
      const payload = { name: form.get('name'), data: form.get('data') };
      if (file?.size) {
        if (file.size > 500 * 1024) throw new Error('Choose a file no larger than 500 KiB.');
        const bytes = new Uint8Array(await file.arrayBuffer());
        let binary = '';
        for (const byte of bytes) binary += String.fromCharCode(byte);
        delete payload.data;
        payload.base64 = btoa(binary);
      }
      await api(path, 'POST', payload);
      location.hash = routeTo(kind);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  async function remove(item) {
    setPending(null);
    setBusy(true);
    setError('');
    try { await api(path + '/' + segment(item.id), 'DELETE'); await load(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  const item = items?.find(entry => entry.id === value);
  const failure = error && <div className="notice error" role="alert">{error}</div>;
  if (action === 'new') return <DetailPage title={'Create ' + singular} section={kind}>
    <form className="editor-form" onSubmit={create}>
      <label>Name <input name="name" required maxLength="64" /></label>
      <label>Value <textarea name="data" rows="7" autoComplete="off" /></label>
      <label>Or upload a file <input name="file" type="file" /></label>
      <button className="primary" disabled={busy || stale}>Create {singular}</button>
    </form>{failure}
  </DetailPage>;
  if (action === 'view') return <DetailPage title={item?.name || (isSecret ? 'Secret details' : 'Config details')} section={kind}>
    {failure}
    {item && <dl><div><dt>Used by</dt><dd>{item.usedBy.join(', ') || '—'}</dd></div>
      <div><dt>Created</dt><dd>{item.created ? new Date(item.created).toLocaleString() : '—'}</dd></div></dl>}
    {isSecret ? <p>{item ? 'Docker does not return stored secret values.' : items ? 'Secret not found.' : !error ? 'Loading secret…' : ''}</p> :
      contents?.base64 ? <a className="secondary" download={item?.name || 'config'} href={'data:application/octet-stream;base64,' + contents.base64}>Download binary config</a> :
        contents && <pre>{contents.data}</pre>}
  </DetailPage>;
  return <Panel title={titles[kind]} description={'Create a new version to rotate an existing ' + singular + '.'}
    action={<a className="primary" href={routeTo(kind, 'new')}>Create {singular}</a>}>
    {failure}
    {pending && <Confirmation text={'Remove ' + pending.name + '?'} confirm={() => remove(pending)} cancel={() => setPending(null)} disabled={busy || stale} />}
    <Table headers={['Name', 'Used by', 'Created', '']} rows={(items || []).map(item => ({
      id: item.id, cells: [item.name, item.usedBy.join(', ') || '—', item.created ? new Date(item.created).toLocaleString() : '—',
        <div className="row-actions"><a className="secondary" href={routeTo(kind, 'view', item.id)}>View</a>
          <button className="secondary" onClick={() => setPending(item)} disabled={busy || stale || item.usedBy.length > 0}>Remove</button></div>]
    }))} />
  </Panel>;
}

function StackEditor({ entry, changed, stale, deployed }) {
  const [type, setType] = useState(entry.type || 'editor');
  const [saved, setSaved] = useState(entry.type ? entry.name : '');
  const [preview, setPreview] = useState(null);
  const [busy, setBusy] = useState(false);
  const [output, setOutput] = useState('');
  const [failed, setFailed] = useState(false);
  const [confirmDeploy, setConfirmDeploy] = useState(false);
  const [deployMode, setDeployMode] = useState('update');
  const [clearVolumes, setClearVolumes] = useState(false);
  const [volumeReview, setVolumeReview] = useState(null);
  const [selectedVolumes, setSelectedVolumes] = useState([]);
  const clearing = deployed && deployMode === 'replace' && clearVolumes;
  const [confirmRemove, setConfirmRemove] = useState(false);
  async function operation(run) {
    setBusy(true);
    setOutput('');
    setFailed(false);
    try { await run(); }
    catch (err) { setFailed(true); setOutput(err.message); }
    finally { setBusy(false); }
  }
  function save(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    const tokenInput = event.currentTarget.elements.token;
    if (tokenInput) tokenInput.value = '';
    const name = entry.name || data.name;
    operation(async () => {
      await api('stacks/' + segment(name), 'PUT', data);
      setPreview(null);
      setVolumeReview(null);
      setSelectedVolumes([]);
      setSaved(name);
      setOutput('Source saved.');
      await changed();
    });
  }
  function run(action) {
    operation(async () => {
      const name = action === 'remove' ? entry.name : saved;
      try {
        const result = await api('stacks/' + segment(name) + '/' + action, 'POST',
          action === 'deploy' || action === 'volumes' ? {
            digest: preview.digest, commit: preview.commit, mode: deployed ? deployMode : 'update',
            ...(action === 'deploy' && clearing ? {clear_volumes: selectedVolumes} : {})
          } : undefined);
        if (action === 'preview') {
          setPreview(result);
          setVolumeReview(null);
          setSelectedVolumes([]);
        } else if (action === 'volumes') {
          setVolumeReview(result);
          setSelectedVolumes([]);
        } else setOutput(result.output);
      } finally {
        if (action === 'deploy' || action === 'remove') await changed().catch(() => {});
      }
    });
  }
  const dirty = () => { setSaved(''); setPreview(null); setConfirmDeploy(false); setVolumeReview(null); setSelectedVolumes([]); };
  return <DetailPage title={entry.name || saved || 'New stack'} section="stacks">
    {entry.type === 'github' && <div className="notice">
      <strong>Saved GitHub source</strong>
      <p>{entry.repo} · {entry.tag} · {entry.path}</p>
      <p>{entry.hasToken ? 'A GitHub token is saved for this source.' : 'This source has no saved GitHub token.'}
        {entry.commit && <><br />Last deployed commit <code>{entry.commit}</code></>}</p>
    </div>}
    <form className="editor-form" onSubmit={save} onChange={dirty}>
      <fieldset disabled={busy || stale}>
        <label>Stack name <input name="name" required defaultValue={entry.name} disabled={Boolean(entry.name)} maxLength="64" /></label>
        <label>Compose source <select name="type" value={type} onChange={event => setType(event.target.value)}>
          <option value="editor">Compose editor</option><option value="folder">Mounted folder</option><option value="github">GitHub tag</option>
        </select></label>
        {type === 'editor' && <label>docker-compose.yml<textarea name="yaml" rows="10" defaultValue={entry.yaml} required spellCheck="false" /></label>}
        {type === 'folder' && <label>Folder relative to source mount<input name="folder" placeholder="production/web" defaultValue={entry.folder} required /></label>}
        {type === 'github' && <>
          <label>Repository <input name="repo" placeholder="owner/repository" defaultValue={entry.repo} required /></label>
          <label>Git tag <input name="tag" placeholder="v1.0.0" defaultValue={entry.tag} required /></label>
          <label>Compose path <input name="path" placeholder="docker-compose.yml" defaultValue={entry.path} /></label>
          <label>GitHub username <input name="user" defaultValue={entry.user} /></label>
          <label>Personal access token <input name="token" type="password" autoComplete="new-password" placeholder={entry.hasToken ? 'Leave blank to keep the saved token' : 'Token for a private repository'} /></label>
        </>}
        <button className="primary">Save source</button>
      </fieldset>
    </form>
    {deployed && <div className="editor-form">
      <label>Update mode
        <select value={deployMode} disabled={busy || stale} onChange={event => { setDeployMode(event.target.value); setConfirmDeploy(false); setClearVolumes(false); setVolumeReview(null); setSelectedVolumes([]); }}>
          <option value="update">Update in place</option>
          <option value="prune">Update and remove orphaned services</option>
          <option value="replace">Replace stack</option>
        </select>
      </label>
      {deployMode === 'replace' && <label className="stack-checkbox"><input type="checkbox" checked={clearVolumes} disabled={busy || stale}
        onChange={event => { setClearVolumes(event.target.checked); setConfirmDeploy(false); setVolumeReview(null); setSelectedVolumes([]); }} />
        Clear selected volumes during replacement
      </label>}
      {clearing && <section className="notice stack-volume-review">
        <p>Selected volume data is permanently deleted. Preview the source, then review eligible volumes by node.</p>
        <button className="secondary" disabled={!saved || !preview || busy || stale} onClick={() => { setConfirmDeploy(false); run('volumes'); }}>
          Review volumes
        </button>
        {volumeReview?.warnings.map(warning => <p key={warning}>{warning}</p>)}
        {volumeReview && volumeReview.items.length === 0 && <p>No eligible volumes were found.</p>}
        {volumeReview?.items.map(item => {
          const checked = selectedVolumes.some(volume => volume.node === item.node && volume.name === item.name);
          return <label className="stack-checkbox" key={item.node + '/' + item.name}>
            <input type="checkbox" checked={checked} disabled={busy || stale || (!checked && selectedVolumes.length >= 20)}
              onChange={event => {
                setConfirmDeploy(false);
                setSelectedVolumes(event.target.checked ? [...selectedVolumes, item]
                  : selectedVolumes.filter(volume => volume.node !== item.node || volume.name !== item.name));
              }} />
            {item.name} · {item.nodeName}
          </label>;
        })}
      </section>}
    </div>}
    <div className="row-actions editor-actions">
      {['preview', 'validate', 'deploy'].map(action => <button key={action} className={action === 'deploy' ? 'primary capitalize' : 'secondary capitalize'}
        disabled={!saved || busy || stale || (action === 'deploy' && (!preview || (clearing && !selectedVolumes.length)))}
        onClick={() => {
          setConfirmRemove(false);
          if (action === 'deploy') setConfirmDeploy(true);
          else run(action);
        }}>{action === 'deploy' ? (deployed ? 'Update stack' : 'Deploy stack') : action}</button>)}
      {deployed && <button className="secondary" disabled={busy || stale} onClick={() => { setConfirmDeploy(false); setConfirmRemove(true); }}>
        Remove deployed stack
      </button>}
    </div>
    {deployed && confirmRemove && <Confirmation
      text={'Remove ' + entry.name + '? This stops its services and removes stack-owned networks, configs, and secrets. Saved sources and volumes are retained.'}
      disabled={busy || stale} cancel={() => setConfirmRemove(false)}
      confirm={() => { setConfirmRemove(false); run('remove'); }} />}
    {confirmDeploy && <Confirmation text={deployed && deployMode === 'replace'
      ? 'Replace ' + saved + '? Docker will remove the running stack before redeploying it. Expect downtime. ' +
        (clearing ? selectedVolumes.length + ' selected volume(s) will be permanently deleted.' : 'Volumes are retained.')
      : deployed && deployMode === 'prune'
        ? 'Update ' + saved + ' and remove services absent from the reviewed Compose file?'
        : 'Deploy this Compose source to ' + saved + '?'}
      disabled={busy || stale} cancel={() => setConfirmDeploy(false)}
      confirm={() => { setConfirmDeploy(false); run('deploy'); }} />}
    {busy && <p role="status">Working…</p>}
    {preview && <><p className="preview-heading">{preview.commit ? 'Commit ' + preview.commit : 'Compose preview'}</p><pre>{preview.yaml}</pre></>}
    {output && <pre className={failed ? 'form-error' : ''} role={failed ? 'alert' : 'status'}>{output}</pre>}
  </DetailPage>;
}

function Stacks({ state, refresh, stale, viewServices, action, value }) {
  const [sources, setSources] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState('');
  async function load() { setSources((await api('stacks')).items); setLoaded(true); }
  useEffect(() => { load().catch(err => setError(err.message)); }, []);
  const names = [...new Set([...stackNames(state), ...sources.map(source => source.name)])].sort();
  if (action === 'source' && !loaded) return <DetailPage title={value} section="stacks">{error || 'Loading source…'}</DetailPage>;
  if (action === 'new' || action === 'source') {
    const entry = action === 'new' ? {} : sources.find(source => source.name === value) || { name: value };
    return <StackEditor key={value || 'new'} entry={entry} stale={stale} deployed={stackNames(state).includes(entry.name)} changed={async () => { await load(); await refresh(); }} />;
  }
  return <Panel title="Stacks" description="Deploy a saved Compose source from this Swarm manager."
    action={<a className="primary" href={routeTo("stacks", "new")}>New stack</a>}>
    {error && <div className="notice error" role="alert">{error}</div>}
    <Table headers={['Stack', 'Source', 'Services', 'Last deployment', '']} rows={names.map(name => {
      const source = sources.find(item => item.name === name);
      return { id: name, cells: [<Identity icon="stacks" title={name} />, source ? { editor: 'Compose editor', folder: source.folder, github: source.repo + '@' + source.tag }[source.type] : 'External',
        state.services.filter(s => s.stack === name).length,
        source?.deployed ? <span title={source.commit || undefined}>{new Date(source.deployed).toLocaleString()}{source.commit && ' · ' + source.commit.slice(0, 8)}</span> : '—',
        <div className="row-actions"><button className="secondary" onClick={() => viewServices(name)}>Services</button>
          <a className="secondary" href={routeTo("stacks", "source", name)}>Source</a></div>] };
    })} />
  </Panel>;
}

const nodeJob = (id, operation, data) => api('node-jobs/' + segment(id) + '/' + operation, 'POST', data);

function byteSize(value) {
  if (value == null) return '—';
  const units = ['B', 'KiB', 'MiB', 'GiB', 'TiB'];
  const unit = Math.min(units.length - 1, Math.max(0, Math.floor(Math.log(Math.max(1, value)) / Math.log(1024))));
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(value / 1024 ** unit) + ' ' + units[unit];
}

function NodeMetrics({ node, stale }) {
  const [sample, setSample] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function collect() {
    setBusy(true);
    setError('');
    try { setSample(await nodeJob(node.id, 'metrics')); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }
  return <div className="metrics-view">
    <div className="section-actions"><p>{sample ? 'Sampled ' + new Date(sample.sampledAt).toLocaleString() : 'Collect a one-second host snapshot.'}</p>
      <button className="primary" onClick={collect} disabled={busy || stale}>{busy ? 'Collecting…' : (sample ? 'Refresh metrics' : 'Collect metrics')}</button></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {sample && <>
      <div className="snapshot-grid">
        <div><small>CPU utilization</small><strong>{sample.cpu == null ? '—' : sample.cpu.toFixed(1) + '%'}</strong><small>Load average {sample.load.join(' / ')}</small></div>
        <div><small>Memory available</small><strong>{byteSize(sample.memory.MemAvailable)}</strong><small>of {byteSize(sample.memory.MemTotal)}</small></div>
        <div><small>Host disk available</small><strong>{byteSize(sample.disk.available)}</strong><small>of {byteSize(sample.disk.total)} · {sample.disk.path}</small></div>
        <div><small>Host uptime</small><strong>{Math.floor(sample.uptime / 86400)}d {Math.floor(sample.uptime / 3600) % 24}h</strong><small>Linux {sample.kernel}</small></div>
      </div>
      <dl><div><dt>Swap available</dt><dd>{byteSize(sample.memory.SwapFree)} of {byteSize(sample.memory.SwapTotal)}</dd></div></dl>
      <h3>Network throughput</h3>
      <Table headers={['Interface', 'Receive', 'Transmit']} rows={sample.network.map(link => ({ id: link.name,
        cells: [link.name, byteSize(link.rx) + '/s', byteSize(link.tx) + '/s'] }))} />
    </>}
  </div>;
}

function Volumes({ nodes, stale, action }) {
  const [scope, setScope] = useState('all');
  const [results, setResults] = useState({});
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(null);
  const [error, setError] = useState('');
  const [createError, setCreateError] = useState('');
  const selected = nodes.filter(node => scope === 'all' || scope === node.id);
  const active = nodes.filter(node => node.status === 'ready' && node.availability === 'active');
  async function refreshNode(node) {
    let result;
    try { result = await nodeJob(node.id, 'volumes'); }
    catch (err) { result = { error: err.message }; }
    setResults(previous => ({ ...previous, [node.id]: result }));
  }
  async function refresh() {
    setBusy(true);
    setError('');
    try {
      for (let index = 0; index < selected.length; index += 3) {
        await Promise.all(selected.slice(index, index + 3).map(refreshNode));
      }
    } finally { setBusy(false); }
  }
  async function create(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const node = active.find(item => item.id === form.get('node'));
    if (!node) {
      setCreateError('Choose a ready, active node.');
      return;
    }
    setBusy(true);
    setCreateError('');
    try {
      await nodeJob(node.id, 'volume-create', { name: form.get('name') });
      await refreshNode(node);
      setScope(node.id);
      location.hash = routeTo("volumes");
    } catch (err) {
      setCreateError(err.message);
      await refreshNode(node);
    } finally { setBusy(false); }
  }
  async function remove(node, volume) {
    setPending(null);
    setBusy(true);
    setError('');
    try { await nodeJob(node.id, 'volume-remove', { name: volume.name }); }
    catch (err) { setError(err.message); }
    finally { await refreshNode(node); setBusy(false); }
  }
  if (action === "new") return <DetailPage title="Create volume" section="volumes">
      <form className="editor-form" onSubmit={create}>
        <label>Node <select name="node" defaultValue={active.some(node => node.id === scope) ? scope : active[0]?.id}>
          {active.map(node => <option key={node.id} value={node.id}>{node.name}</option>)}
        </select></label>
        <label>Volume name <input name="name" required maxLength="64" /></label>
        <button className="primary" disabled={busy || stale || !active.length}>Create local volume</button>
      </form>
      {createError && <div className="notice error" role="alert">{createError}</div>}
  </DetailPage>;
  return <Panel title="Node volumes" description="Volumes with the same name on different nodes can hold different data."
    action={<button className="primary" disabled={busy || stale || active.length === 0} onClick={() => { setCreateError(''); location.hash = routeTo('volumes', 'new'); }}>Create volume</button>}>
    <div className="filter-bar volume-filters">
      <label>Node <select value={scope} disabled={busy} onChange={event => setScope(event.target.value)}>
        <option value="all">All nodes</option>{nodes.map(node => <option value={node.id} key={node.id}>{node.name}</option>)}
      </select></label>
      <button className="secondary" disabled={busy || stale || !selected.length} onClick={refresh}>{busy ? 'Working…' : 'Refresh volumes'}</button>
    </div>
    {error && <div className="notice error" role="alert">{error}</div>}
    {pending && <Confirmation text={'Remove ' + pending.volume.name + ' from ' + pending.node.name + '? This deletes its data.'}
      confirm={() => remove(pending.node, pending.volume)} cancel={() => setPending(null)} disabled={busy || stale} />}
    {selected.filter(node => results[node.id]?.error || results[node.id]?.warnings?.length).map(node =>
      <div className="notice" key={node.id} role="status">{node.name} · {results[node.id].error || results[node.id].warnings.join(' · ')}</div>)}
    {selected.some(node => results[node.id]?.items) ?
      <Table headers={['Volume', 'Node', 'Driver', 'Attached containers', '']} rows={selected.flatMap(node =>
        (results[node.id]?.items || []).map(volume => ({ id: node.id + '/' + volume.name, cells: [
          <Identity icon="volumes" title={volume.name} />, node.name, volume.driver, volume.containers.join(', ') || '—',
          <button className="secondary" onClick={() => setPending({ node, volume })} disabled={busy || stale || volume.containers.length > 0}>Remove</button>
        ] })))} /> : <div className="empty">Refresh volumes to collect an inventory from the selected nodes.</div>}
  </Panel>;
}

const demoNetworks = [
  { id: 'demo-frontend', name: 'frontend_default', driver: 'overlay', scope: 'swarm', stack: 'frontend',
    attachable: true, ipamDriver: 'default', subnets: [{ subnet: '10.42.0.0/24', gateway: '10.42.0.1' }],
    services: [{ id: 's2', name: 'web' }], containers: [] },
  { id: 'demo-ingress', name: 'ingress', driver: 'overlay', scope: 'swarm', ingress: true,
    ipamDriver: 'default', subnets: [{ subnet: '10.0.0.0/24', gateway: '10.0.0.1' }], services: [{ id: 's1', name: 'gateway' }], containers: [] },
  { id: 'demo-bridge', name: 'docker_gwbridge', driver: 'bridge', scope: 'local', ipamDriver: 'default',
    subnets: [{ subnet: '172.18.0.0/16', gateway: '172.18.0.1' }], services: [], containers: [] }
];
const networkFlags = network => [
  network.ingress && 'Ingress', network.internal && 'Internal', network.attachable && 'Attachable', network.ipv6 && 'IPv6'
].filter(Boolean).join(', ');

function Networks({ demo, action, value, revision, swarm }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [filter, setFilter] = useState('');
  useEffect(() => {
    let active = true;
    setError('');
    const path = 'networks' + (action === 'view' ? '/' + segment(value) : '');
    const request = demo ? Promise.resolve(action === 'view' ? demoNetworks.find(network => network.id === value) :
      { items: demoNetworks }) : api(path);
    request.then(result => { if (active) setData(result); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [demo, action, value, revision]);
  const failure = error && <div className="notice error" role="alert">{error}</div>;
  if (action === 'view') return <DetailPage title={data?.name || 'Network details'} section="networks">
    {failure}
    {data ? <>
      <dl>{[['Network ID', data.id], ['Scope', data.scope], ['Driver', data.driver], ['Stack', data.stack],
        ['IPAM driver', data.ipamDriver], ['Properties', networkFlags(data)]].map(([label, value]) =>
        <div key={label}><dt>{label}</dt><dd>{value || '—'}</dd></div>)}</dl>
      <h2>Subnets</h2>
      <Table headers={['Subnet', 'Gateway', 'IP range']} rows={data.subnets.map((item, index) =>
        ({ id: index, cells: [item.subnet || '—', item.gateway || '—', item.range || '—'] }))} />
      {swarm && data.scope === 'swarm' && <><h2>Swarm services</h2>
        <Table headers={['Service']} rows={data.services.map(service => ({ id: service.id,
          cells: [<a className="view-link" href={routeTo('services', 'view', service.id)}>{service.name}</a>] }))} /></>}
      <h2>Endpoints reported by the connected engine</h2>
      <Table headers={['Endpoint', 'IPv4', 'IPv6']} rows={data.containers.map(item =>
        ({ id: item.id, cells: [item.name, item.ipv4 || '—', item.ipv6 || '—'] }))} />
    </> : !error && <p>{data === undefined ? 'Network not found.' : 'Loading network…'}</p>}
  </DetailPage>;
  const items = data?.items?.filter(item => [item.name, item.driver, item.scope, item.stack, networkFlags(item)]
    .some(value => value?.toLowerCase().includes(filter.toLowerCase()))) || [];
  return <Panel title="Network inventory" description={swarm ? 'Swarm-scoped networks and local networks on this manager.' : 'Networks visible to the connected engine.'}>
    <div className="filter-bar"><label className="search"><Icon name="search" /><input type="search" placeholder="Search networks…" aria-label="Search networks"
      value={filter} onChange={event => setFilter(event.target.value)} /></label></div>
    {failure}
    {!data && !error ? <div className="empty">Loading networks…</div> :
      <Table headers={['Network', 'Scope', 'Driver', 'Stack', 'Properties', '']} rows={items.map(item => ({ id: item.id, cells: [
        <Identity icon="networks" title={item.name} />, item.scope, item.driver, item.stack || '—', networkFlags(item) || '—',
        <a className="row-button" href={routeTo('networks', 'view', item.id)} aria-label={'Open ' + item.name}><Icon name="chevron" /></a>
      ] }))} />}
  </Panel>;
}

function App({ configured = false }) {
  const [{ page, action, value }, setRoute] = useState(currentRoute);
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState();
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState('');
  const [stack, setStack] = useState('');
  async function refresh() {
    setLoading(true);
    try {
      const next = await api('state');
      setState(previous => previous?.mode === 'demo' && next.mode === 'demo' ? previous : normalize(next));
      setError('');
      setRevision(previous => previous + 1);
    } catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  useEffect(() => {
    refresh();
    const change = () => {
      const next = currentRoute();
      setRoute(next);
      setSearch('');
      if (next.page !== 'services') setStack('');
      window.scrollTo(0, 0);
    };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  const dockerOnly = state?.mode === 'docker';
  const swarmPages = ['services', 'nodes', 'stacks', 'tasks', 'configs', 'secrets', 'volumes'];
  const open = (kind, item) => { location.hash = routeTo(kind, 'view', item.id); };
  const nav = name => <a key={name} href={'#' + name} aria-current={page === name ? 'page' : undefined}><Icon name={name} />{titles[name]}</a>;
  const stale = Boolean(error);
  const item = state?.[page]?.find(entry => entry.id === value);
  const inventoryDetail = ['services', 'nodes', 'tasks', 'containers'].includes(page) && (action === 'view' || action === 'metrics');
  const detail = Boolean(action && page !== 'overview' && !(dockerOnly && swarmPages.includes(page)));
  let content;
  if (!state) content = <div className="empty">{error ? 'Docker data unavailable.' : 'Loading Docker data…'}</div>;
  else if (page === 'overview') content = <Overview state={state} open={open} />;
  else if (dockerOnly && swarmPages.includes(page)) content = <div className="notice">Connect to a Swarm manager for cluster resources.</div>;
  else if (inventoryDetail) content = item ?
    <Details key={page + '/' + item.id} kind={page} item={item} action={action} demo={state.mode === 'demo' ? state : null} stale={stale}
      changed={next => next ? setState(next) : refresh()} /> :
    <DetailPage title="Resource unavailable" section={page}><p>The requested resource was not found in the current inventory.</p></DetailPage>;
  else if (page === 'networks') content = <Networks key={action + '/' + value} demo={state.mode === 'demo'} action={action} value={value}
    revision={revision} swarm={!dockerOnly} />;
  else if (page === 'stacks') content = <Stacks action={action} value={value} state={state} refresh={refresh} stale={stale} viewServices={name => { setStack(name); location.hash = 'services'; }} />;
  else if (page === 'volumes') content = <Volumes action={action} nodes={state.nodes} stale={stale} />;
  else if (page === 'configs' || page === 'secrets') content = <Resources key={page + '/' + action + '/' + value} action={action} value={value} kind={page} stale={stale} />;
  else {
    const entries = (page === 'tasks' ? recent(state) : state[page]).filter(item =>
      (page !== 'services' || !stack || item.stack === stack) &&
      Object.values(item).some(value => String(value ?? '').toLowerCase().includes(search.toLowerCase())));
    content = <section className="panel"><div className="filter-bar">
      <label className="search"><Icon name="search" /><input type="search" placeholder={'Search ' + page + '…'} aria-label={'Search ' + page} value={search} onChange={event => setSearch(event.target.value)} /></label>
      {page === 'services' && stack && <button className="view-link" onClick={() => setStack('')}>Clear {stack} filter <Icon name="close" /></button>}
    </div><Inventory kind={page} entries={entries} onDetails={open} /></section>;
  }
  return <>
    <aside className="sidebar">
      <a className="brand" href="#overview"><span id="brand-icon"><Icon name="logo" /></span>Swarm<span>Deck</span></a>
      <div className="context"><span className="context-icon"><Icon name="nodes" /></span><div><strong>{state?.name || 'Docker Engine'}</strong><small>{dockerOnly ? 'Docker Engine' : 'Swarm environment'}</small></div></div>
      <nav aria-label="Workspace"><div className="nav-label">WORKSPACE</div>{configured && <a href="#/">Configured targets</a>}{nav('overview')}
        {!dockerOnly && <><div className="nav-label">SWARM</div>{swarmPages.map(nav)}</>}
        <div className="nav-label">ENGINE</div>{nav('networks')}{nav('containers')}
      </nav>
      <div className="sidebar-bottom"><Badge text={error ? 'Connection error' : state?.mode === 'demo' ? 'Demo mode' : state ? 'Connected' : 'Connecting'}
        color={error ? 'bad' : state?.mode === 'demo' ? 'neutral' : 'good'} /><small>SWARMDECK · V0.2</small></div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div id="breadcrumb"><span>Workspace</span><Icon name="chevron" /><strong>{titles[page]}</strong></div>
        <button id="refresh" disabled={loading} onClick={refresh}><Icon name="refresh" />Refresh</button></header>
      <main>{!detail && <div className="page-head"><div><h1>{page === 'overview' ? (dockerOnly ? 'Engine overview' : 'Cluster overview') : titles[page]}</h1>
        <p>{dockerOnly && page === 'overview' ? 'Monitor containers on the connected Docker engine.' : descriptions[page]}</p></div>
        {state?.mode === 'demo' && <Badge text="Demo environment" color="neutral" />}</div>}
        {error && <div className="notice error" role="alert">{state && 'Last loaded data may be stale. '}{error}</div>}
        {content}
      </main>
    </div>
  </>;
}

function Bootstrap() {
  const [configuration, setConfiguration] = useState();
  const [failure, setFailure] = useState('');
  const [legacyRoute, setLegacyRoute] = useState(() => /^#[a-z]/.test(location.hash));
  const reload = () => api('v1/targets').then(setConfiguration);
  useEffect(() => {
    reload().catch(err => setFailure(err.message));
    const update = () => setLegacyRoute(/^#[a-z]/.test(location.hash));
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  if (!configuration) return <main><div className="notice" role={failure ? 'alert' : 'status'}>{failure || 'Loading dashboard…'}</div></main>;
  if (configuration.legacy || (configuration.legacy_workspace && legacyRoute)) return <App configured={Boolean(configuration.legacy_workspace)} />;
  return <ConfiguredDashboard targets={configuration.targets} api={api} settings={configuration.settings}
    legacyWorkspace={configuration.legacy_workspace} reload={reload} />;
}

createRoot(document.getElementById('root')).render(<Bootstrap />);
