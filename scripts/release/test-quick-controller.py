#!/usr/bin/env python3
"""Verify Quickstart deployment settings and the local HTTPS connection."""
import argparse
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import fcntl
import hashlib
import importlib.util
import io
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("quick_controller", Path(__file__).with_name("quick-controller.py"))
quick_controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quick_controller)


@unittest.skipUnless(shutil.which("openssl"), "openssl is required for the temporary TLS certificate")
class QuickControllerTest(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory(prefix="quick-controller-test-")
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)
        self.cert = self.root / "web cert.pem"
        self.key = self.root / "web key.pem"
        (self.root / "meshstrata-node.tar.gz").touch()
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-nodes", "-days", "1", "-subj", "/CN=controller.invalid",
            "-addext", "subjectAltName=DNS:controller.invalid",
            "-out", self.cert, "-keyout", self.key,
        ], check=True, capture_output=True)

    def prepare(self, mode, **overrides):
        directory = self.root / "controller-data"
        args = argparse.Namespace(
            host="controller.invalid",
            control_host="nodes.invalid",
            canary="198.51.100.25:80",
            setup_ip=None,
            setup_port=None,
            tls_cert=self.cert,
            tls_key=self.key,
            web_ca=self.cert,
            mode=mode,
            listen_ip=ipaddress.ip_address("0.0.0.0"),
            https_port=8443,
            control_port=8444,
        )
        vars(args).update(overrides)

        def run(command, **kwargs):
            if command[1] == "prepare-local":
                (directory / "keys").mkdir()

        with patch.object(quick_controller, "DELIVERY", self.root), patch.object(quick_controller.subprocess, "run", side_effect=run):
            config = quick_controller.prepare(args, directory, directory / "controller.json")
        return directory, config

    def test_nginx_uses_public_origin_and_separate_control_listener(self):
        directory, config = self.prepare("nginx", listen_ip=ipaddress.ip_address("192.0.2.2"))
        secure = config["secure"]
        self.assertEqual(config["listen_address"], "127.0.0.1:8443")
        self.assertEqual(secure["public_origin"], "https://controller.invalid")
        self.assertEqual(secure["allowed_origins"], [secure["public_origin"]])
        self.assertEqual(secure["control_listen_address"], "192.0.2.2:8444")
        self.assertEqual(secure["controller_url"], "https://nodes.invalid:8444")
        self.assertNotIn("setup_listen_address", secure)
        self.assertEqual(secure["egress_probes"], ["198.51.100.25:80"])
        self.assertIs(secure["bootstrap_loopback"], True)
        self.assertTrue((directory / "controller.json").exists())
        self.assertFalse((directory / "controller.json.pending").exists())
        site = (directory / quick_controller.NGINX_CONFIG).read_text(encoding="utf-8")
        self.assertIn("listen 443 ssl;", site)
        self.assertIn("proxy_pass https://127.0.0.1:8443;", site)
        self.assertIn("proxy_set_header Host controller.invalid;", site)
        self.assertIn("proxy_ssl_name controller.invalid;", site)
        self.assertIn("proxy_ssl_verify on;", site)
        self.assertIn("access_log off;", site)
        self.assertIn(f'ssl_certificate "{self.cert}";', site)
        self.assertNotIn("8444", site)

    def test_direct_mode_keeps_custom_public_listener_and_origin(self):
        directory, config = self.prepare("direct", host="203.0.113.10", control_host=None, https_port=9443)
        self.assertEqual(config["listen_address"], "0.0.0.0:9443")
        secure = config["secure"]
        self.assertEqual(secure["public_origin"], "https://203.0.113.10:9443")
        self.assertEqual(secure["controller_url"], "https://203.0.113.10:8444")
        self.assertNotIn("bootstrap_loopback", secure)
        self.assertFalse((directory / quick_controller.NGINX_CONFIG).exists())

    def test_nginx_rejects_reserved_port_and_ip_hostname(self):
        with self.assertRaises(argparse.ArgumentTypeError):
            quick_controller.nginx_hostname("203.0.113.10")
        with self.assertRaisesRegex(ValueError, "Nginx uses public port 443"):
            self.prepare("nginx", https_port=443)
        self.assertFalse((self.root / "controller-data").exists())

    def test_wizard_defaults_to_nginx_without_canary_prompt(self):
        answers = [
            "", str(self.root / "controller-data"), "203.0.113.10", "controller.invalid",
            "", str(self.cert), str(self.key), "", "",
        ]
        options = argparse.Namespace(canary=None, setup_ip=None, setup_port=None)
        errors = io.StringIO()
        with ExitStack() as stack:
            stack.enter_context(patch.object(quick_controller.sys.stdin, "isatty", return_value=True))
            stack.enter_context(patch("builtins.input", side_effect=answers))
            stack.enter_context(patch.object(quick_controller.getpass, "getpass", return_value="example-test-password"))
            stack.enter_context(redirect_stdout(io.StringIO()))
            stack.enter_context(redirect_stderr(errors))
            credentials = quick_controller.wizard(options)
        self.assertEqual(options.mode, "nginx")
        self.assertEqual(options.host, "controller.invalid")
        self.assertEqual(options.control_host, options.host)
        self.assertIsNone(options.canary)
        self.assertIn(b'"username": "admin"', credentials)
        self.assertIn("use a DNS hostname", errors.getvalue())

    def test_builtin_resolves_control_host_and_reuses_bind_address(self):
        record = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("198.51.100.5", 0))
        with patch.object(socket, "getaddrinfo", return_value=[record, record]) as lookup:
            _, config = self.prepare("nginx", canary=None, listen_ip=ipaddress.ip_address("192.0.2.1"))
        lookup.assert_called_once_with("nodes.invalid", None, socket.AF_INET, socket.SOCK_STREAM)
        self.assertEqual(config["secure"]["setup_listen_address"], "192.0.2.1:8445")
        self.assertEqual(config["secure"]["egress_probes"], ["198.51.100.5:8445"])
        self.assertNotIn("enable_udp_probe", config["secure"])

    def test_builtin_udp_probe_is_opt_in(self):
        _, config = self.prepare("nginx", canary=None, setup_ip="198.51.100.6", udp_probe=True)
        self.assertIs(config["secure"]["enable_udp_probe"], True)

    def test_builtin_override_and_listener_conflicts(self):
        for conflict in (443, 8443, 8444):
            with self.assertRaisesRegex(ValueError, "separate TCP port"):
                self.prepare("nginx", canary=None, setup_port=conflict)
        _, config = self.prepare("nginx", canary=None, setup_ip="198.51.100.6", setup_port=17445)
        self.assertEqual(config["secure"]["setup_listen_address"], "0.0.0.0:17445")
        self.assertEqual(config["secure"]["egress_probes"], ["198.51.100.6:17445"])

    def test_frozen_b16_requires_external_canary(self):
        with patch.object(quick_controller, "B16_NODE_SHA256", hashlib.sha256(b"").hexdigest()):
            with self.assertRaisesRegex(ValueError, "--canary"):
                self.prepare("nginx", canary=None, setup_ip="192.0.2.2")
            self.assertFalse((self.root / "controller-data").exists())
            _, config = self.prepare("nginx", canary="192.0.2.2:8445")
            self.assertNotIn("setup_listen_address", config["secure"])

    def test_builtin_multiple_or_missing_ipv4(self):
        records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0)) for ip in ("192.0.2.1", "192.0.2.2")]
        with patch.object(socket, "getaddrinfo", return_value=records):
            with patch.object(quick_controller.sys.stdin, "isatty", return_value=False):
                with self.assertRaisesRegex(ValueError, "--setup-ip"):
                    quick_controller.resolve_setup_ip("nodes.invalid")
            with patch.object(quick_controller.sys.stdin, "isatty", return_value=True), redirect_stdout(io.StringIO()):
                with patch("builtins.input", return_value="192.0.2.2"):
                    self.assertEqual(quick_controller.resolve_setup_ip("nodes.invalid"), "192.0.2.2")
        with patch.object(socket, "getaddrinfo", side_effect=socket.gaierror()):
            with patch.object(quick_controller.sys.stdin, "isatty", return_value=True), redirect_stdout(io.StringIO()):
                with patch("builtins.input", return_value="192.0.2.3"):
                    self.assertEqual(quick_controller.resolve_setup_ip("nodes.invalid"), "192.0.2.3")

    def stopped_install(self, probes):
        directory, config = self.prepare("nginx", control_host="192.0.2.1")
        config["secure"]["egress_probes"] = probes
        current = directory / "controller.json"
        current.write_text(json.dumps(config))
        current.chmod(0o600)
        state = directory / "state"
        state.mkdir(mode=0o700)
        (state / "process.lock").touch(mode=0o600)
        return current, directory / "controller.json.before-defaults"

    def run_upgrade(self, config, *extra):
        argv = ["quick-controller.py", "enable-defaults", "--directory", str(config.parent), *extra]
        mask = os.umask(0o077)
        try:
            with patch.object(quick_controller, "DELIVERY", self.root), patch.object(quick_controller.sys, "argv", argv), redirect_stdout(io.StringIO()):
                quick_controller.main()
        finally:
            os.umask(mask)

    def test_upgrade_preserves_existing_probes_and_private_backup(self):
        cfg, backup = self.stopped_install(["198.51.100.4:80", "192.0.2.1:8445", "198.51.100.4:80"])
        before = cfg.read_bytes()
        with patch.object(quick_controller.subprocess, "run") as run:
            self.run_upgrade(cfg)
        self.assertEqual(run.call_args.args[0][1], "check-config")
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.assertEqual(cfg.stat().st_mode & 0o777, 0o600)
        expected = json.loads(before)
        expected["secure"]["egress_probes"] = ["192.0.2.1:8445", "198.51.100.4:80"]
        expected["secure"]["setup_listen_address"] = "0.0.0.0:8445"
        self.assertEqual(json.loads(cfg.read_bytes()), expected)
        with self.assertRaisesRegex(ValueError, "already enabled"):
            self.run_upgrade(cfg)
        self.assertEqual(backup.read_bytes(), before)

    def test_upgrade_does_not_touch_config_if_busy_invalid_or_backup_exists(self):
        cfg, backup = self.stopped_install(["198.51.100.4:80"])
        before = cfg.read_bytes()
        with (cfg.parent / "state" / "process.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "Stop the Controller"):
                self.run_upgrade(cfg)
        with patch.object(quick_controller.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "check-config")):
            with self.assertRaises(subprocess.CalledProcessError):
                self.run_upgrade(cfg)
        self.assertEqual(cfg.read_bytes(), before)
        self.assertFalse(backup.exists())
        backup.write_text("previous backup")
        with patch.object(quick_controller.subprocess, "run"), self.assertRaises(FileExistsError):
            self.run_upgrade(cfg)
        self.assertEqual(backup.read_text(), "previous backup")
        self.assertEqual(cfg.read_bytes(), before)

    def test_upgrade_keeps_all_probes_when_full(self):
        cfg, backup = self.stopped_install([f"198.51.100.4:{i}" for i in range(1, 9)])
        before = cfg.read_bytes()
        with self.assertRaisesRegex(ValueError, "eight probe addresses"):
            self.run_upgrade(cfg)
        self.assertEqual(cfg.read_bytes(), before)
        self.assertFalse(backup.exists())

    def test_loopback_readiness_preserves_tls_identity_and_http_host(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers["Host"]))
                self.send_response_only(200)
                self.end_headers()

        server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_tls.minimum_version = ssl.TLSVersion.TLSv1_3
        server_tls.load_cert_chain(self.cert, self.key)
        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.socket = server_tls.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                address = f"127.0.0.1:{server.server_port}"
                tls = ssl.create_default_context(cafile=str(self.cert))
                tls.minimum_version = ssl.TLSVersion.TLSv1_3
                self.assertTrue(quick_controller.loopback_ready(tls, "https://controller.invalid", address))
                self.assertEqual(requests, [("/readyz", "controller.invalid")])
                with self.assertRaises(ssl.SSLCertVerificationError):
                    quick_controller.loopback_ready(tls, "https://wrong.invalid", address)
                with self.assertRaisesRegex(ValueError, "loopback"):
                    quick_controller.loopback_ready(tls, "https://controller.invalid", "192.0.2.2:8443")
            finally:
                server.shutdown()
                thread.join()

    @unittest.skipUnless(shutil.which("nginx"), "nginx is required for configuration validation")
    def test_nginx_loads_generated_site(self):
        directory, _ = self.prepare("nginx")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        site = directory / quick_controller.NGINX_CONFIG
        site.write_text(site.read_text(encoding="utf-8").replace("listen 443 ssl;", f"listen 127.0.0.1:{port} ssl;"), encoding="utf-8")
        config = self.root / "nginx.conf"
        config.write_text(
            f'pid "{self.root / "nginx.pid"}";\n'
            f'error_log "{self.root / "nginx.log"}";\n'
            "events {}\n"
            f'http {{ include "{site}"; }}\n',
            encoding="utf-8",
        )
        subprocess.run(["nginx", "-t", "-p", str(self.root), "-c", str(config)], check=True)


if __name__ == "__main__":
    unittest.main()
