// hostprobe runs isolated T02 measurements with credentials supplied only via files or stdin.
package main

import (
	"bytes"
	"context"
	"crypto/ecdh"
	"crypto/rand"
	"crypto/tls"
	"database/sql"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"golang.org/x/sys/unix"
	_ "modernc.org/sqlite"
)

func main() {
	if err := run(os.Args[1:]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func emit(data any) error {
	return json.NewEncoder(os.Stdout).Encode(data)
}

func readInput(data any) error {
	dec := json.NewDecoder(io.LimitReader(os.Stdin, 1<<20))
	dec.DisallowUnknownFields()
	return dec.Decode(data)
}

func run(args []string) error {
	if len(args) == 0 {
		return errors.New("expected hostprobe action")
	}
	switch args[0] {
	case "free-port":
		l, err := net.Listen("tcp4", "127.0.0.1:0")
		if err != nil {
			return err
		}
		defer l.Close()
		return emit(l.Addr().(*net.TCPAddr).Port)
	case "pidfd":
		fd, err := unix.PidfdOpen(os.Getpid(), 0)
		if err != nil {
			return err
		}
		defer unix.Close(fd)
		return unix.PidfdSendSignal(fd, 0, nil, 0)
	case "echo":
		var cfg echoConfig
		if err := readInput(&cfg); err != nil {
			return err
		}
		return serveEcho(cfg)
	case "probe":
		var cfg probeConfig
		if err := readInput(&cfg); err != nil {
			return err
		}
		return emit(map[string]any{
			"tcp": observe(cfg.SOCKS, cfg.TCP),
			"udp": cfg.UDP != "" && echoUDP(cfg.SOCKS, cfg.UDP),
			"at":  time.Now().UTC(),
		})
	case "hold":
		var cfg holdConfig
		if err := readInput(&cfg); err != nil {
			return err
		}
		return hold(cfg)
	case "reality":
		if len(args) != 2 || !filepath.IsAbs(args[1]) {
			return errors.New("expected private material output path")
		}
		key, err := ecdh.X25519().GenerateKey(rand.Reader)
		if err != nil {
			return err
		}
		f, err := os.OpenFile(args[1], os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			return err
		}
		defer f.Close()
		if _, err := f.WriteString(base64.RawURLEncoding.EncodeToString(key.Bytes())); err != nil {
			return err
		}
		return emit(base64.RawURLEncoding.EncodeToString(key.PublicKey().Bytes()))
	case "db":
		if len(args) != 2 {
			return errors.New("expected Controller database path")
		}
		return query(args[1])
	case "listener":
		if len(args) != 3 {
			return errors.New("expected network and address")
		}
		if strings.HasPrefix(args[1], "tcp") {
			l, err := net.Listen(args[1], args[2])
			if err != nil {
				return err
			}
			defer l.Close()
		} else if strings.HasPrefix(args[1], "udp") {
			l, err := net.ListenPacket(args[1], args[2])
			if err != nil {
				return err
			}
			defer l.Close()
		} else {
			return errors.New("unsupported transport")
		}
		if err := emit(map[string]bool{"ready": true}); err != nil {
			return err
		}
		time.Sleep(5 * time.Minute)
		return nil
	default:
		return errors.New("unknown hostprobe action")
	}
}

type echoConfig struct {
	Cert string
	Key  string
}

func serveEcho(cfg echoConfig) error {
	tcp, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return err
	}
	defer tcp.Close()
	udp, err := net.ListenPacket("udp4", "127.0.0.1:0")
	if err != nil {
		return err
	}
	defer udp.Close()
	addresses := map[string]string{"tcp": tcp.Addr().String(), "udp": udp.LocalAddr().String()}
	if cfg.Cert != "" {
		cert, err := tls.LoadX509KeyPair(cfg.Cert, cfg.Key)
		if err != nil {
			return err
		}
		server, err := tls.Listen("tcp4", "127.0.0.1:0", &tls.Config{
			Certificates: []tls.Certificate{cert}, MinVersion: tls.VersionTLS13,
		})
		if err != nil {
			return err
		}
		defer server.Close()
		go acceptEcho(server)
		addresses["tls"] = server.Addr().String()
	}
	go acceptEcho(tcp)
	if err := emit(addresses); err != nil {
		return err
	}
	for {
		var data [128]byte
		n, addr, err := udp.ReadFrom(data[:])
		if err != nil {
			return err
		}
		_, _ = udp.WriteTo(data[:n], addr)
	}
}

func acceptEcho(server net.Listener) {
	for {
		c, err := server.Accept()
		if err != nil {
			return
		}
		go func() {
			defer c.Close()
			_ = c.SetDeadline(time.Now().Add(10 * time.Minute))
			_, _ = io.Copy(c, c)
		}()
	}
}

type probeConfig struct {
	SOCKS string
	TCP   string
	UDP   string
}

func socks(socks, target string, command byte) (net.Conn, string, error) {
	c, err := net.DialTimeout("tcp4", socks, 2*time.Second)
	if err != nil {
		return nil, "", err
	}
	relay, err := socksRequest(c, target, command)
	if err != nil {
		c.Close()
		return nil, "", err
	}
	return c, relay, nil
}

func address(target string) ([]byte, error) {
	host, port, err := net.SplitHostPort(target)
	if err != nil {
		return nil, err
	}
	ip := net.ParseIP(host).To4()
	n, err := strconv.ParseUint(port, 10, 16)
	if err != nil || ip == nil {
		return nil, errors.New("expected numeric IPv4 and port")
	}
	out := append([]byte{1}, ip...)
	return binary.BigEndian.AppendUint16(out, uint16(n)), nil
}

func socksRequest(c net.Conn, target string, command byte) (string, error) {
	if err := c.SetDeadline(time.Now().Add(4 * time.Second)); err != nil {
		return "", err
	}
	if _, err := c.Write([]byte{5, 1, 0}); err != nil {
		return "", err
	}
	var header [4]byte
	if _, err := io.ReadFull(c, header[:2]); err != nil || header[0] != 5 || header[1] != 0 {
		return "", errors.New("SOCKS greeting failed")
	}
	addr, err := address(target)
	if err != nil {
		return "", err
	}
	if _, err := c.Write(append([]byte{5, command, 0}, addr...)); err != nil {
		return "", err
	}
	if _, err := io.ReadFull(c, header[:]); err != nil || header != [4]byte{5, 0, 0, 1} {
		return "", errors.New("SOCKS IPv4 request failed")
	}
	var response [6]byte
	if _, err := io.ReadFull(c, response[:]); err != nil {
		return "", err
	}
	return net.JoinHostPort(net.IP(response[:4]).String(), strconv.Itoa(int(binary.BigEndian.Uint16(response[4:])))), nil
}

func observe(proxy, target string) string {
	c, _, err := socks(proxy, target, 1)
	if err != nil {
		return "socks_failed"
	}
	defer c.Close()
	return exchange(c)
}

func exchange(c net.Conn) string {
	_ = c.SetDeadline(time.Now().Add(3 * time.Second))
	var data, reply [32]byte
	if _, err := rand.Read(data[:]); err != nil {
		return "entropy_error"
	}
	_, err := c.Write(data[:])
	if err == nil {
		_, err = io.ReadFull(c, reply[:])
	}
	switch {
	case err == nil && reply == data:
		return "echo_matched"
	case err == nil:
		return "payload_mismatch"
	case errors.Is(err, os.ErrDeadlineExceeded):
		return "timeout"
	case errors.Is(err, io.EOF), errors.Is(err, io.ErrUnexpectedEOF), errors.Is(err, syscall.ECONNRESET), errors.Is(err, syscall.EPIPE):
		return "closed"
	default:
		return "transport_error"
	}
}

func echoUDP(proxy, target string) bool {
	conn, relay, err := socks(proxy, "127.0.0.1:0", 3)
	if err != nil {
		return false
	}
	defer conn.Close()
	udp, err := net.DialTimeout("udp4", relay, time.Second)
	if err != nil {
		return false
	}
	defer udp.Close()
	_ = udp.SetDeadline(time.Now().Add(4 * time.Second))
	addr, err := address(target)
	if err != nil {
		return false
	}
	var data [32]byte
	if _, err := rand.Read(data[:]); err != nil {
		return false
	}
	packet := append(append([]byte{0, 0, 0}, addr...), data[:]...)
	if _, err := udp.Write(packet); err != nil {
		return false
	}
	var reply [128]byte
	n, err := udp.Read(reply[:])
	return err == nil && n == len(packet) && bytes.Equal(reply[:n], packet)
}

type holdConfig struct {
	Old, Keep, Target string
	Expiry            time.Time
}

func hold(cfg holdConfig) error {
	old, _, err := socks(cfg.Old, cfg.Target, 1)
	if err != nil {
		return errors.New("old stream did not connect")
	}
	defer old.Close()
	keep, _, err := socks(cfg.Keep, cfg.Target, 1)
	if err != nil {
		return errors.New("retained stream did not connect")
	}
	defer keep.Close()
	if exchange(old) != "echo_matched" || exchange(keep) != "echo_matched" {
		return errors.New("initial persistent echo failed")
	}
	if err := emit(map[string]any{"ready": true, "at": time.Now().UTC()}); err != nil {
		return err
	}
	for time.Now().Before(cfg.Expiry.Add(15 * time.Second)) {
		if exchange(keep) != "echo_matched" {
			return errors.New("existing retained stream failed")
		}
		oldResult := exchange(old)
		if oldResult == "closed" {
			if time.Now().Before(cfg.Expiry) {
				return errors.New("old stream closed before expiry")
			}
			fresh := observe(cfg.Old, cfg.Target)
			return emit(map[string]any{"old": oldResult, "retained": exchange(keep),
				"fresh_old": fresh, "at": time.Now().UTC()})
		}
		if oldResult != "echo_matched" {
			return fmt.Errorf("old stream result %s", oldResult)
		}
		time.Sleep(300 * time.Millisecond)
	}
	return errors.New("old stream survived expiry")
}

func query(path string) error {
	var input struct {
		SQL  string
		Args []any
	}
	if err := readInput(&input); err != nil {
		return err
	}
	text := strings.TrimSpace(input.SQL)
	if !strings.HasPrefix(text, "SELECT ") && text != "PRAGMA foreign_key_check" {
		return errors.New("test query must be read-only")
	}
	uri := url.URL{Scheme: "file", Path: path, RawQuery: "mode=ro&_pragma=query_only(1)&_pragma=busy_timeout(2500)"}
	db, err := sql.Open("sqlite", uri.String())
	if err != nil {
		return err
	}
	defer db.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	rows, err := db.QueryContext(ctx, text, input.Args...)
	if err != nil {
		return err
	}
	defer rows.Close()
	columns, err := rows.Columns()
	if err != nil {
		return err
	}
	result := make([][]any, 0)
	for rows.Next() {
		values := make([]any, len(columns))
		targets := make([]any, len(columns))
		for i := range values {
			targets[i] = &values[i]
		}
		if err := rows.Scan(targets...); err != nil {
			return err
		}
		result = append(result, values)
	}
	if err := rows.Err(); err != nil {
		return err
	}
	return emit(result)
}
