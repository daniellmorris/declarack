# Set up an empty Declarack with Codex or Claude Code

## 1. Start an empty container

Install Docker and Compose and create a new working directory. Inside it,
create `config/00-system.yaml` with this content:

```yaml
targets: {}
```

Create `compose.yaml` beside the `config` directory. Use the version tag for the release you want to run. The example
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
      DECLARACK_CONFIG: /etc/declarack/config
      DECLARACK_PASSWORD: "${DECLARACK_PASSWORD:?Set a bootstrap password}"
    volumes:
      - declarack-data:/data
      - ./config:/etc/declarack/config:ro
volumes:
  declarack-data:
```

Set a strong `DECLARACK_PASSWORD` in your shell, then run these commands beside
`compose.yaml`:

```sh
docker compose pull
docker compose up -d
```

If your release provides a container archive,
verify it against the accompanying `SHA256SUMS`, load it with
`docker load -i declarack-linux-amd64.tar.gz`, and use the loaded image reference
in Compose. Start it with `docker compose up -d --pull never`.

Open [Declarack on port 8080](http://127.0.0.1:8080) and sign in as **admin** with
the bootstrap password. The password seeds the first account. The named volume
retains accounts, configuration and history. Use a fresh Compose project with
a new data volume for this guide. An existing volume loads its active configuration.

## 2. Install and connect the plugin

From any directory, run the commands for your client.

**Codex**

```sh
codex plugin marketplace add daniellmorris/declarack
codex plugin add declarack@declarack-plugins
```

**Claude Code**

```sh
claude plugin marketplace add daniellmorris/declarack
claude plugin install declarack@declarack-plugins
```

Restart your client. In the empty Declarack workspace, choose **Set up with AI**
and open **Settings → AI assistant access**. Choose **Read, review and save
configuration** to create an expiring token. Ask the client:

> Use the Declarack connection skill to help me connect to my local installation.

Run the helper command it provides in your terminal. Enter the MCP URL shown in
Settings and paste the token into the private terminal prompt. Start a new
client session after setup. Run the client on the same machine for this
loopback example. See the [plugin installation and troubleshooting guide](../docs/AI_PLUGINS.md)
for client prerequisites and remote HTTPS setup.

## 3. Add your first target

Give the assistant a connection address the Declarack container can reach.
For an existing HTTP API, try this prompt with your own URL:

> Use the Declarack configuration skill. Read my current configuration and
> prepare my first HTTP target at https://api.example.com. Show me the proposed
> configuration and validation result before saving.

Review the proposed change and approve the save. In **Settings → Configuration**,
select **Activate saved changes**, then open **Targets** and test the new
connection. This quickstart uses the UI for activation. An assistant needs the
separate **Activate** permission to do it through MCP.

For a local Docker target, add `/var/run/docker.sock:/var/run/docker.sock` to the
service mounts and recreate the container before asking the assistant to
configure that socket. This mount gives Declarack administrative access to the
engine. Keep the data volume when recreating the container.

## Other setup paths

You can use **Targets → Add integration** in the same empty workspace to
select a template, test, review, save and activate your first connection.
For automatic local Docker detection on first startup, mount the Docker socket
and omit `DECLARACK_CONFIG` and the seed folder on a fresh installation.
See the [configuration workflow](../guides/configuration-workflow.md).

Once a target is reachable, try the [guided checks and alerts tutorial](../tutorials/checks.md).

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
