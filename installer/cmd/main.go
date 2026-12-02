package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"os/signal"
	"syscall"

	"github.com/nicccce/meshstrata/installer/node"
)

func main() { os.Exit(run()) }
func run() int {
	os.Setenv("PATH", "/usr/sbin:/usr/bin:/sbin:/bin")
	o := node.Options{}
	f := flag.NewFlagSet("meshstrata-installer", flag.ContinueOnError)
	f.StringVar(&o.Bundle, "bundle", "", "verified offline package directory")
	f.StringVar(&o.TrustKey, "trust-key", "", "independently approved Ed25519 public key PEM")
	f.StringVar(&o.TrustSHA, "trust-key-sha256", "", "independently approved public key file SHA256")
	f.StringVar(&o.InstallerSHA, "installer-sha256", "", "independently approved installer hash; allows trusted bootstrap without OpenSSL")
	f.StringVar(&o.Controller, "controller", "", "HTTPS management control origin")
	f.StringVar(&o.CAFile, "ca-file", "", "independently approved management CA PEM")
	f.StringVar(&o.CAFingerprint, "ca-fingerprint", "", "approved management CA certificate DER SHA256")
	f.StringVar(&o.APIEndpoint, "api-endpoint", "", "explicit numeric Controller API endpoint IP:port")
	f.Var(&o.Endpoints, "protect-endpoint", "approved local/mesh service IP:port; repeatable")
	f.Var(&o.Networks, "protect-network", "additional protected CIDR; repeatable")
	f.Var(&o.Interfaces, "protect-interface", "additional protected interface; repeatable")
	f.BoolVar(&o.Approve, "approve-local-policy", false, "explicitly approve all displayed public plan and local protections")
	f.BoolVar(&o.InputStdin, "input-stdin", false, "read bounded existing setup.v1 input from restricted stdin")
	f.BoolVar(&o.VerifyOnly, "verify-only", false, "verify the entire offline package without installing or consuming stdin")
	if e := f.Parse(os.Args[1:]); e != nil {
		if errors.Is(e, flag.ErrHelp) {
			return 0
		}
		return 2
	}
	if f.NArg() != 0 {
		return 2
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	result, e := node.Install(ctx, o, os.Stdin, os.Stderr)
	if e != nil {
		fmt.Fprintln(os.Stderr, e.Error())
		return 1
	}
	if json.NewEncoder(os.Stdout).Encode(result) != nil {
		return 1
	}
	return 0
}
