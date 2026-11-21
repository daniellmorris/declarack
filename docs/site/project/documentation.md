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

The default production canonical URL is the planned project Pages location. It is
not a claim that Pages is enabled or publicly reachable. Local live preview uses
its own loopback canonical URL.

## Where to edit

| Source | Purpose |
| --- | --- |
| `docs/site/` | Homepage, guides, tutorials, styles and logo |
| Existing `docs/*.md` | Canonical detailed references; reused without a second maintained copy |
| `configurations/` | Downloadable starting configurations |
| `examples/tutorial-api/` | Runnable training API and tutorial fragments |
| `examples/multi-environment/` | Real Docker-in-Docker lab guide and source files |
| `mkdocs.yml` | Navigation, theme, extensions and validation |
| `docs/published-files.txt` | Explicit allowlist of downloadable example/configuration files |
| `tools/docs_stage.py` | Explicit source staging; excludes runtime/hidden/generated content |
| `tools/check_tutorial.py` | Exercises tutorial mappings and an authenticated controller against the training API |

Do not edit `.docs-build/`; its staged sources, preview files and build output are generated. The
stager places website pages at the site root and preserves existing reference and
example paths. Internal website links use those staged paths. No runtime config,
SSH keys, generated credentials, backend data volumes or host screenshots are
included by the staging allowlist.

## Continuous integration

The **Documentation** workflow builds on relevant pushes and pull requests. It
checks the runnable tutorial, builds the site strictly and uploads a
`declarack-docs` artifact. Ordinary pushes do **not** publish the documentation.
Download the artifact to host or review it yourself.

To publish through GitHub Pages:

1. Enable Pages with **GitHub Actions** as its publishing source in repository settings.
2. Choose the intended site visibility/access settings for this private project.
3. Run the **Documentation** workflow manually on `main` with **publish** enabled.
4. Review the `github-pages` environment/deployment result for the actual URL.

The deploy job has the Pages/OIDC permissions and protected environment; the build
job retains read-only repository permissions. Pull requests cannot run the deploy
job. Custom domains should set the `DOCS_SITE_URL` repository variable before
building; DNS/hosting configuration is outside this workflow.

See [GitHub's custom Pages workflow documentation](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
for repository availability, setup and environment requirements.
