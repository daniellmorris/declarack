"""Review and revision-checked commit of one source file against the full merge."""
import difflib
import hashlib
import json

import yaml

from backend.configuration_loader import merge_config
from backend.configuration_store import FileSettings, FolderSettings
from backend.configuration_types import UniqueKeys, mapping
from backend.errors import OperationError


def documents(files):
    merged={}
    for file in sorted(files,key=lambda item:item['path']):
        value=yaml.load(file['yaml'],Loader=UniqueKeys)
        merged=merge_config(merged,{} if value is None else mapping(value,file['path']))
    return merged


def difference(previous, proposed, label):
    lines=list(difflib.unified_diff(previous.splitlines(),proposed.splitlines(),fromfile=label+' (current)',tofile=label+' (draft)',lineterm=''))
    # Source limits are 1 MiB, but reviews need not render every changed line.
    truncated=len(lines)>2000 or sum(len(line) for line in lines)>250000
    selected=[];size=0
    for line in lines[:2000]:
        if size+len(line)>250000:break
        selected.append(line);size+=len(line)
    return {'text':'\n'.join(selected),'truncated':truncated}


def changed_entries(before, after):
    return {
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(key for key in set(before) & set(after) if before[key] != after[key]),
    }


def activation_preview(settings, revision, include_diff=False):
    from backend.configuration.managed import DatabaseSettings

    if not isinstance(settings, DatabaseSettings):
        raise OperationError("Activation previews require database-managed configuration.", 409)
    saved = settings.read()
    if saved["revision"] != revision:
        raise OperationError("Configuration changed. Refresh the saved revision before previewing activation.", 409)
    active = settings.revision(saved["active_revision"])
    old, new = active["config"], saved["config"]
    sections = []
    for section in sorted(set(old) | set(new)):
        if section in old and section in new and old[section] == new[section]:
            continue
        before, after = old.get(section, {}), new.get(section, {})
        entries = changed_entries(before, after) if isinstance(before, dict) and isinstance(after, dict) else changed_entries({}, {})
        sections.append({"section": section, **entries})
    active_documents = {file["path"]: file["yaml"] for file in active["files"]}
    saved_documents = {file["path"]: file["yaml"] for file in saved["files"]}
    changed = changed_entries(active_documents, saved_documents)
    result = {
        "active_revision": active["revision"],
        "saved_revision": saved["revision"],
        "saved_at": saved["saved_at"],
        "sections": sections,
        "documents": changed,
    }
    if include_diff:
        result["effective_diff"] = difference(
            yaml.safe_dump(old, sort_keys=True),
            yaml.safe_dump(new, sort_keys=True),
            "Effective configuration",
        )
        result["effective_diff"]["text"] = (
            result["effective_diff"]["text"]
            .replace("--- Effective configuration (current)", "--- Active configuration", 1)
            .replace("+++ Effective configuration (draft)", "+++ Saved configuration", 1)
        )
        paths = sorted(changed["added"] + changed["changed"] + changed["removed"])
        if not sections and paths:
            def source_text(files):
                return "\n".join(f"# File {path}\n{files[path]}" for path in paths if path in files)

            result["source_diff"] = difference(
                source_text(active_documents),
                source_text(saved_documents),
                "Configuration files",
            )
    return result


def activation(candidate, active):
    reasons=[]
    if candidate.auth_config!=active.auth_config:reasons.append('Authentication changes require a restart.')
    return reasons


class ConfigurationEditor:
    def __init__(self, settings, dashboard, history):
        self.settings,self.dashboard,self.history=settings,dashboard,history

    def review(self, body):
        current=self.settings.read()
        if body.get('revision')!=current['revision']:raise OperationError('The source changed. Read source files again before reviewing.',409)
        content=body.get('yaml')
        path=body.get('path')
        existing=body.get('existing') is True
        if isinstance(self.settings,FolderSettings) and current.get('directory'):
            path=self.settings.new_path(path, existing=existing).as_posix()
            candidate=self.settings.preview_new(path,content,current['revision'],self.dashboard,existing=existing)
            before=next((f['yaml'] for f in current['files'] if f['path']==path),'')
            files=[f for f in current['files'] if f['path']!=path]+[{'path':path,'yaml':content}]
            merged=documents(files)
            original=documents(current['files'])
        else:
            single=current.get('files',[{'path':self.settings.path.name}])[0]['path']
            if path not in (None,single):raise OperationError('Choose the configured source file.')
            path=single;existing=True
            candidate=self.settings.validate(content,self.dashboard,current['yaml'])
            before=current['yaml'];original=yaml.load(before,Loader=UniqueKeys);merged=yaml.load(content,Loader=UniqueKeys)
        if self.settings.read()['revision']!=current['revision']:raise OperationError('The source changed during review. Read it again.',409)
        sections=[]
        for key in ('auth','roles','credentials','targets','environments','views','operations','pages','notifications','notification_defaults','checks','batches','integration_templates','configuration_forms'):
            old=original.get(key,{}) or {};new=merged.get(key,{}) or {}
            sections.append({'section':key, **changed_entries(old,new)})
        identity={'source':self.history.source(self.settings),'revision':current['revision'],'path':path,'existing':existing,'yaml':content}
        digest=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
        return {'valid':True,'path':path,'existing':existing,'revision':current['revision'],'digest':digest,
                'source_diff':difference(before,content,path),
                'effective_diff':difference(yaml.safe_dump(original,sort_keys=False),yaml.safe_dump(merged,sort_keys=False),'Merged configuration'),
                'merged_yaml':yaml.safe_dump(merged,sort_keys=False),'sections':sections,
                'warnings':activation(candidate,self.dashboard),'changed':before!=content or not existing,
                'local':type(self.settings) in (FileSettings,FolderSettings) or getattr(self.settings,'documents',None) is not None,
                'managed':current.get('managed',False),
                'save_label':'Save configuration' if current.get('managed') else 'Save file' if type(self.settings) in (FileSettings,FolderSettings) else current.get('applyLabel','Save settings')}

    def save(self, body):
        review=self.review(body)
        if body.get('digest')!=review['digest']:raise OperationError('Review this draft again before saving.',409)
        if not review['changed']:raise OperationError('There are no source changes to save.')
        local=type(self.settings) in (FileSettings,FolderSettings) or getattr(self.settings,'documents',None) is not None
        previous=self.settings.read()
        if local:self.history.record(self.settings,previous,'Before editing '+review['path'])
        if isinstance(self.settings,FolderSettings) and previous.get('directory'):
            action=self.settings.update if review['existing'] else self.settings.create
            result=action(review['path'],body['yaml'],review['revision'],self.dashboard)
        else:
            _,result=self.settings.write(body['yaml'],review['revision'],self.dashboard)
        if local:
            self.history.record(self.settings,self.settings.read(),'Saved '+review['path'])
            result={**result,'reloadable':True,'message':'Configuration saved in the database. Activate configuration to apply it.' if previous.get('managed') else 'File saved. Reload configuration to apply it.'}
        return {'revision':review['revision'],**result,'path':review['path'],'source_path':self.settings.path.name,'local':local,'warnings':review['warnings']}
