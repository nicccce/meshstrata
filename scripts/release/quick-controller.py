#!/usr/bin/env python3
"""Initialize or start a fresh Linux amd64 Meshstrata Controller."""
import argparse
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.request


DELIVERY = Path(__file__).resolve().parent
CONTROLLER = DELIVERY / "meshstrata-controller"


def hostname(value):
    if len(value) > 253 or any(
        not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in value.split(".")
    ):
        raise argparse.ArgumentTypeError("use a DNS hostname or a numeric IPv4 address")
    return value.lower()


def port(value):
    number = int(value)
    if not 1 <= number <= 65535:
        raise argparse.ArgumentTypeError("port must be in 1-65535")
    return number


def canary_endpoint(value):
    address, separator, service = value.rpartition(":")
    if not separator:
        raise argparse.ArgumentTypeError("use a numeric IP:port; enclose IPv6 in brackets")
    if address.startswith("[") and address.endswith("]"):
        address = address[1:-1]
    try:
        ip = ipaddress.ip_address(address)
    except ValueError as error:
        raise argparse.ArgumentTypeError("canary requires a numeric IP address") from error
    if ip.is_unspecified or ip.is_multicast or "%" in address:
        raise argparse.ArgumentTypeError("canary must be an unscoped unicast address")
    service = port(service)
    return f"[{ip}]:{service}" if ip.version == 6 else f"{ip}:{service}"


def checked_private(path, mode, kind):
    info = path.lstat()
    if not kind(info.st_mode) or stat.S_IMODE(info.st_mode) != mode or info.st_uid != os.geteuid():
        raise ValueError(f"{path} must be owned by the current user with mode {mode:o}")


def write_config(path, config):
    with path.open("x", encoding="utf-8") as output:
        json.dump(config, output, indent=2)
        output.write("\n")


def command(action, config_path):
    return [str(CONTROLLER), action, "-config", str(config_path)]


def prepare(options, directory, config_path):
    default_ca = ssl.get_default_verify_paths().cafile
    if options.web_ca is None and default_ca is None:
        raise ValueError("system CA bundle unavailable; supply --web-ca")
    web_ca = options.web_ca or Path(default_ca)
    for path in (options.tls_cert, options.tls_key, web_ca):
        if not path.is_file():
            raise ValueError(f"missing TLS input {path}")
    if web_ca.stat().st_size > 1 << 20:
        raise ValueError("web CA must be a PEM trust bundle of at most 1 MiB")
    ssl.create_default_context(cafile=str(web_ca)).load_cert_chain(
        options.tls_cert, options.tls_key, password=""
    )
    if options.https_port == options.control_port:
        raise ValueError("HTTPS and control listeners require distinct ports")
    if not (DELIVERY / "meshstrata-node.tar.gz").is_file():
        raise ValueError("meshstrata-node.tar.gz must be beside meshstrata-controller")
    directory.mkdir(mode=0o700)
    keys = directory / "keys"
    host = options.host
    control_host = options.control_host or host
    origin = f"https://{host}"
    if options.https_port != 443:
        origin += f":{options.https_port}"
    bind = f"[{options.listen_ip}]" if options.listen_ip.version == 6 else options.listen_ip
    config = {
        "state_dir": str(directory / "state"),
        "listen_address": f"{bind}:{options.https_port}",
        "log_level": "info",
        "secure": {
            "enable_v2": True,
            "public_origin": origin,
            "egress_probes": [options.canary],
            "tls_cert_file": str(keys / "web-cert.pem"),
            "tls_key_file": str(keys / "web-key.pem"),
            "web_ca_file": str(keys / "web-ca.pem"),
            "allowed_origins": [origin],
            "current_key_id": "quickstart-v1",
            "key_files": {"quickstart-v1": str(keys / "master.key")},
            "bootstrap_file": str(keys / "bootstrap.json"),
            "control_listen_address": f"{bind}:{options.control_port}",
            "controller_url": f"https://{control_host}:{options.control_port}",
            "server_names": sorted({host, control_host}),
        },
    }
    pending = directory / "controller.json.pending"
    write_config(pending, config)
    subprocess.run(command("prepare-local", pending), check=True, stdout=subprocess.DEVNULL)
    for source, name in (
        (options.tls_cert, "web-cert.pem"),
        (options.tls_key, "web-key.pem"),
        (web_ca, "web-ca.pem"),
    ):
        # Replace provisioning's temporary certificates before opening any listener.
        shutil.copyfile(source, keys / name)
    subprocess.run(command("check-config", pending), check=True, stdout=subprocess.DEVNULL)
    pending.rename(config_path)


def administrator(path):
    if path is not None:
        checked_private(path, 0o600, stat.S_ISREG)
        with path.open("rb") as source:
            value = source.read(4097)
    else:
        if not sys.stdin.isatty():
            raise ValueError("use a terminal or supply --admin-file")
        username = input("Administrator username [admin]: ").strip() or "admin"
        password = getpass.getpass("Administrator password (at least 12 bytes): ")
        if password != getpass.getpass("Repeat the password: "):
            raise ValueError("administrator passwords differ")
        value = json.dumps({"username": username, "password": password}).encode()

    if len(value) > 4096:
        raise ValueError("administrator JSON exceeds 4096 bytes")
    try:
        credentials = json.loads(value)
        if (
            isinstance(credentials, dict) and set(credentials) == {"username", "password"}
            and isinstance(credentials["username"], str)
            and re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}", credentials["username"])
            and isinstance(credentials["password"], str)
            and 12 <= len(credentials["password"].encode()) <= 1024
        ):
            return value
    except (ValueError, UnicodeError):
        pass
    raise ValueError("administrator requires a 1-64 character username (letters, digits, '.', '_', '-') and a 12-1024 byte password")


def initialize(config_path, credentials):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    secure = config["secure"]
    origin = secure["public_origin"]
    tls = ssl.create_default_context(cafile=secure["web_ca_file"])
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=tls)
    )
    with subprocess.Popen(command("run", config_path), stdin=subprocess.DEVNULL) as server:
        try:
            deadline = time.monotonic() + 25
            last_error = "readiness endpoint unavailable"
            while server.poll() is None and time.monotonic() < deadline:
                try:
                    with opener.open(origin + "/readyz", timeout=1) as response:
                        if response.geturl() == origin + "/readyz" and response.status == 200:
                            break
                except OSError as error:
                    last_error = str(error)
                time.sleep(0.25)
            else:
                if server.poll() is not None:
                    raise ValueError(f"Controller exited during startup; check logs in {config['state_dir']}")
                raise ValueError(f"Controller not ready through verified HTTPS at {origin} ({last_error})")
            subprocess.run(command("initialize-admin", config_path), check=True, input=credentials)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="action", required=True)
    init = subcommands.add_parser("init", help="configure TLS and initialize the first administrator")
    retry = subcommands.add_parser("initialize-admin", help="retry first admin setup with the Controller stopped")
    start = subcommands.add_parser("start", help="run the installed Controller in the foreground")
    for subcommand in (init, retry, start):
        subcommand.add_argument("--directory", required=True, type=Path, help="private Controller installation directory")
    for subcommand in (init, retry):
        subcommand.add_argument("--admin-file", type=Path, help="private mode-0600 JSON with username and password")
    init.add_argument("--host", required=True, type=hostname, help="public HTTPS hostname covered by the certificate")
    init.add_argument("--control-host", type=hostname, help="agent hostname, defaults to --host")
    init.add_argument("--listen-ip", type=ipaddress.ip_address, default="0.0.0.0")
    init.add_argument("--https-port", type=port, default=8443)
    init.add_argument("--control-port", type=port, default=8444)
    init.add_argument("--canary", required=True, type=canary_endpoint, help="approved reachable numeric IP:port")
    init.add_argument("--tls-cert", required=True, type=Path, help="HTTPS certificate with intermediate chain")
    init.add_argument("--tls-key", required=True, type=Path, help="HTTPS private key in PEM format")
    init.add_argument("--web-ca", type=Path, help="custom CA PEM; defaults to the system CA bundle")
    options = parser.parse_args()

    os.umask(0o077)
    directory = options.directory.absolute()
    config_path = directory / "controller.json"
    if options.action == "init":
        if os.path.lexists(directory):
            raise ValueError("--directory must be new; use start for an existing installation")
        # Collect the password before generating the time-limited bootstrap proof.
        credentials = administrator(options.admin_file)
        prepare(options, directory, config_path)
        initialize(config_path, credentials)
        print("Administrator initialized. Run start with this same --directory.")
        return

    checked_private(directory, 0o700, stat.S_ISDIR)
    checked_private(config_path, 0o600, stat.S_ISREG)
    if options.action == "initialize-admin":
        initialize(config_path, administrator(options.admin_file))
        print("Administrator initialized. Run start with this same --directory.")
        return
    os.execv(CONTROLLER, command("run", config_path))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Controller setup failed: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
