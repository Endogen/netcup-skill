#!/usr/bin/env python3
"""Run a command via OpenSSH after matching the address to one Netcup server."""
import argparse
import ipaddress
import json
import re
import shlex
import subprocess
import sys


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--config", help="trusted SSH config file for ssh -F")
    parser.add_argument("--host", help="SSH alias with a literal HostName (default netcup-ID)")
    parser.add_argument("--sudo", action="store_true", help="run via noninteractive sudo")
    parser.add_argument("id", type=int, help="numeric SCP server ID")
    parser.add_argument("program", help="remote executable, e.g. id or sh")
    parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.id < 1:
        parser.error("expected a positive server ID")
    if args.host is None:
        args.host = f"netcup-{args.id}"
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]*", args.host):
        parser.error("invalid SSH alias")
    return args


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


def run(args):
    ssh = ["ssh", "-T", "-a", "-x", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
           "-o", "StrictHostKeyChecking=yes", "-o", "VerifyHostKeyDNS=no", "-o", "ClearAllForwardings=yes",
           "-o", "ControlPath=none", "-o", "UpdateHostKeys=no", "-o", "PermitLocalCommand=no"]
    if args.config:
        ssh.extend(["-F", args.config])
    ip = checked_ip(args, ssh)
    command = ["sudo", "-n", "--"] if args.sudo else []
    command.extend([args.program, *args.args])
    return subprocess.run([*ssh, "-o", f"Hostname={ip}", args.host, shlex.join(command)]).returncode


def main(argv=None):
    args = parse_args(argv)
    try:
        return run(args)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Netcup SSH failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
