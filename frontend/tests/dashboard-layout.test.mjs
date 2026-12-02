import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { createServer } from 'vite';
let vite, CustomPage;
before(async()=>{
  vite=await createServer({server:{middlewareMode:true,ws:false},appType:'custom'});
  CustomPage=(await vite.ssrLoadModule('/src/features/dashboards/custom-page.jsx')).default;
});
after(async()=>{await vite?.close();});
test('mixed dashboard blocks keep configuration order and expose shared placement',()=>{
  const sources=['sample'];
  const definition={title:'Layout',sources:{sample:{target:'test',operation:'sample.list'}},layout:{columns:12,gap:'spacious'},blocks:[
    {id:'chart-first',type:'chart',chart:'line',title:'Trend',sources,layout:{span:9,min_height:400},series:[{label:'Value',value:'value'}]},
    {id:'metric-second',type:'metric',title:'Count',value:'1',sources,layout:{span:3}},
    {id:'table-last',type:'table',title:'Details',sources,layout:{span:12},columns:[{label:'Name',value:'name'}],limit:8},
  ]};
  const html=renderToStaticMarkup(React.createElement(CustomPage,{definition,targets:[],api:async()=>({}),evaluate:async()=>[],display:String,link:()=> '#'}));
  assert.ok(html.indexOf('data-block-id="chart-first"')<html.indexOf('data-block-id="metric-second"'));
  assert.ok(html.indexOf('data-block-id="metric-second"')<html.indexOf('data-block-id="table-last"'));
  assert.match(html,/--dashboard-columns:12/);assert.match(html,/min-height:400px/);
});

test('nested groups render their children before adjacent blocks using independent grid columns',()=>{
  const sources=['sample'];
  const definition={title:'Groups',sources:{sample:{target:'test',operation:'sample.list'}},layout:{columns:12,gap:'normal'},blocks:[
    {id:'stack',type:'group',layout:{span:3,columns:1,gap:'compact'},blocks:[
      {id:'first',type:'metric',title:'First',value:'1',sources,layout:{span:1}},
      {id:'second',type:'metric',title:'Second',value:'2',sources,layout:{span:1}},
    ]},
    {id:'beside',type:'metric',title:'Beside',value:'3',sources,layout:{span:9,min_height:360}},
  ]};
  const html=renderToStaticMarkup(React.createElement(CustomPage,{definition,targets:[],api:async()=>({}),evaluate:async()=>[],display:String,link:()=> '#'}));
  assert.match(html,/--dashboard-columns:1;/);
  assert.ok(html.indexOf('data-block-id="second"')<html.indexOf('data-block-id="beside"'));
});
