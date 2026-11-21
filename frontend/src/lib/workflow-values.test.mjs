import test from 'node:test';
import assert from 'node:assert/strict';
import jsonata from 'jsonata';
import {normalizeForm,initializeForm,changedPaths,workflowDefaults} from './workflow-values.mjs';
const evaluate=(query,data)=>jsonata(query).evaluate(data);
test('structured fields retain typed values and reject malformed or wrong-shaped JSON',()=>{
  const fields=[{key:'labels',type:'json'},{key:'env',type:'json',json_type:'array'}];
  const result=normalizeForm(fields,{labels:'{"team":"ops"}',env:'["MODE=test"]'});
  assert.deepEqual(result.values,{labels:{team:'ops'},env:['MODE=test']});assert.deepEqual(result.errors,{});
  for(const invalid of ['{','[]','null','{"limit":1e999}'])assert.ok(normalizeForm([fields[0]],{labels:invalid}).errors.labels);
});
test('initial mappings and provider defaults preserve nested inspect values and optional defaults',async()=>{
 const definition={fields:[{key:'labels',type:'json'}],defaults:{env:[]},defaults_by_provider:{swarm:{driver:'overlay'}},initial:{image:'Spec.Image',labels:'Spec.Labels',env:'Spec.Env'}};
 const form=await initializeForm(definition,{ID:'id',Spec:{Image:'app:v1',Labels:{team:'ops'}}},'swarm',evaluate);
 assert.equal(form.image,'app:v1');assert.deepEqual(form.labels,{team:'ops'});assert.deepEqual(form.env,[]);assert.equal(form.driver,'overlay');
 assert.deepEqual(workflowDefaults({fields:[{key:'map',type:'json'}]},'custom'),{map:{}});
 const nullable=await initializeForm(definition,{Spec:{Labels:null}},'swarm',evaluate);assert.deepEqual(nullable.labels,{});
 const params=await evaluate('{"image":form.image,"labels":form.labels}',{form});assert.deepEqual(JSON.parse(JSON.stringify(params)),{image:'app:v1',labels:{team:'ops'}});
});
test('review reports nested additions removals and array replacements without changing input',()=>{
 const before={a:{one:1,remove:true},list:[1]},after={a:{one:2},list:[1,2],added:false};
 assert.deepEqual(changedPaths(before,after).map(item=>item.path),['$.a.one','$.a.remove','$.list','$.added']);
 assert.deepEqual(before,{a:{one:1,remove:true},list:[1]});assert.deepEqual(changedPaths(before,structuredClone(before)),[]);
});
