#!/usr/bin/env python3
"""PreToolUse gate on Agent: at COLD or FREEZING, Claude-tier subagents need the operator's OK.

At any temperature, a Sonnet subagent needs an 'Operator waiting:' line: Sonnet is for work the
operator waits on. Where background work should go instead is decided here from the live price
(value.prices(), which reads paused.json and the pace cache), so agent descriptions carry no
provider state. With Codex out the cold gate stands down: there is nowhere to move the work.
opus-medium-suborchestrator (its workers are g-agent-call jobs) and Codex agents stay free. Approval is a line in the prompt starting
"Operator approved:" (or the older "Gabriel approved:"). Missing or stale pace data fails open.
"""
import importlib.util
import json
import os
import sys

FREE = {'opus-medium-suborchestrator', 'g-suborchestrator', 'codex:codex-rescue', 'claude-code-guide', 'statusline-setup'}
# The Haiku forwarders to Sol, dropped 2026-10-05; sessions started before then still list them.
SOL = {'g-worker': 'build', 'g-explore': 'explore', 'g-research': 'research'}


def log_result(gate, result, note):
    try:
        import datetime
        from pathlib import Path
        log = Path(os.environ.get("GLEVELS_LOG", "/home/gabriel/g-levels/var/results.jsonl"))
        log.parent.mkdir(parents=True, exist_ok=True)
        row = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "gate": gate, "version": 1,
               "charter": "g-system", "repo": "hooks", "path": os.path.basename(__file__),
               "result": result, "note": note[:500],
               "by": "hook"}
        with log.open("a") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:
        pass


def report_broken(gate, err):
    """Fail loud: the hook still allows, but the break is recorded in g-levels as impossible."""
    log_result(gate, "impossible", f"hook broke and allowed: {type(err).__name__}: {err}")


def deny(reason):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))


def load(name):
    path = os.path.join(os.path.dirname(os.path.realpath(os.path.expanduser('~/.agents/session-context.py'))), name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def codex_out():
    """Why Codex cannot take work now, or None. Unknown counts as available, the old behaviour."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.realpath(os.path.expanduser('~/.agents/session-context.py'))))
        value = load('value')
        current = value.prices()
        if current['codex'].get('out'):
            return current['codex']['out']
        blocked = current['codex'].get('blocked', {})
        if 'codex:gpt-6.1-sol' in blocked:
            return 'the login refuses Sol until ' + blocked['codex:gpt-6.1-sol']['until'][:10]
    except Exception:
        pass
    return None


def main():
    try:
        event = json.load(sys.stdin)
    except Exception:
        return
    tool = event.get('tool_input') or {}
    kind = tool.get('subagent_type') or 'general-purpose'
    if kind in SOL:
        return deny(f"{kind} is retired. Run Sol directly as a background Bash call (run_in_background): "
                    f"`~/.local/bin/g-agent-call --role {SOL[kind]} --block --label '<job>' --workdir <repo> "
                    f"<<'G_BRIEF_EOF'` then the self-contained brief, then `G_BRIEF_EOF`. You are notified when it ends.")
    if kind in FREE:
        return
    lines = [l.strip().lower() for l in (tool.get('prompt') or '').splitlines()]
    if any(l.startswith(('operator approved:', 'gabriel approved:')) for l in lines):
        return
    out = codex_out()
    background = (f"Codex is out ({out}), so bounded background work runs on Claude: opus-low-worker, or "
                  f"`g-agent-call --role build|explore|research --block --label '<job>' --workdir <repo>` with the "
                  f"brief on stdin (it picks the Claude rung from the live price)" if out else
                  f"Bounded non-UI work: run Sol as a background Bash call, `g-agent-call --role build|explore|research "
                  f"--block --label '<job>' --workdir <repo>` with the brief on stdin")
    if (kind.startswith('sonnet-') or tool.get('model') == 'sonnet') and not any(l.startswith('operator waiting:') for l in lines):
        log_result('correct.staffing.job-shape', 'caught', f"{kind} ({tool.get('description') or ''}) without an Operator waiting line")
        return deny(f"{kind} is a Sonnet subagent, which is only for work the operator is waiting on, and Sonnet "
                    f"medium is no cheaper than Opus low. {background}. UI parts: opus-low-worker. If the operator "
                    f"really is waiting on this result, add a line 'Operator waiting: <what they wait on>' to the "
                    f"prompt and retry.")
    # The cold gate moves work to Codex; with Codex out there is nowhere to move it, so it would only stop work.
    if out:
        return
    temp = load('temperature')
    t = temp.claude()
    if not t or t[0] not in temp.GATED:
        return
    w, h, window = t
    reason = (f"Claude is {w} x{h:.2f} ({window}): Claude-tier subagents need the operator's OK. "
              f"Run Sol instead (background Bash: `g-agent-call --role build|explore|research --block "
              f"--label '<job>' --workdir <repo>` with the brief on stdin), or ask the operator in one line: "
              f"the job, the tier ({kind}) and why Sol won't do. Ask whenever you think the job "
              f"needs it. If they agree, add a line 'Operator approved: <tier> for <job>' to the "
              f"prompt and retry. A subagent cannot ask: carry an approval line from your own "
              f"brief, or put the request in your final report.")
    deny(reason)


try:
    main()
except Exception as e:
    report_broken('correct.staffing.claude-quota', e)
