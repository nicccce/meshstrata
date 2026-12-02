// Diagnostic fixture for bounded production logging. This is not an Agent or
// Controller API; its private Unix socket only drives the shared CLI/logger.
package main

import (
	"context"
	"encoding/json"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"

	"github.com/nicccce/meshstrata/internal/command"
	"github.com/nicccce/meshstrata/internal/config"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/httpx"
	"github.com/nicccce/meshstrata/internal/logging"
)

func main() {
	app := command.Component[config.Agent]{Name: "agent", Load: config.LoadAgent, Run: run}
	os.Exit(command.Execute(app, os.Args[1:], os.Stdout, os.Stderr))
}
func run(ctx context.Context, cfg config.Agent, logger *slog.Logger) error {
	path := cfg.SocketPath()
	if info, err := os.Lstat(path); err == nil && info.Mode()&os.ModeSocket != 0 {
		os.Remove(path)
	}
	listener, err := net.Listen("unix", path)
	if err != nil {
		return err
	}
	defer listener.Close()
	if err = os.Chmod(path, 0600); err != nil {
		return err
	}
	var previous syscall.Rlimit
	if err = syscall.Getrlimit(syscall.RLIMIT_FSIZE, &previous); err != nil {
		return err
	}
	signal.Ignore(syscall.SIGXFSZ)
	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode(struct {
			Status  string
			Logging *logging.Status
		}{"ready", logging.StatusOf(logger)})
	})
	mux.HandleFunc("/replay", func(w http.ResponseWriter, r *http.Request) {
		n, e := strconv.Atoi(r.URL.Query().Get("count"))
		if e != nil || n < 1 || n > 100000 {
			w.WriteHeader(400)
			return
		}
		id := func(kind string) domain.ID { return domain.ID(kind + "_" + strings.Repeat("1", 32)) }
		for range n {
			logger.Warn("Observation failed", "node", id("node"), "task", id("task"), "request", id("observation"), "session", id("session"), "digest", strings.Repeat("a", 64), "code", "OBSERVATION_UNAVAILABLE", "stage", "collect", "elapsed_ms", 3)
		}
		json.NewEncoder(w).Encode(struct {
			Records int
			Logging *logging.Status
		}{n, logging.StatusOf(logger)})
	})
	mux.HandleFunc("/file-limit", func(w http.ResponseWriter, r *http.Request) {
		limit := previous
		limit.Cur = 1 << 20
		if err := syscall.Setrlimit(syscall.RLIMIT_FSIZE, &limit); err != nil {
			w.WriteHeader(500)
			return
		}
		w.WriteHeader(204)
	})
	mux.HandleFunc("/recover", func(w http.ResponseWriter, r *http.Request) {
		if err := syscall.Setrlimit(syscall.RLIMIT_FSIZE, &previous); err != nil {
			w.WriteHeader(500)
			return
		}
		w.WriteHeader(204)
	})
	return httpx.Serve(ctx, listener, mux, logger)
}
