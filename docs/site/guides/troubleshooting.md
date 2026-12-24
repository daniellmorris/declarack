# Troubleshooting

Start with the active configuration, target/provider, exact error and controller
logs. A configured view is not proof that an upstream engine/API granted every action.

| Symptom | Check |
| --- | --- |
| Configs or secrets absent on standalone | Expected. Native Docker configs/secrets are Swarm resources. |
| New integration is saved but not visible | Activate the saved configuration. External file edits require a reviewed import. |
| Add integration cannot save | Use folder-style logical documents and enabled editing. Writable source mounts are only needed for optional write-back. |
| Save/review says the configuration changed | Read sources/catalog again and review against the current revision. |
| Environment membership disappears | A later list replaces an earlier list. Check source ordering and the merged preview. |
| SSH connection fails | Container-visible identity/known_hosts paths, user, port, host keys and manager reachability. |
| Remote Swarm inventory works but node jobs fail | Matching published job image, node pull access, node eligibility and job support. |
| Existing Compose YAML unavailable | Labels contain paths, not file contents; mount the host source or use a saved source. |
| Volume size unavailable | Run explicit collection and inspect per-node errors; missing data is not zero. |
| Dropdown shows no choices | Inspect its read-operation error, dependencies, mapping and explicit Load options requirement. |
| Check is healthy during a failure | Thresholds count consecutive results; inspect the latest result and failure counter. |
| No email/webhook after failure | Check the active destination, the check’s `notify` list, failure threshold and delivery history in Settings → Notifications. Saved changes require activation; see [notifications](../docs/NOTIFICATIONS.md). |
| Operation says interrupted | Inspect resources and completed steps before retrying a manual write. For tracked Git deployments, check the next branch poll and the [retry behavior](../docs/REGISTRIES_AND_GIT_SOURCES.md#track-a-github-branch). |

## Read controller logs

For the default checkout deployment:

```sh
docker compose logs --tail=100 declarack
```

For the real lab:

```sh
docker compose -f examples/multi-environment/compose.yaml logs --tail=100 declarack
```

Use **Settings → Test all connections** to probe configured targets, or the wizard's
**Test connection** for one draft. A transport probe is not a test of every view.
Do not retry destructive operations simply because a response timed out: a remote
write may have completed. Re-read inventory first.

## Separate the failure layers

1. **Bootstrap:** can the controller read its config, password and data mount?
2. **Connection:** can it reach the socket, SSH host or API origin?
3. **Operation:** are inputs, permissions and the provider binding valid?
4. **Mapping:** does JSONata match the actual response shape?
5. **Presentation:** are dependencies, filters and source states hiding the result?

Keep the response shape and source/target names when reporting mapping failures.
The Inspect JSON and export flows are unmasked; choose what to share deliberately.

For exact constraints, use [configuration limits](../docs/CONFIGURATION.md#troubleshooting-and-current-limits)
and [current coverage](../docs/PORTAINER_PARITY.md).

## Guided setup

- **No check probes listed:** choose a compatible target. Only inventory/detail or
  explicitly check-safe operations using GET/HEAD bindings are eligible. Add a
  trusted operation definition for another endpoint; configuration alone does not
  install protocol clients on a remote host.
- **Destination validates but sends nothing:** save and activate it, then send a
  test to the active destination and read delivery history. Syntax validation does
  not verify a token, channel permissions or network reachability. Route checks
  separately; a new destination does not subscribe to every check.
- **Cannot edit a split definition:** consolidate the check/destination in one YAML
  document, then reopen its form.
- **Form is stale:** another save changed the revision. Reopen setup from the saved
  configuration and review again. Do not reuse an old digest.
- **Volume browsing requests an agent image:** set the Docker target's `agent_image`
  to the controller's compatible, pullable image reference. A mounted Docker socket
  alone does not provide the short-lived file-browser helper.

## SSH connection and host diagnostics

Run **Test connection** on the target or **Test all connections** in Settings.
For SSH targets, the result distinguishes name resolution, transport, host-key,
and authentication failures. Verify a host's fingerprint before updating the
known-hosts credential. A successful connection can report missing optional tools
such as Python, systemctl, or journalctl.

Add `ssh_systemd` to an existing SSH target's `pages` to show **Host → Failed
services** on a Linux host running systemd. Open **Inspect unit status** for the
last exit and result, or **Load unit journal** for up to 100 recent lines. Journal visibility depends on the configured
SSH user's permissions. The view uses read-only host commands.
