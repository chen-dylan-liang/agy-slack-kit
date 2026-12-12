<p align="center">
  <img src="assets/logo.svg" width="76" height="76" alt="agy-slack-kit logo" />
</p>

<h1 align="center">agy-slack-kit</h1>

<p align="center">
  <strong>Never've been so smooth using <code>agy</code>.</strong><br/>
  Make Google Antigravity CLI feel genuinely <em>Slack-native</em> — like messaging a sharp teammate instead of babysitting terminal tabs.
</p>

---

Built on top of [`chenhg5/cc-connect`](https://github.com/chenhg5/cc-connect) (an awesome open-source bridge that connects coding agents to chat apps), `agy-slack-kit` closes the last-mile UX gaps that show up when you actually live in **Slack × Antigravity CLI (`agy`)** every day:

- **One lightweight Antigravity Plugin** (`PreInvocation` + `Stop` hook, Python stdlib only) that prevents stale CLI terminals and Slack sessions from silently overwriting shared conversation history.
- **Drop-in Slack + `cc-connect` templates** ([Slack App Manifest](examples/slack-app-manifest.yaml) + [config.toml](examples/cc-connect.slack.toml)) paired with **11 upstream PRs** to `chenhg5/cc-connect` that make Slack behave like a real instant messenger rather than a cramped terminal mirror.

> **Note on visuals:** The images below are *illustrative diagrams* (stylized mockups faithfully depicting the real Slack workflow without exposing private workspace messages).

---

## Key Features (User-First)

### 1. Forgot `@agy`? Just edit.
Sent a prompt in a channel and forgot to mention `@agy`? Don't retype or repost — just hit **Edit** on your Slack message, add `@agy`, and `agy` wakes up immediately with a `👀` reaction and opens the thread.

### 2. Live emoji status + progress narration → clean `✅`
Long-running tasks shouldn't leave you guessing whether the agent is alive or frozen. While `agy` works, your original message quietly cycles through live working emojis (`👀` → `🕐` → `⏳` → `⚙️` → `🔥` → `🚀` → `✨`) while `agy` posts concise `@User:` milestone updates inside the thread (with noisy raw tool logs hidden). Once the entire task finishes, every working emoji clears away cleanly and leaves a single **`✅`**.

![Illustrative diagram: live emoji progression synced with @User thread summaries](assets/demo-live-progress.png)
*Illustrative diagram: live working emojis on the left stay synced with concise `@User:` progress updates in the thread, then clear cleanly to `✅` on completion.*

### 3. Reads like a real teammate — Slack-native formatting
A big reason reading AI replies feels tiring is formatting. Raw Markdown tables (`|---|---|`), ugly `<file:///...>` links, broken bold markers around punctuation, and stuttering half-sentence typewriter notifications all hurt readability in Slack.

`agy-slack-kit` converts tables into clean Slack bullets, renders file paths as neat inline code chips, converts inline LaTeX (`$...$`) into crisp Unicode math, renders display equations (`$$...$$`, `\begin{align}`) into wide dark-mode Retina PNG equation sheets (up to 4 continuously numbered equations per sheet) while keeping each equation's raw LaTeX source in inline code chips, keeps notifications quiet during tool calls, and supports whole-paragraph debounced delivery (`streaming_card_debounce = "1.2s"`) — so replies land cleanly like a teammate hitting Enter after finishing a thought.

![Illustrative diagram: typical raw AI Markdown output vs. Slack-native readable formatting](assets/demo-slack-native-formatting.png)
*Illustrative diagram: comparing raw Markdown output against Slack-native bullets, clean code chips, and whole-paragraph delivery.*

### 4. Auto-pinned Session Index · Parallel Threads · Channels ≡ Apps DM
Spin up as many long-running tasks in parallel as you want — each Slack thread maps **1-to-1** to its own isolated Antigravity session with its own `/model`, `/reasoning`, and locked `/dir`.

Because Slack never lets you edit a user's `/switch 14` root message to show which session it belongs to, `agy` maintains **one auto-pinned `📌 Active Sessions` index card** per channel (and DM) and updates it in place whenever you `/switch`, `/name`, `/model`, `/reasoning`, or restart `cc-connect`:
- Displays each thread's clickable `/switch` trigger link, session title, short session ID, active model + reasoning effort, and working directory.
- Slack automatically unfurls the permalinks right below the card into **1-click thread-jump previews**, so you can hop between parallel sessions without scrolling.
- Prefer chatting directly with `agy` under **Apps → `agy`** instead of a channel? It uses the exact same threaded `1:1` UX and pinned index — minus having to type `@agy`.

![Illustrative diagram: auto-pinned Active Sessions dashboard with 1-click thread jump cards alongside isomorphic Apps direct chat](assets/demo-parallel-threads.png)
*Illustrative diagram: `agy` auto-pins and updates one live `📌 Active Sessions` card per channel (with Slack's unfurled 1-click thread jump cards), paired with the identical `Apps → agy` direct-chat experience.*

### 5. Auto-synced in Slack · Guardrailed in CLI
Jump freely between Slack (mobile or desktop) and local terminal `agy`:
- **In Slack**: `cc-connect` automatically detects when a session was modified externally on disk and reloads the latest context seamlessly — no manual `/resume`.
- **In local CLI**: if you accidentally type into an older terminal window after chatting in Slack, the `agy-slack-kit` plugin intercepts the turn *before* calling the model and prompts you to `/resume`, so stale local memory never overwrites your history.

![Illustrative diagram: local CLI history guardrail paired with automatic Slack context sync](assets/demo-sync-guardrail.png)
*Illustrative diagram: stale local CLI windows are safely fenced while Slack threads auto-reload shared context from disk.*

---

## Quick Start

### 1. Install the Antigravity Guardrail Plugin

Clone directly into your global Antigravity plugins directory:

```bash
git clone https://github.com/chen-dylan-liang/agy-slack-kit.git ~/.gemini/config/plugins/agy-slack-kit
```

Validate discovery (zero external dependencies — Python 3.9+ stdlib only):

```bash
agy plugin validate ~/.gemini/config/plugins/agy-slack-kit --strict
agy plugin list
```

Restart any already-open `agy` terminals so they pick up the plugin (new `agy` and `agy acp` processes load it automatically).

### 2. Connect Slack via `cc-connect`

1. Create a Slack App at [api.slack.com/apps](https://api.slack.com/apps) using **From a manifest** and paste [`examples/slack-app-manifest.yaml`](examples/slack-app-manifest.yaml).
2. Generate an **App-Level Token** (`xapp-...`, scope `connections:write`) and install the app to get your **Bot User OAuth Token** (`xoxb-...`).
3. Copy [`examples/cc-connect.slack.toml`](examples/cc-connect.slack.toml) to `~/.cc-connect/config.toml`, fill in your tokens, workspace path, and Slack Member ID (`allow_from` ensures nobody else in your workspace can use your bot), then run:

```bash
cc-connect daemon install
cc-connect daemon start
```

> **macOS tip:** If you run `cc-connect` via `launchd` and ask `agy` to read files in `~/Desktop` or `~/Downloads`, grant **Full Disk Access** to your `cc-connect` binary (in the file picker, press `Cmd + Shift + G` to jump directly to the binary path).

---

## Technical Deep-Dive

### Why "Streaming Cards" Break Down on Instant Messengers (IM vs. AI Cards)

[`cc-connect`](https://github.com/chenhg5/cc-connect) was originally designed around platforms with native streaming AI Card APIs (such as DingTalk AI Cards and Lark/Feishu CardKit). When adapted to an Instant Messenger like Slack via standard `chat.postMessage` + `chat.update`, several platform-level mismatches emerge:

1. **One-shot push notifications**: Slack freezes mobile and desktop alert previews at the moment `chat.postMessage` is called. Later `chat.update` edits never refresh the notification banner, so immediate token-by-token posting turns push alerts into 3–5 token fragments.
2. **Coarse `chat.update` rate limits (~3s) vs. 30ms web SSE**: Unlike web chat UIs that stream smoothly at 30ms per frame, Slack Tier-3 rate limits require throttling edits to ~3s. In addition, the original throttle dropped updates inside the 3s window without a trailing timer—leaving mid-turn progress updates stranded in memory whenever the agent paused to wait on a background task or subagent.
3. **Slack `mrkdwn` ≠ GitHub Flavored Markdown**: Slack does not render Markdown pipe tables, wraps `<file://...>` links awkwardly, mishandles `*bold*` adjacent to CJK/full-width punctuation, and enforces UTF-8 byte limits (~4000 bytes) rather than rune counts on `chat.update`.
4. **Socket Mode & reconnect reliability**: Blocking Socket Mode event loops caused ~65s duplicate Slack deliveries on slow commands; `slack-go`'s exponential backoff lacked a max-clamp after long network outages; and out-of-turn ACP bursts emitted per-token `@` notifications.

Every single one of these fixes has been contributed back upstream to `chenhg5/cc-connect`:

| Upstream PR | Scope |
| --- | --- |
| [chenhg5/cc-connect#2553](https://github.com/chenhg5/cc-connect/pull/2553) | Per-session `/model`, `/reasoning`, and `work_dir` isolation for `agent/acp` & `agent/antigravity` |
| [chenhg5/cc-connect#2558](https://github.com/chenhg5/cc-connect/pull/2558) | Bounded conversation-sharded Slack Socket Mode dispatch (FIFO per conversation, clean drain on stop) + 10m dedup TTL |
| [chenhg5/cc-connect#2560](https://github.com/chenhg5/cc-connect/pull/2560) | Slack `mrkdwn` readability: Markdown tables → bullets, clean `file://` chips, heading/list polish, CJK `*bold*` spacing |
| [chenhg5/cc-connect#2561](https://github.com/chenhg5/cc-connect/pull/2561) | Prevent duplicate streaming-card replies (compact rotation + UTF-8 byte-bounded code-fence chunking) & local-timezone `/list` |
| [chenhg5/cc-connect#2564](https://github.com/chenhg5/cc-connect/pull/2564) | Debounce synthetic `EventResult` for out-of-turn ACP streaming bursts (clean scheduled/background reports) |
| [chenhg5/cc-connect#2572](https://github.com/chenhg5/cc-connect/pull/2572) | Configurable Slack `reconnect_max_backoff` (default `30m`) to cap unbounded `slack-go` reconnect backoff |
| [chenhg5/cc-connect#2575](https://github.com/chenhg5/cc-connect/pull/2575) | Trailing flush timer for default streaming cards so throttled mid-turn updates are never stranded during quiet waits |
| [chenhg5/cc-connect#2576](https://github.com/chenhg5/cc-connect/pull/2576) | Opt-in `streaming_card_debounce` (e.g. `"1.2s"`) for whole-paragraph Slack delivery without typewriter flicker |
| [chenhg5/cc-connect#2577](https://github.com/chenhg5/cc-connect/pull/2577) | Opt-in `pin_session_index` maintaining a pinned per-channel active thread session dashboard with live in-place attachment jump cards (backfills `/switch` roots, IDs, models, reasoning effort, and permalinks) |
| [chenhg5/cc-connect#2591](https://github.com/chenhg5/cc-connect/pull/2591) | Steer follow-up prompts concurrently into Antigravity ACP sessions waiting on long-running `schedule` timers or background tasks without blocking or cancelling the timer |
| [chenhg5/cc-connect#2635](https://github.com/chenhg5/cc-connect/pull/2635) | Two-tier Slack LaTeX math rendering: inline `$...$` → Unicode math + opt-in `render_latex_images` compiling display `$$...$$` blocks into wide dark-mode Retina PNG equation sheets (≤4 equations/sheet) while keeping raw LaTeX source code chips in prose |

### How the Session Guardrail Plugin Works

Every local `agy` terminal and every `agy acp` subprocess embeds its own language server, caches the active trajectory in memory, and writes steps to the same flat SQLite table (`~/.gemini/antigravity-cli/conversations/<conversationId>.db`):

```sql
CREATE TABLE steps (
  idx integer,
  step_type integer,
  step_payload blob,
  PRIMARY KEY (idx)
);
```

Because `steps` is a flat `idx`-indexed table (not a branching DAG), prompting an already-open terminal after chatting in Slack writes back to stale `idx` slots and overwrites or splices your conversation:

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

The plugin stores a tiny per-conversation lease file at `<app_data_dir>/cache/agy_slack_kit/<conversationId>.json` (`owner`, `high_water_steps`, `in_flight` verified via OS PID liveness). It fails open on unexpected I/O errors so it never bricks a session.

#### Environment Controls

| Variable | Description |
| --- | --- |
| `AGY_SLACK_KIT_LANG=zh` / `en` | Override guardrail message language (auto-detected from `LC_ALL`/`LANG` by default). |
| `AGY_SLACK_KIT_DISABLED=1` | Emergency bypass switch (no-op passthrough). |

---

## Testing

```bash
python3 -m unittest discover -s tests -v
```

---

## Credits

Built on top of and huge credit to [**`chenhg5/cc-connect`**](https://github.com/chenhg5/cc-connect). Feedback, issues, and tryouts are very welcome!

## License

MIT
