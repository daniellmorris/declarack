# Schedule a readiness check

**Outcome:** a scheduled read with consecutive failure/recovery thresholds and
persisted result history. Start with the folder from the
[dashboard tutorial](dashboard.md). Only the Training API is required for this check.

## 1. Create a check and route alerts

This walkthrough uses the guided forms in the current Declarack build. If your
installed release does not have **Create check**, use the YAML example below.

1. In **Checks → Create check**, select the Training API target and the
   `tutorial.health` probe. Choose **Configure check**.
2. Enter `tutorial-readiness` as the ID and **Training API readiness** as its
   display name. Set the interval to 10 seconds, the failure threshold to two
   and the recovery threshold to one. In **Health condition**, enter
   `status = "ok"`.
3. Choose **Test probe now** and confirm it passes. This draft test runs once
   without recording history or sending alerts. Choose **Review check**, **Save
   configuration**, and **Activate saved changes**.
4. Open **Settings → Notifications → Set up destination**. Choose your service,
   enter its details, review, save and activate. Back on **Notifications**,
   select the destination and choose **Send test to active destination**. This
   sends a real message. Confirm delivery in the history.
5. Back in **Checks**, open the readiness check and choose **Edit check**.
   Under **Notification destinations**, select the destination you tested.
   Review, save and activate again. Future failure and recovery transitions
   will notify that destination.

To practice the failure and recovery steps below without sending alerts, leave
the destination unselected. See [notification setup](../docs/NOTIFICATIONS.md)
for provider credentials and delivery troubleshooting.

### YAML alternative

Use this fragment instead of creating the same check through the form.

```sh
cp examples/tutorial-api/checks.yaml /tmp/declarack-tutorial-config/20-checks.yaml
```

In Declarack Settings, choose **Review import from files**, inspect the diff, and
select **Import & activate**. To import at startup instead, restart with
`DECLARACK_CONFIG_FORCE_LOAD=1`. The fragment is:

```yaml
checks:
  tutorial-readiness:
    title: Training API readiness
    target: training
    operation: tutorial.health
    healthy: status = "ok"
    every: 10s
    failure_threshold: 2
    recovery_threshold: 1
```

`tutorial.health` is already declared in the base tutorial configuration with
`check_safe: true` and a GET binding for `/health`. You can omit `operation` for a
connector-level connection check instead. A scheduler operation must be an eligible
read or explicitly check-safe; mutating HTTP/Docker methods are refused.

## 2. Inspect the first result

Open **Checks**, select **Training API readiness**, and choose **Run now**. A
successful JSON response with `status: ok` should make the check healthy. Its
history and last-success information appear on the detail page.

<figure class="docs-screenshot" markdown="1">

[![Checks inventory showing Training API readiness healthy with its schedule and Run now and Pause controls.](../assets/screenshots/checks-list.jpg){ loading=lazy }](../assets/screenshots/checks-list.jpg)

<figcaption>Find the check in the workspace Checks view. Its target and operation appear underneath its name. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Training API readiness detail page showing a healthy state and recent successful check results.](../assets/screenshots/checks-healthy.jpg){ loading=lazy }](../assets/screenshots/checks-healthy.jpg)

<figcaption>Choose the check name to open history, then Run now. The current state, last-success time and recent results are visible together. Select the image to open it at full size.</figcaption>
</figure>

Definitions live in YAML. Runtime results, current state and operator pauses live
in the shared database (`state.sqlite` under the data directory by default). The tutorial's `/tmp` data path is for
local training; use a persistent deployment volume for production.

## 3. Trigger and recover from failure

Stop the Training API with Ctrl+C. Choose **Run now** twice, waiting for each result
to finish, or allow two scheduled runs. The latest result fails immediately, but a
prior healthy state can remain until the second consecutive failure reaches the
configured threshold. Then the check becomes failing.

<figure class="docs-screenshot" markdown="1">

[![Readiness check with one consecutive failure and a failed recent result while the alarm state remains healthy.](../assets/screenshots/checks-first-failure.jpg){ loading=lazy }](../assets/screenshots/checks-first-failure.jpg)

<figcaption>One failure records a Failed result while the prior healthy alarm state remains below the threshold. Scheduled runs can advance this state before you capture it. Select the image to open it at full size.</figcaption>
</figure>

<figure class="docs-screenshot" markdown="1">

[![Readiness check showing failing after two consecutive failures, with the alarm transition in recent results.](../assets/screenshots/checks-failing.jpg){ loading=lazy }](../assets/screenshots/checks-failing.jpg)

<figcaption>After the second consecutive failure, the alarm state becomes failing. Read Result and Alarm state separately in history. Select the image to open it at full size.</figcaption>
</figure>

Restart the API:

```sh
python3 examples/tutorial-api/server.py
```

Choose **Run now** again. One successful result meets the recovery threshold and
returns the check to healthy. The API's example restart counters reset because its
data is in memory; Declarack's check history remains in its separate data directory.

<figure class="docs-screenshot" markdown="1">

[![Readiness check recovered to healthy after one successful result, retaining earlier failures in history.](../assets/screenshots/checks-recovered.jpg){ loading=lazy }](../assets/screenshots/checks-recovered.jpg)

<figcaption>One successful result meets recovery_threshold: 1. The newest history row marks the healthy transition; earlier failed results remain. Select the image to open it at full size.</figcaption>
</figure>

## 4. Pause deliberately

Pause and resume the check from its detail page. Pause is persisted separately
from YAML `enabled: false`; it survives a controller restart. Paused or disabled
checks cannot be run manually. A run already in flight may finish.

<figure class="docs-screenshot" markdown="1">

[![Readiness check in paused state with Run now disabled and Resume available.](../assets/screenshots/checks-paused.jpg){ loading=lazy }](../assets/screenshots/checks-paused.jpg)

<figcaption>Pause changes the operator state to paused and disables Run now. Resume restores scheduling; it does not erase history. Select the image to open it at full size.</figcaption>
</figure>

This tutorial records local alarms and recovery transitions. Configure destinations
and check routing to send email, webhooks or messages; see
[notifications](../docs/NOTIFICATIONS.md) to enable Apprise delivery. Maintenance
windows and uptime-percentage calculation are not implemented.

[Check behavior, retention and limits](../docs/ENVIRONMENTS_AND_CHECKS.md) ·
[Health sources](../docs/HEALTH_CHECKS.md)

The automated screenshot fixture uses a one-hour schedule and explicit Run now
requests to keep failure/recovery captures deterministic. The runnable tutorial
configuration above retains its ten-second schedule.
