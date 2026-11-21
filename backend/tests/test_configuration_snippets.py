"""Examples must compose with their documented prerequisite fragments."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.server import load_dashboard

ROOT=Path(__file__).resolve().parents[2]/'configurations/snippets'


class ConfigurationSnippetTests(unittest.TestCase):
    def test_catalog_and_documented_compositions(self):
        entries=json.loads((ROOT/'catalog.json').read_text())
        catalog={entry['id']:entry for entry in entries}
        self.assertEqual(len(entries),len(catalog))
        self.assertEqual({file.stem for file in ROOT.glob('*.yaml')},set(catalog))
        for entry in entries:
            with self.subTest(snippet=entry['id']),TemporaryDirectory() as directory:
                credential=Path(directory)/'ssh-fixture'
                credential.write_text('Test-only mounted file; no connections are made.')
                visited=set()
                def include(identifier,trail=()):
                    self.assertNotIn(identifier,trail,'Cyclic snippet prerequisites')
                    if identifier in visited:return
                    for requirement in catalog[identifier]['requires']:include(requirement,(*trail,identifier))
                    visited.add(identifier)
                    content=(ROOT/(identifier+'.yaml')).read_text()
                    self.assertTrue(content.strip())
                    for placeholder in ('/run/secrets/manager_ssh_key','/run/secrets/host_ssh_key','/etc/declarack/known_hosts'):
                        content=content.replace(placeholder,str(credential))
                    (Path(directory)/(identifier+'.yaml')).write_text(content)
                include(entry['id'])
                dashboard=load_dashboard(Path(directory))
                self.assertTrue(dashboard.targets)
