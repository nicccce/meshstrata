# Reproduce readonly offline-medium acceptance

Read [RESULT.md](RESULT.md), [evidence.json](evidence.json) and the independent [approved-pins.json](approved-pins.json). No product or packaging source is modified by this fixture.

From the trusted repository, after `.local/offline-media-contract.json` is ready, choose an unused private run:

```sh
python3 -B scripts/integration/coremedia/run.py --run .local/coremedia/NEW-RUN
```

The runner independently hashes the three previously approved archives, reconstructs the complete transport inventory from archive bytes/reviewed sources, and compares the final actual medium before executing it. `isolate.py` runs under unshare with a minimal readonly Alpine runtime, chroots PID1, drops capabilities, clears the environment and leaves networking unavailable. The original medium is readonly bound to a different mount name. No root tree or payload is copied and no hard links are created. Bootstrap temporary copies use an owned scratch directory; original repository/cache/key paths are not mounted into the target.

The exact guide command is `sh ./media.sh verify`. Network tracing and target-local visibility/mount/runtime proofs are retained privately. The maintenance negative supplies the real B16 archive in the Controller archive slot, targeting the existing healthy medium. It requires `INPUT_ARCHIVE_UNTRUSTED`, no new stage and an unchanged complete medium. It never rebuilds the medium or invokes install/backup/restore/service lifecycle commands.

`--reuse-negative .local/coremedia/PREVIOUS-RUN` can reuse that actual negative only if the contract, complete medium inventory and maintenance-entry hashes are identical. The final medium is still rechecked. A source or medium change requires a new negative. No not-ready contract or failed setup is accepted as a product pass.

Namespace/mount/ptrace steps need normal approval. All targets, descriptors, stdout/stderr, traces and runtime roots belong to new private `.local/coremedia` / `/tmp/meshstrata-coremedia-*` owner directories. Preserve failed runs. After execution, verify target processes have exited and scratch is empty; do not clean historical or publisher files. The target needs its own normal dev tmpfs when the outer temporary filesystem is nodev; host Python setup must finish lazy imports before chroot. These are fixture requirements, not dependencies shipped to the consumer.
