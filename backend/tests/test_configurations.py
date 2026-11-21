"""Validate the shipped full configurations without connecting to real hosts."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.adapter_registry import discover
from backend.configuration_types import load_yaml
from backend.dashboard_core import Dashboard

ROOT=Path(__file__).resolve().parents[2]

class ShippedConfigurations(unittest.TestCase):
    def test_all_catalog_entries_load_with_their_declared_features(self):
        with TemporaryDirectory() as directory:
            credential=Path(directory)/'identity'; credential.write_text('fixture-only')
            for path in sorted((ROOT/'configurations').glob('*.yaml')):
                with self.subTest(configuration=path.name):
                    config=load_yaml(path)
                    for target in config['targets'].values():
                        ssh=target.get('ssh_tunnel',target if target.get('connection')=='ssh' else None)
                        if ssh:
                            ssh['identity_file']=str(credential); ssh['known_hosts_file']=str(credential)
                    dashboard=Dashboard(config,discover([ROOT/'backend/adapters'],{}))
                    public=dashboard.public()
                    self.assertEqual(len(public['targets']),len(config['targets']))
                    for target in public['targets']:
                        self.assertEqual([feature['id'] for feature in target['features']],config['targets'][target['id']]['features'])
