import React, { useEffect, useState } from 'react';
import jsonata from 'jsonata';
import Workflow from './workflow';

const link = (target, feature, item) => '#/' + [target, feature, item].filter(value => value !== undefined).map(encodeURIComponent).join('/');

function route() {
  try {
    if (location.hash.startsWith('#/')) return location.hash.slice(2).split('/').map(decodeURIComponent);
    const [section, action, id] = location.hash.slice(1).split('/').map(decodeURIComponent);
    return ['', action === 'metrics' ? 'host_metrics' : section, action === 'new' ? '~new' : action === 'metrics' ? undefined : id,
      action === 'metrics' ? id : undefined];
  }
  catch { return []; }
}
async function evaluate(query, data) { return jsonata(query).evaluate(data); }
function display(value) {
  if (value == null || value === '') return '—';
  if (typeof value === 'object') return Array.isArray(value) && value.every(item => typeof item !== 'object') ? value.join(', ') || '—' : JSON.stringify(value);
  return String(value);
}
const at = (object, path) => path?.split('.').reduce((value, part) => value?.[part], object);
const EMPTY = Object.freeze({});
const array = value => value == null ? [] : Array.isArray(value) ? value : [value];

function Feature({ target, feature, item, api, revision, selectedNode }) {
  const [nodes, setNodes] = useState([]);
  const [node, setNode] = useState(selectedNode || (feature.inputs.node_id?.type === 'string' ? 'all' : ''));
  const [result, setResult] = useState();
  const [rows, setRows] = useState([]);
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [output, setOutput] = useState(null);
  const creating = item === '~new' && Boolean(feature.workflow?.create_label);
  const details = item !== undefined && !creating ? feature.details : undefined;
  const workflow = feature.workflow && (creating || details);
  const [cards, setCards] = useState([]);
  const [search, setSearch] = useState('');
  const run = (name, inputs) => api('v1/targets/' + encodeURIComponent(target.id) + '/operations/' + encodeURIComponent(name) + '/run',
    'POST', inputs).then(response => response.result);

  async function updateResult(raw) {
    setResult(raw);
    if (feature.cards) {
      setCards(await Promise.all(feature.cards.map(async card => ({ ...card, result: await evaluate(card.value, raw) }))));
      return;
    }
    if (details) {
      setRows(await Promise.all(details.fields.map(async field => [field.label, await evaluate(field.value, raw)])));
      return;
    }
    const entries = array(await evaluate(feature.rows || '$', raw));
    setRows(await Promise.all(entries.map(async entry => ({
      entry, cells: await Promise.all((feature.columns || []).map(column => evaluate(column.value, entry)))
    }))));
  }

  async function collect() {
    setBusy(true);
    setError('');
    try {
      const inputs = details ? { [details.input]: item } : feature.inputs.node_id ? { node_id: node } : {};
      await updateResult(await run(details?.operation || feature.operation, inputs));
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  useEffect(() => {
    if (!feature.selector || details) return;
    let active = true;
    run(feature.selector, {}).then(data => {
      if (!active) return;
      setNodes(data);
      if (!node) setNode(data[0]?.ID || '');
    }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [feature.selector, revision]);

  useEffect(() => {
    if (!creating && (details || !feature.manual) && (!feature.inputs.node_id || node)) collect();
  }, [revision]);

  async function saveAction(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const { action, entry } = pending;
    const params = {};
    for (const [name, schema] of Object.entries(action.inputs)) {
      const source = action.row?.[name];
      if (source && entry) params[name] = entry[source];
      else if (name === 'node_id') params[name] = form.get(name) || node;
      else if (schema.type === 'boolean') params[name] = form.has(name);
      else if (schema.type === 'integer') params[name] = Number(form.get(name));
      else params[name] = form.get(name);
    }
    setError('');
    setBusy(true);
    try {
      const response = await run(action.operation, params);
      if (action.output) setOutput(response?.[action.output]);
      setPending(null);
      setNotice(action.label + ' completed.');
      if (!action.output && (details || result !== undefined)) await collect();
    } catch (err) {
      setError(err.message);
      if (result !== undefined) {
        const listInputs = feature.inputs.node_id ? { node_id: node } : {};
        await run(feature.operation, listInputs).then(updateResult).catch(() => {});
      }
    }
    finally { setBusy(false); }
  }

  const actions = feature.actions || [];
  const title = creating ? feature.workflow.create_label : details ? display(at(result, details.title) || result?.name || result?.Name || result?.Spec?.Name || item) : feature.title;
  const back = () => { location.hash = link(target.id, feature.id); };
  const matchesSearch = ({cells}) => !search || cells.some(cell => display(cell).toLowerCase().includes(search.toLowerCase()));
  if (workflow) return <>
    <a className="view-link back-link" href={link(target.id, feature.id)}>← Back to {feature.title.toLowerCase()}</a>
    <div className="page-head"><h1>{title}</h1></div>
    <section className="panel detail-body">
      {error && <div className="notice error" role="alert">{error}</div>}
      {(creating || result !== undefined) && <Workflow definition={feature.workflow} feature={{...feature, targetLabel:target.label, provider:target.provider}}
        entry={result || EMPTY} creating={creating} nodes={nodes} run={run} evaluate={evaluate} display={display} reload={collect}
        back={back} open={id => { location.hash = link(target.id, feature.id, id); }} />}
    </section>
  </>;
  if (feature.cards) return <>
    <div className="page-head"><h1>{feature.title}</h1></div>
    {error && <div className="notice error" role="alert">{error}</div>}
    <div className="snapshot-grid">{cards.map(card => <a className="panel detail-body" key={card.label} href={link(target.id, card.feature)}>
      <small>{card.label}</small><strong>{display(card.result)}</strong>
    </a>)}</div>
  </>;
  return <>
    {details && <a className="view-link back-link" href={link(target.id, feature.id)}>← Back to {feature.title.toLowerCase()}</a>}
    <div className="page-head"><div><h1>{title}</h1>{feature.description && <p>{feature.description}</p>}</div></div>
    <section className="panel detail-body">
      <div className="row-actions">
        {feature.selector && !details && <label>Node <select value={node} disabled={busy} onChange={event => { setNode(event.target.value); setResult(undefined); setRows([]); setPending(null); setError(''); }}>
          {feature.inputs.node_id?.type === 'string' && <option value="all">All nodes</option>}
          {!node && <option value="">Choose a node</option>}
          {nodes.map(item => <option key={item.ID} value={item.ID}>{item.Description?.Hostname || item.ID}</option>)}
        </select></label>}
        {!details && feature.workflow?.create_label && <a className="primary" href={link(target.id, feature.id, '~new')}>{feature.workflow.create_label}</a>}
        {!details && (feature.columns || []).length > 0 && <label className="search"><input type="search" placeholder="Search" aria-label="Search"
          value={search} onChange={event => setSearch(event.target.value)} /></label>}
        <button className="secondary" onClick={collect} disabled={busy || (feature.inputs.node_id && !node)}>
          {busy ? 'Working…' : feature.manual && result === undefined ? 'Collect' : 'Refresh'}
        </button>
        {actions.filter(action => details ? action.detail && (!action.requires || at(result, action.requires)) : !action.row && !action.detail).map(action =>
          <button key={action.operation} className="primary" disabled={busy || (details && !result)} onClick={() => setPending({ action, entry: details ? result : undefined })}>{action.label}</button>)}
      </div>
      {pending && <form className="editor-form notice confirmation" onSubmit={saveAction}>
        <h2>{pending.action.label}</h2>
        {pending.action.confirmation && <p>{pending.action.confirmation}</p>}
        {Object.entries(pending.action.inputs).filter(([name]) => !pending.entry || !pending.action.row?.[name]).map(([name, schema]) =>
          <label key={name}>{schema.label || name.replaceAll('_', ' ')}
            {name === 'node_id' && feature.selector ? <select name={name} required defaultValue={node === 'all' ? '' : node}>
              <option value="">Choose a node</option>{nodes.map(item => <option key={item.ID} value={item.ID}>{item.Description?.Hostname || item.ID}</option>)}
            </select> : schema.type === 'choice' ? <select name={name}>{schema.choices.map(value => <option key={value}>{value}</option>)}</select> :
              <input name={name} required={schema.required !== false && schema.type !== 'boolean'} min={schema.min} max={schema.max}
                type={schema.type === 'integer' ? 'number' : schema.type === 'boolean' ? 'checkbox' : 'text'} />}
          </label>)}
        <div className="row-actions"><button className="primary" disabled={busy}>{pending.action.confirmation ? 'Confirm' : 'Apply'}</button>
          <button type="button" className="secondary" disabled={busy} onClick={() => setPending(null)}>Cancel</button></div>
      </form>}
      {notice && <p className="notice" role="status">{notice}</p>}
      {output !== null && <pre>{output || 'No output returned.'}</pre>}
      {error && <div className="notice error" role="alert">{error}</div>}
      {result?.nodes && <div className="notice" role="status">
        <p>{result.nodes.filter(entry => !entry.error).length} of {result.nodes.length} nodes reported</p>
        {result.nodes.filter(entry => entry.error).map(entry => <p key={entry.node_id}>{entry.node_name} · {entry.error}</p>)}
      </div>}
      {details ? <dl>{rows.map(([label, value], index) => <div key={index}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl> :
        rows.length ? <div className="table-scroll configured-table"><table>
          <thead><tr>{(feature.columns || []).map((column, index) => <th scope="col" key={index}>{column.label}</th>)}
            {(feature.details || actions.some(action => action.row && !action.detail)) && <th scope="col">Actions</th>}</tr></thead>
          <tbody>{rows.filter(matchesSearch).map(({ entry, cells }, index) => <tr key={index}>
            {cells.map((value, column) => <td key={column}>{display(value)}</td>)}
            {(feature.details || actions.some(action => action.row && !action.detail)) && <td><div className="row-actions">
              {feature.details && entry?.[feature.details.row_id] && <a className="secondary"
                href={link(target.id, feature.id, entry[feature.details.row_id])}>View details</a>}
              {actions.filter(action => action.row && !action.detail).map(action => <button key={action.operation} className="secondary"
                disabled={busy || Boolean(action.disabled && (Array.isArray(entry[action.disabled]) ? entry[action.disabled].length : entry[action.disabled]))}
                onClick={() => setPending({ action, entry })}>{action.label}</button>)}
            </div></td>}
          </tr>)}</tbody>
        </table></div> :
          <p className="empty">{result !== undefined ? 'No matching resources.' : feature.manual ? 'Collect data when you need it.' : busy ? 'Loading…' : ''}</p>}
    </section>
  </>;
}

function Settings({ api, saved }) {
  const [config, setConfig] = useState(null);
  const [content, setContent] = useState('');
  const [testTarget, setTestTarget] = useState('');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null);
  useEffect(() => {
    api('v1/settings').then(data => { setConfig(data); setContent(data.yaml); })
      .catch(error => setStatus({ error: error.message }));
  }, []);
  async function apply(save) {
    setBusy(true);
    setStatus(null);
    try {
      if (save) {
        const next = await api('v1/settings', 'PUT', { yaml: content, revision: config.revision });
        setConfig(next);
        if (!next.message) await saved();
        setStatus({ message: next.message || 'Configuration saved.', url: next.url });
      } else {
        await api('v1/settings/validate', 'POST', { yaml: content });
        setStatus({ message: 'Configuration is valid.' });
      }
    } catch (error) { setStatus({ error: error.message }); }
    finally { setBusy(false); }
  }
  async function testConnection(event) {
    event.preventDefault();
    setBusy(true);
    setStatus(null);
    try {
      await api('v1/settings/test', 'POST', { yaml: content, target: testTarget.trim() });
      setStatus({ message: 'Connection test passed.' });
    } catch (error) { setStatus({ error: error.message }); }
    finally { setBusy(false); }
  }
  return <>
    <div className="page-head"><h1>Settings</h1></div>
    <section className="panel detail-body">
      {config && <div className="editor-form">
        <label>Dashboard YAML<textarea rows="24" spellCheck="false" value={content} onChange={event => setContent(event.target.value)} /></label>
        <div className="row-actions"><button className="secondary" disabled={busy} onClick={() => apply(false)}>Validate</button>
          {config.writable && <button className="primary" disabled={busy} onClick={() => apply(true)}>{config.applyLabel || 'Save settings'}</button>}</div>
      </div>}
      {config && <form className="editor-form" onSubmit={testConnection}>
        <label>Target ID <input value={testTarget} onChange={event => setTestTarget(event.target.value)} required /></label>
        <button className="secondary" disabled={busy}>Test connection</button>
      </form>}
      {status && <div className={status.error ? 'notice error' : 'notice'} role={status.error ? 'alert' : 'status'}>{status.error || status.message}{status.url && <a className="view-link" href={status.url}>View pull request</a>}</div>}
    </section>
  </>;
}

export default function ConfiguredDashboard({ targets, api, settings, reload, legacyWorkspace }) {
  const [[targetId, featureId, item, selectedNode], setRoute] = useState(route);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const update = () => { setRoute(route()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  const selected = targets.find(target => target.id === (targetId || legacyWorkspace)) || targets[0];
  const settingsPage = targetId === 'settings' && !featureId && settings;
  const feature = selected.features.find(feature => feature.id === featureId) || selected.features[0];
  return <>
    <aside className="sidebar">
      <a className="brand" href={link(selected.id, selected.features[0]?.id)}>Swarm<span>Deck</span></a>
      <div className="context"><div><strong>{selected.label}</strong><small>{selected.provider.replaceAll('_', ' ')}</small></div></div>
      {targets.length > 1 && <label className="target-select">Target <select value={selected.id} onChange={event => {
        const next = targets.find(target => target.id === event.target.value);
        location.hash = link(next.id, next.features[0]?.id);
      }}>{targets.map(target => <option key={target.id} value={target.id}>{target.label}</option>)}</select></label>}
      <nav aria-label="Workspace">{selected.features.map(entry => <a key={entry.id} href={link(selected.id, entry.id)}
        aria-current={!settingsPage && entry.id === feature?.id ? 'page' : undefined}>{entry.title}</a>)}
        {settings && <a href="#/settings" aria-current={settingsPage ? 'page' : undefined}>Settings</a>}</nav>
    </aside>
    <div className="workspace">
      <header className="topbar"><div id="breadcrumb"><span>{selected.label}</span>{settingsPage ? <strong>Settings</strong> : feature && <strong>{feature.title}</strong>}</div>
        {!settingsPage && feature && !feature.manual && <button className="secondary" onClick={() => setRevision(previous => previous + 1)}>Refresh</button>}</header>
      <main>{settingsPage ? <Settings api={api} saved={reload} /> : feature ? <Feature key={JSON.stringify([selected.id, feature.id, item, selectedNode])} {...{ target: selected, feature, item, api, revision, selectedNode }} /> :
        <div className="notice">No features are enabled for this target.</div>}</main>
    </div>
  </>;
}
