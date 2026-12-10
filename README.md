# agy-slack-kit

**Remote-control Google Antigravity CLI (`agy`) cleanly from Slack — with thread-per-session UX and split-brain context protection.**

`agy-slack-kit` combines two lightweight pieces:
1. **A native Antigravity Plugin (`PreInvocation` + `Stop` hook)** that stops stale terminals, Slack ACP bridges, or concurrent `agy` windows from silently overwriting your shared conversation SQLite trajectory.
2. **Drop-in Slack + [`cc-connect`](https://github.com/chenhg5/cc-connect) templates** ([Slack App Manifest](examples/slack-app-manifest.yaml) + [config.toml](examples/cc-connect.slack.toml)) for a clean thread-per-session Slack workflow in both channels and DMs.

Zero runtime dependencies (Python 3.9+ stdlib only). Fails open on unexpected I/O errors so it never bricks your session.

---

## Why You Need a Guardrail When Mixing Local `agy` + Slack

Every local `agy` terminal and every `agy acp` subprocess embeds its own language server, caches the active trajectory in memory, and writes steps to the same SQLite database (`~/.gemini/antigravity-cli/conversations/<conversationId>.db`):

```sql
CREATE TABLE steps (
  idx integer,
  step_type integer,
  step_payload blob,
  PRIMARY KEY (idx)
);
```

Because `steps` is a flat `idx`-indexed table (not a branching DAG), sending a prompt from an already-open terminal after you chatted in Slack (or another terminal) writes back to old `idx` slots and overwrites or splices your history:

```text
Local Terminal A (alive, memory 0..99)      Slack / cc-connect (agy acp)
  │                                           │
  │                                           ├─ loads 0..99 from disk
  │                                           ├─ runs turn -> writes 100..109
  │                                           │
  ├─ user sends prompt (forgot /resume!)      │
  │  memory still at 0..99 -> next idx=100    │
  ▼                                           │
[agy-slack-kit PreInvocation hook]            │
  owner = B != A, initialNumSteps (101) <= high_water (110)
  => TERMINATE BEFORE MODEL CALL
  => Prompts you to run `/resume` or restart `agy`
```

---

## Quick Start

### 1. Install the Antigravity Guardrail Plugin

Clone directly into your global Antigravity plugins directory:

```bash
git clone https://github.com/chen-dylan-liang/agy-slack-kit.git ~/.gemini/config/plugins/agy-slack-kit
```

Validate and check discovery:

```bash
agy plugin validate ~/.gemini/config/plugins/agy-slack-kit --strict
agy plugin list
```

Restart any already-open `agy` terminals so they pick up the plugin (new `agy` and `agy acp` processes load it automatically).

### 2. Set Up Slack Remote Control (`cc-connect`)

1. Create a Slack App at [api.slack.com/apps](https://api.slack.com/apps) using **From a manifest** and paste [`examples/slack-app-manifest.yaml`](examples/slack-app-manifest.yaml).
2. Generate an **App-Level Token** (`xapp-...`, scope `connections:write`) and install the app to get your **Bot User OAuth Token** (`xoxb-...`).
3. Copy [`examples/cc-connect.slack.toml`](examples/cc-connect.slack.toml) to `~/.cc-connect/config.toml`, fill in your tokens, workspace path, and Slack Member ID, then run:
   ```bash
   cc-connect daemon install
   cc-connect daemon start
   ```

> **Upstream `cc-connect` PRs**: Related remote-control fixes and improvements for `agy` × Slack are tracked in:
> - [chenhg5/cc-connect#2553](https://github.com/chenhg5/cc-connect/pull/2553) — per-session `/model`, `/reasoning`, and `work_dir` isolation for `agent/acp` and `agent/antigravity`
> - [chenhg5/cc-connect#2558](https://github.com/chenhg5/cc-connect/pull/2558) — bounded conversation-sharded Slack Socket Mode dispatch (FIFO per conversation, clean in-flight shutdown, immediate ACK) + 10-minute dedup TTL (fixes ~65s duplicate replies on `/list` and `/switch`)
> - [chenhg5/cc-connect#2560](https://github.com/chenhg5/cc-connect/pull/2560) — Slack `mrkdwn` readability (Markdown tables → bullets, clean `file://` inline-code links, heading/list/HR polish, CJK `*bold*` spacing, and >10 placeholder bug fixes)
> - [chenhg5/cc-connect#2561](https://github.com/chenhg5/cc-connect/pull/2561) — prevent duplicate Slack streaming-card messages (compact hidden-step rotation + UTF-8 byte-bounded code-fence-aware oversize continuation) and local-timezone `/list` timestamps
> - [chenhg5/cc-connect#2564](https://github.com/chenhg5/cc-connect/pull/2564) — debounce synthetic `EventResult` for out-of-turn ACP streaming replies (coalesces scheduled background cron bursts into one clean message)
> - [chenhg5/cc-connect#2572](https://github.com/chenhg5/cc-connect/pull/2572) — configurable Slack `reconnect_max_backoff` (default `30m`) to cap `slack-go`'s unbounded exponential reconnect backoff after network outages
> - [chenhg5/cc-connect#2575](https://github.com/chenhg5/cc-connect/pull/2575) — add trailing flush timer to Slack streaming card updates so throttled mid-turn text bursts are never stranded during quiet waits
> - [chenhg5/cc-connect#2576](https://github.com/chenhg5/cc-connect/pull/2576) — opt-in Slack `streaming_card_debounce` (e.g. `"1.2s"`) for whole-paragraph delivery without half-sentence push notifications or typewriter flicker

---

## How the Session Guardrail Works

The plugin stores a tiny per-conversation lease file at `<app_data_dir>/cache/agy_slack_kit/<conversationId>.json`:

- `owner`: unique ancestor `agy` process identity (`<pid>:<process_start_time>`)
- `high_water_steps`: highest step count observed across disk & memory
- `in_flight`: whether the current owner is actively running a turn (checked via OS `kill(pid, 0)` liveness so crashed processes never leave stale locks)

On every `PreInvocation`:
1. **Concurrent turn guard**: if another live process has `in_flight = true`, block immediately before calling the model.
2. **Stale memory guard**: if another process last wrote this session and this window's `initialNumSteps <= high_water_steps`, block immediately and instruct you to `/resume` (or exit and restart `agy`).
3. **Clean handover**: after `/resume` or starting a fresh `agy --resume` / `agy acp` process, it loads all `high_water_steps` plus the new prompt (`initialNumSteps > high_water_steps`) and seamlessly takes ownership.
4. **Source-agnostic**: works identically whether the other writer is Slack (`agy acp`), a second local terminal, or another Antigravity surface sharing `<app_data_dir>`.

### Environment Controls

| Variable | Description |
| --- | --- |
| `AGY_SLACK_KIT_LANG=zh` / `en` | Override block message language (defaults to `LC_ALL`/`LANG`, English otherwise). |
| `AGY_SLACK_KIT_DISABLED=1` | Emergency bypass switch (no-op passthrough). |

---

## Testing

```bash
python3 -m unittest discover -s tests -v
```

---

## License

MIT
