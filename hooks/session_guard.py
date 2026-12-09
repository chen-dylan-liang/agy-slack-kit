#!/usr/bin/env python3
"""agy-slack-kit: Cross-process session conflict guardrail for Antigravity (agy).

Prevents stale or concurrent processes (local terminals, Slack / cc-connect ACP
bridges, App/IDE) from silently overwriting the linear `steps(idx)` table of a
shared Antigravity conversation SQLite database.

Zero external dependencies (Python 3.9+ stdlib only). Fails open on unexpected
I/O errors so a hook glitch never bricks agy.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def parse_ps_line(line: str):
    """Parse output of `ps -o ppid=,lstart=,args= -p <pid>`."""
    parts = line.strip().split(None, 6)
    if len(parts) < 7:
        return None
    try:
        ppid = int(parts[0])
    except ValueError:
        return None
    lstart = " ".join(parts[1:6])
    args = parts[6]
    return ppid, lstart, args


def is_agy_args(args: str) -> bool:
    """Return True if a command line belongs to an agy / Antigravity process."""
    if not args:
        return False
    base = os.path.basename(args.split()[0])
    return base == "agy" or base.startswith("language_server")


def find_actor() -> tuple[str, int, str]:
    """Identify the nearest ancestor agy process as (actor_id, pid, kind)."""
    override = os.environ.get("AGY_SLACK_KIT_ACTOR_ID", "").strip()
    if override:
        try:
            pid = int(override.split(":", 1)[0])
        except ValueError:
            pid = os.getpid()
        kind = os.environ.get("AGY_SLACK_KIT_ACTOR_KIND", "cli").strip() or "cli"
        return override, pid, kind

    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            break
        try:
            out = subprocess.check_output(
                ["/bin/ps", "-o", "ppid=,lstart=,args=", "-p", str(pid)],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=1.5,
            )
        except Exception:
            break
        parsed = parse_ps_line(out)
        if not parsed:
            break
        ppid, lstart, args = parsed
        if is_agy_args(args):
            kind = "acp" if " acp" in f" {args} " else "cli"
            return f"{pid}:{lstart}", pid, kind
        pid = ppid
    return f"{os.getppid()}:unknown", os.getppid(), "cli"


def pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return False


def is_zh_locale() -> bool:
    lang = (
        os.environ.get("AGY_SLACK_KIT_LANG")
        or os.environ.get("LC_ALL")
        or os.environ.get("LANG")
        or ""
    ).lower()
    return lang.startswith("zh")


def resolve_app_data_dir(transcript_path: str) -> Path:
    if transcript_path and "/brain/" in transcript_path:
        prefix = transcript_path.split("/brain/", 1)[0]
        if prefix:
            return Path(os.path.expanduser(prefix))
    return Path(os.path.expanduser("~/.gemini/antigravity-cli"))


def read_disk_steps(db_path: Path) -> int:
    if not db_path.exists():
        return 0
    conn = None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        row = conn.execute("SELECT COUNT(*) FROM steps").fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except Exception:
        return 0
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def load_state(state_path: Path) -> dict | None:
    try:
        with state_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_state(state_path: Path, state: dict) -> None:
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".guard_", suffix=".tmp", dir=str(state_path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False)
            os.replace(tmp_name, state_path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    except Exception:
        pass


def block_response(reason: str) -> dict:
    return {
        "injectSteps": [{"errorMessage": {"userMessage": reason}}],
        "terminationBehavior": "terminate",
    }


def format_owner_label(owner_kind: str, owner_pid: int, zh: bool) -> str:
    if owner_kind == "acp":
        return "远程 ACP / Slack 进程 (agy acp)" if zh else f"a remote ACP/Slack bridge (agy acp, PID {owner_pid})"
    return f"另一个本地进程 (PID {owner_pid})" if zh else f"another local process (PID {owner_pid})"


def format_in_flight_msg(owner_label: str, zh: bool) -> str:
    if zh:
        return (
            f"⛔ [agy-slack-kit] 该会话当前正由{owner_label}执行中，已阻止本次发送以防并发写入损坏上下文！\n"
            "请等对方完成后，再执行 /resume 重新加载或 exit 后重启 agy。"
        )
    return (
        f"[agy-slack-kit] Blocked: this session is currently running in {owner_label}. "
        "Wait for that turn to finish, then run /resume (or exit and restart agy) to reload fresh context."
    )


def format_stale_msg(owner_label: str, hw: int, initial_steps: int, zh: bool) -> str:
    if zh:
        return (
            f"⛔ [agy-slack-kit] 检测到该会话已被{owner_label}更新（最新进度 {hw} 步，当前窗口内存仅 {initial_steps} 步），"
            "已阻止本次发送以防覆盖历史上下文！\n"
            "请先执行 /resume 重新加载该会话，或 exit 后重启 agy。"
        )
    return (
        f"[agy-slack-kit] Blocked: this session was updated by {owner_label} "
        f"(latest disk high-water: {hw} steps, this window's memory: {initial_steps} steps). "
        "Run /resume to reload from disk (or exit and restart agy) before sending another prompt."
    )


def evaluate(
    payload: dict,
    actor_id: str,
    actor_pid: int,
    actor_kind: str,
    app_data_dir: Path,
    now: float | None = None,
    pid_alive_fn=pid_alive,
    zh: bool | None = None,
) -> dict:
    if os.environ.get("AGY_SLACK_KIT_DISABLED", "").strip() in ("1", "true", "yes"):
        return {}

    event = payload.get("hookEventName", "")
    cid = str(payload.get("conversationId") or "").strip()
    if not cid or "/" in cid or "\\" in cid:
        return {}

    now = time.time() if now is None else now
    zh = is_zh_locale() if zh is None else zh
    db_path = app_data_dir / "conversations" / f"{cid}.db"
    state_path = app_data_dir / "cache" / "agy_slack_kit" / f"{cid}.json"
    disk_steps = read_disk_steps(db_path)
    state = load_state(state_path)

    if event == "Stop":
        # Never let a hook-blocked stale actor overwrite ownership or high-water mark.
        if payload.get("terminationReason") == "TERMINAL_CUSTOM_HOOK":
            return {}
        if state and state.get("owner") not in (None, "", actor_id):
            if disk_steps <= int(state.get("high_water_steps", 0)):
                return {}
        prev_hw = int(state.get("high_water_steps", 0)) if state else 0
        save_state(
            state_path,
            {
                "owner": actor_id,
                "owner_pid": actor_pid,
                "owner_kind": actor_kind,
                "high_water_steps": max(prev_hw, disk_steps),
                "in_flight": False,
                "updated_at": now,
            },
        )
        return {}

    if event != "PreInvocation":
        return {}

    initial_steps = payload.get("initialNumSteps")
    if not isinstance(initial_steps, int):
        return {}

    if state and state.get("owner") and state["owner"] != actor_id:
        owner_pid = int(state.get("owner_pid") or 0)
        owner_kind = state.get("owner_kind") or "other"
        owner_label = format_owner_label(owner_kind, owner_pid, zh)
        hw = int(state.get("high_water_steps", 0))

        # 1. Fence concurrent writers while another live process is mid-turn.
        if state.get("in_flight") and pid_alive_fn(owner_pid):
            return block_response(format_in_flight_msg(owner_label, zh))

        # 2. Fence stale writers whose in-memory trajectory is behind disk high-water.
        # A freshly resumed/restarted process loads >= hw steps plus the new prompt,
        # so its initialNumSteps is strictly > hw.
        if initial_steps <= hw:
            return block_response(format_stale_msg(owner_label, hw, initial_steps, zh))

    prev_hw = int(state.get("high_water_steps", 0)) if state else 0
    save_state(
        state_path,
        {
            "owner": actor_id,
            "owner_pid": actor_pid,
            "owner_kind": actor_kind,
            "high_water_steps": max(prev_hw, initial_steps, disk_steps),
            "in_flight": True,
            "updated_at": now,
        },
    )
    return {}


def main() -> int:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            print("{}")
            return 0
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            print("{}")
            return 0
        actor_id, actor_pid, actor_kind = find_actor()
        app_data_dir = resolve_app_data_dir(str(payload.get("transcriptPath") or ""))
        out = evaluate(payload, actor_id, actor_pid, actor_kind, app_data_dir)
        print(json.dumps(out, ensure_ascii=False))
    except Exception:
        print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
