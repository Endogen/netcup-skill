# Netcup Skill

[![Tests](https://github.com/Endogen/netcup-skill/actions/workflows/tests.yml/badge.svg)](https://github.com/Endogen/netcup-skill/actions/workflows/tests.yml)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-SKILL.md-4659A7)](netcup/SKILL.md)

Manage a Netcup server from your workstation or from an agent running on the server itself. **Keep the Netcup account on your workstation.** Both agents can check the same Linux services, and the workstation can still reach the control panel when the server is down.

> Check disk space and failed services on my web server. If nginx needs an update, verify that we have a fresh snapshot before changing anything.

The server agent can inspect nginx locally. If a snapshot is needed, it pauses and tells you what to request on the workstation. The workstation agent can create the snapshot and verify that it finished. You pass the result back to the server agent. There is no background relay between them.

[Install](#install) · [Workstation setup](#workstation-setup) · [Server setup](#server-setup) · [Examples](#examples) · [Tests](#tests)

## How it works

The same [Python helper](netcup/scripts/host.py) checks its execution environment on every call. You enroll a server once. After that, no mode flag is needed.

| | Workstation · `remote` | Linux server · `local` |
| --- | --- | --- |
| Guest commands | OpenSSH with strict host-key checking | Direct execution as the agent's Unix user |
| Target check | Server ID and assigned IP from Netcup | Enrolled ID, hostname and machine identity |
| Provider operations | Snapshots, metrics, power, firewall and rescue via the SCP API | Hand off to the workstation |
| Requirements | Python, Git, OpenSSH and [netcup-scp](https://github.com/fbnlrz/netcup-scp) | Python standard library and a Linux machine ID |

**SCP** means Netcup's [Server Control Panel](https://www.netcup.com/en/helpcenter/documentation/server/rest-api). The skill uses its REST API through a [pinned CLI dependency](netcup/requirements.txt). Domain registration and authoritative DNS belong to the separate Customer Control Panel.

## Install

Use a shell-capable agent with Python 3.8 or newer. From a POSIX shell, clone the repository and copy the **inner `netcup/` directory** to your agent's skill directory.

```sh
git clone https://github.com/Endogen/netcup-skill.git
cd netcup-skill
```

| Agent | Suggested destination |
| --- | --- |
| Codex or OpenCode | `~/.agents/skills/netcup` |
| Claude Code | `~/.claude/skills/netcup` |
| Hermes | `~/.hermes/skills/devops/netcup` under the active profile |
| Other shell agents | Point the agent to [SKILL.md](netcup/SKILL.md) and keep the scripts and references beside it. |

Choose the setup for the machine you're on. Each example starts in the repository root and assumes a fresh installation. If you're updating a server, preserve its `scripts/local-only` marker.

### Workstation setup

This example installs for Codex or OpenCode. Adjust `skill` for another client. Install [pipx](https://pipx.pypa.io/) first, or use the [virtual environment instructions](netcup/references/access.md#remote-workstation-only).

```sh
skill="$HOME/.agents/skills/netcup"
mkdir -p "$skill"
cp -R netcup/. "$skill/"
cd "$skill"
python3 scripts/host.py --mode
```

Expect `{"mode": "remote"}`. In a private terminal, install the pinned client and approve the device login in your browser.

```sh
pipx install "$(cat requirements.txt)"
ncscp auth login
ncscp auth status
ncscp api GET /api/v1/servers -q limit=200 -q offset=0
```

Choose the numeric server ID. For guest commands, [configure a trusted OpenSSH alias](netcup/references/access.md#connect-an-existing-linux-server) named `netcup-ID` with a literal assigned IP. Verify the host key independently before first use. Provider-only operations work without SSH.

### Server setup

Run these commands **on the verified Linux server as the agent's Unix account**. The example uses Hermes. Substitute the numeric server ID you verified on your workstation for `42`.

```sh
skill="${HERMES_HOME:-$HOME/.hermes}/skills/devops/netcup"
mkdir -p "$skill/scripts"
touch "$skill/scripts/local-only"
cp -R netcup/. "$skill/"
cd "$skill"
python3 scripts/host.py --bind-local 42
python3 scripts/host.py --mode
```

For a server named `web`, the result should look like this.

```json
{"mode": "local", "id": 42, "hostname": "web"}
```

The binding lives in `~/.config/netcup-skill/local.json` outside the skill. The empty `scripts/local-only` marker makes the guest copy stop if the binding disappears. Keep the workstation login, private SSH keys and Netcup client off the server.

## Examples

Try a read-only request first.

- **Workstation** — “Compare Netcup's CPU metrics with the guest's current load. Explain any discrepancy.”
- **Server** — “Check disk usage, failed units and container health. Report findings without changing anything.”
- **Recovery** — “SSH is unreachable. Check power state, recent tasks and the provider firewall before proposing a fix.”

From the installed skill directory, both modes accept the same commands. Replace `42` with your verified ID.

```sh
python3 scripts/host.py 42 hostname
python3 scripts/host.py 42 df -h /
python3 scripts/host.py 42 systemctl --failed --no-pager
```

> [!IMPORTANT]
> The target checks help prevent wrong-server mistakes. Unix permissions, sudo policy and access to credentials determine what an agent can actually do. An agent with unrestricted passwordless sudo can control the operating system. Grant only the access you intend.

See [Access](netcup/references/access.md) for SSH enrollment, verification and revocation. See [Operations](netcup/references/operations.md) for snapshot preflight, maintenance, file transfers and recovery.

## Tests

Run from the repository root with Python 3.11+, Git and OpenSSH. The integration tests use a loopback API, a disposable SSH server and temporary keys. They require no Netcup account or production server.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r tests/requirements.txt
python -m unittest discover -s tests -v
```

Built on [fbnlrz/netcup-scp](https://github.com/fbnlrz/netcup-scp) and the [Agent Skills format](https://agentskills.io/specification). This is an independent community project.
