#!/usr/bin/env python3
"""Initialize or manage a Linux amd64 Meshstrata Controller."""
import argparse
import fcntl
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
import urllib.request


DELIVERY = Path(__file__).resolve().parent
CONTROLLER = DELIVERY / "meshstrata-controller"
NGINX_CONFIG = "meshstrata-nginx.conf"
DEFAULT_HTTPS_PORT = 8443
DEFAULT_CONTROL_PORT = 8444
DEFAULT_SETUP_PORT = 8445
B16_NODE_SHA256 = "9728b088f66cd7730d512dae4e73b0c3704c6a3d933cc607cfaa8e89f379c337"


def hostname(value):
    if len(value) > 253 or any(
        not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
        for label in value.split(".")
    ):
        raise argparse.ArgumentTypeError("use a DNS hostname or a numeric IPv4 address")
    return value.lower()


def port(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be in 1-65535") from error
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


def setup_ipv4(value):
    ip = ipaddress.IPv4Address(value)
    if ip.is_unspecified or ip.is_multicast or int(ip) == 0xffffffff:
        raise ValueError("Use the Controller IPv4 address reachable by nodes")
    return str(ip)


def resolve_setup_ip(host):
    try:
        return setup_ipv4(host)
    except ValueError:
        pass
    try:
        results = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except socket.gaierror:
        results = []
    addresses = []
    for result in results:
        try:
            address = setup_ipv4(result[4][0])
        except ValueError:
            continue
        if address not in addresses and not ipaddress.IPv4Address(address).is_loopback:
            addresses.append(address)
    if len(addresses) == 1:
        return addresses[0]
    reason = f"{host} resolves to {', '.join(addresses)}" if addresses else f"No usable IPv4 address found for {host}"
    if not sys.stdin.isatty():
        raise ValueError(f"{reason}. Supply --setup-ip with the Controller IPv4 address reachable by nodes.")
    print(reason)
    return prompt("Controller IPv4 reachable by nodes", setup_ipv4, addresses[0] if addresses else None)


def configure_setup(config, options):
    # The frozen B16 Agent uses unmarked echo requests.
    digest = hashlib.sha256()
    with (DELIVERY / "meshstrata-node.tar.gz").open("rb") as archive:
        for block in iter(lambda: archive.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() == B16_NODE_SHA256:
        raise ValueError("B16 nodes require an external --canary. Use a newer signed Quickstart package for built-in checks.")
    secure = config["secure"]
    control = urlsplit("//" + secure["control_listen_address"])
    origin = urlsplit(secure["public_origin"])
    web = urlsplit("//" + config["listen_address"])
    service = options.setup_port or DEFAULT_SETUP_PORT
    if service in (control.port, web.port, origin.port or 443):
        raise ValueError("The built-in node check requires a separate TCP port. Choose --setup-port.")
    if ipaddress.ip_address(control.hostname).version != 4:
        raise ValueError("The built-in node check requires an IPv4 listener. Use --listen-ip or an external --canary.")
    host = urlsplit(secure["controller_url"]).hostname
    address = options.setup_ip or resolve_setup_ip(host)
    endpoint = f"{address}:{service}"
    probes = list(dict.fromkeys([endpoint, *secure.get("egress_probes", [])]))
    if len(probes) > 8:
        raise ValueError("At most eight probe addresses are supported. Free one slot before enabling defaults.")
    secure["setup_listen_address"] = f"{control.hostname}:{service}"
    if getattr(options, "udp_probe", False):
        secure["enable_udp_probe"] = True
    secure["egress_probes"] = probes


def describe_setup(secure):
    if secure.get("setup_listen_address"):
        protocols = "TCP and UDP" if secure.get("enable_udp_probe") else "TCP"
        print(f"Built-in node checks use {secure['egress_probes'][0]}. Allow {protocols} access from your nodes only.")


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


def enable_defaults(config_path, options):
    directory = config_path.parent
    original = config_path.read_bytes()
    config = json.loads(original)
    secure = config.get("secure")
    if not secure or not secure.get("enable_v2"):
        raise ValueError("A Quickstart Controller with node setup enabled is required.")
    if secure.get("setup_listen_address"):
        raise ValueError("Built-in node checks are already enabled.")
    configure_setup(config, options)
    # Take the same process lock as Controller before changing the live configuration.
    state = Path(config["state_dir"])
    checked_private(state, 0o700, stat.S_ISDIR)
    lock = state / "process.lock"
    checked_private(lock, 0o600, stat.S_ISREG)
    with lock.open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise ValueError("Stop the Controller before enabling defaults.") from error
        with tempfile.TemporaryDirectory(dir=directory) as temp:
            pending = Path(temp) / "controller.json"
            write_config(pending, config)
            subprocess.run(command("check-config", pending), check=True, stdout=subprocess.DEVNULL)
            if config_path.read_bytes() != original:
                raise ValueError("Controller configuration changed. Retry with the current configuration.")
            backup = directory / "controller.json.before-defaults"
            # Never overwrite an existing backup, even after an interrupted upgrade.
            os.link(config_path, backup)
            os.replace(pending, config_path)
    print(f"Previous configuration saved to {backup}.")
    describe_setup(secure)
    print(f"Start Controller with {shlex.quote(str(Path(__file__).absolute()))} start --directory {shlex.quote(str(directory))}")


def nginx_hostname(value):
    host = hostname(value)
    if "." not in host or all(label.isdigit() for label in host.split(".")):
        raise argparse.ArgumentTypeError("use a DNS hostname covered by the TLS certificate")
    return host


def nginx_path(path):
    value = str(path.absolute())
    if any(character in value for character in "$\r\n\0"):
        raise ValueError(f"TLS path cannot be used in Nginx configuration: {path}")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def nginx_config(options, web_ca):
    host = options.host
    return f"""# Include this file from the Nginx http context.
server {{
    listen 443 ssl;
    server_name {host};
    ssl_certificate {nginx_path(options.tls_cert)};
    ssl_certificate_key {nginx_path(options.tls_key)};
    ssl_protocols TLSv1.2 TLSv1.3;
    access_log off;

    if ($host != {host}) {{ return 421; }}

    location / {{
        proxy_pass https://127.0.0.1:{options.https_port};
        proxy_http_version 1.1;
        proxy_set_header Host {host};
        proxy_set_header Connection "";
        proxy_set_header Forwarded "";
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Host {host};
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-Port 443;
        proxy_ssl_server_name on;
        proxy_ssl_name {host};
        proxy_ssl_protocols TLSv1.3;
        proxy_ssl_verify on;
        proxy_ssl_verify_depth 4;
        proxy_ssl_trusted_certificate {nginx_path(web_ca)};
        proxy_cache off;
        proxy_buffering off;
    }}
}}
"""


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
    proxied = options.mode == "nginx"
    if proxied and 443 in (options.https_port, options.control_port):
        raise ValueError("Nginx uses public port 443; choose different HTTPS upstream and control ports")
    proxy_config = nginx_config(options, web_ca) if proxied else None
    if not (DELIVERY / "meshstrata-node.tar.gz").is_file():
        raise ValueError("meshstrata-node.tar.gz must be beside meshstrata-controller")
    keys = directory / "keys"
    host = options.host
    control_host = options.control_host or host
    origin = f"https://{host}"
    if not proxied and options.https_port != 443:
        origin += f":{options.https_port}"
    bind = f"[{options.listen_ip}]" if options.listen_ip.version == 6 else options.listen_ip
    web_bind = "127.0.0.1" if proxied else bind
    config = {
        "state_dir": str(directory / "state"),
        "listen_address": f"{web_bind}:{options.https_port}",
        "log_level": "info",
        "secure": {
            "enable_v2": True,
            "public_origin": origin,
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
    if proxied:
        config["secure"]["bootstrap_loopback"] = True
    if options.canary:
        config["secure"]["egress_probes"] = [options.canary]
    else:
        configure_setup(config, options)
    directory.mkdir(mode=0o700)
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
    if proxy_config is not None:
        with (directory / NGINX_CONFIG).open("x", encoding="utf-8") as output:
            output.write(proxy_config)
    pending.rename(config_path)
    return config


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


def loopback_ready(tls, origin, listen_address):
    listener = urlsplit("//" + listen_address)
    if listener.port is None or not ipaddress.ip_address(listener.hostname).is_loopback:
        raise ValueError("local administrator setup requires a numeric loopback listener")
    public = urlsplit(origin)
    with socket.create_connection((listener.hostname, listener.port), timeout=1) as connection:
        with tls.wrap_socket(connection, server_hostname=public.hostname) as upstream:
            request = http.client.HTTPConnection(public.netloc)
            request.sock = upstream
            request.request("GET", "/readyz", headers={"Host": public.netloc, "Connection": "close"})
            with request.getresponse() as response:
                return response.status == 200


def initialize(config_path, config, credentials):
    secure = config["secure"]
    origin = secure["public_origin"]
    tls = ssl.create_default_context(cafile=secure["web_ca_file"])
    tls.minimum_version = ssl.TLSVersion.TLSv1_3
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=tls)
    )
    bootstrap_loopback = secure.get("bootstrap_loopback", False)
    endpoint = f"{config['listen_address']} for {origin}" if bootstrap_loopback else origin
    print(f"Waiting for Controller over verified HTTPS at {endpoint}.", flush=True)
    with subprocess.Popen(command("run", config_path), stdin=subprocess.DEVNULL) as server:
        try:
            deadline = time.monotonic() + 25
            last_error = "readiness endpoint unavailable"
            while server.poll() is None and time.monotonic() < deadline:
                try:
                    if bootstrap_loopback:
                        if loopback_ready(tls, origin, config["listen_address"]):
                            break
                    else:
                        with opener.open(origin + "/readyz", timeout=1) as response:
                            if response.geturl() == origin + "/readyz" and response.status == 200:
                                break
                except (OSError, http.client.HTTPException) as error:
                    last_error = str(error)
                time.sleep(0.25)
            else:
                if server.poll() is not None:
                    raise ValueError(f"Controller exited during startup; check logs in {config['state_dir']}")
                raise ValueError(f"Controller not ready through verified HTTPS at {endpoint} ({last_error})")
            subprocess.run(command("initialize-admin", config_path), check=True, input=credentials)
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def prompt(label, parse, default=None):
    suffix = f" [{default}]" if default is not None else ""
    while True:
        value = input(label + suffix + ": ").strip() or default
        if value is None:
            print("A value is required.", file=sys.stderr)
            continue
        try:
            return parse(value)
        except (argparse.ArgumentTypeError, OSError, ValueError) as error:
            print(error, file=sys.stderr)


def new_directory(value):
    path = Path(value).expanduser()
    if os.path.lexists(path) or not path.parent.is_dir():
        raise ValueError("Choose a new directory below an existing parent directory.")
    return path


def existing_file(value):
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"File not found: {path}")
    return path


def deployment_mode(value):
    mode = value.lower()
    if mode not in {"nginx", "direct"}:
        raise ValueError("Enter nginx or direct.")
    return mode


def wizard(options):
    if not sys.stdin.isatty():
        raise ValueError("setup requires a terminal; use init for scripted installation")
    print("Meshstrata Controller setup")
    print("The recommended nginx mode serves the browser, subscriptions and node downloads through Nginx on HTTPS 443.")
    print("The Controller web listener uses HTTPS 8443 on this host's loopback interface.")
    print("In direct mode the Controller serves web HTTPS on public port 8443.")
    print("Both modes use port 8444 for direct node control. mTLS authenticates the node and Controller.")
    options.mode = prompt("Web HTTPS mode", deployment_mode, "nginx")
    options.directory = prompt("Controller data directory", new_directory, str(Path.cwd() / "controller-data"))
    if options.mode == "nginx":
        options.host = prompt("Public DNS hostname", nginx_hostname)
    else:
        options.host = prompt("Public DNS hostname or IPv4 address", hostname)
    options.control_host = prompt("DNS hostname or IPv4 address that nodes use for control", hostname, options.host)
    print("Use the public site's PEM certificate with intermediates and its unencrypted PEM private key.")
    options.tls_cert = prompt("TLS certificate chain file", existing_file)
    options.tls_key = prompt("TLS private key file", existing_file)
    options.web_ca = prompt(
        "Web CA trust bundle file (use system for the system CA bundle)",
        lambda value: None if value == "system" else existing_file(value),
        "system",
    )
    options.listen_ip = ipaddress.IPv4Address("0.0.0.0")
    options.https_port = DEFAULT_HTTPS_PORT
    options.control_port = DEFAULT_CONTROL_PORT
    while True:
        try:
            return administrator(None)
        except ValueError as error:
            print(error, file=sys.stderr)


def installed(directory, config):
    secure = config["secure"]
    print("Administrator initialized.")
    describe_setup(secure)
    if secure.get("bootstrap_loopback"):
        source = shlex.quote(str(directory / NGINX_CONFIG))
        print("Install this site in a directory included by Nginx's http configuration.")
        print(f"  sudo install -m 0644 {source} /etc/nginx/conf.d/meshstrata.conf")
        print("  sudo nginx -t")
        print("  sudo systemctl enable --now nginx")
        print("  sudo systemctl reload nginx")
    executable = shlex.quote(str(Path(__file__).absolute()))
    print("Start Controller in the foreground.")
    print(f"  {executable} start --directory {shlex.quote(str(directory))}")
    print(f"Open {secure['public_origin']} for management and subscriptions.")
    print(f"Nodes connect directly to {secure['controller_url']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="action", required=True)
    setup = subcommands.add_parser("setup", help="interactive first-time setup (Nginx recommended)")
    init = subcommands.add_parser("init", help="configure TLS and initialize the first administrator")
    retry = subcommands.add_parser("initialize-admin", help="retry first admin setup with the Controller stopped")
    start = subcommands.add_parser("start", help="run the installed Controller in the foreground")
    upgrade = subcommands.add_parser("enable-defaults", help="enable built-in node checks on a stopped Quickstart installation")
    for subcommand in (init, retry, start, upgrade):
        subcommand.add_argument("--directory", required=True, type=Path, help="private Controller installation directory")
    for subcommand in (setup, init, upgrade):
        subcommand.add_argument("--setup-ip", type=setup_ipv4, help="Controller IPv4 reachable by nodes (default: resolve the control hostname)")
        subcommand.add_argument("--setup-port", type=port, help="built-in node check TCP port (default 8445)")
        subcommand.add_argument("--udp-probe", action="store_true", help="also answer UDP forwarding probes on the built-in check port")
    for subcommand in (setup, init):
        subcommand.add_argument("--canary", type=canary_endpoint, help="use an external TCP echo IP:port instead of built-in checks")
    for subcommand in (init, retry):
        subcommand.add_argument("--admin-file", type=Path, help="private mode-0600 JSON with username and password")
    init.add_argument("--mode", choices=("direct", "nginx"), default="direct", help="direct web HTTPS (default) or Nginx on 443 with a loopback HTTPS upstream")
    init.add_argument("--host", required=True, type=hostname, help="public HTTPS hostname covered by the certificate; DNS name required in Nginx mode")
    init.add_argument("--control-host", type=hostname, help="agent hostname, defaults to --host")
    init.add_argument("--listen-ip", type=ipaddress.ip_address, default="0.0.0.0", help="node control bind address, also the web bind address in direct mode")
    init.add_argument("--https-port", type=port, default=DEFAULT_HTTPS_PORT, help="Controller web listener port (default 8443)")
    init.add_argument("--control-port", type=port, default=DEFAULT_CONTROL_PORT, help="direct node control port (default 8444)")
    init.add_argument("--tls-cert", required=True, type=Path, help="HTTPS certificate with intermediate chain")
    init.add_argument("--tls-key", required=True, type=Path, help="HTTPS private key in PEM format")
    init.add_argument("--web-ca", type=Path, help="custom CA PEM; defaults to the system CA bundle")
    arguments = sys.argv[1:]
    options = parser.parse_args(["setup"] if not arguments and sys.stdin.isatty() else arguments)

    os.umask(0o077)
    if options.action in {"setup", "init"} and options.canary and (options.setup_ip or options.setup_port or options.udp_probe):
        parser.error("Choose either an external --canary or built-in --setup-ip / --setup-port / --udp-probe.")
    if options.action == "setup":
        credentials = wizard(options)
    elif options.action == "init" and options.mode == "nginx":
        try:
            options.host = nginx_hostname(options.host)
        except argparse.ArgumentTypeError as error:
            init.error(f"--host: {error}")

    directory = options.directory.absolute()
    config_path = directory / "controller.json"
    if options.action in {"init", "setup"}:
        if os.path.lexists(directory):
            raise ValueError("--directory must be new; use start for an existing installation")
        # Collect the password before generating the time-limited bootstrap proof.
        if options.action == "init":
            credentials = administrator(options.admin_file)
        print(f"Preparing private Controller files in {directory}.", flush=True)
        config = prepare(options, directory, config_path)
        try:
            initialize(config_path, config, credentials)
        except (OSError, ValueError, subprocess.CalledProcessError):
            print("After resolving the error, retry with initialize-admin within 30 minutes of provisioning.", file=sys.stderr)
            raise
        installed(directory, config)
        return

    checked_private(directory, 0o700, stat.S_ISDIR)
    checked_private(config_path, 0o600, stat.S_ISREG)
    if options.action == "enable-defaults":
        enable_defaults(config_path, options)
        return
    if options.action == "initialize-admin":
        config = json.loads(config_path.read_text(encoding="utf-8"))
        initialize(config_path, config, administrator(options.admin_file))
        installed(directory, config)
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
