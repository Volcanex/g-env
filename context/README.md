# Shared context

`shared.md` is the short, vendor-neutral standing policy. `reference.md` retains
supporting guidance for selective reading. `session-context.py` is the single
loader for Claude, Codex and direct CLI use; it requires Python's standard
library and no client installation. The disposable `agents/` kickoff briefs
are deliberately separate.

`bootstrap-base.sh` calls `scripts/install-context.py`. It installs:

- `~/.agents/host.md`: host facts, migrated from the old Claude root.
- `~/.agents/context.json`: live source paths for shared policy, gcore conventions
  and topology; independent source overrides survive repeat installation.
- `~/.agents/session-context.py`: link to this loader.
- `~/.agents/skills`: real shared library, assembled from `genv/skills` and
  installed sibling repositories; `~/.claude/skills` normally aliases it.

Legacy whole-client directory symlinks are materialized before migration so
client writes cannot modify repository sources. Host migration removes only
managed imports, expands remaining relative paths,
and copies imports inside the Claude directory into `~/.agents/imports`. It
preserves original host files and displaced aliases as `.pre-neutral` backups.
Canonical host facts stay outside git. Existing neutral facts are retained and
legacy facts appended once. Unmanaged skill directories/links survive; divergent
same-name Claude/neutral skills remain in their respective namespaces and are
reported. Only unchanged links recorded in the managed skill ledger are removed
when a managed skill disappears. Vendor settings, hooks, credentials and sessions
are not migration inputs. Independent settings/hook configs are preserved by
bootstrap; merge the tracked hook if needed.

The loader never truncates. It has two outputs (see `CLAUDE.md` here): the core,
injected every session and kept under 4 KB, and `--topic NAME` reference read on demand.

- host: identity rendered from the manifest (`G_HOST`, the runner on macOS, else
  hostname or address match), then `~/.agents/host.md`'s SESSION block, or all of it when
  unmarked, so forgetting the markers costs length, never content.
- rules: the SESSION blocks of `shared.md` and the instance's `conventions.md`. Each rule
  lives in one place: the operator's agent-interaction rules in `conventions.md`,
  standing policy in `shared.md` (core in its SESSION block, the rest in sections that
  topics render), detail in `reference.md`.
- now: price and normal picks from compute pace, Claude's quota lines, pause state from
  `paused.json`, health (at most six per state plus a count), Pulse priority entries (at
  most five plus a count) and one Brain line, housekeeping only when actionable.
- topics: `hosts` from `manifest.json`, `roster` from `models.json` (refreshed weekly by
  `bin/refresh-models`; `as_of` marks staleness after 45 days), `staffing`, `research`,
  `brain` and `conventions` from named sections. No prose copy of either data file.

A section whose builder fails renders one line naming what to read instead.
`CORE_CHARS` (4096) bounds the core and `SOURCE_CHARS` each SESSION excerpt. `scripts/test_codex_context.py` renders
the real shared/gcore sources with realistic Pulse, health and orientation and fails if the
core or any excerpt grows past its budget. It also checks every phrase in
`context/rules.ledger` against shared.md (core or reference section), so dropping a rule takes a visible ledger
edit. Trim rationale into reference.md when a budget is hit, never a rule.

Local/public Brain reads run concurrently, with 2/4 second request timeouts,
32KB response ceilings and explicit unavailable messages. Project/task are
optional, properly encoded inputs, not inferred work to resume:

```sh
python3 ~/.agents/session-context.py --project gbrain --task 'orientation ranking'
python3 ~/.agents/session-context.py --no-pulse
```

`G_SYSTEM_PROJECT` and `G_SYSTEM_TASK` supply optional defaults. `--hook` reads
SessionStart event JSON and emits the shared hook envelope. Claude/Codex hook
configs invoke this directly. The old Codex helper and Claude pulse hook remain
thin compatibility entry points; Codex's `additionalContextLimit` stays 12000 as headroom.
There is no task handover store, automatic resumption, or MCP registry change.

Validation: `python3 -m unittest scripts.test_codex_context
scripts.test_install_context scripts.test_mirror_claude` (fixture homes only).
