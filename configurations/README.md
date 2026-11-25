# Ready-to-use Declarack configurations

Each YAML file is a complete **system configuration**. Choose one, edit connection
settings, mount it in Declarack, and set `DECLARACK_CONFIG` to its container path.
No adapter installation or frontend rebuild is needed for these definitions.
The runtime image also includes them at `/app/configurations`. To select an unedited
built-in preset, set e.g. `DECLARACK_CONFIG=/app/configurations/docker.yaml` without
a config mount. Use an edited mounted copy for real remote addresses/credentials.

| Configuration | What it provides | Setup |
| --- | --- | --- |
| [folder-example/](folder-example/README.md) | Ordered config fragments and a local Engine dashboard | Mounted host Docker socket; explicit reload |
| [roles.yaml](roles.yaml) | Docker inventory and explicit Observer/Operator role definitions | Mounted Docker socket; activate roles then assign accounts in Users |
| [docker.yaml](docker.yaml) | Containers, Compose projects, images, networks, volumes, disk usage | Mounted Docker socket |
| [swarm.yaml](swarm.yaml) | Services, nodes, tasks, stacks, configs/secrets, node-local volume/metrics jobs | Manager socket; matching published job image |
| [operations-dashboard.yaml](operations-dashboard.yaml) | Custom cards/tables combining Docker, Swarm, and Prometheus sources | Production socket mount and existing Prometheus API |
| [remote-swarm.yaml](remote-swarm.yaml) | Local Docker and remote Swarm in one workspace | SSH manager address, identity and known-hosts mounts |
| [ssh-host.yaml](ssh-host.yaml) | On-demand Linux host metrics | SSH files and remote Python 3 |
| [prometheus.yaml](prometheus.yaml) | Target health, active alerts, summary counts | Existing Prometheus HTTP API |
| [grafana.yaml](grafana.yaml) | Dashboard inventory and returned-dashboard count | Existing Grafana API; anonymous read access or service-account token |
| [Custom application example](../docs/examples/http-environments.yaml) | Application inventory, details, restart action, summaries | An API implementing the documented example contract |

Docker/Swarm configurations expose management actions. Prometheus and Grafana
configurations are read-only views; they do not install these services, create
Grafana dashboards, or define new Prometheus alert rules. SSH metrics remain manual.
None of these templates adds background polling or persistent health history.

## Run a selected configuration

From the repository root, save this as `compose.config.yaml`:

```yaml
services:
  declarack:
    environment:
      DECLARACK_CONFIG: /etc/declarack/dashboard.yaml
    volumes:
      - ./configurations/docker.yaml:/etc/declarack/dashboard.yaml:ro
```

Change the source filename to the selected template. Keep the base Compose password
setting and socket/data mounts. Mount any referenced credentials separately. Then:

```sh
docker compose -f compose.yaml -f compose.config.yaml up -d --build
```

Set `DECLARACK_PASSWORD` before running. For Swarm jobs, publish the same Declarack
version, configure registry access where necessary, and preferably pin `agent_image`
to its digest. The sample `latest` reference is a starting point, not a guarantee
that a private registry image is accessible to your workers.

To combine solutions, merge their `targets`, `operations`, and `features` mappings
into one file. Do not repeat top-level keys. The monitoring definitions use namespaced
IDs to avoid collisions. Multiple environments can reuse the same feature definitions.
JSONata and request templates are explained in the [configuration guide](../docs/CONFIGURATION.md).

## API and compatibility notes

The Prometheus preset follows its [HTTP API](https://prometheus.io/docs/prometheus/latest/querying/api/)
for `/api/v1/targets` and `/api/v1/alerts`. Alert results contain current active
alerts; Prometheus owns their evaluation and history. The alerts endpoint has
weaker stability guarantees than the overall v1 API.

The Grafana preset uses the [legacy dashboard Search API](https://grafana.com/docs/grafana/latest/developer-resources/api-reference/http-api/api-legacy/folder_dashboard_search/).
Grafana documents that legacy `/api` routes remain operative but are deprecated
starting with Grafana 13. This preset intentionally uses the widely deployed
response shape; review it against your version. Only dashboards visible to the
credential are returned. The preset fetches page 1 (up to 1000 results), not every
page. Declarack's frontend paging does not fetch further upstream pages.

Templates are validated against Declarack's schema and representative API fixtures.
They are not a claim of live integration certification against every provider version.

For smaller building blocks, use the [snippet catalog](snippets/README.md), also
available in Declarack under **Settings → Example snippets**. Search examples,
inspect prerequisites, and copy YAML into the reviewed configuration editor.
