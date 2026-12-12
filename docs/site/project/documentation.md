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
built site and fonts use the system stack. External analytics are added only to
the assembled public bundle when explicitly configured; local docs previews and
application builds do not include them.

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
| `tools/screenshots.py`, `tools/screenshots/` | Disposable fixtures, browser capture workflow and public screenshot plan |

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

The application repository is public. The publisher copies only the curated docs
build and compiled demo into the website, not the source checkout. Only the generated Declarack directory
is updated, preserving the website’s other pages. A repository-scoped SSH deploy
key is stored as the source repository’s `DECLARACK_SITE_DEPLOY_KEY` Actions secret.
The key grants writes to the website repository; the publishing script restricts
its own changes to the generated paths. Pull requests never receive a publish job.

The resulting locations are [docs](https://daniellmorris.com/declarack/docs/) and
[demo](https://daniellmorris.com/declarack/demo/). See the
[browser playground guide](../docs/BROWSER_DEMO.md#publish-on-static-hosting)
for local bundle builds and credential rotation. Neither output needs a running
backend or database. Normal GitHub Actions usage limits still apply.

## Public website analytics (GA4)

Google Analytics is optional and restricted to the published landing page,
documentation and browser demo. `tools/site.py` injects the public analytics
script during assembly when `GA4_MEASUREMENT_ID` is set. Neither frontend build,
the backend demo mode nor self-hosted application images include tracking.
Without an ID, no tracking script is loaded and no analytics prompt appears.

To activate it:

1. In [Google Analytics](https://analytics.google.com/), create an account if needed,
   then a GA4 property named Declarack. Choose your reporting time zone.
2. Add a **Web** data stream for `https://daniellmorris.com`, named Declarack public
   site. Copy its Measurement ID (`G-…`). No API key or paid plan is required.
3. **Turn off Enhanced measurement** for this stream. This integration sends its
   own page views and fixed events. Automatic history, form, search and outbound
   tracking could duplicate events or collect visitor-authored demo values.
   Keep Google Signals and advertising features disabled.
4. In this application's GitHub repository, open **Settings → Secrets and variables
   → Actions → Variables** and add `GA4_MEASUREMENT_ID` with that ID. This is a public
   identifier, not a secret. Run **Documentation and demo** from `main` after the
   integration has been merged to publish the configured site.
5. Visit the published site, choose **Allow analytics cookies**, and check GA4 **Realtime**.
   Open the demo and follow documentation/quickstart links. Under GA4 event
   management, mark `installation_clicked` as a key event after it appears.

The public bundle uses [Google Advanced Consent Mode](https://developers.google.com/tag-platform/security/concepts/consent-mode).
The Google script loads with `analytics_storage`, `ad_storage`, `ad_user_data`,
and `ad_personalization` denied before configuration or events. Limited cookieless
measurements are sent before a choice and after **Reject analytics cookies**.
**Allow analytics cookies** grants only analytics storage for fuller measurement;
advertising consent remains denied. Cookieless measurement still sends data to
Google and is not a blanket exemption from applicable privacy requirements.

**Turn off all analytics** stops this integration's collection, including
cookieless events. A saved full opt-out prevents the Google script loading on
subsequent pages. Existing `denied` preferences from the previous opt-in-only
implementation retain their original no-collection meaning. The choice is shared
across public site paths; **Analytics preferences** allows changing it at any time.
Rejecting cookies or opting out removes this integration's analytics cookies.
Previously transmitted measurements cannot be recalled by this control.

Consent mode does not guarantee modeled reports: Google's separate eligibility
thresholds apply. Blockers and full opt-outs still leave gaps in reports.

Events are `page_view`, `demo_opened`, `demo_navigation`, `demo_clicked`,
`documentation_clicked`, and `installation_clicked`. Demo navigation uses fixed
section categories: raw hashes, resource/target identifiers, custom page names,
form values and configuration contents are excluded. Page locations omit hashes
and arbitrary query strings; only bounded `utm_source`, `utm_medium`, and
`utm_campaign` labels are retained. Referrers are reduced to their origin.
Use campaign labels such as `?utm_source=reddit&utm_medium=community&utm_campaign=launch`.
Installation clicks measure intent, not successful installations. Register
`demo_section` as an event-scoped custom dimension to break down demo navigation.

Local verification (the example ID is deliberately synthetic):

```sh
GA4_MEASUREMENT_ID=G-TEST123 python3 tools/site.py
node tools/screenshots/test-analytics.mjs
```

The browser check uses a disposable local server and intercepts Google's script;
it sends no live analytics. It requires the Playwright dependencies and Chromium
described below, plus the built docs/demo. To remove analytics from publication,
clear the repository variable and rebuild/publish the site.

## Regenerating the screenshots

All home-page and documentation screenshots are captured from the actual current
renderer with synthetic data. They are static illustrations, not live dashboards.
The home page uses `landing/assets/workspace.jpg`; documentation assets live in
`docs/site/assets/screenshots/`. Captions describe the illustrated state rather
than promising fixed production totals or timestamps.

From the repository root, with the normal backend development dependencies installed:

```sh
npm ci --prefix frontend
npm run build --prefix frontend
npm run build:demo --prefix frontend
npm ci --prefix tools/screenshots
node tools/screenshots/node_modules/playwright/cli.js install chromium
.venv/bin/python tools/screenshots.py
.venv/bin/python tools/screenshots.py --check
.venv-docs/bin/python tools/docs.py build
```

Browser tooling is development-only and excluded from the runtime image. On Linux
CI hosts, Playwright may also need `install --with-deps chromium`. The screenshot
command launches its own loopback training APIs, controller, static browser demo,
and fresh Chromium context. Ports, the generated administrator password, database,
and configuration documents are temporary. It never connects to your Docker socket,
SSH hosts, private API, or existing Declarack deployment. Processes and fixture state
are cleaned up when it exits, including after failure.

`tools/screenshots/scenes.json` records each public image's ID, output path, route,
required visible text, optional scroll target, and full-page choice. The workflow
in `tools/screenshots/capture.mjs` performs the prerequisite UI interactions: forms,
confirmation dialogs, reviewed saves and activation, source failure/recovery,
manual check runs, and synthetic resource expansion. It fails if a required control
or state is missing; it does not substitute a screenshot of an unrelated page.
Add a scene and its interaction sequence when introducing a new illustrated flow.

Capture a subset while keeping its setup steps:

```sh
.venv/bin/python tools/screenshots.py --only api-table,config-review,home-workspace
```

`--check` validates that every screenshot referenced by the home page and docs has
a capture-plan entry and a nonempty asset. The Documentation and demo workflow runs
that check without installing a browser. Image generation stays an explicit local
maintenance task, so timing and browser changes do not silently rewrite public
assets during every publish. Review regenerated images, captions and diffs before
committing; then run the regular documentation and demo checks.

The check fixture runs on a one-hour schedule and drives explicit check requests
so screenshots cannot race a ten-second scheduler. The published runnable tutorial
still uses its documented ten-second schedule. API fixtures expose only synthetic
state; source failures are controlled inside this temporary fixture. Git source
screens show a configured form, not an assertion that a repository was fetched or
a workload deployed. Browser-demo screenshots use fresh storage rather than deleting
any saved visitor configuration.

The runner uses a fixed 1440 × 1050 viewport, dark theme, reduced motion and JPEG
outputs. It waits for visible state and fonts, scrolls only when a scene requests it,
and captures genuine UI controls. A failed run writes a diagnostic screenshot to
`/tmp/declarack-capture-failure.jpg`, outside the published assets. Existing PNG
references should be replaced with the current JPEG paths when adding a scene.

## Configuration diagrams

The configuration overview uses committed SVGs so diagrams render without
JavaScript or external services. Edit `tools/docs_diagrams.py` and regenerate with
`python3 tools/docs_diagrams.py`, then build the docs and inspect the diagrams.
The complete example is `examples/configuration-overview.yaml`; keep the guide’s
copy in sync and validate it with the installed backend before publishing.

## API reference

The HTTP API guide is maintained in `docs/API.md`. The endpoint catalog and
OpenAPI 3.1 document are committed under `docs/site/api/`. Regenerate them using
the backend development environment:

```sh
.venv/bin/python tools/api_reference.py
.venv/bin/python tools/api_reference.py --check
```

The generator reads registered `/api/v1` Flask routes without starting a controller,
connecting to targets or opening a database. Human descriptions and top-level
request fields live in `tools/api_reference_data.py`. A new or removed endpoint
without matching metadata fails generation; changed methods or paths make the
committed output stale. CI checks both. This does not infer arbitrary nested
request/response schemas from Python code: update the maintained fields and
response descriptions when handler behavior changes.

Run the backend API-reference tests, build the docs to validate links, and keep the
first-call tutorial aligned with the runnable training API. No OpenAPI UI, external
script, or schema-validation dependency is included in the runtime image.

## Coverage and accuracy

Keep the public landing page, README, configuration guide, operator workflows and
AI authoring instructions aligned with the implemented schema. A complete review
includes these reader paths, not only a successful static build:

| Area | Maintained references |
| --- | --- |
| First install and empty-server setup | Quickstart, configuration workflow, MCP and AI plugins |
| Configuration authority and recovery | Storage, configuration folders, configuration reference |
| Connections and credentials | Integration templates, credentials, registry/Git sources |
| Pages, forms and data mapping | Pages/views, custom pages, workflow, generic capabilities and table references |
| Docker/Compose/Swarm execution | Docker actions, resource plans, volume/batch guide and detailed Portainer coverage |
| Checks, alerts and public visibility | Checks, notifications, authorization and their tutorials |
| Accounts, delegation and TLS | Users/TLS, authorization and explicitly labeled authorization roadmap |
| Automation clients | HTTP API guide, generated catalog/OpenAPI, MCP and plugin skills |
| Examples and screenshots | Runnable tutorial, snippet catalog, multi-environment lab and screenshot scene plan |
| Product positioning | Landing comparison, README and the [source-backed comparison](../docs/COMPARISON.md) |

Describe the current repository and flag when a released installation can lag it.
Label built-in workflows, custom configuration and absent features separately.
A generic SSH command is not a shipped protocol monitor, a public check view is
not a complete incident portal, and a configuration save is not activation.
Distinguish a delivery retry from an outage reminder and a process history record
from a complete audit trail. Keep architecture/design proposals visibly separate
from implemented guarantees.

For external comparisons, link primary upstream documentation, note the review
date and edition scope, and preserve the other tool's actual strengths. Avoid
unsupported parity percentages, unmeasured performance claims or target counts
that imply every transport works in the controller's headless environment.
Link/example validation proves structure, not every remote protocol or provider's
end-to-end delivery. Update verification statements when that evidence changes.
