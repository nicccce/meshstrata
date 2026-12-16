// t02-artifact checks an enrolled node's authorization and integrity in place.
// Inputs contain task bindings only. The node's key and downloaded bytes stay local.
package main

import (
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	channel "github.com/nicccce/meshstrata/agent/internal/control"
	"github.com/nicccce/meshstrata/agent/internal/enrollment"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/privatefile"
)

func main() {
	path := flag.String("config", "", "isolated enrolled Agent config")
	mode := flag.String("mode", "", "binding or removed")
	flag.Parse()
	if err := run(*path, *mode); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(path, mode string) error {
	cfg, err := config.LoadAgent(path)
	if err != nil || cfg.Control == nil {
		return errors.New("isolated Agent configuration unavailable")
	}
	var key control.ArtifactKey
	if err := json.NewDecoder(os.Stdin).Decode(&key); err != nil {
		return errors.New("expected artifact binding")
	}
	identity, err := enrollment.Open(filepath.Join(cfg.StateDir, "identity"))
	if err != nil {
		return err
	}
	ca, err := privatefile.Read(cfg.Control.CAFile, 32<<10)
	if err != nil {
		return err
	}
	node := domain.ID(cfg.Control.NodeID)
	auth, err := enrollment.New(identity, enrollment.Options{
		ControllerURL: cfg.Control.ControllerURL, CAPEM: ca,
		CAFingerprint: cfg.Control.CAFingerprint, NodeID: node,
	})
	if err != nil {
		return err
	}
	options := channel.Options{
		URL:    "wss" + strings.TrimPrefix(cfg.Control.ControllerURL, "https") + "/control/v1",
		NodeID: node, TLSConfig: auth.TLSConfig, ControlOnly: dummyHello{},
	}
	client, err := channel.New(options)
	if err != nil {
		return err
	}
	tlsConfig, err := auth.TLSConfig()
	if err != nil {
		return err
	}
	tr := &http.Transport{TLSClientConfig: tlsConfig, DisableKeepAlives: true}
	defer tr.CloseIdleConnections()
	httpClient := &http.Client{Transport: tr, Timeout: 5 * time.Second}
	target := cfg.Control.ControllerURL + "/control/v1/tasks/" + string(key.TaskID) + "/bundle"
	if mode == "removed" {
		resp, err := httpClient.Get(target)
		if resp != nil {
			resp.Body.Close()
			if resp.StatusCode == 401 || resp.StatusCode == 403 {
				return json.NewEncoder(os.Stdout).Encode(map[string]any{"http": resp.StatusCode})
			}
		}
		var alert tls.AlertError
		if errors.As(err, &alert) || (err != nil && strings.Contains(err.Error(), "remote error: tls: bad certificate")) {
			return json.NewEncoder(os.Stdout).Encode(map[string]string{"tls": "remote alert"})
		}
		return errors.New("removed certificate denial was inconclusive")
	}
	if mode != "binding" {
		return errors.New("unknown isolated probe")
	}
	for _, query := range []string{"?revision=0", "?digest=" + strings.Repeat("0", 64)} {
		resp, err := httpClient.Get(target + query)
		if err != nil {
			return err
		}
		resp.Body.Close()
		if resp.StatusCode != 400 {
			return fmt.Errorf("unexpected explicit binding query status %d", resp.StatusCode)
		}
	}

	ctx, cancel := context.WithTimeout(context.Background(), 12*time.Second)
	defer cancel()
	data, err := client.DownloadArtifact(ctx, key, control.MaxBundleBytes)
	if err != nil || control.DigestBytes(data) != key.TargetDigest {
		return errors.New("valid binding positive control failed")
	}
	if _, err = control.DecodeBundle(data, key, node); err != nil {
		return errors.New("valid bundle could not be decoded")
	}
	wrong := key
	wrong.TargetRevision++
	if _, err = control.DecodeBundle(data, wrong, node); err == nil {
		return errors.New("wrong target revision decoded")
	}
	clear(data)
	wrong = key
	wrong.TargetDigest = strings.Repeat("0", 64)
	bad, err := client.DownloadArtifact(ctx, wrong, control.MaxBundleBytes)
	clear(bad)
	if err == nil {
		return errors.New("wrong digest was accepted")
	}
	return json.NewEncoder(os.Stdout).Encode(map[string]any{
		"explicit_query_status": 400, "wrong_revision_decode_rejected": true, "wrong_digest_download_rejected": true,
	})
}

// The probe uses the ordinary artifact downloader without starting a control WS.
type dummyHello struct{}

func (dummyHello) Hello(context.Context) (control.Hello, error) {
	return control.Hello{}, errors.New("probe has no control session")
}
