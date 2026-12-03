import assert from 'node:assert/strict';
import { after,before,test } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import {createServer} from 'vite';
let vite,DisplayCell,TableRow,Badge;
before(async()=>{vite=await createServer({server:{middlewareMode:true,ws:false},appType:'custom'});DisplayCell=(await vite.ssrLoadModule('/src/components/ui/display-cell.jsx')).default;({TableRow,Badge}=await vite.ssrLoadModule('/src/components/ui/primitives.jsx'));});
after(async()=>{await vite?.close();});
test('formatted cells retain exact numeric accessible text and truncate tooltips',()=>{
 const html=renderToStaticMarkup(React.createElement(DisplayCell,{column:{format:'bytes',truncate:true},value:2049}));
 assert.match(html,/2 KiB/);assert.match(html,/title="2049 bytes"/);assert.doesNotMatch(html,/object Object/);
});
test('row classes preserve shared hover styles and semantic badges use allowlisted tones',()=>{
 const html=renderToStaticMarkup(React.createElement(TableRow,{'data-tone':'warning',className:'extra'},React.createElement('td',null,'Warning')));
 assert.match(html,/presentation-row/);assert.match(html,/hover:bg-elevated/);assert.match(html,/extra/);
 assert.match(renderToStaticMarkup(React.createElement(Badge,{variant:'warning'},'Warning')),/data-tone="warning"/);
});
