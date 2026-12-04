# Working on Declarack

Declarack is a configurable administration framework. Docker Swarm is its first
full management application; standalone Docker, SSH hosts and HTTP APIs are also
supported. SwarmDeck and swarmpit are historical names. Use Declarack for new
product-facing text.

## Start with the source of truth

- Check the current branch, working tree and applicable instructions before edits.
  Preserve unrelated changes and follow the user's current Git/publishing instructions.
- Read [ARCHITECTURE.md](ARCHITECTURE.md) for boundaries and
  [docs/CODE_ORGANIZATION.md](docs/CODE_ORGANIZATION.md) for module ownership and checks.
- For configuration work, use [CONFIG_SKILL.md](CONFIG_SKILL.md). The implemented
  schema and execution code take precedence over aspirational architecture notes.
- Distinguish shipped workflows from capabilities merely possible through custom
  operations. Record material limitations in the relevant maintained documentation.

## Architecture and implementation

- Keep the core generic. Resource-specific connections, execution, validation and
  coordination belong in adapters discovered under `backend/adapters/`.
- Describe navigation, columns, mappings, forms, details, actions and layouts in
  page/view/operation YAML. Use JSONata for result mapping. Add React behavior only
  when it is a reusable renderer capability; avoid Docker/Swarm-specific JSX.
- Views are reusable definitions. Pages bind view instances to explicit targets;
  targets enable page templates. Environments group targets and reference pages.
  Settings and authentication are installation-wide.
- Keep backend modules cohesive and pass explicit collaborators. Organize frontend
  code by feature and reuse shared UI, table and workflow components. Avoid duplicate
  implementations, forwarding-only modules and splits driven solely by file length.
- Do not add compatibility layers without a concrete requirement. When changing a
  contract, update its callers, examples, documentation and relevant tests together.
- Keep runtime dependencies intentional. Development/build tools stay out of the
  runtime image. When reporting image size, distinguish compressed from local size.

## Execution and deployment invariants

- Swarm mode connects to a manager. Node-local work uses short-lived Swarm jobs
  from the controller's image. Swarm workflows never SSH into individual workers.
  Manager SSH tunnels and SSH Git sources are separate from worker execution.
- Make manager-engine, selected-node and cluster-wide scope explicit. A working
  worker terminal does not make every Docker resource/action cluster-wide.
- Metrics are on demand unless the user explicitly configures scheduled behavior.
- Preserve preview/digest/version checks for reviewed writes and deployments.
  Configuration saves and activation are separate; restoring history loads a draft.
  The database owns active configuration; files are import/write-back sources.
  Preserve explicit FORCE_LOAD/WRITE_BACK behavior and recovery journal ordering.
- Prefer dedicated resource/detail/edit pages. Use confirmation dialogs for
  destructive actions and preserve navigation grouping and visual hierarchy.
- Keep Git and registry authentication separate. Prefer mounted credential-file
  references; preserve target isolation, ephemeral CLI auth and documented source
  persistence. Saved metadata and runtime history still require persistent storage.
- Use disposable, clearly identified fixtures for live mutation tests. Preserve
  existing workloads and clean up only resources created by that test.

## Verification and documentation

Storage changes must pass the shared SQLite/PostgreSQL contracts using a disposable
database; see [storage verification](docs/STORAGE.md#storage-verification).

Run checks appropriate to the change; install development dependencies only when
needed. The complete application checks, from the repository root, are:

```sh
.venv/bin/ruff check backend tools
npm --prefix frontend run lint
npm --prefix frontend run format:check
.venv/bin/python -m unittest discover -s backend/tests
npm --prefix frontend test
npm --prefix frontend run test:views
npm --prefix frontend run build
```

See [code organization](docs/CODE_ORGANIZATION.md#local-verification) for dependency
setup and the runnable tutorial check. For docs, install `docs/requirements.txt`
in a suitable environment and run `python tools/docs.py build`; it validates local
links and anchors. Changes to snippets must validate with their documented
prerequisites and remain shared between the app and generated docs.

Verify changed UI flows in a browser. Integration execution changes also need the
relevant live workflow when a suitable lab is available: unit tests cannot prove
worker helper startup, registry pulls, tunnel reachability or terminal transport.
Report what was actually tested and any unverified scope. Documentation-only
changes need relevant link/example validation, not an unrelated Docker rebuild.

Keep session ports, passwords, temporary paths, test totals and work logs out of
this file. Put durable behavior and setup instructions in maintained docs.
