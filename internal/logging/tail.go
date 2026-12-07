package logging

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"os"
	"slices"
	"syscall"
	"time"
)

const (
	MaxTailLines = 200
	MaxTailBytes = 64 << 10
)

var (
	ErrTailLimits      = errors.New("invalid log tail limits")
	ErrTailUnavailable = errors.New("component log tail unavailable")
)

// TailRecord contains the public projection used for component diagnostics.
type TailRecord struct {
	Time    time.Time `json:"time"`
	Level   string    `json:"level"`
	Message string    `json:"msg"`
	Code    string    `json:"code,omitempty"`
	Error   string    `json:"error,omitempty"`
	Stage   string    `json:"stage,omitempty"`
	Task    string    `json:"task,omitempty"`
	Node    string    `json:"node,omitempty"`
	Request string    `json:"request,omitempty"`
}

type TailResult struct {
	Records   []TailRecord `json:"records"`
	Truncated bool         `json:"truncated"`
	Skipped   int          `json:"skipped"`
}

// FilterTailRecord projects one bounded disk or wire record onto the same
// public fields. Malformed records never fall back to displaying raw bytes.
func FilterTailRecord(raw []byte) (TailRecord, bool) {
	var r TailRecord
	if len(raw) > MaxRecordBytes || json.Unmarshal(raw, &r) != nil || r.Time.IsZero() || r.Message == "" {
		return TailRecord{}, false
	}
	switch r.Level {
	case "DEBUG", "INFO", "WARN", "ERROR":
	default:
		return TailRecord{}, false
	}
	r.Time = r.Time.UTC()
	if r.Time.Year() < 0 || r.Time.Year() > 9999 {
		return TailRecord{}, false
	}
	r.Message = safeMessage(r.Message)
	for key, field := range map[string]*string{"code": &r.Code, "stage": &r.Stage, "task": &r.Task, "node": &r.Node, "request": &r.Request} {
		if _, ok := safeAttr(slog.String(key, *field)); !ok {
			*field = ""
		}
	}
	// The disk/wire representation of an error is its public error code.
	if !codePattern.MatchString(r.Error) {
		r.Error = ""
	}
	return r, true
}

// TailOf uses the writer owned by this logger, including a logger with
// additional attributes. It accepts no file or component selector.
func TailOf(ctx context.Context, logger *slog.Logger, maxLines, maxBytes int) (TailResult, error) {
	if logger != nil {
		if handler, ok := logger.Handler().(*safeHandler); ok {
			if writer, ok := handler.sink.(*Writer); ok {
				return writer.Tail(ctx, maxLines, maxBytes)
			}
		}
	}
	return TailResult{}, ErrTailUnavailable
}

// Tail reads at most maxBytes of recent file contents plus one byte to
// recognize an exact line boundary. Returned JSONL is also at most maxBytes.
func (w *Writer) Tail(ctx context.Context, maxLines, maxBytes int) (TailResult, error) {
	if maxLines < 1 || maxLines > MaxTailLines || maxBytes < 1 || maxBytes > MaxTailBytes {
		return TailResult{}, ErrTailLimits
	}
	if err := ctx.Err(); err != nil {
		return TailResult{}, err
	}
	// A query deadline also applies while a write, rotation or previous
	// read holds the mutex. Poll only on contention.
	if !w.mu.TryLock() {
		retry := time.NewTicker(5 * time.Millisecond)
		defer retry.Stop()
		for !w.mu.TryLock() {
			select {
			case <-ctx.Done():
				return TailResult{}, ctx.Err()
			case <-retry.C:
			}
		}
	}
	defer w.mu.Unlock()
	if w.closed {
		return TailResult{}, os.ErrClosed
	}
	if w.root == nil {
		return TailResult{}, ErrTailUnavailable
	}
	// Each component keeps at most 1024 files. Bound directory traversal
	// independently of the number of foreign entries in the private directory.
	files, err := w.listContext(ctx, 4096)
	if err != nil {
		return TailResult{}, err
	}
	now := w.now()
	result := TailResult{Records: []TailRecord{}}
	readLeft, outputLeft := maxBytes, maxBytes
	for _, file := range slices.Backward(files) {
		if err := ctx.Err(); err != nil {
			return TailResult{}, err
		}
		if file.size == 0 || !w.retained(file, now) {
			continue
		}
		if readLeft == 0 || len(result.Records) == maxLines {
			result.Truncated = true
			break
		}
		size := int(min(file.size, int64(readLeft)))
		readLeft -= size
		data, partial, err := w.readSuffix(file, size)
		if err != nil {
			return TailResult{}, err
		}
		result.Truncated = result.Truncated || partial
		end := bytes.LastIndexByte(data, '\n')
		if end != len(data)-1 {
			result.Skipped++ // interrupted append without a terminating newline
		}
		for end >= 0 {
			if err := ctx.Err(); err != nil {
				return TailResult{}, err
			}
			if len(result.Records) == maxLines {
				result.Truncated = true
				break
			}
			prev := bytes.LastIndexByte(data[:end], '\n')
			record, ok := FilterTailRecord(data[prev+1 : end])
			end = prev
			if !ok {
				result.Skipped++
				continue
			}
			encoded, err := json.Marshal(record)
			if err != nil {
				return TailResult{}, err
			}
			if len(encoded)+1 > outputLeft {
				result.Truncated = true
				slices.Reverse(result.Records)
				return result, nil
			}
			outputLeft -= len(encoded) + 1
			result.Records = append(result.Records, record)
		}
	}
	slices.Reverse(result.Records)
	return result, nil
}

func (w *Writer) readSuffix(file logFile, size int) ([]byte, bool, error) {
	f, err := w.root.OpenFile(file.name, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, false, err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		return nil, false, err
	}
	if !regular(info) || !os.SameFile(info, file.info) || info.Size() != file.size {
		return nil, false, ErrUnsafe
	}
	start := file.size - int64(size)
	partial := start > 0
	if partial {
		start--
		size++
	}
	data := make([]byte, size)
	if _, err := f.ReadAt(data, start); err != nil {
		return nil, false, err
	}
	if partial {
		_, data, _ = bytes.Cut(data, []byte{'\n'})
	}
	return data, partial, nil
}
