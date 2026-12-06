import assert from 'node:assert/strict';
import {before,after,test} from 'node:test';
import React from 'react';
import {renderToString} from 'react-dom/server';
import {createServer} from 'vite';
let vite,DashboardShell,ResourceTable;
const feature={id:'items',title:'Items',group:'Workspace',operation:'items.list',inputs:{},columns:[{label:'Name',value:'name'}],actions:[],details:{row_id:'id',input:'id',operation:'items.inspect',title:'name',fields:[{label:'Name',value:'name'}]}};
const target={id:'engine',label:'Test engine',provider:'docker_standalone',views:[feature],pages:[{id:'items',title:'Items',sources:{},layout:{columns:12,gap:'normal'},blocks:[{id:'main',type:'view',view:'items',target:'engine',title:'Items',layout:{span:12}}]}]};
const configuration={targets:[target],environments:[{id:'production',label:'Production',targets:['engine'],pages:[]}],pages:[],batches:[],settings:true,api:async()=>({}),reload:async()=>{}};
before(async()=>{
 globalThis.localStorage={getItem:()=>null,setItem:()=>{}};
 vite=await createServer({server:{middlewareMode:true},appType:'custom'});
 DashboardShell=(await vite.ssrLoadModule('/src/app/dashboard-shell.jsx')).default;
 ResourceTable=(await vite.ssrLoadModule('/src/features/resources/resource-table.jsx')).default;
});
after(async()=>{await vite?.close();delete globalThis.location;delete globalThis.localStorage;});
function render(hash,overrides={}){globalThis.location={hash};return renderToString(React.createElement(DashboardShell,{...configuration,...overrides}));}
test('target resource view composes sidebar, toolbar and explicit navigation',()=>{
 const html=render('#/engine/items');
 assert.match(html,/Test engine/);assert.match(html,/href="#\/engine\/items"/);assert.match(html,/>Items<\/h1>/);assert.match(html,/Search/);
});
test('environment and settings routes render their own feature modules',()=>{
 assert.match(render('#/environments'),/Production/);
 const settings=render('#/settings');assert.match(settings,/>Configuration<\/h1>/);assert.match(settings,/Read source files/);
});
test('workflow view composes field editor and title without collecting inventory',()=>{
 const configured={...feature,workflow:{create_label:'Create item',fields:[{key:'name',label:'Name'}],actions:[],defaults:{}}};
 const html=render('#/engine/items/views/main/~new',{targets:[{...target,views:[configured]}]});assert.match(html,/Create item/);assert.match(html,/Name/);
});
test('unavailable custom pages remain explicit errors',()=>{assert.match(render('#/environments/missing/pages/missing'),/Custom page is unavailable/);});
test('resource table composes sorting, selection, detail links and edge pagination',()=>{
 const html=renderToString(React.createElement(ResourceTable,{feature,target,visibleColumns:[{...feature.columns[0],index:0}],hasBulk:true,busy:false,bulkBusy:false,pagedRows:[{entry:{id:'first'},cells:['First'],enabled:[]}],selected:[],selectionKey:'id',setSelected:()=>{},sort:{column:null,direction:'asc'},setSort:()=>{},setPage:()=>{},actions:[],filteredRows:[{}],run:async()=>({}),activate:()=>{},pageSize:25,setPageSize:()=>{},currentPage:1}));
 assert.match(html,/Sort by Name/);assert.match(html,/Select first/);assert.match(html,/href="#\/engine\/items\/first"/);assert.match(html,/>First<\/button>/);assert.match(html,/>Last<\/button>/);
});
test('snippet library renders shared YAML examples and explicit prerequisites',async()=>{
 const module=await vite.ssrLoadModule('/src/features/settings/configuration-snippets.jsx');
 assert.ok(module.snippets.length >= 13);
 for(const snippet of module.snippets){assert.ok(snippet.yaml?.trim(),snippet.id);for(const id of snippet.requires)assert.ok(module.snippets.some(entry=>entry.id===id),id);}
 const html=renderToString(React.createElement(module.default));
 assert.match(html,/Search configuration snippets/);assert.match(html,/Copy YAML/);assert.match(html,/Standalone Docker/);assert.match(html,/Nothing is saved or applied here/);assert.match(html,/example_docker/);
});
test('root navigation is ordered and fleet pages use only their environment targets',()=>{
 const environments=[{id:'root',label:'Home',targets:[],pages:[],batches:[],navigation:[{item:'checks',label:'Monitoring'},{item:'settings'}]},
 {id:'ssh',label:'SSH hosts',targets:['engine'],pages:[],batches:['fleet'],navigation:[{batch:'fleet'}]}];
 const batches=[{id:'fleet',title:'Fleet metrics',targets:['engine','outside'],inputs:{},columns:[]}];
 const home=render('',{environments,batches});
 assert.match(home,/Monitoring/);assert.doesNotMatch(home,/href="#\/~targets"/);assert.doesNotMatch(home,/Fleet metrics/);
 const scoped=render('#/environments/ssh/batches/fleet',{environments,batches});
 assert.match(scoped,/Fleet metrics/);assert.match(scoped,/Test engine/);assert.doesNotMatch(scoped,/>outside</);
 const unavailable=render('#/environments/root/batches/fleet',{environments,batches});
 assert.match(unavailable,/Batch page not found/);
});

test('environment editing has a dedicated settings route',()=>{
 const html=render('#/settings/~environments');
 assert.match(html,/Home &amp; environments/);
 assert.match(html,/YAML settings &amp; history/);
 assert.doesNotMatch(html,/Read source files/);
});
test('navigation editor exposes assigned links and root-only tools',async()=>{
 const Navigation=(await vite.ssrLoadModule('/src/features/settings/environment-navigation.jsx')).default;
 const value={pages:['overview'],batches:[],navigation:[{page:'overview',group:'Dashboards'}]};
 const props={id:'team',value,catalog:{pages:[{id:'overview',label:'Overview'}],batches:[]},busy:false,change:()=>{}};
 const html=renderToString(React.createElement(Navigation,props));
 assert.match(html,/Move Overview up/);assert.match(html,/Dashboards/);
 assert.doesNotMatch(html,/>Settings<\/option>/);
 const root=renderToString(React.createElement(Navigation,{...props,id:'root'}));
 assert.match(root,/>Settings<\/option>/);
});
test('database configuration panel distinguishes saved and active revisions',async()=>{
 const Storage=(await vite.ssrLoadModule('/src/features/settings/configuration-storage.jsx')).default;
 const config={revision:'saved-1234567890',active_revision:'active-1234567890',pending_activation:true,write_back:false};
 const html=renderToString(React.createElement(Storage,{config,api:async()=>({}),setBusy:()=>{},changed:()=>{},activated:()=>{},disabled:false}));
 assert.match(html,/Saved changes are waiting for activation/);
 assert.match(html,/GUI edits stay in the database/);
 assert.match(html,/Review import from files/);
 assert.match(html,/Export documents/);
});

test('credentials have a dedicated installation settings page',()=>{
 const html=render('#/settings/~credentials');
 assert.match(html,/>Credentials<\/h1>/);
 assert.match(html,/Configuration/);
 assert.match(html,/Create reusable profiles/);
});

test('scoped resource navigation keeps both target drawers, environment selection and detail links',()=>{
 const second={...target,id:'second',label:'Second Swarm'};
 const env={id:'production',label:'Production',targets:['engine','second'],pages:[],batches:['fleet'],navigation:[{batch:'fleet'}]};
 const batches=[{id:'fleet',title:'Run fleet command',targets:['engine','second','outside'],inputs:{},columns:[]}];
 const html=render('#/environments/production/targets/engine/items',{targets:[target,second],environments:[env],batches});
 assert.match(html,/<option value="production" selected="">Production/);
 assert.match(html,/Second Swarm/);
 assert.match(html,/href="#\/environments\/production\/targets\/second\/items"/);
 assert.match(html,/href="#\/environments\/production\/batches\/fleet"/);
 assert.match(html,/class="target-drawer" open=""/);
 assert.doesNotMatch(html,/href="#\/engine\/items"/);
 const denied=render('#/environments/production/targets/outside/items',{environments:[env]});
 assert.match(denied,/unavailable in this scope/);
 assert.doesNotMatch(denied,/>Items<\/h1>/);
});

test('scoped creation workflows keep their return path inside the environment',()=>{
 const configured={...feature,workflow:{create_label:'Create item',fields:[{key:'name',label:'Name'}],actions:[],defaults:{}}};
 const html=render('#/environments/production/targets/engine/items/views/main/~new',{targets:[{...target,views:[configured]}]});
 assert.match(html,/Create item/);
 assert.match(html,/href="#\/environments\/production\/targets\/engine\/items"/);
 assert.doesNotMatch(html,/href="#\/engine\/items"/);
});

test('notifications have a dedicated settings route and delivery history',()=>{
 const html=render('#/settings/~notifications');
 assert.match(html,/>Notifications<\/h1>/);assert.match(html,/Notification deliveries/);
 assert.match(html,/No additional server or Apprise account/);
});
