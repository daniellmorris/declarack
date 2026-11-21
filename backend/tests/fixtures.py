"""Small provider-independent framework configurations for regression tests."""
from backend.adapter_registry import Registry


def memory_inventory():
    registry=Registry()
    registry.connection('memory',lambda settings:settings,lambda state:'memory')
    registry.executor('memory.read','memory',lambda binding,schema:None,lambda target,binding,inputs:inputs)
    config={'targets':{'workspace':{'connection':'memory','features':['records']}},
      'operations':{'teams':{'bindings':{'memory':{'executor':'memory.read'}}},
        'records':{'bindings':{'memory':{'executor':'memory.read','inputs':{'team':{'type':'string','pattern':'product|platform'}}}}}},
      'features':{'records':{'title':'Records','operation':'records','rows':'items','columns':[],
        'selector':{'operation':'teams','input':'team','label':'Team','rows':'payload.teams','value':'slug','text':'title','all':{'value':'all','label':'Every team'}}}}}
    return registry,config
