# Netcup operations

Run `python3 scripts/host.py --mode` first. All examples assume `id` holds the verified numeric server ID. Use the same ID throughout one operation. Commands using `ncscp` and all provider operations belong exclusively on the remote workstation. In local mode, hand these off with the target ID and requested outcome. Wait for any required snapshot or other precondition before changing the guest. Limit output to necessary fields. Task results, snapshot exports and rescue responses can contain secrets.

## Check the guest in either mode

```sh
python3 scripts/host.py "$id" sh -se <<'REMOTE'
hostname
id
uptime
df -h /
REMOTE
```

Check the workload. On a systemd host inspect the relevant unit, failed units and a bounded, redacted log sample. For containers check the expected services and their health. If the local agent shares the machine with the affected service, consider how a restart could interrupt the agent.

## Provider checks from the workstation

```sh
ncscp server show "$id" --json
ncscp metrics "$id" cpu --hours 1
ncscp metrics "$id" disk --hours 1
ncscp metrics "$id" network --hours 1
ncscp server logs "$id" -n 10
ncscp task list --server "$id" -n 10
```

A provider state of `RUNNING` alone says nothing about readiness. For an outage check power, tasks, interfaces, provider firewall and the exact SSH error before diagnosing the guest firewall, SSH daemon or application. Distinguish SSH exit 255 from a confirmed failed remote command.

## Snapshots from the workstation

Use the snapshot listing for inventory. The deprecated server detail field `snapshotCount` mirrors the export count and can disagree with the actual list. For a handoff to a local agent, give the verified server ID, snapshot name, UTC creation time and task outcome. The local agent should verify all four before proceeding with dependent changes.

- Inspect existing names, free space and live state first. Check for an existing snapshot with the requested name and timestamp before creating or retrying. An online snapshot may be inconsistent for a running database. Use the application's backup or quiescing procedure when needed. A snapshot on this server is not an independent backup.
- The pinned `snapshot check` omits the required body. For an online snapshot, run the preflight below. Require a successful response and an empty array before continuing. Use a unique, simple name such as `pre-update-20261228T120000Z` with the actual UTC time.

```sh
ncscp snapshot list "$id"
ncscp api POST "/api/v1/servers/$id/snapshots:dryrun" --data '{"onlineSnapshot":true}'
```

Once authorized, run `ncscp snapshot create "$id" "$name"`. The CLI waits for a task by default. Check `ncscp snapshot list "$id"` again for the intended name and creation time before changing the guest. If preflight fails, explain the reason. Do not silently stop the machine or skip a required snapshot.

For offline snapshots, verify `SHUTOFF`, inspect `ncscp api GET "/api/v1/servers/$id/disks"` and select the requested disk. Send `{"onlineSnapshot":false,"diskName":"DISK"}` to the same dry run. For creation use `ncscp api POST "/api/v1/servers/$id/snapshots" --data @request.json --wait` with the same fields plus `name`. Construct JSON with a serializer in a private temporary directory.

## Guest maintenance in either mode

Record current versions and health before an update or deployment. Preview package changes and check for automatic service restarts, especially when downtime is excluded. Proceed only within the agreed scope. Validate configuration, reload only affected services as needed, and verify both the running version and availability. A configuration reload may leave the old executable running.

On failure, stop before additional risky steps and assess recovery. Reverting a snapshot can destroy newer writes. Require clear authorization for that specific restore and verify the source disk, snapshot and server before proceeding.

## Power and reconnects from the workstation

- To start a stopped server use `ncscp server start "$id"`, then verify live state and guest readiness.
- For a normal authorized Linux reboot, record `/proc/sys/kernel/random/boot_id`, then use the guest's reboot command (for example `python3 scripts/host.py --sudo "$id" systemctl reboot`). Recheck with bounded backoff, for example every 10 seconds for up to five minutes. Confirm a changed boot ID and application health. A disconnect can be expected. Do not issue a second reboot to test the first.
- The pinned `server restart` performs a stop followed by a start. Its `--acpi` option sends a value absent from the current API schema. Prefer the guest for graceful shutdown or reboot. When the OS is unreachable, use a separately authorized provider operation, verify current state and distinguish normal stop from forced power-off or reset. Do not escalate automatically.

## Commands and files in either mode

In local mode the shell and the target share a filesystem. Use local file operations and skip the SSH transfer examples below.

Use the smallest privilege needed. Use a quoted heredoc with `sh -se` for reviewed scripts. For arguments containing spaces or metacharacters, pass each as its own argument. Avoid embedding untrusted strings in scripts. For a transfer without a second SSH configuration, stream bytes through the helper in a binary-safe shell. For example, on a Linux guest with GNU coreutils, choose a private staging path and use a local temporary file for downloads.

```sh
python3 scripts/host.py "$id" sh -c 'umask 077 && set -C && cat > "$1"' sh "$stage" < "$local_file"
python3 scripts/host.py "$id" sha256sum -- "$stage"
python3 scripts/host.py "$id" cat -- "$remote_file" > "$local_temp"
```

Compare checksums on both ends. Only publish a completed transfer after verifying its exit status and content. For a deployment, preserve a recovery copy, check permissions and syntax, and use an atomic rename on the same filesystem when possible. Keep credentials and file contents out of transcripts.

## Network and other API operations from the workstation

Consult the [live OpenAPI document](https://www.servercontrolpanel.de/scp-core/api/v1/openapi) for the operation's path, schema, limits, preconditions and responses. `ncscp api METHOD /api/v1/...` uses the authenticated client. Use `-q key=value` for query parameters and `--data @request.json` for JSON bodies. Use `--wait` for a task and verify the final state. A literal `{userId}` in a quoted path resolves to the current SCP user. Use one patch schema per request. Never construct path segments from unvalidated user or API text. Check the actual server after a write. If a call times out, inspect recent tasks and the resource before resubmitting.

- Inspect `ncscp api GET "/api/v1/servers/$id/interfaces"` and `ncscp firewall policies`. The Netcup interface firewall and the guest firewall are independent. Shared policies can affect other servers. Preserve management access, validate the proposed rules, and verify a new connection before closing the original session. Apply the same care to SSH daemon, network and routing changes.
- Disk formatting, image installation, rescue, credential changes and snapshot restore require particular care. Check which disks and data would be affected and the recovery plan. Do not use reinstall as an SSH bootstrap.
- For rescue status use `rescueSystemActive` from server details. The client's rescue commands may print passwords. Handle sensitive steps through a private console or an approved secret channel. Verify the rescue environment's separate host key, keep its known-hosts entry separate, and identify mounted disks before changing anything. The usual helper deliberately stops in rescue mode. After restoration, deactivate rescue as authorized and verify the normal OS, host identity and services.
- If the SCP API is unavailable, use standalone OpenSSH only for an independently verified, authorized destination, with strict known-host checks and forwarding disabled. Never use that fallback to bypass a mismatch or changed key.
