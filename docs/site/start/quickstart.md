# Set up an empty Declarack with Codex or Claude Code

Start Declarack, connect your AI assistant, and use it to add and test your
first server or API.

## 1. Start an empty container

Install Docker and Compose and create a new working directory. Inside it,
create `config/00-system.yaml` with this content:

```yaml
targets: {}
```

Create `compose.yaml` beside the `config` directory. This example pins a
published build that supports combined MCP tokens and Git branch tracking.

```yaml
services:
  declarack:
    image: ghcr.io/daniellmorris/declarack:sha-b420fc7186bf746fd1298f5d69595cf2aabf7bee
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

## 2. Connect your AI assistant

Run Codex or Claude Code on the same computer as Declarack for this loopback
setup. Make sure `python3` is Python 3.10 or newer. Install the Declarack plugin
from your client's terminal.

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

1. In Declarack, open **Settings → AI assistant access**. Give the token a name,
   choose **Read, review and save configuration**, and select **Create token**.
   Keep the token handy for the private prompt.
2. Open a new Codex or Claude Code session and ask:

   > Use the Declarack connection skill to connect to my local Declarack at
   > http://127.0.0.1:8080/mcp. Give me the setup command for the installed plugin.

3. Run the setup command in your terminal. Enter the MCP URL shown in Settings
   and paste the token into the hidden terminal prompt. Keep the token out of chat.
4. Restart the client or reconnect its Declarack MCP server. In a new chat, ask:

   > Use Declarack to read my configuration and list my configured targets.

   The assistant should confirm that it reached Declarack and that the fresh
   installation has no targets yet. For remote servers, private certificates,
   or connection errors, see the [plugin setup guide](../docs/AI_PLUGINS.md).
   The connection helper’s `check` command lists what the current token can do.
   Use it if the assistant can connect but a save, activation, or deployment
   tool is missing.

## 3. Add your first target through AI

For an existing HTTP API, replace `https://api.example.com` in the prompt with a
URL the Declarack container can reach. For an API on the same Compose network,
use its service name and container port. If you only have a local Docker
engine, skip to that setup below.

> Use the Declarack configuration skill. Read my current configuration and
> prepare my first HTTP target at https://api.example.com. Show me the proposed
> configuration and validation result before saving.

Review the proposed change and approve the save. If Codex asks whether to run
`configuration_save`, choose **Allow** to authorize that tool call once. This is
a Codex permission prompt. It can still appear if you opt out of chat confirmation
by saying, “Review and save this target without waiting for another reply.”

For manual activation, select **Activate saved changes** in **Settings →
Configuration**. The pending changes preview shows the live and saved revisions,
the changed files, and a diff. It also shows when the revision was saved.
To have the assistant activate instead, create a new token in
**Settings → AI assistant access**
with **Read, review and save configuration** and **Allow this token to activate
saved changes**. Update the connector with the new token as in step 2 and reconnect.
Then ask the assistant to activate the saved change. You can also say, “Review,
save, and activate this target without asking me to confirm in chat.” If Codex
prompts to run `configuration_activate`, choose **Allow** to run it once.

After activation, go to **Settings → Configuration**, select **Test all connections**,
and look for **Passed** beside your target. Open **Targets** to use it.

For a local Docker target, add `/var/run/docker.sock:/var/run/docker.sock` to the
service mounts and run `docker compose up -d` again. This mount gives Declarack
administrative access to the engine. Keep the data volume, then ask:

> Use the Declarack configuration skill to add my local Docker engine through
> /var/run/docker.sock. Show me the reviewed change before saving.

After saving and activating, test the connection from **Settings → Configuration**
as above. To have the assistant also inspect or deploy workloads, create a
target-scoped token with the access you need. Choose **Add full configuration
access** if you want the same token to manage configuration. See
[MCP permissions](../docs/MCP.md#access-and-revocation).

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
