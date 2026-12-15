import importlib.machinery
import importlib.util
import unittest
from pathlib import Path

_path = str(Path(__file__).resolve().parents[1] / "bin/g-cron")
_spec = importlib.util.spec_from_loader("g_cron", importlib.machinery.SourceFileLoader("g_cron", _path))
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)

NOW = 1_800_000_000.0
H = 3600


def timer(name, last_ok, result="success", active=True):
    return {"host": "h2", "kind": "timer", "name": name, "last_ok": last_ok, "result": result,
            "exit": "0" if result == "success" else "1", "timer_state": "active" if active else "inactive",
            "enabled": active, "service_state": "inactive"}


def data(rows, hosts=(("h2", "ok"),), stat=None):
    return {"hosts": [{"id": h, "status": s, "error": None, "role": "server"} for h, s in hosts],
            "jobs": rows, "stat": stat or {}}


def job(jid, **kw):
    return {"id": jid, "host": "h2", "max_age": "26h", "success": "unit-result", "criticality": "important", **kw}


class Judge(unittest.TestCase):
    def verdict(self, decl, d, state=None):
        state = state if state is not None else {"first_seen": {j["id"]: NOW - 100 * H for j in decl}}
        return {v["id"]: v for v in g.judge(decl, d, state, NOW)}, state

    def test_fresh_success_is_ok(self):
        v, _ = self.verdict([job("a")], data([timer("a", NOW - H)]))
        self.assertEqual(v["a"]["state"], "ok")

    def test_failing_past_max_age_is_stale(self):
        v, _ = self.verdict([job("a")], data([timer("a", NOW - 30 * H, "exit-code")]))
        self.assertEqual(v["a"]["state"], "stale")
        self.assertIn("exit-code", v["a"]["detail"])

    def test_failing_within_max_age_is_ok(self):
        v, _ = self.verdict([job("a")], data([timer("a", NOW - 2 * H, "exit-code")]))
        self.assertEqual(v["a"]["state"], "ok")

    def test_switched_off_and_missing_go_stale(self):
        v, _ = self.verdict([job("a"), job("b")], data([timer("a", NOW - 30 * H, active=False)]))
        self.assertEqual(v["a"]["state"], "stale")
        self.assertIn("switched off", v["a"]["detail"])
        self.assertEqual(v["b"]["state"], "stale")

    def test_new_job_without_success_is_pending_then_stale(self):
        decl = [job("a")]
        v, _ = self.verdict(decl, data([timer("a", None, "-")]), {"first_seen": {"a": NOW - H}})
        self.assertEqual(v["a"]["state"], "pending")
        v, _ = self.verdict(decl, data([]), {"first_seen": {"a": NOW - H}})
        self.assertEqual(v["a"]["state"], "pending")
        v, _ = self.verdict(decl, data([timer("a", None, "exit-code")]), {"first_seen": {"a": NOW - H}})
        self.assertEqual(v["a"]["state"], "stale")
        v, _ = self.verdict(decl, data([timer("a", None, "-")]), {"first_seen": {"a": NOW - 30 * H}})
        self.assertEqual(v["a"]["state"], "stale")

    def test_remembered_success_outlives_the_journal(self):
        state = {"first_seen": {"a": 0}, "last_success": {"a": NOW - H}}
        v, _ = self.verdict([job("a")], data([timer("a", None, "exit-code")]), state)
        self.assertEqual(v["a"]["state"], "ok")

    def test_unreachable_host_and_paused(self):
        decl = [job("a"), job("b", paused="waiting on vendor")]
        v, _ = self.verdict(decl, data([], hosts=(("h2", "unreachable"),)))
        self.assertEqual(v["a"]["state"], "unreachable")
        self.assertEqual(v["b"]["state"], "paused")

    def test_file_mtime_and_pulse(self):
        decl = [job("f", success="file-mtime", path="/x"), job("p", success="pulse-ok", max_age="3h")]
        rows = [{"host": "h2", "kind": "pulse", "name": "p", "last_ok": NOW - 4 * H, "enabled": True,
                 "result": "fail", "summary": "env: gate command not found"}]
        v, _ = self.verdict(decl, data(rows, stat={"h2": {"/x": NOW - H}}))
        self.assertEqual(v["f"]["state"], "ok")
        self.assertEqual(v["p"]["state"], "stale")
        self.assertIn("env:", v["p"]["detail"])


class Escalate(unittest.TestCase):
    def test_page_once_remind_daily_recover_once(self):
        sent = []
        send = lambda level, source, msg, click=None: sent.append((level, source, msg)) or True
        g.command_url = lambda: None
        state = {}
        alarm = {"job:a": {"level": "error", "source": "h2 a", "msg": "stale"}}
        g.escalate(alarm, state, NOW, send)
        g.escalate(alarm, state, NOW + H, send)
        self.assertEqual(len(sent), 1)
        g.escalate(alarm, state, NOW + 25 * H, send)
        self.assertEqual(len(sent), 2)
        self.assertIn("still open", sent[-1][2])
        g.escalate({}, state, NOW + 26 * H, send)
        g.escalate({}, state, NOW + 27 * H, send)
        self.assertEqual([s[0] for s in sent], ["error", "error", "info"])

    def test_many_new_alarms_are_one_page(self):
        sent = []
        send = lambda level, source, msg, click=None: sent.append((level, source, msg)) or True
        g.command_url = lambda: None
        state = {}
        alarms = {f"job:{i}": {"level": "warn" if i else "critical", "source": f"h2 {i}", "msg": "stale"} for i in range(4)}
        g.escalate(alarms, state, NOW, send)
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][:2], ("critical", "4 new alarms"))
        self.assertEqual(len(state["alarms"]), 4)
        g.escalate({}, state, NOW + H, send)
        self.assertEqual(sent[-1][1], "4 alarms cleared")
        self.assertEqual(state["alarms"], {})

    def test_failed_send_retries(self):
        calls = []
        g.command_url = lambda: None
        state = {}
        alarm = {"job:a": {"level": "error", "source": "h2 a", "msg": "stale"}}
        g.escalate(alarm, state, NOW, lambda *a, **k: calls.append(1) and False)
        g.escalate(alarm, state, NOW + 60, lambda *a, **k: calls.append(1) or True)
        self.assertEqual(len(calls), 2)
        self.assertIn("job:a", state["alarms"])

    def test_runner_host_never_alarms(self):
        rows = [{"id": "mac", "status": "unreachable", "role": "runner"},
                {"id": "b", "status": "unreachable", "role": "server", "error": "x"}]
        self.assertEqual(list(g.open_alarms([], rows)), ["host:b"])


class Render(unittest.TestCase):
    def test_units(self):
        out = g.render(job("x", schedule="every 5min", user="gabriel", description="X job",
                           run={"exec": "/bin/true", "workdir": "/tmp", "env": {"A": "1", "B": "two words"},
                                "service": {"Nice": "10"}}))
        svc, tim = out["x.service"], out["x.timer"]
        self.assertTrue(svc.startswith(g.GENERATED))
        for line in ("User=gabriel", "ExecStart=/bin/true", "Environment=A=1", 'Environment="B=two words"', "Nice=10", "Type=oneshot"):
            self.assertIn(line, svc)
        self.assertIn("OnUnitActiveSec=5min", tim)
        out = g.render(job("y", schedule="*-*-* 04:15:00", user="root", run={"exec": "/bin/true"}))
        self.assertNotIn("User=", out["y.service"])
        self.assertIn("OnCalendar=*-*-* 04:15:00", out["y.timer"])
        self.assertIn("Persistent=true", out["y.timer"])

    def test_durations(self):
        self.assertEqual([g.parse_dur(x) for x in ("300", "45m", "26h", "1h 30min", "2d")],
                         [300, 2700, 93600, 5400, 172800])


if __name__ == "__main__":
    unittest.main()
