"""Stage published documentation from maintained sources, never runtime state."""
import json
import os
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'.docs-build/source'


def stage(source_dir=SOURCE):
    files={}
    def add(source,destination):
        if source.is_symlink():raise RuntimeError('Documentation sources cannot be symlinks: '+str(source))
        if source.is_file():files[destination]=source.read_bytes()
    for source in (ROOT/'docs').rglob('*'):
        relative=source.relative_to(ROOT/'docs')
        if any(part.startswith('.') for part in relative.parts) or relative.parts[0]=='site':continue
        if source.suffix=='.md':add(source,Path('docs')/relative)
    for source in (ROOT/'docs/site').rglob('*'):
        relative=source.relative_to(ROOT/'docs/site')
        if not any(part.startswith('.') for part in relative.parts):add(source,relative)
    for line in (ROOT/'docs/published-files.txt').read_text().splitlines():
        if not line or line.startswith('#'):continue
        relative=Path(line)
        if relative.is_absolute() or any(part.startswith('.') or part=='runtime' for part in relative.parts):raise RuntimeError('Invalid published resource: '+line)
        if not (ROOT/relative).is_file():raise RuntimeError('Missing published resource: '+line)
        add(ROOT/relative,relative)
    for name in ('ARCHITECTURE.md','dashboard.example.yaml','compose.yaml','compose.host-files.yaml','compose.host-files.macos.yaml'):
        add(ROOT/name,Path(name))
    add(ROOT/'README.md',Path('project-readme.md'))
    # The app and documentation read the same curated snippet catalog.
    snippets=ROOT/'configurations/snippets'
    catalog=json.loads((snippets/'catalog.json').read_text())
    names={entry['id']:entry['title'] for entry in catalog}
    page=['# Configuration snippet library', '',
          'In Declarack, open **Settings → Example snippets** to search these examples and copy YAML.',
          'These are fragments: add prerequisites as separate YAML files first, adapt placeholders and IDs, then review, save and reload.',
          'Files merge in filename order. Lists replace earlier lists. Copying an example does not save or apply configuration.', '',
          'SSH examples need mounted identity and known-hosts files. Checks start scheduling after reload; persist the data directory for history.', '']
    for entry in catalog:
        identifier=entry['id']
        page.extend([f"## {entry['title']}", '', f"**{entry['category']}** — {entry['description']}", '', entry['notes'], ''])
        if entry['requires']:
            page.extend(['Requires: '+', '.join(names[required] for required in entry['requires'])+' (including their prerequisites), or equivalent existing definitions.', ''])
        page.extend([f'Suggested filename: `{identifier}.yaml`.', '', '```yaml', (snippets/(identifier+'.yaml')).read_text().rstrip(), '```', ''])
    files[Path('guides/snippets.md')]='\n'.join(page).encode()
    # Keep repository-relative source links working after the README is renamed
    # to avoid competing with the documentation homepage.
    for destination,raw in list(files.items()):
        if destination.suffix!='.md':continue
        def link(match):
            path=match[1];fragment=match[2] or ''
            if path.endswith('README.md') and (source_dir/destination.parent/path).resolve()==(source_dir/'README.md').resolve():path=path[:-9]+'project-readme.md'
            resolved=(source_dir/destination.parent/path).resolve()
            if resolved.is_relative_to((source_dir/'docs/site').resolve()):path=os.path.relpath(source_dir/resolved.relative_to(source_dir/'docs/site'),source_dir/destination.parent)
            return ']('+path+fragment+')'
        text=re.sub(r'\]\(([^\s)#]+)(#[^\s)]*)?\)',link,raw.decode())
        files[destination]=text.encode()
    source_dir.mkdir(parents=True,exist_ok=True)
    for destination,raw in files.items():
        target=source_dir/destination
        if not target.exists() or target.read_bytes()!=raw:
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
    for old in source_dir.rglob('*'):
        if old.is_file() and old.relative_to(source_dir) not in files:old.unlink()
    return len(files)
