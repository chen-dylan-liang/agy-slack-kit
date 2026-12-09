import importlib.util
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

HOOK_PATH = Path(__file__).resolve().parent.parent / "hooks" / "session_guard.py"
SPEC = importlib.util.spec_from_file_location("session_guard", HOOK_PATH)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


class SessionGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.tmp.name)
        self.conv_dir = self.app_dir / "conversations"
        self.conv_dir.mkdir()
        self.cid = "11111111-2222-3333-4444-555555555555"
        self.db_path = self.conv_dir / f"{self.cid}.db"

    def tearDown(self):
        self.tmp.cleanup()

    def set_steps(self, n: int):
        conn = sqlite3.connect(self.db_path)
        conn.execute("CREATE TABLE IF NOT EXISTS steps (idx INTEGER PRIMARY KEY)")
        conn.execute("DELETE FROM steps")
        conn.executemany("INSERT INTO steps(idx) VALUES (?)", [(i,) for i in range(n)])
        conn.commit()
        conn.close()

    def state_file(self) -> Path:
        return self.app_dir / "cache" / "agy_slack_kit" / f"{self.cid}.json"

    def test_single_actor_multi_turn_allowed(self):
        self.set_steps(3)
        self.assertEqual(
            guard.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 1},
                "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
            ),
            {},
        )
        self.set_steps(4)
        self.assertEqual(
            guard.evaluate(
                {"hookEventName": "Stop", "conversationId": self.cid, "terminationReason": "NO_TOOL_CALL"},
                "100:t0", 100, "cli", self.app_dir, zh=False,
            ),
            {},
        )
        self.set_steps(6)
        self.assertEqual(
            guard.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 5},
                "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
            ),
            {},
        )

    def test_fresh_handover_and_stale_actor_fenced(self):
        self.set_steps(3)
        guard.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 1},
            "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
        )
        self.set_steps(4)
        guard.evaluate(
            {"hookEventName": "Stop", "conversationId": self.cid, "terminationReason": "NO_TOOL_CALL"},
            "100:t0", 100, "cli", self.app_dir, zh=False,
        )

        # Remote ACP/Slack process B cleanly resumes (loads 4 steps + prompt -> 5 > 4).
        self.set_steps(7)
        self.assertEqual(
            guard.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 5},
                "200:t1", 200, "acp", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
            ),
            {},
        )

        # While B is still in_flight, actor C is blocked concurrently.
        concurrent = guard.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 9},
            "300:t2", 300, "cli", self.app_dir, pid_alive_fn=lambda p: p == 200, zh=False,
        )
        self.assertEqual(concurrent.get("terminationBehavior"), "terminate")
        self.assertIn("currently running", concurrent["injectSteps"][0]["errorMessage"]["userMessage"])

        # B finishes turn 2 (8 steps).
        self.set_steps(8)
        guard.evaluate(
            {"hookEventName": "Stop", "conversationId": self.cid, "terminationReason": "NO_TOOL_CALL"},
            "200:t1", 200, "acp", self.app_dir, zh=False,
        )

        # Old stale Terminal A (still at 4 steps -> initialNumSteps=5 <= 8) is blocked.
        stale = guard.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 5},
            "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
        )
        self.assertEqual(stale.get("terminationBehavior"), "terminate")
        self.assertIn("/resume", stale["injectSteps"][0]["errorMessage"]["userMessage"])

        # Blocked Stop (TERMINAL_CUSTOM_HOOK) must not clobber B's ownership or high-water mark.
        guard.evaluate(
            {"hookEventName": "Stop", "conversationId": self.cid, "terminationReason": "TERMINAL_CUSTOM_HOOK"},
            "100:t0", 100, "cli", self.app_dir, zh=False,
        )
        st = guard.load_state(self.state_file())
        self.assertEqual(st["owner"], "200:t1")
        self.assertEqual(st["high_water_steps"], 8)

        # After /resume in Terminal A (loads 8 steps + prompt -> 9 > 8), A cleanly takes over.
        self.set_steps(10)
        self.assertEqual(
            guard.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 9},
                "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
            ),
            {},
        )

    def test_dead_owner_does_not_permanently_lock(self):
        self.set_steps(4)
        guard.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 1},
            "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=False,
        )
        self.set_steps(5)
        self.assertEqual(
            guard.evaluate(
                {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 5},
                "200:t1", 200, "cli", self.app_dir, pid_alive_fn=lambda _: False, zh=False,
            ),
            {},
        )

    def test_zh_locale_and_disable_switch(self):
        self.set_steps(4)
        guard.evaluate(
            {"hookEventName": "Stop", "conversationId": self.cid, "terminationReason": "NO_TOOL_CALL"},
            "200:t1", 200, "acp", self.app_dir, zh=True,
        )
        stale_zh = guard.evaluate(
            {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 2},
            "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=True,
        )
        self.assertIn("已阻止本次发送", stale_zh["injectSteps"][0]["errorMessage"]["userMessage"])

        old_val = os.environ.get("AGY_SLACK_KIT_DISABLED")
        os.environ["AGY_SLACK_KIT_DISABLED"] = "1"
        try:
            self.assertEqual(
                guard.evaluate(
                    {"hookEventName": "PreInvocation", "conversationId": self.cid, "initialNumSteps": 2},
                    "100:t0", 100, "cli", self.app_dir, pid_alive_fn=lambda _: True, zh=True,
                ),
                {},
            )
        finally:
            if old_val is None:
                os.environ.pop("AGY_SLACK_KIT_DISABLED", None)
            else:
                os.environ["AGY_SLACK_KIT_DISABLED"] = old_val

    def test_parse_ps_line(self):
        parsed = guard.parse_ps_line("  12345 Wed Dec  9 19:15:33 2026 /usr/local/bin/agy acp --stdio")
        self.assertEqual(parsed, (12345, "Wed Dec 9 19:15:33 2026", "/usr/local/bin/agy acp --stdio"))
        self.assertTrue(guard.is_agy_args(parsed[2]))
        self.assertFalse(guard.is_agy_args("/bin/sh -c python3 ./hooks/session_guard.py"))


if __name__ == "__main__":
    unittest.main()
