SHELL := /bin/bash
.SHELLFLAGS := -e -o pipefail -c
.DEFAULT_GOAL := build

export GOMAXPROCS ?= 2
export CGO_ENABLED ?= 0
export GOCACHE ?= $(CURDIR)/.local/cache/go
export GOTMPDIR ?= $(CURDIR)/.local/cache/go-tmp
export npm_config_cache ?= $(CURDIR)/.local/cache/npm
GO_PARALLEL ?= 2
VERSION ?= dev
COMMIT := $(shell git rev-parse --short HEAD)
BUILD_TIME := $(shell date -u +%Y-%m-%dT%H:%M:%SZ)
BUILD_PACKAGE := github.com/nicccce/meshstrata/internal/buildinfo
LDFLAGS := -X $(BUILD_PACKAGE).Version=$(VERSION) -X $(BUILD_PACKAGE).Commit=$(COMMIT) -X $(BUILD_PACKAGE).BuildTime=$(BUILD_TIME)
QUICKSTART_DIR := bin/quickstart
QUICKSTART_ARCHIVE := bin/meshstrata-quickstart-linux-amd64.tar.gz

.PHONY: build web-build web-install generate check check-generated test smoke dev-controller dev-agent dev-web go-prepare
.PHONY: quickstart quickstart-build quickstart-package
.NOTPARALLEL: check

go-prepare:
	mkdir -p "$(GOTMPDIR)"

web-install: controller/web/node_modules/.meshstrata-installed

controller/web/node_modules/.meshstrata-installed: controller/web/package.json controller/web/package-lock.json
	npm --prefix controller/web ci --no-audit --no-fund
	touch $@

web-build: web-install
	find controller/internal/webui/dist -mindepth 1 ! -name .gitkeep -delete
	npm --prefix controller/web run build

build: web-build go-prepare
	mkdir -p bin
	CGO_ENABLED=0 go build -p $(GO_PARALLEL) -trimpath -ldflags '$(LDFLAGS)' -o bin/meshstrata-controller ./controller/cmd
	CGO_ENABLED=0 go build -p $(GO_PARALLEL) -trimpath -ldflags '$(LDFLAGS)' -o bin/meshstrata-agent ./agent/cmd

quickstart: quickstart-build
	$(MAKE) quickstart-package

quickstart-build: web-build go-prepare
	mkdir -p "$(QUICKSTART_DIR)"
	GOOS=linux GOARCH=amd64 CGO_ENABLED=0 go build -p $(GO_PARALLEL) -ldflags '-s -w -X $(BUILD_PACKAGE).Version=quickstart-v1' -o "$(QUICKSTART_DIR)/meshstrata-controller" ./controller/cmd

quickstart-package:
	test -x "$(QUICKSTART_DIR)/meshstrata-controller"
	test -f "$(QUICKSTART_DIR)/meshstrata-node.tar.gz" || sh scripts/release/quick-node.sh
	sh scripts/release/quick-node.sh --verify "$(QUICKSTART_DIR)/meshstrata-node.tar.gz"
	chmod 0644 "$(QUICKSTART_DIR)/meshstrata-node.tar.gz"
	install -m 0755 scripts/release/quick-controller.py "$(QUICKSTART_DIR)/quick-controller.py"
	install -m 0644 documents/deployment/QUICKSTART.md "$(QUICKSTART_DIR)/README.md"
	install -m 0644 documents/deployment/NODE-UNINSTALL.md "$(QUICKSTART_DIR)/NODE-UNINSTALL.md"
	cd "$(QUICKSTART_DIR)" && sha256sum meshstrata-controller meshstrata-node.tar.gz quick-controller.py README.md NODE-UNINSTALL.md > SHA256SUMS
	tar -C bin -czf "$(QUICKSTART_ARCHIVE).tmp" quickstart/meshstrata-controller quickstart/meshstrata-node.tar.gz quickstart/quick-controller.py quickstart/README.md quickstart/NODE-UNINSTALL.md quickstart/SHA256SUMS
	mv "$(QUICKSTART_ARCHIVE).tmp" "$(QUICKSTART_ARCHIVE)"
	cd bin && sha256sum "$(notdir $(QUICKSTART_ARCHIVE))" > "$(notdir $(QUICKSTART_ARCHIVE)).sha256"

generate:
	sqlc generate

check-generated:
	python3 scripts/check_generated.py

test: go-prepare
	go test -p $(GO_PARALLEL) ./...
	go vet -p $(GO_PARALLEL) ./...

check: check-generated test build
	python3 scripts/smoke.py

smoke: build
	python3 scripts/smoke.py

dev-controller: web-build go-prepare
	go run -p $(GO_PARALLEL) ./controller/cmd run -config controller/configs/controller.dev.json

dev-agent: go-prepare
	go run -p $(GO_PARALLEL) ./agent/cmd run -config agent/configs/agent.dev.json

dev-web: web-install
	npm --prefix controller/web run dev
