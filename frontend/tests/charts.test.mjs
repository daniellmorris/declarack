import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
let vite, ChartPlot;
before(async () => {
  vite = await createServer({server:{middlewareMode:true,ws:false},appType:'custom'});
  ChartPlot = (await vite.ssrLoadModule('/src/features/dashboards/chart-plot.jsx')).default;
});
after(async () => { await vite?.close(); });
test('all chart types render accessible SVG and expose actual out-of-range values', () => {
  const data={points:[{label:'First',values:[40]},{label:'Last',values:[150]}],min:0,max:150};
  for (const type of ['line','area','bar','stacked_bar','donut','gauge','progress','sparkline']) {
    const html=renderToStaticMarkup(React.createElement(ChartPlot,{definition:{title:'Example',chart:type,series:[{label:'Value'}]},data,format:String}));
    assert.match(html,/role="img"/); assert.match(html,/Example/);
    if (type==='gauge'||type==='progress') {assert.match(html,/150/);assert.match(html,/visual clamped/);}
    if(type==='area')assert.match(html,/<polygon/);
  }
});
test('a missing latest gauge value never reuses an earlier reading',()=>{
  const html=renderToStaticMarkup(React.createElement(ChartPlot,{definition:{title:'Latest',chart:'gauge'},data:{points:[{values:[42]},{values:[null]}]},format:String}));
  assert.match(html,/Latest value unavailable/); assert.doesNotMatch(html,/42/);
});
