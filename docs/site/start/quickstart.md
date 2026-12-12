# Get started with Declarack

## Install the released container

Install Docker and Compose, then create a working directory with this
`compose.yaml`. Use the version tag for the release you want to run. The example
uses v0.5.1. Check the [release page](https://github.com/daniellmorris/declarack/releases/latest)
for newer tags.

```yaml
services:
  declarack:
    image: ghcr.io/daniellmorris/declarack:v0.5.1
    restart: unless-stopped
    ports:
      - "127.0.0.1:8080:8080"
    environment:
      DECLARACK_PASSWORD: "${DECLARACK_PASSWORD:?Set a bootstrap password}"
    volumes:
      - declarack-data:/data
      - /var/run/docker.sock:/var/run/docker.sock
volumes:
  declarack-data:
```

Set a strong `DECLARACK_PASSWORD` in your shell, then run these commands beside
`compose.yaml`:

```sh
docker compose pull
docker compose up -d
```

If GHCR requires authentication, sign in with `docker login ghcr.io` using an
account with package read access. If your release provides a container archive,
verify it against the accompanying `SHA256SUMS`, load it with
`docker load -i declarack-linux-amd64.tar.gz`, and use the loaded image reference
in Compose. Start it with `docker compose up -d --pull never`.

Open [Declarack on port 8080](http://127.0.0.1:8080) and sign in as **admin** with
the bootstrap password. The password seeds the first account. The named volume
retains accounts, configuration and history. Mounting the Docker socket grants
administrative access to that engine.

## Connect your first target

With the socket mounted, Declarack detects the local Docker engine on first
startup and creates a target. Open **Targets**, select the local engine and open
an inventory page to verify the connection.

For a fresh installation where you want to choose the first connection yourself,
seed a configuration folder before starting:

1. Create `config/00-system.yaml` containing `targets: {}`.
2. Add `DECLARACK_CONFIG: /etc/declarack/config` to the service environment and
   `./config:/etc/declarack/config:ro` to its mounts. Omit the Docker socket mount
   if none of your targets need it.
3. Start Declarack with a fresh data volume. Sign in and go to **Targets → Add
   integration**. Pick a template and fill in the connection details as seen
   from the container. For an HTTP API, enter a base URL reachable by Declarack.
   For SSH, mount the required credentials and configure a profile first.
4. Review the YAML, test the connection, save and activate configuration. Open
   the target to confirm it appears. See the [configuration workflow](../guides/configuration-workflow.md).

You can also use **Set up with AI** on an empty installation. Open **Settings →
MCP**, create a scoped token and follow the client setup instructions. Have the
assistant prepare the first target, review the proposed configuration, then
activate the saved revision. See [AI setup](../docs/MCP.md).

Proceed to the [guided checks and alerts tutorial](../tutorials/checks.md) when
the target is reachable.

## Build from source

For development, clone the repo and build from its Compose file. Set the
bootstrap password in your shell before starting.

```sh
git clone https://github.com/daniellmorris/declarack.git
cd declarack
docker compose up -d --build
```

To explore sample data without connecting an engine, open the
[browser playground](https://daniellmorris.com/declarack/demo/).

## Learn the framework without Docker

The [first API interface tutorial](../tutorials/api-interface.md) starts a real local
HTTP server and connects Declarack to it. You will inspect data, perform a harmless
training action and use dynamic dropdowns before building a dashboard across targets.

## Stop and return later

```sh
docker compose stop
```

Start again with `docker compose up -d`. Keep the data volume and configuration
folder. Do not remove volumes as a routine shutdown step. See
[deployment and persistence](../guides/deployment.md) before moving an installation.
