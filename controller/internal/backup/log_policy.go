package backup

import (
	"path/filepath"

	agentbackup "github.com/nicccce/meshstrata/agent/backup"
)

func collectLogPolicy(b *bundle, index, schema int) error {
	c := &b.Manifest.Components[index]
	raw, err := agentbackup.ReadLogPolicy(c.SourceState)
	if err != nil {
		return ErrInvalid
	}
	defer clear(raw)
	if schema == 12 {
		if len(raw) != 0 {
			return ErrVersion
		}
		return nil
	}
	if schema != 15 {
		return ErrVersion
	}
	c.LogPolicy = &LogPolicyPresence{Present: len(raw) != 0}
	if len(raw) == 0 {
		return nil
	}
	c.LogPolicy.SHA256 = hash(raw)
	b.Manifest.Directories = append(b.Manifest.Directories, c.ID+"/state/logs")
	// add takes ownership; the temporary read buffer is cleared on return.
	return add(b, c.ID+"/state/"+agentbackup.ManagedLogPolicy, append([]byte(nil), raw...))
}

func validateLogPolicies(root string, m Manifest, schema int, controllerAuthority string) error {
	if schema == 12 && m.ReleaseSchema != 0 || schema == 15 && m.ReleaseSchema != 15 || schema != 12 && schema != 15 {
		return ErrVersion
	}
	for _, c := range m.Components {
		raw, err := agentbackup.ReadLogPolicy(filepath.Join(root, c.ID, "state"))
		if err != nil {
			return ErrInvalid
		}
		if schema == 12 {
			if c.LogPolicy != nil || len(raw) != 0 {
				clear(raw)
				return ErrVersion
			}
			continue
		}
		presence := c.LogPolicy
		if presence == nil || presence.Present != (len(raw) != 0) || !presence.Present && presence.SHA256 != "" || presence.Present && presence.SHA256 != hash(raw) {
			clear(raw)
			return ErrInvalid
		}
		if c.Role == "controller" && len(raw) != 0 {
			state, err := agentbackup.DecodeLogPolicy(raw)
			if err != nil || state.Command.Authority != controllerAuthority {
				clear(raw)
				return ErrInvalid
			}
		}
		clear(raw)
	}
	return nil
}
