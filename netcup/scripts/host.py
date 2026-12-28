#!/usr/bin/env python3
"""Run a command on the enrolled Linux host or via verified Netcup SSH."""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys

LOCAL_FILE = Path.home() / ".config/netcup-skill/local.json"
LOCAL_ONLY = Path(__file__).resolve().with_name("local-only")
MACHINE_ID = Path("/etc/machine-id")


def server_id(value):
    number = int(value)
    if number < 1:
        raise ValueError("expected a positive server ID")
    return number


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--mode", action="store_true", help="show detected routing as JSON and exit")
    action.add_argument("--bind-local", type=server_id, metavar="ID",
                        help="enroll this verified Linux server once for the current user")
    parser.add_argument("--config", help="trusted SSH config file for ssh -F")
    parser.add_argument("--host", help="SSH alias with a literal HostName (default netcup-ID)")
    parser.add_argument("--sudo", action="store_true", help="run via noninteractive sudo")
    parser.add_argument("id", type=server_id, nargs="?", help="numeric SCP server ID")
    parser.add_argument("program", nargs="?", help="executable, e.g. id or sh")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.mode or args.bind_local:
        if any((args.id, args.config, args.host, args.sudo)):
            parser.error("use --mode or --bind-local ID alone")
    elif not args.program:
        parser.error("expected ID PROGRAM [ARG ...]")
    if args.host is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]*", args.host):
        parser.error("invalid SSH alias")
    return args


def binding(number):
    raw = MACHINE_ID.read_bytes().strip()
    if not re.fullmatch(b"[a-f0-9]{32}", raw) or not int(raw, 16):
        raise ValueError("invalid Linux machine ID")
    # Keep the machine ID private and bind the digest to this specific server ID.
    digest = hashlib.blake2s(raw + str(number).encode(), person=b"netcup").hexdigest()
    return {"id": number, "hostname": socket.gethostname(), "machine": digest}


def local_target():
    try:
        LOCAL_FILE.parent.stat()
    except FileNotFoundError:
        if LOCAL_ONLY.exists():
            raise ValueError("this guest requires a local enrollment for the current account")
        return None
    record = json.loads(LOCAL_FILE.read_text())
    number = server_id(record["id"])
    if record != binding(number):
        raise ValueError("local enrollment does not match this host, refusing to run")
    return {"mode": "local", "id": number, "hostname": record["hostname"]}


def enroll(number):
    record = binding(number)
    LOCAL_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with LOCAL_FILE.open("x") as stream:
            json.dump(record, stream)
    except FileExistsError:
        if local_target()["id"] != number:
            raise ValueError("a different server is already enrolled")


def output(command):
    return subprocess.run(command, stdout=subprocess.PIPE, text=True, check=True).stdout


def address_matches(ip, server):
    if ip.version == 4:
        return any(ip == ipaddress.IPv4Address(row["ip"]) for row in server.get("ipv4Addresses", []))
    for row in server.get("ipv6Addresses", []):
        network = ipaddress.IPv6Network((row["networkPrefix"], row["networkPrefixLength"]))
        if ip in network and network.prefixlen:
            return True
    return False


def checked_ip(args, ssh):
    server = json.loads(output(["ncscp", "server", "show", str(args.id), "--json"]))
    if server["id"] != args.id or server.get("rescueSystemActive"):
        raise ValueError("unexpected server ID or rescue system active")
    settings = output([*ssh, "-G", args.host])
    value = next((line.split(" ", 1)[1] for line in settings.splitlines() if line.startswith("hostname ")), "")
    try:
        ip = ipaddress.ip_address(value)
    except ValueError as error:
        raise ValueError(f"set HostName to the assigned IP for {args.host} or use --host ALIAS") from error
    if not address_matches(ip, server):
        raise ValueError("SSH address does not match this server's assigned addresses")
    return ip


def via_ssh(args, command):
    args.host = args.host or f"netcup-{args.id}"
    ssh = ["ssh", "-T", "-a", "-x", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
           "-o", "StrictHostKeyChecking=yes", "-o", "VerifyHostKeyDNS=no", "-o", "ClearAllForwardings=yes",
           "-o", "ControlPath=none", "-o", "UpdateHostKeys=no", "-o", "PermitLocalCommand=no"]
    if args.config:
        ssh.extend(["-F", args.config])
    ip = checked_ip(args, ssh)
    return [*ssh, "-o", f"Hostname={ip}", args.host, shlex.join(command)]


def command_for(args, target):
    command = ["sudo", "-n", "--"] if args.sudo else []
    command.extend([args.program, *args.args])
    if target is None:
        return via_ssh(args, command)
    if target["id"] != args.id or args.host or args.config is not None:
        raise ValueError("local mode permits only the enrolled server and no SSH options")
    return command


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.bind_local:
            enroll(args.bind_local)
        target = local_target()
        if args.mode or args.bind_local:
            print(json.dumps(target or {"mode": "remote"}))
            return 0
        return subprocess.run(command_for(args, target)).returncode
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Netcup command failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
