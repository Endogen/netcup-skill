# Enrollment and access

## Runtime

An [Agent Skills](https://agentskills.io/specification) client can discover the `netcup/` folder in its skills directory. Both modes require shell access and Python 3.8 or newer. Only the trusted workstation needs the API client, Netcup login, SSH and network access to the server.

| Runtime | Where to put the folder |
| --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) and [OpenCode](https://opencode.ai/docs/skills/) | `~/.agents/skills/netcup/` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/netcup/` or a symlink there to the shared folder |
| [Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/skills/) | `$HERMES_HOME/skills/devops/netcup/` (usually `~/.hermes/skills/devops/netcup/`) |
| Another shell agent | Use its skills directory or point it to the full path of `SKILL.md`. Resolve relative paths from that file's directory. |

## Local Linux guest

1. On the workstation, verify the server ID and address in SCP, then verify the guest and its SSH host key. Confirm the local agent's Unix account, skills directory and terminal backend. A sandbox or container may have a different identity and filesystem.
2. Transfer just the skill files into that skills directory. No API credentials, SSH material, virtual environments or account configuration belong in the package. Local mode uses the Python standard library. In the **guest copy only**, run `touch scripts/local-only` and preserve that empty file across updates. It keeps this installation from becoming a remote controller if the account changes or the enrollment directory disappears. Skip all workstation setup below.
3. During initial installation **on the verified server as the agent account**, run `python3 scripts/host.py --bind-local 42` with the actual numeric ID. This records the ID, hostname and a machine-specific digest in `~/.config/netcup-skill/local.json`. It reads the local Linux machine ID without transmitting it. Repeating enrollment with the same identity is safe. Run `python3 scripts/host.py --mode` and `python3 scripts/host.py 42 hostname` from the agent's terminal and check the results.
4. The binding is separate from the skill so it survives updates. Do not copy it between machines. If the machine or hostname changes, first verify the replacement independently. Archive the old binding privately and re-enroll only after confirming the change. A missing file in an existing enrollment directory or a mismatch stops execution.

Enrollment prevents accidental routing mistakes. It does not sandbox a shell-capable agent. Local commands use the Unix account's existing permissions. A user with unrestricted passwordless sudo can administer the entire OS. Keep provider credentials on the trusted workstation even if local sudo is restricted.

## Remote workstation only

The requirements file pins [netcup-scp](https://github.com/fbnlrz/netcup-scp) to a Git commit. Use a supported Python 3 interpreter (3.8 minimum), Git, and OpenSSH for guest operations. Check `ncscp --help` and `ssh -V`. If missing, install the pinned CLI from this folder into a dedicated environment. On a machine with pipx and a POSIX shell use

```sh
pipx install "$(cat requirements.txt)"
pipx runpip netcup-scp freeze
```

Alternatively run `python -m pip install -r requirements.txt` in an activated virtual environment. Keep its executables on PATH for the CLI and the helper. In PowerShell use `python` or `py -3` for the helper and PowerShell quoting. The SSH guest still needs a POSIX-compatible login shell. Do not overwrite a different package with the same executable name.

### Connect the Server Control Panel

1. Run `ncscp auth status`. If there are no credentials, run `ncscp auth login` from a private terminal on the runner. The account owner opens the device link and approves in the browser. Keep the device code and URL out of shared logs. Confirm with `ncscp auth status`, then list servers as described in SKILL.md.
2. On access errors, check the [SCP REST API IP filter](https://www.netcup.com/en/helpcenter/documentation/server/rest-api) against the runner's outbound IP. Preserve existing restrictions. A successful login alone does not demonstrate server access.
3. The CLI stores tokens under `$XDG_CONFIG_HOME/netcup-scp` or `~/.config/netcup-scp`. Keep that directory private. Select a separate configuration directory for each account before login and keep it consistent across commands. Never mix accounts through environment overrides or expose `ncscp auth token`. Reauthenticate on an expired grant. To retire a login, use `ncscp auth logout` and verify revocation in the account.

### Connect an existing Linux server

Use an existing verified SSH alias if available. Otherwise, set one up for the confirmed numeric ID. You need a trusted path to the OS, for example the Netcup console or a working administrator login. The [SCP SSH key library](https://www.netcup.com/en/helpcenter/documentation/server/scp-home) supports image installation. Adding a key there alone does not grant access to an existing OS.

1. Choose an authorized account and a dedicated key. If a new key is needed, have its owner create it locally with `ssh-keygen -t ed25519 -f ~/.ssh/netcup-42` at an unused path and load it with `ssh-add ~/.ssh/netcup-42` in the runner's SSH agent. Keep passphrase entry local. Only the public `.pub` file goes to the server. With authorization, add it once to the intended account's `~/.ssh/authorized_keys` through the trusted channel, preserving existing entries and ownership. On Unix use mode 700 for the directory and 600 for the file.
2. Use the real assigned address from `ncscp server show 42 --json`. Add a host block to a trusted SSH config before broad defaults. Replace all example values. Avoid duplicating an existing entry. A separate config can be selected with `--config FILE` or OpenSSH's `-F FILE`.

```sshconfig
Host netcup-42
    HostName 192.0.2.42
    User ops
    Port 22
    IdentityFile ~/.ssh/netcup-42
    IdentitiesOnly yes
    ForwardAgent no
```

3. Verify the host key independently. For example, in the trusted server console run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. In a private local terminal use `ssh -o StrictHostKeyChecking=ask -o ForwardAgent=no -o HostKeyAlgorithms=ssh-ed25519 netcup-42 id -u` and accept the key only on an exact fingerprint match. For another host-key type compare the corresponding key. Recheck after a reinstall or a change. Never blindly trust a key scan, discard known hosts or disable verification.
4. Verify both the user and hostname from the agent's environment with `python3 scripts/host.py 42 id` and `python3 scripts/host.py 42 hostname`. The helper requires an IPv4 assigned to the server or an address in an assigned IPv6 prefix. DNS names, failover addresses outside that set and active rescue mode require separate verification.

### Full administration

For an authorized root login, verify UID 0. For a non-root account check `python3 scripts/host.py 42 sudo -n -l` for its actual permissions and `python3 scripts/host.py --sudo 42 id -u` for UID 0. Permission to run one command as root does not imply unrestricted sudo. Full unattended administration requires an authorized root key or a sudo policy permitting all required commands without a prompt. An administrator can review and grant the intended scope with `visudo` from a trusted console if explicitly requested. Preserve a second way in and verify the new session before retiring old access.

A helper or Markdown rule cannot limit an agent which can read the credentials or invoke SSH itself. Use trusted runners for full access. For less trusted agents, isolate credentials and enforce permissions in the account, sudo policy or a separate service. To revoke access, remove the specific public key and any dedicated sudo grant through a separate admin session, then check that the old login no longer works. Revoke the SCP grant separately.
