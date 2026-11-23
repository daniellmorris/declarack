# Build, maintain and host the documentation

This site is a static documentation build, separate from the Declarack runtime.
It uses [Zensical](https://zensical.org/), with its MkDocs-compatible configuration
format. Documentation dependencies are pinned in `docs/requirements.txt`; application dependencies and
image build stages are unchanged.

## Preview locally

From a repository checkout:

```sh
python3 -m venv .venv-docs
.venv-docs/bin/pip install -r docs/requirements.txt
.venv-docs/bin/python tools/docs.py serve --port 9100
```

Open [http://127.0.0.1:9100](http://127.0.0.1:9100). The server binds to loopback.
Changes to guides/reference sources rebuild the preview. Preview sources, output
and caches are isolated from clean builds, so a build can run beside the preview. Search is local to the
built site, fonts use the system stack, and no external analytics are configured.

## Build and check

```sh
.venv-docs/bin/python tools/docs.py build
```

The command stages maintained sources, runs a strict static-site build and checks local
HTML links/anchors. Output is `.docs-build/site/`, which can be served by any static
host. To preview that exact artifact:

```sh
python3 -m http.server 9100 --bind 127.0.0.1 --directory .docs-build/site
```

Set `DOCS_SITE_URL` to the final canonical URL, including its project prefix, when
building for a different host/domain:

```sh
DOCS_SITE_URL=https://docs.example.com/ .venv-docs/bin/python tools/docs.py build
```

The production canonical URL is `https://daniellmorris.com/declarack/docs/`.
Local live preview uses
its own loopback canonical URL.

## Where to edit

| Source | Purpose |
| --- | --- |
| `docs/site/` | Homepage, guides, tutorials, styles and logo |
| Existing `docs/*.md` | Canonical detailed references; reused without a second maintained copy |
| `configurations/` | Downloadable starting configurations |
| `examples/tutorial-api/` | Runnable training API and tutorial fragments |
| `examples/multi-environment/` | Real Docker-in-Docker lab guide and source files |
| `landing/` | Product landing page HTML, CSS and curated public assets |
| `mkdocs.yml` | Navigation, theme, extensions and validation |
| `docs/published-files.txt` | Explicit allowlist of downloadable example/configuration files |
| `tools/docs_stage.py` | Explicit source staging; excludes runtime/hidden/generated content |
| `tools/check_tutorial.py` | Exercises tutorial mappings and an authenticated controller against the training API |

Do not edit `.docs-build/`; its staged sources, preview files and build output are generated. The
stager places website pages at the site root and preserves existing reference and
example paths. Internal website links use those staged paths. No runtime config,
SSH keys, generated credentials or backend data volumes are included by the
staging allowlist. The checked-in tutorial screenshots under
`docs/site/assets/screenshots/` are intentionally published site assets.

## Build and publication workflow

`.github/workflows/docs.yml` builds the documentation and browser demo together.
Pull requests validate both and upload the `declarack-site` artifact. Main-branch
pushes and manual runs additionally publish generated `demo/`, `docs/`, landing-page assets and HTML into `public/declarack/` in the existing public personal website
repository. The Astro Pages workflow there performs the final deployment.

The application repository stays private. The publisher copies the curated docs
build and compiled demo, not the checkout. Only the generated Declarack directory
is updated, preserving the website’s other pages. A repository-scoped SSH deploy
key is stored as the source repository’s `DECLARACK_SITE_DEPLOY_KEY` Actions secret.
The key grants writes to the website repository; the publishing script restricts
its own changes to the generated paths. Pull requests never receive a publish job.

The resulting locations are [docs](https://daniellmorris.com/declarack/docs/) and
[demo](https://daniellmorris.com/declarack/demo/). See the
[browser playground guide](../docs/BROWSER_DEMO.md#publish-on-static-hosting)
for local bundle builds and credential rotation. Neither output needs a running
backend or database. Normal GitHub Actions usage limits still apply.

## Maintaining the walkthrough screenshots

The tutorials and guides include 25 screenshots captured
from the actual application with synthetic training data. Each has descriptive alt
text and a caption explaining the next action or expected result. Images load
lazily; select any image to open the original PNG at full size. They are static
illustrations, not live dashboards, and contain no production resources.

To refresh them after UI changes:

1. Build the frontend and run the two APIs from the [first tutorial](../tutorials/api-interface.md)
   and [dashboard tutorial](../tutorials/dashboard.md).
2. Run a separate folder-backed controller with the three checked-in tutorial
   fragments, editable configuration, and its own temporary data directory.
3. Capture the table and detail page before changing counters. Capture one row
   confirmation/result and the two-resource bulk review. Cancel that bulk review.
4. In Restart by team, select Platform/Catalog API, then switch to Product and
   capture the cleared application field before selecting Customer portal.
5. Capture the complete dashboard. Stop only Staging for the partial-failure
   screenshot and restart it afterward.
6. Open Checks and its readiness detail. Stop Training, run two checks and capture
   the one-failure and threshold-reached states. Scheduled runs also count, so
   verify the displayed state before saving each image. Restart Training, run a
   check, capture recovery, then pause/capture/resume.
7. In Settings, edit only a comment in `20-checks.yaml`, capture the draft, save it,
   capture the save status, then reload and capture its status. Use New file with
   `30-notes.yaml` and `{}` as an illustration; Cancel without creating it.
8. Use Custom HTTP API to add `training-copy` with `/apps`, rows `items`, environment
   `tutorial` and the host-reachable API origin. Capture the catalog, fields,
   reviewed YAML/test result and saved fragment before reloading. Test all
   connections in Settings afterward.
9. For the generic selector guide, add `selectors.yaml`, open Applications by team,
   select Product and capture the resulting Customer portal row.
10. Replace the matching PNGs in `docs/site/assets/screenshots/`, preserve readable
   text and surrounding navigation, then run `python tools/docs.py build`. Inspect
   the rendered guides and open a full-size image to verify its link.

Workspace totals, timestamps and counters change as the tutorials progress. Keep
captions focused on the meaningful controls and states. Screenshots are excluded
from the runtime Docker build context; they are served only by the documentation
website. Capture genuine UI results rather than drawing replacement controls.

## Configuration diagrams

The configuration overview uses committed SVGs so diagrams render without
JavaScript or external services. Edit `tools/docs_diagrams.py` and regenerate with
`python3 tools/docs_diagrams.py`, then build the docs and inspect the diagrams.
The complete example is `examples/configuration-overview.yaml`; keep the guide’s
copy in sync and validate it with the installed backend before publishing.
