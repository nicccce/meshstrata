package routes

import (
	"context"
	"errors"
	"testing"
)

func TestPublicationWaitCancellationReleasesSlot(t *testing.T) {
	var locks publicationLocks
	id := idAt("publication", 1)
	release, e := locks.acquire(context.Background(), id)
	testOK(t, e)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, e := locks.acquire(ctx, id); !errors.Is(e, context.Canceled) {
		t.Fatal(e)
	}
	release()
	if len(locks.slots) != 0 {
		t.Fatal("abandoned slot")
	}
	release, e = locks.acquire(context.Background(), id)
	testOK(t, e)
	release()
}
