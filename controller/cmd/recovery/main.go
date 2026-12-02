// meshstrata-recovery is a local administrator tool; no HTTP surface.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"path/filepath"
	"syscall"

	"github.com/nicccce/meshstrata/controller/internal/backup"
	"github.com/nicccce/meshstrata/internal/buildinfo"
)

type paths []string

func (p *paths) String() string     { return "repeatable private configuration paths" }
func (p *paths) Set(v string) error { *p = append(*p, v); return nil }
func main()                         { os.Exit(run()) }
func run() int {
	syscall.Umask(0077)
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: meshstrata-recovery keygen|backup|restore [flags]")
		return 2
	}
	action := os.Args[1]
	if action == "version" && len(os.Args) == 2 {
		if json.NewEncoder(os.Stdout).Encode(buildinfo.Current("recovery")) != nil {
			return 1
		}
		return 0
	}
	o := backup.Options{}
	var agents paths
	f := flag.NewFlagSet("meshstrata-recovery "+action, flag.ContinueOnError)
	f.StringVar(&o.Config, "config", "", "Controller config for cold backup")
	f.Var(&agents, "agent-config", "Agent config to include; repeatable")
	f.StringVar(&o.ReleaseDir, "release-dir", "", "exact currently deployed trusted offline release directory")
	f.StringVar(&o.TrustKey, "trust-key", "", "independently approved release public key")
	f.StringVar(&o.TrustSHA, "trust-key-sha256", "", "independently approved public key file SHA256")
	f.StringVar(&o.ControllerBinary, "controller-binary", "", "composite RC: exact separately approved Controller executable")
	f.StringVar(&o.ControllerSHA256, "controller-sha256", "", "composite RC: independently approved Controller SHA256; required on backup AND restore")
	f.StringVar(&o.KeyFile, "key-file", "", "private 32-byte recovery key; keep separate from archives")
	f.StringVar(&o.Output, "output", "", "new encrypted backup or recovery-key file")
	f.StringVar(&o.Input, "input", "", "authenticated-encrypted recovery archive")
	f.StringVar(&o.Target, "target", "", "NEW isolated recovery root; never an existing installation")
	f.BoolVar(&o.Stopped, "ack-services-stopped", false, "all selected Controller/Agent/owned runtime processes are stopped")
	f.BoolVar(&o.OriginalNodePathsAcknowledged, "ack-original-node-paths", false, "node runtime digests require the original absolute state paths; bind each returned image only on an independent clean target")
	f.BoolVar(&o.RollbackAcknowledged, "ack-snapshot-boundary", false, "acknowledge post-snapshot revocations/password/token changes are outside this snapshot; keep isolated until reconciled")
	if e := f.Parse(os.Args[2:]); e != nil {
		return 2
	}
	if f.NArg() != 0 {
		return 2
	}
	for _, p := range []*string{&o.Config, &o.ReleaseDir, &o.TrustKey, &o.KeyFile, &o.Output, &o.Input, &o.Target, &o.ControllerBinary} {
		if *p != "" {
			abs, e := filepath.Abs(*p)
			if e != nil {
				return 2
			}
			*p = abs
		}
	}
	for _, p := range agents {
		abs, e := filepath.Abs(p)
		if e != nil {
			return 2
		}
		o.AgentConfigs = append(o.AgentConfigs, abs)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	var result any
	var e error
	switch action {
	case "keygen":
		e = backup.Keygen(o.Output)
		result = map[string]string{"action": "keygen", "status": "created"}
	case "backup":
		result, e = backup.Backup(ctx, o)
	case "restore":
		result, e = backup.Restore(ctx, o)
	default:
		return 2
	}
	if e != nil {
		fmt.Fprintln(os.Stderr, e)
		return 1
	}
	if json.NewEncoder(os.Stdout).Encode(result) != nil {
		return 1
	}
	return 0
}
