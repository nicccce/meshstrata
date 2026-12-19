#!/usr/bin/env python3
"""Build a versioned Linux amd64 Quickstart with a signed, pinned node archive."""

import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODULE = "github.com/nicccce/meshstrata"
TARGETS = {name: f"./{name}/cmd" for name in ("controller", "agent", "installer")}
NODE_FILES = (
    "install.sh", "meshstrata-installer", "meshstrata-agent", "meshstrata-controller",
    "mihomo", "meshstrata-node.service", "meshstrata-node.openrc", "manifest.json",
    "source-files.json", "source.tar.gz", "README.md",
)
NODE_INPUTS = {
    "install.sh": "installer/install.sh",
    "meshstrata-node.service": "installer/templates/meshstrata-node.service",
    "meshstrata-node.openrc": "installer/templates/meshstrata-node.openrc",
    "README.md": "installer/README.md",
}
QUICK_INPUTS = {
    "quick-controller.py": "scripts/release/quick-controller.py",
    "README.md": "documents/deployment/QUICKSTART.md",
    "NODE-UNINSTALL.md": "documents/deployment/NODE-UNINSTALL.md",
    "PROTOCOLS-UDP.md": "documents/deployment/PROTOCOLS-UDP.md",
    "examples/traffic-budget.py": "documents/deployment/examples/traffic-budget.py",
}
CORE_LOCK = "scripts/compat/mihomo/version-lock.json"


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def write_sums(folder, names):
    (folder / "SHA256SUMS").write_text("".join(f"{sha(folder / name)}  {name}\n" for name in names),
                                      encoding="utf-8", newline="\n")


def archive(path, folder, names, prefix=""):
    with path.open("wb") as out, gzip.GzipFile(filename="", fileobj=out, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w|") as tar:
            for name in names:
                file = folder / name
                member = tarfile.TarInfo(prefix + name)
                member.size = file.stat().st_size
                member.mode = 0o755 if file.stat().st_mode & stat.S_IXUSR else 0o644
                if prefix == "quickstart/" and name in ("quick-controller.py", "meshstrata-controller"):
                    member.mode = 0o755
                with file.open("rb") as payload:
                    tar.addfile(member, payload)


def snapshot(source, env, quick_inputs):
    names = {
        "go.mod", "go.sum", CORE_LOCK, Path(__file__).relative_to(ROOT).as_posix(),
        *NODE_INPUTS.values(), *quick_inputs.values(),
    }
    packages = subprocess.check_output(
        ["go", "list", "-mod=readonly", "-deps", "-json=Dir,Module,GoFiles,EmbedFiles", *TARGETS.values()],
        cwd=ROOT, env=env, encoding="utf-8",
    )
    decoder = json.JSONDecoder()
    remaining = packages.strip()
    while remaining:
        package, end = decoder.raw_decode(remaining)
        remaining = remaining[end:].lstrip()
        if package.get("Module", {}).get("Path") == MODULE:
            directory = Path(package["Dir"]).relative_to(ROOT)
            names.update((directory / file).as_posix() for field in ("GoFiles", "EmbedFiles") for file in package.get(field, []))
    if "controller/internal/webui/dist/index.html" not in names:
        raise SystemExit("Build the web UI first with make web-build.")
    for name in sorted(names):
        src = ROOT / name
        if not src.is_file() or not src.resolve().is_relative_to(ROOT):
            raise SystemExit(f"Invalid build input: {name}")
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    return {name: sha(source / name) for name in sorted(names)}


def build(target, output, source, env, identity, pins=None):
    flags = ["-s", "-w"]
    for field, value in identity.items():
        flags.extend(("-X", f"{MODULE}/internal/buildinfo.{field}={value}"))
    if pins:
        flags.extend(("-X", f"{MODULE}/controller/internal/controller.nodeReleasePins={pins}"))
    subprocess.run(
        ["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-p", "1",
         "-ldflags", " ".join(flags), "-o", output, TARGETS[target]],
        cwd=source, env=env, check=True,
    )


def sign_node(node, signing_key):
    if signing_key is None:
        # Only the public key and signature leave this process.
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        private = Ed25519PrivateKey.generate()
        (node / "review-key.pub").write_bytes(private.public_key().public_bytes(
            Encoding.PEM, PublicFormat.SubjectPublicKeyInfo))
        (node / "SHA256SUMS.sig").write_bytes(private.sign((node / "SHA256SUMS").read_bytes()))
    else:
        subprocess.run(["openssl", "pkey", "-in", signing_key, "-pubout", "-out", "review-key.pub"],
                       cwd=node, check=True)
        subprocess.run([
            "openssl", "pkeyutl", "-sign", "-rawin", "-inkey", signing_key,
            "-in", "SHA256SUMS", "-out", "SHA256SUMS.sig",
        ], cwd=node, check=True)
    subprocess.run([
        "openssl", "pkeyutl", "-verify", "-pubin", "-rawin", "-inkey", "review-key.pub",
        "-in", "SHA256SUMS", "-sigfile", "SHA256SUMS.sig",
    ], cwd=node, check=True)


def verify_node(node, key_sha, installer_sha):
    bundle = node
    command = []
    if os.name == "nt":
        # The installer is a Linux executable. Mount only the signed payload.
        bundle = Path("/bundle")
        command = [
            "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
            "--user=65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--tmpfs=/tmp:rw,exec,nosuid,nodev,size=64m,mode=1777",
            "--mount", f"type=bind,src={node},dst=/bundle,readonly", "docker.io/library/python:3.13-alpine",
        ]
    subprocess.run([
        *command, "sh", (bundle / "install.sh").as_posix(), "--verify-only",
        "--trust-key", (bundle / "review-key.pub").as_posix(), "--trust-key-sha256", key_sha,
        "--installer-sha256", installer_sha,
    ], check=True, stdin=subprocess.DEVNULL)


def assemble(args, work, env):
    source, node, quick = (work / name for name in ("source", "node", "quickstart"))
    node.mkdir()
    quick.mkdir()
    base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    quick_inputs = QUICK_INPUTS.copy()
    notes = f"documents/releases/{args.version}.md"
    if (ROOT / notes).is_file():
        quick_inputs["RELEASE-NOTES.md"] = notes
    inventory = snapshot(source, env, quick_inputs)
    write_json(node / "source-files.json", inventory)
    source_digest = sha(node / "source-files.json")
    build_commit = f"{base}+working-tree.{source_digest[:16]}"
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    identity = {"Version": args.version, "Commit": build_commit, "BuildTime": now}
    core = json.loads((source / CORE_LOCK).read_text())
    shutil.copyfile(args.mihomo, node / "mihomo")
    if sha(node / "mihomo") != core["binary_sha256"]:
        raise SystemExit("The Mihomo binary does not match the version lock.")
    for name, path in NODE_INPUTS.items():
        shutil.copyfile(source / path, node / name)
    for target in TARGETS:
        build(target, node / f"meshstrata-{target}", source, env, identity)
    archive(node / "source.tar.gz", source, inventory)
    write_json(node / "manifest.json", {
        "contract": "meshstrata.node-package.v1", "os": "linux", "architecture": "amd64",
        "base_commit": base, "build_commit": build_commit, "source_digest": source_digest,
        "dirty": True, "build_time": now, "version": args.version,
        "go_version": subprocess.check_output(["go", "version"], env=env, text=True).strip(),
        "mihomo_version": core["version"], "mihomo_sha256": core["binary_sha256"],
        "trust": ("Quickstart per-build signing key" if args.signing_key is None else
                  "Quickstart candidate signing key" if "-rc." in args.version else "Quickstart local signing key"),
        "files": {name: sha(node / name) for name in NODE_FILES if name != "manifest.json"},
    })
    write_sums(node, NODE_FILES)
    sign_node(node, args.signing_key)
    key_sha, installer_sha = sha(node / "review-key.pub"), sha(node / "meshstrata-installer")
    verify_node(node, key_sha, installer_sha)
    node_archive = quick / "meshstrata-node.tar.gz"
    for name in NODE_FILES:
        (node / name).chmod(0o644)
    archive(node_archive, node, (*NODE_FILES, "SHA256SUMS", "SHA256SUMS.sig", "review-key.pub"))
    if node_archive.stat().st_size > 80 << 20:
        raise SystemExit("Node archive exceeds the Controller download limit.")
    # The node role contains a standalone Controller. Only the outer Controller
    # can pin the completed node archive without introducing a digest cycle.
    pins = ":".join((sha(node_archive), key_sha, installer_sha))
    build("controller", quick / "meshstrata-controller", source, env, identity, pins=pins)
    for name, path in quick_inputs.items():
        (quick / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / path, quick / name)
    (quick / "quick-controller.py").chmod(0o755)
    names = ("meshstrata-controller", "meshstrata-node.tar.gz", *quick_inputs)
    write_sums(quick, names)
    output = work / args.output.name
    archive(output, quick, (*names, "SHA256SUMS"), prefix="quickstart/")
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True, help="new .tar.gz file in an existing directory")
    parser.add_argument("--mihomo", type=Path, required=True, help="Linux amd64 binary from the version lock")
    keys = parser.add_mutually_exclusive_group(required=True)
    keys.add_argument("--signing-key", type=Path, help="private Ed25519 PEM in a private directory")
    keys.add_argument("--ephemeral-signing-key", action="store_true", help="create a one-off Ed25519 key for this package")
    args = parser.parse_args()
    if args.signing_key:
        args.signing_key = args.signing_key.resolve(strict=True)
    args.output = args.output.absolute()
    sums = args.output.with_name(args.output.name + ".sha256")
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-rc\.[0-9]+)?", args.version):
        parser.error("--version must be a release or release candidate, such as v0.1.0 or v0.1.0-rc.2")
    if not re.fullmatch(r"[a-zA-Z0-9._-]+\.tar\.gz", args.output.name):
        parser.error("--output must end in .tar.gz and use a shell-safe basename")
    if args.output.exists() or sums.exists() or args.output.is_symlink() or sums.is_symlink():
        parser.error("output files already exist")
    if args.signing_key and (not args.signing_key.is_file() or args.signing_key.stat().st_mode & 0o077
            or args.signing_key.parent.stat().st_mode & 0o077):
        parser.error("signing key and directory must be private")
    env = dict(os.environ, GOOS="linux", GOARCH="amd64", CGO_ENABLED="0", GOWORK="off")
    with tempfile.TemporaryDirectory(prefix=".meshstrata-quickstart-", dir=args.output.parent) as temp:
        output = assemble(args, Path(temp), env)
        sums_temp = Path(temp) / sums.name
        sums_temp.write_text(f"{sha(output)}  {output.name}\n", encoding="utf-8", newline="\n")
        os.link(output, args.output)
        try:
            os.link(sums_temp, sums)
        except OSError:
            args.output.unlink()
            raise
    print(sums.read_text().strip())


if __name__ == "__main__":
    main()
