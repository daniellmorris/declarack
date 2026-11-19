import React, { useEffect, useState } from 'react';

const read = (data, key) => key?.split('.').reduce((value, part) => value?.[part], data);
const matches = (data, rule) => Object.entries(rule || {}).every(([key, expected]) => read(data, key) === expected);
const present = value => Array.isArray(value) ? value.length > 0 : value !== undefined && value !== null && value !== '' && value !== false;

export default function Workflow({ definition, feature, creating, entry, nodes, run, evaluate, display, reload, back, open }) {
  const [form, setForm] = useState(() => ({ ...definition.defaults, ...entry }));
  const [results, setResults] = useState({});
  const [summary, setSummary] = useState([]);
  const [confirmation, setConfirmation] = useState(null);
  const [error, setError] = useState('');
  const [output, setOutput] = useState('');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const context = { form, entry: { running: false, ...entry }, creating, results, provider: feature.provider };
  const visibleFields = definition.fields.filter(field => matches(context, field.when));
  useEffect(() => {
    let active = true;
    Promise.all((definition.summary || []).map(async field => [field.label, await evaluate(field.value, entry)]))
      .then(items => { if (active) setSummary(items.filter(([,value]) => present(value))); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [entry]);

  function change(field, value) {
    setForm(current => ({ ...current, [field.key]: value }));
    setConfirmation(null);
    if (field.changes_source) {
      setDirty(true);
      setResults({});
    }
    if (field.reset) {
      setForm(current => ({ ...current, ...field.reset }));
      setResults(current => Object.fromEntries(Object.entries(current).filter(([key]) => !field.reset_results?.includes(key))));
    }
  }

  async function fileValue(field, file) {
    setError('');
    if (!file) { change(field, undefined); return; }
    if (file.size > 500 * 1024) { change(field, undefined); setError('Choose a file no larger than 500 KiB.'); return; }
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = '';
      for (const byte of bytes) binary += String.fromCharCode(byte);
      change(field, btoa(binary));
    } catch (err) { setError(err.message); }
  }

  async function execute(action) {
    const inputs = { ...action.values };
    for (const [name, path] of Object.entries(action.bind || {})) {
      if (path.startsWith('form.') && !visibleFields.some(field => field.key === path.slice(5))) continue;
      const value = read(context, path);
      if (value != null) inputs[name] = value;
    }
    if (action.validate && visibleFields.some(field => field.required && !present(form[field.key]))) {
      setError('Fill in the required fields.');
      return;
    }
    setBusy(true);
    setConfirmation(null);
    setError('');
    setOutput('');
    try {
      const response = await run(action.operation, inputs);
      if (action.reset) setForm(current => ({ ...current, ...Object.fromEntries(action.reset.map(key => [key, definition.defaults?.[key] ?? ''])) }));
      if (action.store) setResults(previous => ({ ...previous, [action.store]: response }));
      if (action.validate) setDirty(false);
      setOutput(action.output ? response[action.output] || '' : action.success || '');
      if (action.back) back();
      else if (creating && action.open) open(inputs[action.open]);
      else if (action.reload) await reload();
    } catch (err) {
      setError(err.message);
      if (action.reload && !creating) await reload();
    } finally { setBusy(false); }
  }

  return <>
    {summary.length > 0 && <dl>{summary.map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{display(value)}</dd></div>)}</dl>}
    {definition.readout && (entry[definition.readout.download] ?
      <a className="secondary" download={entry[definition.readout.filename]} href={'data:application/octet-stream;base64,' + entry[definition.readout.download]}>Download file</a>
      : entry[definition.readout.text] !== undefined && <pre>{entry[definition.readout.text]}</pre>)}
    <div className="editor-form">
      {visibleFields.map(field => {
        const value = form[field.key];
        const disabled = busy || (field.locked && matches(context, field.locked));
        if (field.type === 'selection') {
          const choices = read(context, field.source);
          return <section className="notice" key={field.key}>
            <h2>{field.label}</h2>{field.description && <p>{field.description}</p>}
            {read(context, field.warnings)?.map(warning => <p key={warning}>{warning}</p>)}
            {choices && !choices.length && <p>{field.empty || 'No eligible items found.'}</p>}
            {choices?.map((item, index) => {
              const selected = Array.isArray(value) ? value : [];
              const checked = selected.includes(item);
              return <label className="stack-checkbox" key={index}><input type="checkbox" checked={checked}
                disabled={busy || (!checked && selected.length >= field.limit)} onChange={event =>
                  change(field, event.target.checked ? [...selected,item] : selected.filter(choice => choice !== item))} />
                {field.label_fields.map(key => display(item[key])).join(' · ')}
              </label>;
            })}
          </section>;
        }
        if (field.type === 'checkbox') return <label className="stack-checkbox" key={field.key}><input type="checkbox"
          checked={Boolean(value)} disabled={disabled} onChange={event => change(field, event.target.checked)} />{field.label}</label>;
        return <label key={field.key}>{field.label}
          {field.type === 'textarea' ? <textarea value={value || ''} rows={field.rows || 7} spellCheck={false}
            disabled={disabled} onChange={event => change(field, event.target.value)} /> :
            field.type === 'select' ? <select value={value || ''} disabled={disabled}
              onChange={event => change(field, event.target.value)}>{Object.entries(field.choices).map(([option, label]) =>
                <option key={option} value={option}>{label}</option>)}</select> :
              field.type === 'node-picker' ? <select value={value || ''} disabled={disabled}
              onChange={event => change(field, event.target.value)}><option value="">Choose a node</option>
              {nodes.map(node => <option key={node.ID} value={node.ID}>{node.Description?.Hostname || node.ID}</option>)}
            </select> :
            field.type === 'file' ? <input type="file" disabled={disabled} onChange={event => fileValue(field, event.target.files[0])} /> :
                <input type={field.type || 'text'} value={value || ''} disabled={disabled} autoComplete={field.type === 'password' ? 'new-password' : 'off'}
                  onChange={event => change(field, event.target.value)} />}
        </label>;
      })}
    </div>
    <div className="row-actions editor-actions">
      {definition.actions.filter(action => matches(context, action.when)).map(action => {
        const message = action.confirmation || action.confirmation_by?.choices[read(context, action.confirmation_by.field)];
        const disabled = busy || (action.clean && dirty) || (action.needs && !present(read(context, action.needs)))
          || (action.disabled && present(read(context, action.disabled)));
        return <button key={action.label} className={action.primary ? 'primary' : 'secondary'} disabled={disabled}
          onClick={() => message ? setConfirmation({ action, message }) : execute(action)}>{action.label}</button>;
      })}
    </div>
    {confirmation && <div className="notice confirmation"><p>{confirmation.message} Target: {feature.targetLabel}.</p><div className="row-actions">
      <button className="primary" disabled={busy} onClick={() => execute(confirmation.action)}>Confirm</button>
      <button className="secondary" onClick={() => setConfirmation(null)}>Cancel</button>
    </div></div>}
    {busy && <p role="status">Working…</p>}
    {output && <pre role="status">{output}</pre>}
    {error && <pre className="form-error" role="alert">{error}</pre>}
  </>;
}
