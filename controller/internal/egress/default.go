package egress

import (
	"context"
	"encoding/json"

	"github.com/nicccce/meshstrata/controller/internal/stage3"
	"github.com/nicccce/meshstrata/controller/internal/storage/dbgen"
	"github.com/nicccce/meshstrata/internal/control"
	"github.com/nicccce/meshstrata/internal/domain"
)

// EnsureDefault resolves the terminal node's current default exit. Discovery,
// creation and the replay record share one transaction, including on a cache hit.
func (s *Service) EnsureDefault(ctx context.Context, m domain.Mutation, node domain.ID, dns control.Pin) (control.Pin, error) {
	const op = "egress.policy.default"
	if err := validateWrite(m, "", "default"); err != nil {
		return control.Pin{}, err
	}
	target := control.EgressTarget{NodeID: node, Type: "node_default"}
	if !target.Valid() || !dns.Valid() {
		return control.Pin{}, problem(domain.InvalidArgument, "")
	}
	hash, err := control.ComponentDigest(struct {
		Node domain.ID
		DNS  control.Pin
	}{node, dns})
	if err != nil {
		return control.Pin{}, safe(ctx, err)
	}
	var result control.Pin
	err = s.opts.DB.Write(ctx, func(q *dbgen.Queries) error {
		replay, found, err := getReplay(ctx, q, op, m.IdempotencyKey, hash)
		if err != nil || found {
			result = replay
			return err
		}
		n, err := q.GetNode(ctx, string(node))
		if err != nil {
			return err
		}
		if n.RemovedAt.Valid {
			return problem(domain.NotFound, "/node_id")
		}
		prepared, err := q.I03CPreparation(ctx, string(node))
		if err != nil {
			return err
		}
		var current control.DNSInput
		if err := json.Unmarshal(prepared.Dns, &current); err != nil {
			return err
		}
		if current.Pin != dns || n.TargetDnsRevision != int64(dns.Revision) {
			return problem(domain.RevisionConflict, "/dns")
		}
		result, err = s.resolveDefault(ctx, q, m, target, dns)
		if err != nil {
			return err
		}
		b, _ := json.Marshal(result)
		return q.B06InsertMutation(ctx, dbgen.B06InsertMutationParams{Operation: op, IdemKey: m.IdempotencyKey, RequestDigest: hash, Result: b})
	})
	if err != nil {
		return control.Pin{}, safe(ctx, err)
	}
	return result, nil
}

func defaultSpec(target control.EgressTarget, pin, dns control.Pin) control.EgressSpec {
	return control.EgressSpec{
		NodeID: target.NodeID, DNS: dns,
		Targets: []control.PinnedEgressTarget{{Pin: pin, Spec: target}},
		Rules:   []control.EgressRule{{Destination: "MATCH", Target: &pin}},
	}
}

// Match by immutable content, never by name. Several manually created targets
// can be equivalent, so consider policies referring to any active target head.
func (s *Service) resolveDefault(ctx context.Context, q *dbgen.Queries, m domain.Mutation, target control.EgressTarget, dns control.Pin) (control.Pin, error) {
	node := target.NodeID
	digest, err := control.ComponentDigest(target)
	if err != nil {
		return control.Pin{}, err
	}
	var chosen control.Pin
	candidates := make(map[string]bool)
	for _, kind := range []string{"target", "policy"} {
		if kind == "policy" && !chosen.Valid() {
			break
		}
		page := dbgen.I03CListEgressParams{Kind: kind, NodeID: string(node), PageSize: 200}
		for {
			rows, err := q.I03CListEgress(ctx, page)
			if err != nil {
				return control.Pin{}, err
			}
			for _, row := range rows {
				pin := control.Pin{ID: domain.ID(row.ID), Revision: domain.Revision(row.Revision), Digest: row.Digest}
				if kind == "policy" && candidates[pin.Digest] {
					return pin, nil
				}
				if kind == "target" && pin.Digest == digest {
					if !chosen.Valid() {
						chosen = pin
					}
					expected, err := control.ComponentDigest(defaultSpec(target, pin, dns))
					if err != nil {
						return control.Pin{}, err
					}
					candidates[expected] = true
				}
			}
			if int64(len(rows)) < page.PageSize {
				break
			}
			page.AfterID = rows[len(rows)-1].ID
		}
	}
	if !chosen.Valid() {
		chosen, err = s.insertDefault(ctx, q, m, node, "target", target)
		if err != nil {
			return control.Pin{}, err
		}
	}
	spec := defaultSpec(target, chosen, dns)
	policy, err := s.insertDefault(ctx, q, m, node, "policy", spec)
	if err != nil {
		return control.Pin{}, err
	}
	if err := spec.Validate(policy, false); err != nil {
		return control.Pin{}, err
	}
	err = q.B06InsertPolicyTarget(ctx, dbgen.B06InsertPolicyTargetParams{PolicyID: string(policy.ID), PolicyRevision: int64(policy.Revision), TargetID: string(chosen.ID), TargetRevision: int64(chosen.Revision)})
	return policy, err
}

func (s *Service) insertDefault(ctx context.Context, q *dbgen.Queries, m domain.Mutation, node domain.ID, kind string, spec any) (control.Pin, error) {
	id, err := s.opts.NewID(kind)
	if err != nil {
		return control.Pin{}, err
	}
	pin, err := stage3.NewPin(id, 1, spec)
	if err != nil {
		return control.Pin{}, err
	}
	if err := stage3.RequireActive(ctx, q, kind, id); err != nil {
		return control.Pin{}, err
	}
	if err := update(ctx, q, m, id, node, kind, "default-"+string(node[len(node)-8:])); err != nil {
		return control.Pin{}, err
	}
	data, _ := json.Marshal(spec)
	err = q.B06InsertEgressVersion(ctx, dbgen.B06InsertEgressVersionParams{ID: string(id), Revision: 1, Digest: pin.Digest, Spec: data})
	return pin, err
}
