function checkFinite(value) {
  if(typeof value==='number' && !Number.isFinite(value))throw new Error('JSON numbers must be finite.');
  if(value && typeof value==='object')for(const child of Object.values(value))checkFinite(child);
}
export function workflowDefaults(definition,provider) {
  return {...Object.fromEntries(definition.fields.filter(field=>field.type==='json').map(field=>[field.key,field.json_type==='array'?[]:{}])),...definition.defaults,...definition.defaults_by_provider?.[provider]};
}
export function normalizeForm(fields, form) {
  const values={...form}, errors={};
  for (const field of fields.filter(field=>field.type==='json')) {
    try {
      const value=typeof form[field.key]==='string'?JSON.parse(form[field.key]):form[field.key];
      const kind=field.json_type || 'object';
      if(kind==='array'?!Array.isArray(value):!value || Array.isArray(value) || typeof value!=='object') throw new Error('Expected a JSON '+kind+'.');
      checkFinite(value);
      values[field.key]=value;
    } catch(error) {values[field.key]=undefined;errors[field.key]=error.message;}
  }
  return {values,errors};
}
export async function initializeForm(definition, entry, provider, evaluate) {
  const mapped=await Promise.all(Object.entries(definition.initial || {}).map(async ([key,expression])=>[key,await evaluate(expression,entry)]));
  const defaults=workflowDefaults(definition,provider);
  const form={...defaults,...entry,...Object.fromEntries(mapped.filter(([,value])=>value!==undefined))};
  for(const field of definition.fields.filter(field=>field.type==='json'))if(form[field.key]===null)form[field.key]=defaults[field.key];
  return form;
}
export function changedPaths(before,after,path='$') {
  if(JSON.stringify(before)===JSON.stringify(after))return [];
  if(before && after && typeof before==='object' && typeof after==='object' && !Array.isArray(before) && !Array.isArray(after))return [...new Set([...Object.keys(before),...Object.keys(after)])].flatMap(key=>changedPaths(before[key],after[key],path+'.'+key));
  return [{path,before,after}];
}
