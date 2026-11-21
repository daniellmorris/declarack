# Documentation training API

A standard-library HTTP API used by the documentation tutorials. It binds only to
`127.0.0.1` and needs no Docker engine. Data and restart counters are in memory.
The restart endpoint changes example data; it never restarts a real process.

```sh
python3 examples/tutorial-api/server.py
```

Start a second independent instance for the multi-target tutorial:

```sh
python3 examples/tutorial-api/server.py --port 9011 --label Staging
```

Run Declarack as a host Python process with `declarack.yaml`; its loopback URLs
are intentionally host-process URLs, not container-network addresses. The full
[tutorial](../../docs/site/tutorials/api-interface.md) explains prerequisites,
startup, actions and dependent form fields. The [dashboard tutorial](../../docs/site/tutorials/dashboard.md)
and [checks tutorial](../../docs/site/tutorials/checks.md) use the extra fragments.

The API provides GET `/`, `/health`, `/apps`, `/apps/<id>`, `/teams`, and
`/teams/<id>/apps`, plus POST `/apps/<id>/restart`. Stop with Ctrl+C. Do not use
this unauthenticated training server as a production management API.
