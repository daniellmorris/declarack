import { selectionOptions, terminalScope } from './lib/resource-capabilities.mjs';
import React, { lazy, Suspense, useEffect, useState, useRef } from 'react';
import jsonata from 'jsonata';
import { pageLink, resolvePage } from './lib/page-placement.mjs';
import { readPreference } from './lib/preferences.mjs';
import { sortRows } from './lib/sort-rows.mjs';
import Workflow from './workflow';
import IntegrationSetup from './integration-setup';
import OperationRuns from './operation-runs';
import BulkActions from './bulk-actions';
import {filterRows,rowKey} from './lib/table-tools.mjs';
import {startAutoRefresh} from './lib/auto-refresh.mjs';
import {ExportButtons,TableFilters,RefreshControl} from './components/ui/table-tools';
import Environments from './environments';
import Checks from './checks';
import BatchPage from './batch-page';
import FileBrowser from './file-browser';
import CustomPage from './custom-page';
import ConfirmationDialog from './components/ui/confirmation-dialog';
import RelatedResources, { ExpandableResourceRow } from './related-resources';
import JsonInspector, { StructuredValue } from './components/ui/json-inspector';
import ActionLabel from './components/ui/action-label';
const ContainerTerminal = lazy(() => import('./terminal'));
import { ArrowDown, ArrowUp, ArrowUpDown, Activity, ArrowLeft, ArrowUpRight, Box, ChevronRight, CircleGauge, Cpu, HardDrive, Layers3, LayoutDashboard, ListChecks, Network, RefreshCw, Search, Server, Settings2, Shield, KeyRound, FileText, TerminalSquare } from 'lucide-react';
import { Alert, Badge, Button, Card, Input, Select, Table, TableBody, TableCell, TableHead, TableHeader, TableRow, Textarea } from './components/ui/primitives';

const icons = {dashboard:LayoutDashboard, layers:Layers3, server:Server, checklist:ListChecks, box:Box,
  network:Network, drive:HardDrive, activity:Activity, file:FileText, key:KeyRound,
  gauge:CircleGauge, settings:Settings2, cpu:Cpu, shield:Shield};

function FeatureIcon({ name, className = 'size-4 shrink-0' }) {
  const Icon = icons[name] || Box;
  return <Icon className={className} aria-hidden="true" />;
}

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
function DisplayCell({ column, value, overrideTone }) {
  const tone = overrideTone || (typeof value === 'string' ? column?.badges?.[value] : undefined);
  const content = tone ? <Badge variant={tone} className="capitalize">{display(value)}</Badge> : display(value);
  return column?.truncate ? <span className="block max-w-64 truncate" title={display(value)}>{content}</span> : content;
}

const at = (object, path) => path?.split('.').reduce((value, part) => value?.[part], object);
const EMPTY = Object.freeze({});
const array = value => value == null ? [] : Array.isArray(value) ? value : [value];

function CollectionStatus({definition, data, evaluate}) {
  const [items,setItems] = useState([]);
  useEffect(() => {let active=true; Promise.resolve().then(async () => {
    const rows=array(await evaluate(definition.rows,data));
    return Promise.all(rows.map(async row=>({label:display(await evaluate(definition.label,row)),error:await evaluate(definition.error,row)})));
  }).then(value=>{if(active)setItems(value);}).catch(()=>{if(active)setItems([]);});return()=>{active=false;};},[definition,data]);
  if(!items.length)return null;
  return <Alert><Badge variant={items.every(item=>!item.error)?'active':'muted'}>{items.filter(item=>!item.error).length} of {items.length} {definition.title || 'resources'} reported</Badge>{items.filter(item=>item.error).map((item,index)=><p key={index}>{item.label} · {String(item.error)}</p>)}</Alert>;
}

function Feature({ target, feature, item, api, revision, selectedValue }) {
  const [options, setOptions] = useState([]);
  const selector = feature.selector;
  const selectorInput = selector?.input;
  const [selection, setSelection] = useState(selectedValue || selector?.all?.value || '');
  const selectionInputs = selectorInput && selection ? {[selectorInput]: selection} : {};
  const [result, setResult] = useState();
  const [rows, setRows] = useState([]);
  const [pending, setPending] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [output, setOutput] = useState(null);
  const [jsonOutput, setJsonOutput] = useState(null);
  const [density, setDensity] = useState(() => readPreference('declarack-density') || 'compact');
  const [hiddenColumns, setHiddenColumns] = useState(() => {
    try { return JSON.parse(readPreference('declarack-columns-' + feature.id)) || (feature.columns || []).filter(column => column.optional_by_provider?.[target.provider] ?? column.optional).map(column => column.label); }
    catch { return []; }
  });
  const visibleColumns = (feature.columns || []).map((column, index) => ({...column, index})).filter(column => !hiddenColumns.includes(column.label));
  function toggleColumn(label) {
    const next=hiddenColumns.includes(label)?hiddenColumns.filter(value=>value!==label):[...hiddenColumns,label];
    if (next.length >= (feature.columns || []).length) return;
    setHiddenColumns(next); localStorage.setItem('declarack-columns-' + feature.id,JSON.stringify(next));
  }

  const terminalMode = item?.startsWith('~terminal:');
  const fileMode = item?.startsWith('~files:');
  const creating = item === '~new' && Boolean(feature.workflow?.create_label);
  const details = item !== undefined && !creating && !terminalMode && !fileMode ? feature.details : undefined;
  const workflow = feature.workflow && (creating || (details && !feature.workflow.create_only));
  const [cards, setCards] = useState([]);
  const [panels, setPanels] = useState([]);
  const [search, setSearch] = useState('');
  const [filters,setFilters]=useState({});
  const [selected,setSelected]=useState([]);
  const [refreshInterval,setRefreshInterval]=useState(feature.refresh_interval||0);
  const [bulkBusy,setBulkBusy]=useState(false);
  const selectionKey=feature.selection_key||feature.details?.row_id;
  const hasBulk=Boolean(selectionKey&&feature.actions.some(action=>action.bulk));
  const [pageSize, setPageSize] = useState(() => {const saved=Number(readPreference('declarack-page-size'));return [10,25,50,100,250].includes(saved)?saved:25;});
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState({column:null, direction:'asc'});
  useEffect(() => {setPage(1);}, [search, pageSize,filters]);
  const run = (name, inputs,options={}) => api('v1/targets/' + encodeURIComponent(target.id) + '/operations/' + encodeURIComponent(name) + '/run',
    'POST', inputs,options).then(response => response.result);

  async function updateResult(raw) {
    setResult(raw);
    if (feature.cards) {
      setCards(await Promise.all(feature.cards.map(async card => ({ ...card, result: await evaluate(card.value, raw),
        detail: card.caption ? await evaluate(card.caption, raw) : undefined }))));
      setPanels(await Promise.all((feature.panels || []).map(async panel => ({ ...panel,
        items: await Promise.all(array(await evaluate(panel.rows, raw)).map(async entry => ({
          id: entry[panel.row_id], cells: await Promise.all(panel.columns.map(column => evaluate(column.value, entry))),
          tones: await Promise.all(panel.columns.map(column => column.tone ? evaluate(column.tone, entry) : null)),
        }))),
      }))));
      return;
    }
    if (details) {
      setRows(await Promise.all(details.fields.map(async field => [field.label, await evaluate(field.value, raw)])));
      return;
    }
    const entries = array(await evaluate(feature.rows || '$', raw));
    setSelected([]);
    setRows(await Promise.all(entries.map(async entry => {
      const cells = await Promise.all((feature.columns || []).map(column => evaluate(column.value, entry)));
      return {entry, cells,
        filters:Object.fromEntries(await Promise.all((feature.filters||[]).map(async filter=>[filter.key,await evaluate(filter.value,entry)]))),
        sortValues: await Promise.all((feature.columns || []).map((column, index) => column.sort_value ? evaluate(column.sort_value, entry) : cells[index])),
        enabled: await Promise.all((feature.actions || []).map(action => action.enabled_when ? evaluate(action.enabled_when, entry) : true))};
    })));

  }

  async function collect() {
    setBusy(true);
    setError('');
    try {
      const inputs = details ? { [details.input]: item } : selectionInputs;
      await updateResult(await run(details?.operation || feature.operation, inputs));
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  useEffect(() => {
    if (!feature.selector || details) return;
    let active = true;
    run(selector.operation, selector.inputs || {}).then(async data => {
      const values = await selectionOptions(selector, data, evaluate);
      if (!active) return;
      setOptions(values);
      setSelection(previous => selector.all?.value === previous || values.some(option => option.value === previous) ? previous : selector.all?.value || values[0]?.value || '');
    }).catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [feature.selector, revision]);

  useEffect(() => {
    if (!fileMode && !terminalMode && !creating && (details || !feature.manual) && (!selector || selection)) collect();
  }, [revision,selection]);

  useEffect(()=>{
    if(details||creating||fileMode||terminalMode||feature.manual||busy||bulkBusy||pending||selected.length||!result)return;
    return startAutoRefresh({seconds:refreshInterval,read:collect});
  },[refreshInterval,busy,bulkBusy,pending,selection,details,creating,fileMode,terminalMode,feature.manual,result,selected.length]);

  async function saveAction(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const { action, entry } = pending;
    const params = {};
    for (const [name, schema] of Object.entries(action.inputs)) {
      const source = action.row?.[name];
      if (source && entry) params[name] = at(entry,source);
      else if (name === selectorInput) params[name] = form.get(name) || selection;
      else if (schema.type === 'boolean') params[name] = form.has(name);
      else if (schema.type === 'integer') params[name] = Number(form.get(name));
      else if (schema.type === 'object' || schema.type === 'list') {
        try {params[name]=JSON.parse(form.get(name));} catch {setError('Enter valid JSON for '+name+'.');return;}
      }
      else params[name] = form.get(name);
    }
    await executeAction(action, params);
  }

  async function executeAction(action, params) {
    setError('');
    setBusy(true);
    try {
      const response = await run(action.operation, params);
      if (action.output === 'json') setJsonOutput(response);
      else if (action.output) setOutput(action.output === '$' ? JSON.stringify(response, null, 2) : response?.[action.output]);
      setPending(null);
      setNotice(action.label + ' completed.');
      if (action.result === 'replace') await updateResult(response);
      else if (action.back && details) location.hash = link(target.id, feature.id);
      else if (!action.output && (details || result !== undefined)) await collect();
    } catch (err) {
      setError(err.message);
      if (result !== undefined && action.result !== 'replace') {
        const reloadInputs = details ? {[details.input]:item} : selectionInputs;
        await run(details?.operation || feature.operation, reloadInputs).then(updateResult).catch(() => {});
      }
    }
    finally { setBusy(false); }
  }

  const actions = (feature.actions || []).filter(action => !action.hidden);
  const activate = (action, entry) => {
    if(bulkBusy)return;
    setError('');
    if (action.file_browser) location.hash = link(target.id, feature.id, '~files:' + JSON.stringify(Object.fromEntries(Object.entries(action.row || {}).map(([name, field]) => [name, at(entry,field)]))));
    else if (action.immediate) executeAction(action, {...(selectionInputs), ...Object.fromEntries(Object.entries(action.row || {}).map(([name, field]) => [name, at(entry,field)]))});
    else if (action.terminal) location.hash = link(target.id, feature.id, '~terminal:' + JSON.stringify(Object.fromEntries(Object.entries(action.row || {}).map(([name, field]) => [name, at(entry,field)]))));
    else setPending({action, entry});
  };
  if (fileMode) {
    const action = actions.find(action => action.file_browser);
    let scope;
    try {scope=JSON.parse(item.slice(7));} catch {return <Alert>Invalid file browser location.</Alert>;}
    if (!scope || typeof scope !== 'object' || Object.values(scope).some(value => typeof value !== 'string')) return <Alert>Invalid file browser location.</Alert>;
    return action ? <FileBrowser key={item} {...{action,scope,run}} backLabel={feature.title.toLowerCase()} back={()=>{location.hash=link(target.id,feature.id);}}/> : <Alert>File browser unavailable.</Alert>;
  }
  if (terminalMode) {
    const action = actions.find(action => action.terminal);
    let scope;
    if (!action) return <Alert>Terminal is unavailable for this target.</Alert>;
    try {scope = terminalScope(action,item.slice(10));} catch(error) {return <Alert>{error.message}</Alert>;}
    return action ? <Suspense fallback={<Alert>Loading terminal…</Alert>}><ContainerTerminal action={action} scope={scope} run={run} backLabel={'Back to ' + feature.title.toLowerCase()} back={() => {location.hash=link(target.id,feature.id);}}/></Suspense> : <Alert>Terminal is unavailable for this target.</Alert>;
  }
  const title = creating ? feature.workflow.create_label : details ? display(at(result, details.title) || item) : feature.title;
  const back = () => { location.hash = link(target.id, feature.id); };
  const filteredRows = details?rows:sortRows(filterRows(rows,search,filters),sort.column,sort.direction);
  const pageCount = Math.max(1, Math.ceil(filteredRows.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pagedRows = filteredRows.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  if (workflow && (creating || !feature.workflow.embedded)) return <>
    <a className="view-link back-link" href={link(target.id, feature.id)}><ArrowLeft className="size-4" aria-hidden="true" /> Back to {feature.title.toLowerCase()}</a>
    <div className="page-head"><h1>{title}</h1></div>
    <Card className="detail-body">
      {error && <Alert variant="destructive" role="alert">{error}</Alert>}
      {!creating && actions.filter(action => action.detail && action.output === 'json').map(action => <Button key={action.operation} variant="outline" disabled={busy || !result} onClick={() => activate(action, result)}><ActionLabel action={action}/></Button>)}
      {jsonOutput !== null && <JsonInspector value={jsonOutput} onClose={() => setJsonOutput(null)}/>}
      {!creating && result && feature.related && <RelatedResources definition={feature.related} entry={result} {...{run,evaluate,display,target}}/>}
      {(creating || result !== undefined) && <Workflow definition={feature.workflow} feature={{...feature, targetLabel:target.label, provider:target.provider}}
        entry={result || EMPTY} creating={creating} run={run} evaluate={evaluate} display={display} api={api} reload={collect}
        back={back} open={id => { location.hash = link(target.id, feature.id, id); }} />}
    </Card>
  </>;
  if (feature.cards) return <>
    <div className="page-head"><h1>{feature.title}</h1></div>
    {error && <Alert variant="destructive" role="alert">{error}</Alert>}
    <div className="snapshot-grid">{cards.map(card => <Card asChild key={card.label}>
      <a className="group grid gap-4 p-5 transition-colors hover:border-primary/45" href={link(target.id, card.feature)}>
        <div className="flex items-center justify-between"><span className={'brand-mark ' + ({blue:'text-[#a6bbff] bg-[#1f2c4c] border-[#344c7d]', amber:'text-[#f3c499] bg-[#352920] border-[#5a4431]', purple:'text-[#c5afff] bg-[#2b2445] border-[#4d3c72]'}[card.tone] || '')}><FeatureIcon name={card.icon || target.features.find(feature=>feature.id===card.feature)?.icon} /></span>
          <ArrowUpRight className="size-4 text-muted-foreground group-hover:text-primary" aria-hidden="true" /></div>
        <div><small>{card.label}</small><strong>{display(card.result)}</strong>{card.detail && <small className="mt-1">{card.detail}</small>}</div>
      </a>
    </Card>)}</div>
    {panels.length > 0 && <div className="mt-5 grid gap-4 xl:grid-cols-2">
      {panels.map(panel => <Card key={panel.title} className={panel.wide ? 'space-y-4 p-5 xl:col-span-2' : 'space-y-4 p-5'}>
        <div className="flex items-center justify-between gap-2"><h2>{panel.title}</h2>
          <a className="view-link" href={link(target.id, panel.feature)}>View all <ArrowUpRight className="size-4" aria-hidden="true" /></a>
        </div>
        {panel.items.length ? <Table>
          <TableHeader><TableRow>{panel.columns.map(column => <TableHead scope="col" key={column.label}>{column.label}</TableHead>)}</TableRow></TableHeader>
          <TableBody>{panel.items.map(row => <TableRow key={row.id}>{row.cells.map((value, index) => <TableCell key={index}>
            {index === 0 && row.id ? <a className="view-link" href={link(target.id, panel.feature, row.id)}>{display(value)}</a>
              : <DisplayCell value={value} column={panel.columns[index]} overrideTone={row.tones[index]} />}
          </TableCell>)}</TableRow>)}</TableBody>
        </Table> : <p className="empty">No matching resources.</p>}
      </Card>)}
    </div>}
  </>;
  return <>
    {details && <a className="view-link back-link" href={link(target.id, feature.id)}><ArrowLeft className="size-4" aria-hidden="true" /> Back to {feature.title.toLowerCase()}</a>}
    <div className="page-head"><div><h1>{title}</h1>{feature.description && <p>{feature.description}</p>}</div></div>
    <Card className={"detail-body density-" + density}>
      <div className="row-actions">
        <Button variant="outline" title="Toggle compact or comfortable spacing" onClick={() => {const next=density==='compact'?'comfortable':'compact';setDensity(next);localStorage.setItem('declarack-density',next);}}>{density === 'compact' ? 'Compact' : 'Comfortable'}</Button>
        {selector && !details && <label className="flex items-center gap-2 text-sm text-muted-foreground">{selector.label} <Select aria-label={selector.label} value={selection} disabled={busy} onChange={event => {setSelection(event.target.value);setSelected([]);setResult(undefined);setRows([]);setPending(null);setError('');}}>
          {selector.all && <option value={selector.all.value}>{selector.all.label}</option>}
          {!selection && <option value="">Choose {selector.label.toLowerCase()}</option>}
          {options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
        </Select></label>}
        {!details && (feature.columns || []).length > 0 && <details className="column-picker"><summary className="cursor-pointer rounded-md border border-border px-3 py-2 text-xs">Columns</summary><div className="column-options">{feature.columns.map(column=><label key={column.label} className="flex items-center gap-2 text-sm"><input type="checkbox" aria-label={column.label} checked={!hiddenColumns.includes(column.label)} onChange={()=>toggleColumn(column.label)}/>{column.label}</label>)}</div></details>}
        {!details && feature.workflow?.create_label && <Button asChild><a href={link(target.id, feature.id, '~new')}><ActionLabel action={{label:feature.workflow.create_label, icon:'plus'}}/></a></Button>}
        {!details && (feature.columns || []).length > 0 && <label className="relative min-w-[12rem] flex-1 sm:max-w-64"><Search aria-hidden="true" className="pointer-events-none absolute top-3 left-3 size-4 text-muted-foreground" /><Input className="pl-9" type="search" placeholder="Search" aria-label="Search"
          value={search} onChange={event => setSearch(event.target.value)} /></label>}
        {!details && (feature.columns||[]).length>0 && <><TableFilters definitions={feature.filters} values={filters} onChange={setFilters}/><ExportButtons columns={visibleColumns} rows={filteredRows} name={feature.id}/><RefreshControl value={refreshInterval} onChange={setRefreshInterval} disabled={feature.manual||bulkBusy}/></>}
        <Button variant="outline" onClick={collect} disabled={busy || bulkBusy || (selector && !selection)}>
          {busy ? 'Working…' : feature.manual && result === undefined ? 'Collect' : 'Refresh'}
        </Button>
        {actions.filter(action => details ? action.detail && (!action.requires || at(result, action.requires)) : !action.row && !action.detail).map(action =>
          <Button key={action.operation} disabled={busy || (details && !result) || (action.immediate && !details && selector && !selection)} title={action.help || action.confirmation || action.label} variant={action.variant} onClick={() => activate(action, details ? result : undefined)}><ActionLabel action={action}/></Button>)}
      </div>
      {!details&&hasBulk&&<BulkActions {...{target,feature,api}} keys={selected} inputs={selectionInputs} disabled={busy} onBusyChange={setBulkBusy} onClear={()=>setSelected([])} onComplete={collect}/>}
      {pending && <ConfirmationDialog modal={Boolean(pending.action.confirmation)} title={pending.action.label} busy={busy} onCancel={() => setPending(null)}>
      <form className="editor-form confirmation rounded-lg border border-border bg-elevated/45 p-4" onSubmit={saveAction}>
        {!pending.action.confirmation && <h2>{pending.action.label}</h2>}
        {pending.action.confirmation && <p className="text-sm text-muted-foreground">Target: {target.label}{pending.entry && " · " + display(pending.entry.Name || pending.entry.name || pending.entry.Spec?.Name || pending.entry.Names || pending.entry.RepoTags || pending.entry.Id || pending.entry.ID)}.</p>}
        {error && pending.action.confirmation && <Alert variant="destructive" role="alert">{error}</Alert>}
        {pending.action.confirmation && <p>{pending.action.confirmation}</p>}
        {pending.action.help && pending.action.help !== pending.action.confirmation && <p className="text-sm text-muted-foreground">{pending.action.help}</p>}
        {Object.entries(pending.action.inputs).filter(([name]) => !pending.entry || !pending.action.row?.[name]).map(([name, schema]) =>
          <label key={name}>{schema.label || name.replaceAll('_', ' ')}
            {name === selectorInput ? <Select name={name} required defaultValue={selection === selector?.all?.value ? '' : selection}>
              <option value="">Choose {selector.label.toLowerCase()}</option>{options.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
            </Select> : schema.type === 'choice' ? <Select name={name} defaultValue={schema.default}>{schema.choices.map(value => <option key={value}>{value}</option>)}</Select> : (schema.type==='object' || schema.type==='list') ? <Textarea name={name} rows={6} defaultValue={JSON.stringify(schema.default ?? (schema.type==='list'?[]:{}),null,2)} required={schema.required!==false}/> :
              <Input name={name} defaultValue={schema.type==='boolean'?undefined:schema.default} defaultChecked={schema.type==='boolean'?Boolean(schema.default):undefined} required={schema.required !== false && schema.type !== 'boolean'} min={schema.min} max={schema.max}
                type={schema.type === 'integer' ? 'number' : schema.type === 'boolean' ? 'checkbox' : 'text'} />}
          </label>)}
        <div className="row-actions"><Button variant={pending.action.variant} disabled={busy}>{busy ? 'Working…' : pending.action.confirmation ? 'Confirm' : 'Apply'}</Button>
          <Button data-dialog-cancel type="button" variant="outline" disabled={busy} onClick={() => setPending(null)}>Cancel</Button></div>
      </form></ConfirmationDialog>}
      {notice && <Alert>{notice}</Alert>}
      {output !== null && <pre>{output || 'No output returned.'}</pre>}
      {jsonOutput !== null && <JsonInspector value={jsonOutput} onClose={() => setJsonOutput(null)}/>}

      {error && <Alert variant="destructive" role="alert">{error}</Alert>}
      {result?.warning && <Alert>{result.warning}</Alert>}
      {feature.collection_status && result && <CollectionStatus definition={feature.collection_status} data={result} evaluate={evaluate}/>}

      {details && result && feature.children && <RelatedResources definition={feature.children} entry={result} {...{run,evaluate,display,target}}/>}
      {details && result && feature.workflow?.embedded && <Workflow definition={feature.workflow} feature={{...feature,targetLabel:target.label,provider:target.provider}} entry={result} creating={false} {...{run,evaluate,display,api}} reload={collect} back={back} open={id=>{location.hash=link(target.id,feature.id,id);}}/>}
      {details ? <dl className="detail-grid">{rows.map(([label, value], index) => <div key={index}><dt>{label}</dt><dd><StructuredValue value={value}/></dd></div>)}</dl> :
        rows.length ? <div className="configured-table"><Table>
          <TableHeader><TableRow>{feature.children && <TableHead scope="col">Expand</TableHead>}{hasBulk&&<TableHead><input type="checkbox" aria-label="Select current page" disabled={busy||bulkBusy} checked={Boolean(pagedRows.length)&&pagedRows.every(row=>selected.includes(rowKey(row,selectionKey)))} onChange={event=>setSelected(event.target.checked?[...new Set([...selected,...pagedRows.map(row=>rowKey(row,selectionKey)).filter(Boolean)])].slice(0,100):selected.filter(key=>!pagedRows.some(row=>rowKey(row,selectionKey)===key)))}/></TableHead>}{visibleColumns.map(column => <TableHead scope="col" key={column.index} aria-sort={sort.column === column.index ? (sort.direction === 'asc' ? 'ascending' : 'descending') : 'none'}><button type="button" className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-sm text-left hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring" aria-label={'Sort by ' + column.label} title={'Sort ' + (sort.column === column.index && sort.direction === 'asc' ? 'descending' : 'ascending')} onClick={()=>{setSort({column:column.index,direction:sort.column===column.index&&sort.direction==='asc'?'desc':'asc'});setPage(1);}}>{column.label}{sort.column===column.index?(sort.direction==='asc'?<ArrowUp className="size-3" aria-hidden="true"/>:<ArrowDown className="size-3" aria-hidden="true"/>):<ArrowUpDown className="size-3 opacity-40" aria-hidden="true"/>}</button></TableHead>)}
            {(actions.some(action => action.row && !action.detail)) && <TableHead scope="col">Actions</TableHead>}</TableRow></TableHeader>
          <TableBody>{filteredRows.length === 0 && <TableRow><TableCell colSpan={visibleColumns.length + (hasBulk ? 1 : 0) + (feature.children ? 1 : 0) + (actions.some(action => action.row && !action.detail) ? 1 : 0)}>No matching resources.</TableCell></TableRow>}{pagedRows.map(({ entry, cells, enabled }, index) => <ExpandableResourceRow key={entry[feature.children?.row_id || feature.details?.row_id] || index} definition={feature.children} rowEntry={entry} colSpan={visibleColumns.length + (hasBulk?1:0) + 1 + (actions.some(action=>action.row&&!action.detail)?1:0)} {...{run,evaluate,display,target}}>
            {hasBulk&&<TableCell><input type="checkbox" aria-label={'Select '+rowKey({entry},selectionKey)} disabled={!rowKey({entry},selectionKey)||busy||bulkBusy||(!selected.includes(rowKey({entry},selectionKey))&&selected.length>=100)} checked={selected.includes(rowKey({entry},selectionKey))} onChange={event=>setSelected(event.target.checked?[...selected,rowKey({entry},selectionKey)]:selected.filter(key=>key!==rowKey({entry},selectionKey)))}/></TableCell>}{visibleColumns.map(column => <TableCell key={column.index}>{column.index === visibleColumns[0]?.index && feature.details && entry?.[feature.details.row_id] ? <a className="view-link" href={link(target.id, feature.id, entry[feature.details.row_id])}><DisplayCell value={cells[column.index]} column={column}/></a> : <DisplayCell value={cells[column.index]} column={column}/>}</TableCell>)}
            {(actions.some(action => action.row && !action.detail)) && <TableCell><div className="row-actions">
              {actions.filter(action => action.row && !action.detail).map(action => <span key={action.operation} className="inline-flex" title={action.help || action.confirmation || action.label}><Button variant={action.variant || "outline"} title={action.help || action.confirmation || action.label} aria-label={action.label} className="h-8 w-8 p-0 [&_span]:sr-only"
                disabled={busy || bulkBusy || enabled?.[(feature.actions || []).indexOf(action)] === false || Boolean(action.disabled && (Array.isArray(entry[action.disabled]) ? entry[action.disabled].length : entry[action.disabled]))}
                onClick={() => activate(action, entry)}><ActionLabel action={action}/></Button></span>)}
            </div></TableCell>}
          </ExpandableResourceRow>)}</TableBody>
        </Table><div className="row-actions mt-3 justify-between" aria-label="Pagination">
          <label className="flex items-center gap-2 text-xs text-muted-foreground">Rows per page<Select aria-label="Rows per page" value={pageSize} onChange={event => {const next=Number(event.target.value);setPageSize(next);localStorage.setItem('declarack-page-size',String(next));}}>{[10,25,50,100,250].map(size=><option key={size} value={size}>{size}</option>)}</Select></label>
          <span className="text-xs text-muted-foreground">{filteredRows.length ? (currentPage-1)*pageSize+1 : 0}–{Math.min(currentPage*pageSize,filteredRows.length)} of {filteredRows.length}</span>
          <div className="row-actions"><Button variant="outline" disabled={currentPage===1} onClick={()=>setPage(1)}>First</Button><Button variant="outline" disabled={currentPage===1} onClick={()=>setPage(currentPage-1)}>Previous</Button><span className="text-xs">Page {currentPage} of {pageCount}</span><Button variant="outline" disabled={currentPage===pageCount} onClick={()=>setPage(currentPage+1)}>Next</Button><Button variant="outline" disabled={currentPage===pageCount} onClick={()=>setPage(pageCount)}>Last</Button></div>
        </div></div> :
          <p className="empty">{result !== undefined ? 'No matching resources.' : feature.manual ? 'Collect data when you need it.' : busy ? 'Loading…' : ''}</p>}
    </Card>
  </>;
}

function Settings({ api, saved,initialPath }) {
  const [config, setConfig] = useState(null);
  const [content, setContent] = useState('');
  const [testResults, setTestResults] = useState(null);
  const [sourceFile, setSourceFile] = useState('');
  const [sourceContent, setSourceContent] = useState('');
  const sourceOriginal = config?.files?.find(file => file.path === sourceFile)?.yaml || '';
  const dirty = Boolean(config && (content !== config.yaml || (sourceFile && sourceContent !== sourceOriginal)));
  const [newFile, setNewFile] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState(null);
  useEffect(() => {
    api('v1/settings').then(data => { setConfig(data); setContent(data.yaml);if(initialPath&&data.files?.some(file=>file.path===initialPath)){setSourceFile(initialPath);setSourceContent(data.files.find(file=>file.path===initialPath).yaml);} })
      .catch(error => setStatus({ error: error.message }));
  }, []);
  async function readSource() {
    setBusy(true); setStatus(null); setTestResults(null);
    try {
      const next = await api('v1/settings');
      setConfig(next); setContent(next.yaml); setSourceFile('');
      setStatus({message: 'Source configuration read. Use Reload configuration to apply it to the running system.'});
    } catch (error) { setStatus({error:error.message}); }
    finally { setBusy(false); }
  }
  async function reloadSource() {
    setBusy(true); setStatus(null); setTestResults(null);
    try {
      const next = await api('v1/settings');
      const result = await api('v1/settings/reload', 'POST', {revision:next.revision});
      setConfig(next); setContent(next.yaml); setSourceFile('');
      await saved();
      setStatus({message:result.message});
    } catch (error) { setStatus({error:error.message}); }
    finally { setBusy(false); }
  }
  async function saveNewFile(create) {
    setBusy(true); setStatus(null); setTestResults(null);
    try {
      const next = await api('v1/settings/files' + (create ? '' : '/validate'), 'POST', {path:newFile.path, yaml:newFile.yaml, revision:config.revision});
      if (create) {
        setConfig(next); setContent(next.yaml); setSourceFile(next.created_path); setSourceContent(next.files.find(file => file.path === next.created_path)?.yaml || ''); setNewFile(null);
        setStatus({message:next.message});
      } else setStatus({message:'The new file is valid as part of the full merged configuration.'});
    } catch (error) { setStatus({error:error.message}); }
    finally { setBusy(false); }
  }
  async function saveSource(save) {
    setBusy(true); setStatus(null); setTestResults(null);
    try {
      const body = {path:sourceFile, yaml:sourceContent, revision:config.revision, existing:true};
      const next = await api('v1/settings/files' + (save ? '' : '/validate'), save ? 'PUT' : 'POST', body);
      if (save) {
        setConfig(next); setContent(next.yaml);
        setSourceContent(next.files.find(file => file.path === sourceFile)?.yaml || '');
      }
      setStatus({message:save ? next.message : 'Source file is valid as part of the full merged configuration.'});
    } catch (error) { setStatus({error:error.message}); }
    finally { setBusy(false); }
  }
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
    setTestResults(null);
    try {
      const result = await api('v1/settings/test', 'POST', { yaml: content });
      setTestResults(result.results);
      setStatus({ message: `${result.passed} passed, ${result.failed} failed. Configuration was not saved or applied.` });
    } catch (error) { setStatus({ error: error.message }); }
    finally { setBusy(false); }
  }
  return <>
    <div className="page-head"><h1>Settings</h1></div>
    <Card className="detail-body">
      <div className="row-actions"><Button asChild variant="outline"><a href="#/~integrations">Add integration</a></Button><Button variant="outline" disabled={busy || dirty} onClick={readSource}>Read source files</Button>
        {config?.creatable && <Button variant="outline" disabled={busy || dirty || Boolean(newFile)} onClick={() => {setNewFile({path:'',yaml:'# New Declarack configuration fragment\n'}); setStatus(null);}}>New file</Button>}
        {config?.reloadable && <Button disabled={busy || Boolean(newFile) || dirty} onClick={reloadSource}><RefreshCw aria-hidden="true"/>Reload configuration</Button>}</div>
      {dirty && <Alert>Save or discard your draft before reloading configuration from disk. <Button variant="outline" disabled={busy} onClick={() => {setContent(config.yaml); setSourceContent(sourceOriginal); setStatus(null);}}>Discard draft</Button></Alert>}
      {config?.directory && <>
        <Alert>{config.files.length} YAML files merged in filename order. Mappings merge recursively; later scalar/list values replace earlier values. Select a source file to edit it, click Save file, then Reload configuration. The merged preview is read-only. A writable mount and DECLARACK_CONFIG_EDIT=1 enable editing.</Alert>
        <label className="grid gap-2 text-sm">Configuration source<Select aria-label="Configuration source" disabled={busy || dirty || Boolean(newFile)} value={sourceFile} onChange={event => {setSourceFile(event.target.value);setSourceContent(config.files.find(file => file.path === event.target.value)?.yaml || '');setStatus(null);}}><option value="">Merged configuration</option>{config.files.map(file => <option key={file.path} value={file.path}>{file.path}</option>)}</Select></label>
      </>}
      {newFile && <form className="editor-form" onSubmit={event => {event.preventDefault();saveNewFile(true);}}>
        <h2>New configuration file</h2>
        <label>Relative file path<Input aria-label="Relative file path" placeholder="features/grafana-alerts.yaml" value={newFile.path} required disabled={busy} onChange={event => setNewFile(previous => ({...previous,path:event.target.value}))}/></label>
        <label>New file YAML<Textarea aria-label="New file YAML" rows={18} spellCheck={false} value={newFile.yaml} disabled={busy} onChange={event => setNewFile(previous => ({...previous,yaml:event.target.value}))}/></label>
        <p className="text-xs text-muted-foreground">The full merge is validated before creation. Existing files are never overwritten. Creating the file does not apply it until you reload configuration.</p>
        <div className="row-actions"><Button type="button" variant="outline" disabled={busy || !newFile.path} onClick={() => saveNewFile(false)}>Validate new file</Button><Button type="submit" disabled={busy || !newFile.path}>Create file</Button><Button type="button" variant="outline" disabled={busy} onClick={() => {setNewFile(null);setStatus(null);}}>Cancel</Button></div>
      </form>}
      {config && !newFile && <div className="editor-form">
        <label>{config.directory ? sourceFile || 'Merged system configuration YAML' : 'System configuration YAML'}<Textarea rows="24" spellCheck={false} readOnly={config.directory ? !sourceFile || !config.editable : !config.writable} value={config.directory && sourceFile ? sourceContent : content} onChange={event => {if (config.directory) setSourceContent(event.target.value); else setContent(event.target.value);setTestResults(null);}} /></label>
        <div className="row-actions"><Button variant="outline" disabled={busy} onClick={() => config.directory && sourceFile ? saveSource(false) : apply(false)}>{config.directory ? sourceFile ? 'Validate file' : 'Validate merged configuration' : 'Validate'}</Button>
          {config.directory && sourceFile && config.editable && <Button disabled={busy || !dirty} onClick={() => saveSource(true)}>Save file</Button>}
          {config.writable && <Button disabled={busy} onClick={() => apply(true)}>{config.applyLabel || 'Save settings'}</Button>}</div>
      </div>}
      {config && <form className="editor-form" onSubmit={testConnection}>
        <p className="text-sm text-muted-foreground">Test every target in the configuration shown here. This does not save or apply changes.</p>
        <Button variant="outline" disabled={busy || Boolean(newFile) || (config.directory && dirty)}>Test all connections</Button>
      </form>}
      {testResults && <div aria-live="polite"><Table aria-label="Connection test results"><TableHeader><TableRow><TableHead>Target</TableHead><TableHead>Result</TableHead><TableHead>Details</TableHead></TableRow></TableHeader><TableBody>{testResults.map(result => <TableRow key={result.id}><TableCell>{result.label}<div className="text-xs text-muted-foreground">{result.id}</div></TableCell><TableCell><Badge variant={result.ok ? 'secondary' : 'destructive'}>{result.ok ? 'Passed' : 'Failed'}</Badge></TableCell><TableCell>{result.message}</TableCell></TableRow>)}</TableBody></Table></div>}
      {status && <Alert variant={status.error ? 'destructive' : 'default'} role={status.error ? 'alert' : 'status'}>{status.error || status.message}{status.url && <a className="view-link" href={status.url}>View pull request</a>}</Alert>}
    </Card>
  </>;
}

function EnvironmentGroups({ environments, environment, featureId, targets, pages, ...props }) {
  if (featureId && !environment) return <Alert variant="destructive">Environment not found.</Alert>;
  if (environment) return <>
    <div className="mb-4 flex flex-wrap gap-2">{environment.pages.map(id => <Button asChild variant="outline" key={id}><a href={pageLink(id,environment.id)}>{pages.find(page => page.id === id)?.title || id}</a></Button>)}</div>
    <Environments {...props} targets={targets.filter(target => environment.targets.includes(target.id))} title={environment.label}/>
  </>;
  return <><div className="page-head"><h1>Environments</h1></div><div className="environments-grid">{environments.map(entry => <Card className="detail-body" key={entry.id}>
    <h2><a className="view-link" href={'#/environments/' + encodeURIComponent(entry.id)}>{entry.label}</a></h2>
    <p>{entry.targets.length} targets</p><div className="flex flex-wrap gap-2">{entry.targets.map(id => {const target = targets.find(item => item.id === id);return <Button variant="outline" asChild key={id}><a href={props.link(id,target?.features[0]?.id)}>{target?.label || id}</a></Button>;})}</div>
    {entry.pages.map(id => <a className="view-link" key={id} href={pageLink(id,entry.id)}>{pages.find(page => page.id === id)?.title || id}</a>)}
  </Card>)}</div>{!environments.length && <Alert>No environments defined. Connections are available under Targets, and checks can use any target.</Alert>}</>;
}

export default function ConfiguredDashboard({ targets, pages = [], environments = [], batches = [], api, settings, reload, legacyWorkspace }) {
  const [[targetId, featureId, item, selectedValue], setRoute] = useState(route);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const update = () => { setRoute(route()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', update);
    return () => window.removeEventListener('hashchange', update);
  }, []);
  const selected = targets.find(target => target.id === (targetId || legacyWorkspace)) || targets[0];
  const environmentsPage = targetId === 'environments' || (!targetId && !featureId);
  const environment = targetId === 'environments' ? environments.find(entry => entry.id === featureId) : undefined;
  const environmentPageRoute = targetId === 'environments' && item === 'pages';
  const globalPages = pages.filter(page => page.top_level !== false);
  const environmentPages = environment ? pages.filter(page => environment.pages.includes(page.id)) : [];
  const targetsPage = targetId === '~targets';
  const integrationsPage = targetId === '~integrations'&&settings;
  const checksPage = targetId === '~checks';
  const runsPage = targetId === '~runs';
  const batchPage = targetId === '~batches';
  const batch = batches.find(entry=>entry.id===featureId);
  const customPageRoute = targetId === '~pages' || environmentPageRoute;
  const customPage = customPageRoute ? resolvePage(pages,environments,environmentPageRoute ? selectedValue : featureId,environmentPageRoute ? featureId : undefined) : null;
  const settingsPage = targetId === 'settings' && settings;
  const globalPage = environmentsPage || customPageRoute || settingsPage || targetsPage || checksPage || batchPage || runsPage || integrationsPage;
  const feature = selected.features.find(feature => feature.id === featureId) || selected.features[0];
  const navigation = new Map();
  for (const entry of globalPage ? [] : selected.features) {
    const group = entry.group || 'Workspace';
    if (!navigation.has(group)) navigation.set(group, []);
    navigation.get(group).push(entry);
  }
  if (settings && globalPage) {
    if (!navigation.has('Workspace')) navigation.set('Workspace', []);
    navigation.get('Workspace').push({ id: 'settings', title: 'Settings', settings: true });
  }
  return <>
    <aside className="sidebar">
      <a className="brand" href="#/environments"><span className="brand-mark"><Box className="size-4" aria-hidden="true" /></span><span>Decla<span className="text-primary">rack</span></span></a>
      <div className="context"><Server className="size-4 shrink-0 text-primary" aria-hidden="true"/><div className="min-w-0"><strong>{environmentPageRoute ? environment?.label || 'Environment' : globalPage ? 'Workspace' : selected.label}</strong><small>{globalPage ? environments.length + ' environments · ' + targets.length + ' targets' : selected.provider.replaceAll('_', ' ')}</small></div></div>
      {environments.length > 0 && <label className="target-select">Environment <Select aria-label="Select environment" value={environmentsPage && environment ? environment.id : ''} onChange={event => {location.hash = '#/environments/' + encodeURIComponent(event.target.value);}}><option value="" disabled>Select environment…</option>{environments.map(entry => <option key={entry.id} value={entry.id}>{entry.label}</option>)}</Select></label>}
      <nav aria-label="Workspace"><a href="#/environments" aria-current={environmentsPage ? 'page' : undefined}><LayoutDashboard className="size-4" aria-hidden="true"/>Environments</a><a href="#/~targets" aria-current={targetsPage ? 'page' : undefined}><Server className="size-4" aria-hidden="true"/>Targets</a><a href="#/~checks" aria-current={checksPage ? 'page' : undefined}><Activity className="size-4" aria-hidden="true"/>Checks</a><a href="#/~runs" aria-current={runsPage?'page':undefined}><ListChecks className="size-4" aria-hidden="true"/>Operations</a>{batches.map(entry=><a key={entry.id} href={'#/~batches/'+encodeURIComponent(entry.id)} aria-current={batch?.id===entry.id?'page':undefined}><TerminalSquare className="size-4" aria-hidden="true"/>{entry.title}</a>)}{globalPages.length > 0 && <div className="nav-group"><div className="nav-label">Custom pages</div>{globalPages.map(page => <a key={page.id} href={pageLink(page.id)} aria-current={!environmentPageRoute && customPage?.id === page.id ? 'page' : undefined}><LayoutDashboard className="size-4" aria-hidden="true"/>{page.title}</a>)}</div>}{environmentPages.length > 0 && <div className="nav-group"><div className="nav-label">{environment.label} pages</div>{environmentPages.map(page=><a key={page.id} href={pageLink(page.id,environment.id)} aria-current={environmentPageRoute && customPage?.id===page.id?'page':undefined}><LayoutDashboard className="size-4" aria-hidden="true"/>{page.title}</a>)}</div>}{[...navigation].map(([group, entries]) => <div className="nav-group" key={group}>
        <div className="nav-label">{group}</div>
        {entries.map(entry => <a key={entry.id} href={entry.settings ? '#/settings' : link(selected.id, entry.id)}
          aria-current={(entry.settings ? settingsPage : !settingsPage && !globalPage && entry.id === feature?.id) ? 'page' : undefined}>
          <FeatureIcon name={entry.icon || (entry.settings ? 'settings' : undefined)} />{entry.title}
        </a>)}
      </div>)}</nav>
    </aside>
    <div className="workspace">
      <header className="topbar"><div id="breadcrumb"><span className="truncate">{environmentPageRoute ? environment?.label || 'Environment' : globalPage ? 'Workspace' : selected.label}</span><ChevronRight className="size-4 shrink-0" aria-hidden="true" />{integrationsPage?<strong>Add integration</strong>:customPageRoute ? <strong>{customPage?.title || 'Custom page'}</strong> : environmentsPage ? <strong>{environment?.label || 'Environments'}</strong> : targetsPage ? <strong>Targets</strong> : batchPage ? <strong>{batch?.title || 'Batch'}</strong> : runsPage ? <strong>Operations</strong> : checksPage ? <strong>Checks</strong> : settingsPage ? <strong>Settings</strong> : feature && <strong>{feature.title}</strong>}</div>
        {!settingsPage && !batchPage && (globalPage || (feature && !feature.manual)) && <Button variant="outline" onClick={() => setRevision(previous => previous + 1)}><RefreshCw aria-hidden="true" />Refresh</Button>}</header>
      <main>{integrationsPage?<IntegrationSetup {...{api}} reload={reload}/>:customPageRoute ? customPage ? <CustomPage key={JSON.stringify([environment?.id,customPage.id])} definition={customPage} {...{targets, api, evaluate, display, link, revision}}/> : <Alert variant="destructive">Custom page is unavailable in this scope.</Alert> : batchPage ? batch ? <BatchPage key={batch.id} definition={batch} {...{targets,api,evaluate,display}}/> : <Alert>Batch page not found.</Alert> : runsPage ? <OperationRuns key={featureId || 'all'} {...{api,revision}} runId={featureId}/> : checksPage ? <Checks key={featureId || 'all'} {...{api, revision}} checkId={featureId}/> : targetsPage ? <>{settings&&<div className="mb-4"><Button asChild><a href="#/~integrations">Add integration</a></Button></div>}<Environments {...{targets, api, evaluate, link, display, revision}}/></> : environmentsPage ? <EnvironmentGroups {...{environments, environment, featureId, targets, pages, api, evaluate, link, display, revision}}/> : settingsPage ? <Settings key={featureId||"merged"} initialPath={featureId} api={api} saved={reload} /> : feature ? <Feature key={JSON.stringify([selected.id, feature.id, item, selectedValue])} {...{ target: selected, feature, item, api, revision, selectedValue }} /> :
        <Alert>No features are enabled for this target.</Alert>}</main>
    </div>
  </>;
}
