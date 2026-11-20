import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowUpRight, ArrowUpDown, RefreshCw } from 'lucide-react';
import { Alert, Badge, Button, Card, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from './components/ui/primitives';
import { createLimiter } from './lib/environment-summary.mjs';
import { collectPageSources, dependencyState, mapPageCard, pageContext } from './lib/custom-page.mjs';
import { sortRows } from './lib/sort-rows.mjs';
const array = value => value == null ? [] : Array.isArray(value) ? value : [value];
const stateText = { idle: 'Collect source to view', loading: 'Loading…', error: 'Source unavailable' };

function PageCard({ definition, context, evaluate, display, link }) {
  const [mapped, setMapped] = useState({ state: 'loading' });
  useEffect(() => {
    let active = true;
    mapPageCard(definition, context, evaluate).then(value => { if (active) setMapped(value); });
    return () => { active = false; };
  }, [definition, context, evaluate]);
  // Gate immediately on dependency state, even before the async mapping commits.
  const state = dependencyState(definition.sources, context.sources);
  const ready = state === 'ready' && mapped.state === 'ready';
  const content = <><small>{definition.label}</small><strong className={ready && mapped.tone === 'destructive' ? 'text-destructive' : ''}>{ready ? display(mapped.value) : '—'}</strong>
    {!ready && <span className="text-xs text-muted-foreground">{mapped.error || stateText[state] || 'Mapping…'}</span>}
    {ready && mapped.caption && <span className="text-xs text-muted-foreground">{display(mapped.caption)}</span>}</>;
  return <Card className="p-4">{definition.feature ? <a className="block" href={link(definition.target, definition.feature)}>{content}</a> : content}</Card>;
}

function PagePanel({ definition, context, evaluate, display, link }) {
  const [rows, setRows] = useState([]);
  const [error, setError] = useState('');
  const [sort, setSort] = useState({ column: null, direction: 'asc' });
  const state = dependencyState(definition.sources, context.sources);
  useEffect(() => {
    let active = true;
    setRows([]); setError('');
    if (state !== 'ready') return () => { active = false; };
    Promise.resolve().then(async () => Promise.all(array(await evaluate(definition.rows, context)).map(async entry => {
      const cells = await Promise.all(definition.columns.map(column => evaluate(column.value, entry)));
      return { entry, cells, sortValues: await Promise.all(definition.columns.map((column, index) => column.sort_value ? evaluate(column.sort_value, entry) : cells[index])),
        tones: await Promise.all(definition.columns.map(column => column.tone ? evaluate(column.tone, entry) : undefined)) };
    }))).then(value => { if (active) setRows(value); }).catch(failure => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [definition, context, evaluate, state]);
  const sorted = sortRows(rows, sort.column, sort.direction);
  return <Card className={'custom-page-panel ' + (definition.wide ? 'xl:col-span-2' : '')}>
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2>{definition.title}</h2>
      {definition.feature && <a className="view-link" href={link(definition.target, definition.feature)}>Open view <ArrowUpRight className="size-3" aria-hidden="true"/></a>}</div>
    {state !== 'ready' ? <p className="text-sm text-muted-foreground">{stateText[state]}</p> : error ? <Alert variant="destructive">{error}</Alert> : <>
      <Table><TableHeader><TableRow>{definition.columns.map((column, index) => <TableHead key={column.label} aria-sort={sort.column === index ? (sort.direction === 'asc' ? 'ascending' : 'descending') : 'none'}>
        <button className="inline-flex items-center gap-1" aria-label={'Sort by ' + column.label} onClick={() => setSort({ column: index, direction: sort.column === index && sort.direction === 'asc' ? 'desc' : 'asc' })}>{column.label}<ArrowUpDown className="size-3" aria-hidden="true"/></button>
      </TableHead>)}</TableRow></TableHeader><TableBody>
        {sorted.slice(0, definition.limit).map((row, rowIndex) => <TableRow key={rowIndex}>{row.cells.map((value, columnIndex) => {
          const column = definition.columns[columnIndex];
          const tone = row.tones[columnIndex] || column.badges?.[value];
          const content = tone ? <Badge variant={tone}>{display(value)}</Badge> : display(value);
          return <TableCell key={columnIndex}>{columnIndex === 0 && definition.feature && row.entry?.[definition.row_id] ? <a className="view-link" href={link(definition.target, definition.feature, row.entry[definition.row_id])}>{content}</a> : <span className={column.truncate ? 'block max-w-64 truncate' : ''} title={display(value)}>{content}</span>}</TableCell>;
        })}</TableRow>)}
        {!rows.length && <TableRow><TableCell colSpan={definition.columns.length}>No resources.</TableCell></TableRow>}
      </TableBody></Table><p className="mt-2 text-xs text-muted-foreground">Showing {Math.min(rows.length, definition.limit)} of {rows.length} rows</p>
    </>}
  </Card>;
}

export default function CustomPage({ definition, targets, api, evaluate, display, link, revision }) {
  const [sources, setSources] = useState({});
  const limit = useMemo(() => createLimiter(4), []);
  const controllers = useRef(new Set());
  const previousDefinition = useRef(null);
  function collect(selected) {
    const controller = new AbortController(); controllers.current.add(controller);
    collectPageSources(definition.sources, { api, limit, selected, signal: controller.signal,
      update: (name, value) => setSources(previous => ({ ...previous, [name]: value }))
    }).finally(() => controllers.current.delete(controller));
  }
  useEffect(() => {
    const sameDefinition = previousDefinition.current === definition;
    previousDefinition.current = definition;
    setSources(previous => Object.fromEntries(Object.entries(definition.sources).map(([name, source]) => [name, source.manual && sameDefinition && ['ready', 'error'].includes(previous[name]?.state) ? previous[name] : { state: source.manual ? 'idle' : 'loading' }])));
    collect();
    return () => { for (const controller of controllers.current) controller.abort(); controllers.current.clear(); };
  }, [definition, api, limit, revision]);
  const context = useMemo(() => pageContext(sources), [sources]);
  return <>
    <div className="page-head"><div><h1>{definition.title}</h1>{definition.description && <p className="mt-2 text-sm text-muted-foreground">{definition.description}</p>}</div><Badge>{new Set(Object.values(definition.sources).map(source => source.target)).size} targets</Badge></div>
    <div className="mb-4 grid gap-2 sm:grid-cols-2">{Object.entries(definition.sources).map(([name, source]) => {
      const result = sources[name] || { state: source.manual ? 'idle' : 'loading' };
      const target = targets.find(target => target.id === source.target);
      return <div className="rounded-lg border border-border bg-surface px-3 py-2" key={name}>
        <div className="flex items-center gap-2"><span className="min-w-0 flex-1 text-sm"><strong>{source.label || name}</strong><span className="ml-2 text-xs text-muted-foreground">{target?.label || source.target}</span></span>
          <Badge variant={result.state === 'ready' ? 'active' : result.state === 'error' ? 'destructive' : 'muted'}>{result.state === 'ready' ? 'Loaded' : result.state === 'error' ? 'Unavailable' : result.state === 'idle' ? 'On demand' : 'Loading'}</Badge>
          <Button variant="ghost" disabled={result.state === 'loading'} aria-label={(source.manual && result.state === 'idle' ? 'Collect source ' : 'Refresh source ') + name} title={source.manual && result.state === 'idle' ? 'Collect this on-demand source' : 'Refresh this source'} onClick={() => collect(name)}><RefreshCw/>{source.manual && result.state === 'idle' && <span>Collect</span>}</Button></div>
        {result.error && <p role="alert" className="mt-2 text-xs text-destructive">{result.error}</p>}
        {result.checked && <small className="text-xs text-muted-foreground">Checked {new Date(result.checked).toLocaleTimeString()}</small>}
      </div>;
    })}</div>
    {definition.cards.length > 0 && <div className="snapshot-grid mb-4">{definition.cards.map((card, index) => <PageCard key={index} definition={card} {...{context, evaluate, display, link}}/>)}</div>}
    <div className="grid gap-4 xl:grid-cols-2">{definition.panels.map((panel, index) => <PagePanel key={index} definition={panel} {...{context, evaluate, display, link}}/>)}</div>
  </>;
}
