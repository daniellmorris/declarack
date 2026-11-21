import React from 'react';
import {Button,Input,Select} from './primitives';
import {exportText} from '../../lib/table-tools.mjs';
export function ExportButtons({columns,rows,name='resources'}) {
 function download(format) {
  const url=URL.createObjectURL(new Blob([exportText(format,columns,rows)],{type:format==='csv'?'text/csv;charset=utf-8':'application/json'}));
  const anchor=document.createElement('a');anchor.href=url;anchor.download=name.replace(/[^a-zA-Z0-9_-]/g,'-')+'.'+format;anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 }
 return <><Button type="button" variant="outline" disabled={!rows.length} onClick={()=>download('csv')}>Export CSV</Button><Button type="button" variant="outline" disabled={!rows.length} onClick={()=>download('json')}>Export JSON</Button></>;
}
export function TableFilters({definitions=[],values,onChange}) {
 return definitions.map(filter=><label key={filter.key} className="flex items-center gap-2 text-xs text-muted-foreground">{filter.label}<Select aria-label={'Filter '+filter.label} value={values[filter.key]||''} onChange={event=>onChange({...values,[filter.key]:event.target.value})}><option value="">All</option>{Object.entries(filter.choices).map(([value,label])=><option key={value} value={value}>{label}</option>)}</Select></label>);
}
export function RefreshControl({value,onChange,disabled=false}) {
 return <label className="flex items-center gap-2 text-xs text-muted-foreground">Auto refresh<Select aria-label="Auto refresh" disabled={disabled} value={value} onChange={event=>onChange(Number(event.target.value))}>{[...new Set([0,5,15,30,60,300,value])].sort((a,b)=>a-b).map(seconds=><option key={seconds} value={seconds}>{seconds?seconds+'s':'Off'}</option>)}</Select></label>;
}
export function PanelPagination({total,page,size,onPage,onSize}) {
 const pages=Math.max(1,Math.ceil(total/size));const current=Math.min(page,pages);
 return <div className="mt-3 flex flex-wrap items-center justify-between gap-2"><label className="flex items-center gap-2 text-xs">Rows per page<Select aria-label="Panel rows per page" value={size} onChange={event=>onSize(Number(event.target.value))}>{[...new Set([10,25,50,100,size])].sort((a,b)=>a-b).map(value=><option key={value} value={value}>{value}</option>)}</Select></label><span className="text-xs">{total} rows · Page {current} of {pages}</span><div className="flex gap-2"><Button variant="outline" disabled={current===1} onClick={()=>onPage(current-1)}>Previous</Button><Button variant="outline" disabled={current===pages} onClick={()=>onPage(current+1)}>Next</Button></div></div>;
}
