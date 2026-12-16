# Meshstrata offline node installation

This directory supplies the Q1-B offline installer for **Linux amd64,
Ubuntu/systemd and Alpine/OpenRC**. It does not enable the global frontend
capability gate. Page plan/enrollment download integration is a separate owner.

Obtain `install.sh`, the release public key, and its SHA256 through an approved
independent offline channel. A key included with an unknown package cannot
establish trust. No production release key currently exists in this repository;
the delivered local acceptance package identifies its local review key explicitly.
Verify and approve that key before transferring it to a node. Likewise obtain the
Controller management CA and its **certificate DER SHA256** independently.
Never retrieve that CA from the unverified Controller as proof of itself.

On a clean node, sha256sum and the platform's ordinary init/account utilities
must already be available. With OpenSSL 3, the bootstrap verifies the signature
before execution. Without OpenSSL (minimal Alpine), provide the independently
approved installer binary SHA256: bootstrap verifies that exact executable
before running it, and its Go verifier verifies the Ed25519 signature and all
payloads before consuming input. This hash must come from the approved offline
channel, not an unverified manifest. No compiler, Python, Node or package-manager
network access is needed on the node. Do not run the package from a directory
another user can modify while the root installer is running.

From the package directory, run one command (omit sudo in an Alpine root shell):

```sh
sudo sh ./install.sh --trust-key /media/trusted/release.pub --trust-key-sha256 APPROVED_KEY_FILE_SHA256 --installer-sha256 APPROVED_INSTALLER_SHA256 --controller https://CONTROL_HOST:CONTROL_PORT --ca-file /media/trusted/controller-ca.pem --ca-fingerprint APPROVED_CA_CERTIFICATE_SHA256 --api-endpoint API_NUMERIC_IP:PORT --protect-endpoint LOCAL_OR_MESH_IP:PORT --input-stdin < /secure/node-setup.input
```

The existing setup-plan response and enrollment token are placed in the
`meshstrata.setup.v1` input file by the page/client, not manually composed by an
operator. Keep its directory 0700 and file 0600. Input is limited to 256KiB, read
from stdin, never included in argv/environment/logs, and not saved by the
installer. Anonymous process pipes are also accepted. A consumed token can be
empty when the existing local identity is valid. Root-owned installed config contains public policy; the pinned public CA is
service-owned 0600 under `/etc/meshstrata-node/trust`, a private trust directory as required by A. Agent
identity/private keys remain service-owned
0700/0600 in `/var/lib/meshstrata-node`.

The installer displays the complete public choices and local policy. Type
`APPROVE` on `/dev/tty`; automation can explicitly pass
`--approve-local-policy`. Repeat `--protect-endpoint IP:port`,
`--protect-network CIDR`, and `--protect-interface name` as needed. The mandatory
numeric API endpoint, all resolved management endpoints, all observed interfaces
(including TUN), observed local IPs, and `198.18.0.0/16` are protected. The
operator must include additional mesh/local service endpoints; the installer
cannot infer every administrative service. DNS, REALITY numeric destination,
SNI, advertise IPv4, port pool, numeric canary and next nodes come from the
explicitly approved plan. The Controller independently approves its canary
allowlist. There are no default third-party destinations or DNS providers.

Success JSON means `installed=true`, `service_running=true`,
`setup_reported=true`: an exact accepted **public report receipt**, plus init
active and ordinary Agent health. It does not mean applied/verified/currently
ready. The page must GET setup, explicitly setup-apply, then observe/read current
ready. A failure prints only a stable code and exits nonzero. If A persisted an
outbox before failure, the owned service is started for ordinary recovery;
otherwise rerun the same command/input to resume its initialization. A stale
plan needs an explicitly approved new plan from the current revision, never an
automatic CAS change. Existing accepted identical setup replay does not restart
an already running service and works after that plan's historical expiry.

For a newly approved plan on an installed node, keep the same trusted package,
node identity, local choices and complete protection policy. Rerun the same
installer command with the new page-generated restricted input. The installer
recognizes an exact accepted replay; otherwise it stops its owned Agent before
calling setup and starts the service afterward. Finish with the normal explicit
setup-apply and current-ready checks. Do not call Agent setup alongside a running
Agent or delete identity/outbox files to make a new plan fit. A changed identity
or local policy remains a conflict, not an automatic renewal.

The focused [renewal diagnosis and repeatable checks](../documents/deployment/NODE-SETUP-RENEW.md)
also documents a test-runner stdin loss with util-linux2.41.3 `nsenter
--join-cgroup`. A saved valid input does not prove those bytes reached the CLI;
the Agent correctly rejects empty input with `SETUP_LOCAL_MISMATCH`. This does
not require an Agent/installer update or new release package.

The installer owns only `meshstrata-node` user/group and service,
`/opt/meshstrata-node`, `/etc/meshstrata-node`, and `/var/lib/meshstrata-node`.
The package's Controller CLI is installed for inspection but no Controller
service is created. Mihomo is the exact project-locked v1.19.33 binary and runs
under the Agent's existing supervisor; no generic Mihomo service is touched.
Normal operations are `systemctl start|stop|restart meshstrata-node` or
`rc-service meshstrata-node start|stop|restart`. Stop also invokes the existing
`stop-runtime` for this instance. The Node runtime does not require a node TUN;
Ubuntu grants only CAP_NET_BIND_SERVICE, while Alpine requires approved
unprivileged listener ports unless the administrator separately grants that
capability. No automatic TUN/interface or unrelated firewall changes occur.

The state filesystem must support Linux user xattrs: its ownership marker uses
`user.meshstrata.node-install` so A's pristine directory allowlist is preserved.
The public CA lives outside the state directory.

The signed Quickstart node release installs a local maintenance command. Run
`sudo /etc/meshstrata-node/meshstrata-installer uninstall` on the node to preview
the removal. Add `--confirm` to stop and disable the managed service and remove
its programs. Add `--purge --confirm` to remove its private configuration and
state, including node identity and keys. The Quickstart distribution includes
the full instructions in `NODE-UNINSTALL.md`.

A durable, atomic install intent precedes account/config/state creation. File
installation uses fsync and no-replace rename; existing bytes/owner/mode and the
package/policy must match. Unknown existing services, users, directories,
modified payloads or changed policies are refused. There is no automatic
upgrade, cleanup of identity, or destructive rollback. Interrupted temporary
staging directories can remain and are never adopted as a completed install.
Do not remove an intent or marker to bypass a conflict.

For read-only package verification, use the same trusted bootstrap:

```sh
sh ./install.sh --trust-key /media/trusted/release.pub --trust-key-sha256 APPROVED_KEY_FILE_SHA256 --installer-sha256 APPROVED_INSTALLER_SHA256 --verify-only
```

To rebuild on the build host using the existing project locks:

```sh
python3 scripts/package-node.py --output .local/i04-batch2-release/linux-amd64 --mihomo .local/stage1-artifacts/mihomo --signing-key /secure/local-review-signing-key.pem --trust-description 'independently approved local review key; not production release trust'
```

The builder snapshots the actual Go sources, SQL embeds, existing embedded UI,
installer sources/templates and lock files. `source-files.json` and
`source.tar.gz` allow independent audit/rebuild. It builds both CLIs and installer
from that frozen snapshot with `-mod=readonly`, CGO disabled, trimpath and
explicit build metadata. The complete base commit plus
`+working-tree.<source digest>` identifies this uncommitted product. Existing
embedded UI bytes are inventoried, not represented as a fresh frontend build.
The static manifest and all fixed package paths are covered by an Ed25519
signature and hashes. This is an offline reviewed artifact, not an online
signature/update/rollback service.
