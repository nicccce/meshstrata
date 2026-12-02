# I04 ordinary browser journey acceptance

Latest result: **PASS**, 2026-11-29. See [FINAL.md](FINAL.md) and
[final-evidence.json](final-evidence.json). Earlier failed runs and navigation
diagnosis remain unchanged in their original reports and private evidence.

Run from the repository root, with normal tool approval for loopback sockets:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 scripts/integration/i04journey/local.py --private-root .local/i04journey/run-next --wait-seconds 900
```

The private root must not already exist. `--prepare-only` checks two ordinary
single-plan CLI setup paths and cleanup without claiming any UI acceptance.
The complete run waits at most the specified budget for
`.local/i04-batch1-ui-ready`, which must name an actual built directory/index
and its SHA256. Missing artifacts yield `waiting_for_artifact_ui_not_run`.
They are neither a product failure nor a pass. Status and results are private
`status.json` and `result.json` under the selected run root.

An announced Controller is reused if available. Otherwise only Controller is
built under the existing backend lock, using a small Go-only staging tree and
the announced frontend assets. Backend source and the full asset manifest must
also match before reusing an existing binary. The served HTTPS index must match the
announced SHA256 before the production browser opens. No test harness, mocked
API, application context injection or old frontend is accepted as this run's UI.

The browser uses visible production links/forms/buttons to log in, select ingress
and exit, read current ready public material, confirm the controlled `test.local`
destination, create Node Default, save/review/publish the route, create a confirmed
default profile and subscription, and click Copy URL. Its actual browser clipboard
value must equal that response and be absent from page content and storage. The
isolated Chromium trusts only the generated test leaf's exact SPKI; the native
HTTPS downloader validates the generated Controller CA normally.

`prepare-local` emits an Ed25519 HTTPS leaf, which this installed Chromium cannot
negotiate. The browser fixture therefore explicitly imports an ECDSA P-256 test
web certificate and its CA through supported Controller TLS configuration after
administrator initialization. Management mTLS identities are unchanged. The first
attempt's pre-form TLS failure remains in private `run1` evidence.

The copied complete subscription retains default TUN for syntax verification by
locked Mihomo v1.19.33. Forwarding uses the inherited explicit local HTTP proxy /
TUN-off test mode and client-only `test.local=127.0.0.1` mapping. No host networking,
DNS, service configuration, SQL state, real domestic network or OS TUN claim is
made. The controlled HTTP response must arrive through the two-node REALITY /
Vision route. Stopping each owned Agent runtime in turn must break forwarding;
ordinary restart must restore it. Cleanup stops only owned processes and invokes
ordinary stop-runtime, then checks their process exits and Unix API sockets.

Private inputs, browser clipboard URL, full downloaded configuration, screenshots,
raw private errors and credentials remain under the 0700 run root. Publicly useful
evidence contains only sanitized operation names, outcome, versions, hashes and
log-scan counts. The fixture never stages, commits, pushes, repairs product code,
or edits files outside its own source directory and private runtime directory.

Navigation diagnosis after run5 uses `navprobe.py` / `navprobe.mjs` and records
only hashes, visible headings/dialog buttons, static resource paths/statuses and
error categories. It clones the own stopped Controller DB onto fresh loopback
ports, performs no business write, and writes the explicitly requested sanitized
handoff `.local/i04-batch1-nav-observation`. It does not start any Agents.

After the product owner's `.local/i04-batch1-nav-handoff` is present, resume the
already published own route with:

```sh
python3 scripts/integration/i04journey/resume.py .local/i04journey/resume-next
```

This preserves old failure files and cold-copies the own small Controller/Agent
state before ordinary recovery. It reuses the original own ports only if binding
succeeds, never touches another process, verifies the current announced frontend
and backend, then uses real UI links through the mandatory sidebar navigation.
The anonymous subscription download uses only the actual clipboard capability,
without administrator cookies. Browser-loaded static asset bytes are checked
against the entire announced frontend manifest.
