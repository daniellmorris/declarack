"""Export built-in renderer contracts and synthetic data for the static playground.

Run with the backend development environment; no Docker/SSH/HTTP calls are made.
The checked-in JSON lets static hosts build with Node alone. CI checks for drift.
"""

import argparse
import json
from pathlib import Path

from backend.adapter_registry import discover
from backend.configuration.forms import definitions as configuration_forms
from backend.configuration_types import load_yaml
from backend.dashboard_core import Dashboard
from backend.demo_data import CONTAINERS, NETWORKS, NODES, SERVICES, TASKS
from backend.input_schema import form_fields
from backend.notification_templates import contract

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "frontend/src/demo"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    config = load_yaml(DEMO / "config.yaml")
    registry = discover([ROOT / "backend/adapters"], {})
    Dashboard(config, registry)  # Validate against the actual production schema.
    seed = {
        "config": config,
        "configuration_forms": configuration_forms({}, registry.configuration_forms),
        "check_fields": {
            key: {
                provider: form_fields(binding.get("inputs", {}))
                for provider, binding in operation["bindings"].items()
            }
            for key, operation in registry.operations.items()
        },
        "notification_templates": contract(),
        "views": registry.views,
        "pages": registry.pages,
        "operations": registry.operations,
        "resources": {
            "nodes": NODES,
            "services": SERVICES,
            "tasks": TASKS,
            "networks": NETWORKS,
            "containers": CONTAINERS,
        },
    }
    text = json.dumps(seed, indent=2) + "\n"
    path = DEMO / "seed.json"
    if args.check:
        if path.read_text() != text:
            raise SystemExit("Demo contracts changed. Run: python -m tools.demo_seed")
    else:
        path.write_text(text)


if __name__ == "__main__":
    main()
