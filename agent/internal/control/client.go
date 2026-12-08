// Package control transports v1 commands; durable execution/outbox belong to B05.
package control

import (
	"context"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"log/slog"
	"math/big"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"

	"github.com/gorilla/websocket"
	protocol "github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
	"github.com/nicccce/meshstrata/internal/logging"
	"github.com/nicccce/meshstrata/internal/pki"
)

const Subprotocol = "meshstrata.control.v1"

var ErrUnavailable = errors.New("agent control dependency unavailable")
var ErrSetupUnsupported = errors.New("SETUP_UNSUPPORTED")

// Execute MUST persist checkpoint + result outbox before returning. Hello returns
// at most 100 durable pending results. Acknowledge durably removes only the exact
// matching receipt. No in-memory fallback is supplied when B05 is absent.
type Runtime interface {
	Hello(context.Context) (protocol.Hello, error)
	Execute(context.Context, protocol.Command) (protocol.Result, error)
	Acknowledge(context.Context, protocol.Receipt) error
}
type SetupOutbox interface {
	PendingSetup(context.Context) (*protocol.SetupReport, error)
	AcknowledgeSetup(context.Context, protocol.SetupReceipt) error
}

type Options struct {
	LogPolicy func(context.Context, *logging.ManagedPolicy) (logging.PolicyReport, error)
	ReadLogs  func(context.Context, int, int) (logging.TailResult, error)
	Resources func(context.Context, protocol.ResourceRequest) (protocol.ResourceSnapshot, error)
	Usage     func(context.Context, protocol.UsageRequest) (protocol.UsageSnapshot, error)
	Setup     SetupOutbox
	EnableV2  bool // explicit; Runtime must independently attest completed recovery
	URL       string
	NodeID    domain.ID
	TLSConfig func() (*tls.Config, error)
	Runtime   Runtime
	// Local collector uses provisioned configuration and a numeric probe allowlist.
	ObserveV2    func(context.Context, protocol.ObservationRequestV2) (protocol.ObservationReportV2, error)
	ControlOnly  HelloSource
	OnRejected   func()
	Now          func() time.Time
	MinBackoff   time.Duration
	MaxBackoff   time.Duration
	PingInterval time.Duration
	PongTimeout  time.Duration
	WriteTimeout time.Duration
	// Called before each attempt; inject enrollment.Client.Renew when due.
	BeforeConnect func(context.Context) error
}
type Client struct {
	o       Options
	mu      sync.Mutex
	running bool
	cancel  context.CancelFunc
	conn    *websocket.Conn
	session domain.ID
	done    chan struct{}
	closed  bool
}

func New(o Options) (*Client, error) {
	u, e := url.Parse(o.URL)
	if e != nil || u.Scheme != "wss" || u.Host == "" || u.Path != "/control/v1" || u.RawQuery != "" || u.Fragment != "" || u.User != nil || !o.NodeID.Valid() || o.TLSConfig == nil || (o.Runtime == nil) == (o.ControlOnly == nil) {
		return nil, ErrUnavailable
	}
	if o.Now == nil {
		o.Now = time.Now
	}
	if o.MinBackoff == 0 {
		o.MinBackoff = time.Second
	}
	if o.MaxBackoff == 0 {
		o.MaxBackoff = time.Minute
	}
	if o.PingInterval == 0 {
		o.PingInterval = 20 * time.Second
	}
	if o.PongTimeout == 0 {
		o.PongTimeout = time.Minute
	}
	if o.WriteTimeout == 0 {
		o.WriteTimeout = 10 * time.Second
	}
	if o.MinBackoff <= 0 || o.MaxBackoff < o.MinBackoff || o.PingInterval <= 0 || o.PongTimeout <= o.PingInterval || o.WriteTimeout <= 0 {
		return nil, ErrUnavailable
	}
	return &Client{o: o}, nil
}
func (c *Client) Run(parent context.Context) error {
	c.mu.Lock()
	if c.running || c.closed {
		c.mu.Unlock()
		return ErrUnavailable
	}
	ctx, cancel := context.WithCancel(parent)
	c.running = true
	c.cancel = cancel
	c.done = make(chan struct{})
	c.mu.Unlock()
	defer func() {
		cancel()
		c.mu.Lock()
		c.running = false
		c.conn = nil
		close(c.done)
		c.mu.Unlock()
	}()
	delay := c.o.MinBackoff
	for {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		established := false
		err := c.runOnce(ctx, func() { established = true })
		if c.o.Setup != nil && errors.Is(err, ErrSetupUnsupported) {
			return err
		}
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if established {
			delay = c.o.MinBackoff
		}
		jitter, e := rand.Int(rand.Reader, big.NewInt(int64(delay/2)+1))
		if e != nil {
			return ErrUnavailable
		}
		timer := time.NewTimer(delay/2 + time.Duration(jitter.Int64()))
		select {
		case <-ctx.Done():
			timer.Stop()
			return ctx.Err()
		case <-timer.C:
		}
		if delay < c.o.MaxBackoff {
			delay *= 2
			if delay > c.o.MaxBackoff {
				delay = c.o.MaxBackoff
			}
		}
	}
}
func (c *Client) runOnce(ctx context.Context, markEstablished func()) error {
	if c.o.BeforeConnect != nil {
		if e := c.o.BeforeConnect(ctx); e != nil {
			return e
		}
	}
	config, e := c.o.TLSConfig()
	if e != nil {
		return e
	}
	if config == nil || config.InsecureSkipVerify || config.RootCAs == nil || config.ServerName == "" || len(config.Certificates) == 0 {
		return ErrUnavailable
	}
	if len(config.Certificates[0].Certificate) == 0 {
		return ErrUnavailable
	}
	leaf, err := x509.ParseCertificate(config.Certificates[0].Certificate[0])
	if err != nil {
		return ErrUnavailable
	}
	node, err := pki.NodeID(leaf)
	if err != nil || node != c.o.NodeID {
		return ErrUnavailable
	}
	config = config.Clone()
	config.MinVersion = tls.VersionTLS13
	config.NextProtos = []string{"http/1.1"}
	selected := Subprotocol
	if c.o.EnableV2 {
		r, ok := c.o.Runtime.(interface {
			RecoveryFormat(context.Context) (int, error)
		})
		if !ok {
			return ErrUnavailable
		}
		format, err := r.RecoveryFormat(ctx)
		if err != nil || format != 2 {
			return ErrUnavailable
		}
		selected = protocol.SubprotocolV2
	}
	subprotocols := []string{selected}
	if c.o.EnableV2 {
		subprotocols = []string{protocol.SubprotocolV2ObservationStatus, protocol.SubprotocolV2}
		if c.o.Setup != nil {
			subprotocols = []string{protocol.SubprotocolV2Setup}
		}
	}
	if c.o.Resources != nil {
		offers := make([]string, 0, len(subprotocols)*2)
		for _, base := range subprotocols {
			if c.o.ReadLogs != nil {
				offers = append(offers, base+protocol.ResourceSuffix+protocol.LogTailSuffix)
			}
			offers = append(offers, base+protocol.ResourceSuffix)
		}
		subprotocols = append(offers, subprotocols...)
	}
	if c.o.Usage != nil {
		offers := []string{}
		for _, offer := range subprotocols {
			_, resources, _ := protocol.LogTailBase(offer)
			if resources {
				offers = append(offers, offer+protocol.UsageSuffix)
			}
		}
		subprotocols = append(offers, subprotocols...)
	}
	if c.o.LogPolicy != nil {
		offers := []string{}
		for _, offer := range subprotocols {
			_, r, _, _ := protocol.UsageBase(offer)
			if r {
				offers = append(offers, offer+protocol.LogPolicySuffix)
			}
		}
		subprotocols = append(offers, subprotocols...)
	}
	dialer := websocket.Dialer{TLSClientConfig: config, Subprotocols: subprotocols, HandshakeTimeout: 10 * time.Second, ReadBufferSize: 4096, WriteBufferSize: 4096, EnableCompression: false}
	conn, resp, e := dialer.DialContext(ctx, c.o.URL, http.Header{})
	if resp != nil && resp.Body != nil {
		resp.Body.Close()
	}
	if e != nil {
		if c.o.Setup != nil && resp != nil && resp.StatusCode == 400 {
			return ErrSetupUnsupported
		}
		return ErrUnavailable
	}
	defer conn.Close()
	stopOnCancel := context.AfterFunc(ctx, func() { _ = conn.Close() })
	defer stopOnCancel()
	base, resourceSupport, logs, usage, policySupport := protocol.LogPolicyBase(conn.Subprotocol())
	if policySupport && c.o.LogPolicy == nil {
		return ErrUnavailable
	}
	if usage && c.o.Usage == nil {
		return ErrUnavailable
	}
	if logs && c.o.ReadLogs == nil {
		return ErrUnavailable
	}
	if resourceSupport && c.o.Resources == nil {
		return ErrUnavailable
	}
	setup := c.o.EnableV2 && c.o.Setup != nil && base == protocol.SubprotocolV2Setup
	observationStatus := setup || c.o.EnableV2 && base == protocol.SubprotocolV2ObservationStatus
	if c.o.Setup != nil && !setup {
		return ErrSetupUnsupported
	}
	if base != selected && !observationStatus {
		return ErrUnavailable
	}
	var session domain.ID
	if c.o.EnableV2 {
		conn.SetReadLimit(protocol.MaxMessageBytes)
		_ = conn.SetReadDeadline(time.Now().Add(c.o.PongTimeout))
		typ, data, e := conn.ReadMessage()
		if e != nil || typ != websocket.TextMessage {
			return ErrUnavailable
		}
		w, e := protocol.DecodeSessionV2(data, c.o.NodeID)
		if e != nil || w.Type != "welcome" {
			return ErrUnavailable
		}
		session = w.SessionID
	} else if resourceSupport {
		conn.SetReadLimit(protocol.MaxMessageBytes)
		_ = conn.SetReadDeadline(time.Now().Add(c.o.PongTimeout))
		typ, data, err := conn.ReadMessage()
		if err != nil || typ != websocket.TextMessage {
			return ErrUnavailable
		}
		w, err := protocol.DecodeResource(data, c.o.NodeID)
		if err != nil || w.Type != "resource_welcome" {
			return ErrUnavailable
		}
		session = w.SessionID
	}
	c.mu.Lock()
	c.session = session
	c.conn = conn
	c.mu.Unlock()
	defer func() {
		c.mu.Lock()
		if c.conn == conn {
			c.conn = nil
			c.session = ""
		}
		c.mu.Unlock()
	}()
	conn.SetReadLimit(protocol.MaxMessageBytes)
	_ = conn.SetReadDeadline(time.Now().Add(c.o.PongTimeout))
	conn.SetPongHandler(func(string) error {
		markEstablished()
		return conn.SetReadDeadline(time.Now().Add(c.o.PongTimeout))
	})
	local, cancel := context.WithCancel(ctx)
	defer cancel()
	var write sync.Mutex
	writeData := func(data []byte) error {
		write.Lock()
		defer write.Unlock()
		_ = conn.SetWriteDeadline(time.Now().Add(c.o.WriteTimeout))
		return conn.WriteMessage(websocket.TextMessage, data)
	}
	var policyJob logPolicyReader
	defer func() { cancel(); policyJob.wg.Wait() }()
	var usageJob usageReader
	defer usageJob.close()
	var logJob logReader
	defer func() { cancel(); logJob.wait.Wait() }()
	var resourceJobs *resourceCollector
	if resourceSupport {
		resourceJobs = newResourceCollector(local, c.o.NodeID, session, c.o.Resources, c.o.Now, writeData)
		defer resourceJobs.close()
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		tick := time.NewTicker(c.o.PingInterval)
		defer tick.Stop()
		for {
			select {
			case <-local.Done():
				conn.Close()
				return
			case <-tick.C:
				if e := conn.WriteControl(websocket.PingMessage, nil, time.Now().Add(c.o.WriteTimeout)); e != nil {
					conn.Close()
					return
				}
			}
		}
	}()
	defer func() { cancel(); <-done }()
	writeV2 := func(v protocol.SessionV2) error {
		if v.Validate(c.o.NodeID) != nil {
			return ErrUnavailable
		}
		data, e := json.Marshal(v)
		if e != nil || len(data) > protocol.MaxMessageBytes {
			return ErrUnavailable
		}
		return writeData(data)
	}
	send := func(m protocol.Message) error {
		m.Version = protocol.Version
		m.NodeID = c.o.NodeID
		m.SentAt = c.o.Now()
		id, e := domain.NewID("msg")
		if e != nil {
			return e
		}
		m.MessageID = id
		if e = m.Validate(c.o.NodeID); e != nil {
			return e
		}
		var payload any = m
		if c.o.EnableV2 {
			m.Version = 2
			v := protocol.SessionV2{Message: m, SessionID: session}
			if m.Type == "hello" {
				v.RecoveryFormat = 2
			}
			return writeV2(v)
		}
		data, e := json.Marshal(payload)
		if e != nil || len(data) > protocol.MaxMessageBytes {
			return ErrUnavailable
		}
		return writeData(data)
	}

	// Keep the reader free to process ping/pong while B05 performs slow work.
	// One worker serializes all runtime calls and data writes; bounded queue fails
	// closed if the peer floods commands or receipts.
	type job struct {
		protocol.Message
		request      *protocol.ObservationRequestV2
		setupReceipt *protocol.SetupReceipt
	}
	jobs := make(chan job, 128)
	workerDone := make(chan struct{})
	go func() {
		defer close(workerDone)
		defer conn.Close()
		type resultKey struct {
			task     domain.ID
			sequence int64
		}
		pending := map[resultKey]bool{}
		sendHello := func() error {
			hello, e := c.hello(local)
			if e != nil {
				return e
			}
			for _, r := range hello.PendingResults {
				pending[resultKey{r.TaskID, r.Sequence}] = true
			}
			return send(protocol.Message{Type: "hello", Hello: &hello})
		}
		if sendHello() != nil {
			return
		}
		if setup {
			report, err := c.o.Setup.PendingSetup(local)
			if err != nil {
				return
			}
			if report != nil {
				id, err := domain.NewID("msg")
				if err != nil {
					return
				}
				v := protocol.SetupSession{SessionV2: protocol.SessionV2{Message: protocol.Message{Version: 2, Type: "setup_report", MessageID: id, NodeID: c.o.NodeID, SentAt: c.o.Now()}, SessionID: session}, SetupReport: report}
				if v.Validate(c.o.NodeID) != nil {
					return
				}
				b, err := json.Marshal(v)
				if err != nil {
					return
				}
				if writeData(b) != nil {
					return
				}
			}
		}
		// A Pong after the first Hello distinguishes an accepted short
		// session from an upgraded connection whose Hello was rejected.
		if conn.WriteControl(websocket.PingMessage, nil, time.Now().Add(c.o.WriteTimeout)) != nil {
			return
		}
		for {
			select {
			case <-local.Done():
				return
			case m := <-jobs:
				switch m.Type {
				case "setup_receipt":
					if !setup || m.setupReceipt == nil || c.o.Setup.AcknowledgeSetup(local, *m.setupReceipt) != nil {
						return
					}
				case "observe":
					if c.o.ObserveV2 == nil || m.request == nil || m.request.Deadline.After(c.o.Now().Add(30*time.Second)) {
						return
					}
					probe, cancelProbe := context.WithDeadline(local, m.request.Deadline)
					var report protocol.ObservationReportV2
					var err error
					if !m.request.Deadline.After(c.o.Now()) {
						err = context.DeadlineExceeded
					} else {
						report, err = c.o.ObserveV2(probe, *m.request)
					}
					cancelProbe()
					if err != nil {
						// Advisory failure cannot cancel commands/receipts. Base V2 retains
						// its deadline-bound slot; negotiated peers release the exact ID now.
						code := "OBSERVATION_UNAVAILABLE"
						if errors.Is(err, context.DeadlineExceeded) {
							code = "OBSERVATION_EXPIRED"
						}
						if errors.Is(err, context.Canceled) {
							code = "OBSERVATION_CANCELLED"
						}
						slog.Warn("Observation unavailable", "request", m.request.ID, "stage", "collect", "code", code)
						if !observationStatus {
							continue
						}
						report = protocol.ObservationReportV2{ID: m.request.ID, Failure: &protocol.ObservationFailureV2{Code: code}}
					} else if report.Failure != nil {
						return
					}
					if report.ID != m.request.ID || !report.Valid(c.o.NodeID) {
						return
					}
					id, err := domain.NewID("msg")
					if err != nil || writeV2(protocol.SessionV2{Message: protocol.Message{Version: 2, Type: "observation", MessageID: id, NodeID: c.o.NodeID, SentAt: c.o.Now()}, SessionID: session, ObservationReport: &report}) != nil {
						return
					}
				case "command":
					if c.o.Runtime == nil {
						c.reject(conn)
						return
					}
					if !c.o.Now().Before(m.Command.Deadline) {
						return
					}
					execution, cancelExecution := context.WithDeadline(local, m.Command.Deadline)
					result, e := c.o.Runtime.Execute(execution, *m.Command)
					cancelExecution()
					if e != nil || result.TaskID != m.Command.TaskID || result.NodeID != c.o.NodeID || result.TargetRevision != m.Command.TargetRevision || result.TargetDigest != m.Command.TargetDigest {
						return
					}
					pending[resultKey{result.TaskID, result.Sequence}] = true
					if send(protocol.Message{Type: "result", Result: &result}) != nil {
						return
					}
				case "receipt":
					if c.o.Runtime == nil {
						c.reject(conn)
						return
					}
					if !pending[resultKey{m.Receipt.TaskID, m.Receipt.Sequence}] {
						return
					}
					if c.o.Runtime.Acknowledge(local, *m.Receipt) != nil {
						return
					}
					delete(pending, resultKey{m.Receipt.TaskID, m.Receipt.Sequence})
					if len(pending) == 0 {
						hello, e := c.hello(local)
						if e != nil {
							return
						}
						if len(hello.PendingResults) > 0 {
							for _, r := range hello.PendingResults {
								pending[resultKey{r.TaskID, r.Sequence}] = true
							}
							if send(protocol.Message{Type: "hello", Hello: &hello}) != nil {
								return
							}
						}
					}
				default:
					return
				}
			}
		}
	}()
	defer func() { cancel(); <-workerDone }()
	for {
		typ, data, e := conn.ReadMessage()
		if e != nil {
			return e
		}
		if typ != websocket.TextMessage {
			return ErrUnavailable
		}
		kind := protocol.FrameType(data)
		if strings.HasPrefix(kind, "log_policy_") {
			if !policySupport {
				return ErrUnavailable
			}
			m, e := protocol.DecodeLogPolicy(data, c.o.NodeID, session)
			if e != nil || m.Type != "log_policy_query" {
				return ErrUnavailable
			}
			if e = policyJob.start(local, m, c.o.LogPolicy, writeData); e != nil {
				return e
			}
			markEstablished()
			continue
		}
		if strings.HasPrefix(kind, "usage_") {
			if !usage {
				return ErrUnavailable
			}
			m, err := protocol.DecodeUsage(data, c.o.NodeID, session)
			if err != nil {
				return ErrUnavailable
			}
			if err = usageJob.receive(local, m, c.o.Usage, writeData); err != nil {
				return err
			}
			markEstablished()
			continue
		}
		if strings.HasPrefix(kind, "log_") {
			if !logs {
				return ErrUnavailable
			}
			m, err := protocol.DecodeLogMessage(data, c.o.NodeID, session)
			if err != nil || m.Type != "log_query" {
				return ErrUnavailable
			}
			if err = logJob.start(local, m, c.o.ReadLogs, writeData); err != nil {
				return err
			}
			markEstablished()
			continue
		}
		if strings.HasPrefix(kind, "resource_") {
			if resourceJobs == nil || resourceJobs.receive(data) != nil {
				return ErrUnavailable
			}
			markEstablished()
			continue
		}
		var m protocol.Message
		var request *protocol.ObservationRequestV2
		var setupReceipt *protocol.SetupReceipt
		if c.o.EnableV2 {
			var v protocol.SessionV2
			if setup {
				var sv protocol.SetupSession
				sv, e = protocol.DecodeSetupSession(data, c.o.NodeID)
				v = sv.SessionV2
				setupReceipt = sv.SetupReceipt
			} else {
				v, e = protocol.DecodeSessionV2(data, c.o.NodeID)
			}
			if v.SessionID != session {
				e = ErrUnavailable
			}
			m = v.Message
			request = v.ObservationRequest
			m.Version = protocol.Version
		} else {
			m, e = protocol.Decode(data, c.o.NodeID)
		}
		if e != nil {
			return e
		}
		if m.Type != "command" && m.Type != "receipt" && (m.Type != "observe" || request == nil) && (m.Type != "setup_receipt" || !setup || setupReceipt == nil) {
			return ErrUnavailable
		}
		markEstablished()
		select {
		case jobs <- job{Message: m, request: request, setupReceipt: setupReceipt}:
		case <-local.Done():
			return local.Err()
		default:
			return ErrUnavailable
		}
	}
}

func (c *Client) Close() error {
	c.mu.Lock()
	c.closed = true
	if c.cancel != nil {
		c.cancel()
	}
	if c.conn != nil {
		c.conn.Close()
	}
	done := c.done
	running := c.running
	c.mu.Unlock()
	if running {
		<-done
	}
	return nil
}

// Reconnect adopts a newly renewed identity without stopping the Run lifecycle.
func (c *Client) Reconnect() {
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.conn != nil {
		c.conn.Close()
	}
}

func (c *Client) hello(ctx context.Context) (protocol.Hello, error) {
	if c.o.ControlOnly != nil {
		return c.o.ControlOnly.Hello(ctx)
	}
	return c.o.Runtime.Hello(ctx)
}
func (c *Client) reject(conn *websocket.Conn) {
	if c.o.OnRejected != nil {
		c.o.OnRejected()
	}
	_ = conn.WriteControl(websocket.CloseMessage, websocket.FormatCloseMessage(websocket.ClosePolicyViolation, "business execution unavailable"), time.Now().Add(c.o.WriteTimeout))
}
