package routes

import (
	"context"
	"sync"

	"github.com/nicccce/meshstrata/internal/domain"
)

// HTTP and the recovery worker resume the same durable publication. Coordinate
// its preparation through task binding so one compiler cannot report failure
// from a stale snapshot after the other has already accepted that exact intent.
// This is not a CAS retry: route, node, inventory and full Pin fences still run.
// Database checks remain authoritative across service/process reconstruction.
type publicationLocks struct {
	mu    sync.Mutex
	slots map[domain.ID]*publicationSlot
}
type publicationSlot struct {
	token chan struct{}
	users int
}

func (p *publicationLocks) acquire(ctx context.Context, id domain.ID) (func(), error) {
	p.mu.Lock()
	slot := p.slots[id]
	if slot == nil {
		if len(p.slots) >= 128 {
			p.mu.Unlock()
			return nil, problem(domain.DependencyInUse, "/publication")
		}
		if p.slots == nil {
			p.slots = make(map[domain.ID]*publicationSlot)
		}
		slot = &publicationSlot{token: make(chan struct{}, 1)}
		slot.token <- struct{}{}
		p.slots[id] = slot
	}
	slot.users++
	p.mu.Unlock()
	drop := func() {
		p.mu.Lock()
		slot.users--
		if slot.users == 0 {
			delete(p.slots, id)
		}
		p.mu.Unlock()
	}
	select {
	case <-ctx.Done():
		drop()
		return nil, ctx.Err()
	case <-slot.token:
		if ctx.Err() != nil {
			slot.token <- struct{}{}
			drop()
			return nil, ctx.Err()
		}
		return func() { slot.token <- struct{}{}; drop() }, nil
	}
}
