---
name: mw-task-dispatch
description: "Dispatch Team Work tasks via the mw launch endpoint. Use when asked to delegate, assign, distribute, or hand off work to a worker/coder/agent, run tasks in the agent matrix, orchestrate multi-agent jobs, or when the user mentions `派发/分发/委派/多智能体任务/Team Work`."
version: 3.0.0
platforms: [linux]
metadata:
  hermes:
    tags: [Agent, Matrix, Dispatch, Middleware, Kanban, TeamWork]
---

# MW Task Dispatch (Agent Matrix · 1A Boundary · Team Work Top-level Object)

This environment is a multi-container Agent matrix. **1A boundary: card lifecycle belongs to you (main); the worker is
only spawned by mw.** mw never builds a kanban card — you do.

⚠️ **The only call point for creating a new Team Work task is enqueueing into the inbox via `POST /api/schedule/tasks` (the same entry as the web console's "Add Task" button); the mainline = inbox task -> start -> create run -> create cards.** Execution after the trigger MUST go through `POST /api/team-work/launch`, never use `mw.cli dispatch`.

`launch` is the **execution mechanism** after an inbox task is triggered (or when main orchestrates a chain on the fly), not the new-task entry.

`launch` is the **only trigger** that creates a `team_work_runs` row in the ledger: the instant you create your cards,
launch synchronously writes the run into the ledger (`run_id` + each card's `team_work_run_id` + initiating session +
current-card slot), **the Team Works board sees it right away, reaper starts scanning it immediately**.

`mw.cli dispatch` bypasses launch; the resulting card has `team_work_run_id=NULL`, the Team Works board can't see it,
and reaper SKIPs it (orphan card, the chain is dead).

## When to Use

- The user asks "let worker / coder / some agent do X"
- The task needs isolated execution and auditable settlement
- The user mentions: dispatch, distribute, hand off, multi-agent, task matrix, worker, Team Work (`派发/分发/委派/多智能体/任务矩阵`)

## New-Task Entry (unified call point)

Creating a new Team Work task starts with enqueueing into the inbox via `POST /api/schedule/tasks` (the same entry as the web console's "Add Task" button): put the original request in `detail`; the `workflow` / `workspace` fields map one-to-one to `api_schedule_create`. The engine evaluates immediately via `evaluate_now()` and, when due, triggers main with an equivalent message to create cards and dispatch — mainline = inbox task -> start -> create run -> create cards. The three steps below = the execution flow after the trigger.

## How to Dispatch (three steps, fixed order)

⚠️ Your terminal session PATH may not include the venv; **always use an absolute path**:

```bash
export PATH=/opt/hermes/.venv/bin:$PATH   # contains python3 (with pydantic) and hermes

# ① You yourself create the kanban card (mw does not create cards) — one step per card
TID=$(hermes kanban create "Task title" --assignee coder --body "Self-contained task description" \
      | grep -oE 't_[a-z0-9]+' | head -1)

# ② You yourself claim this card
hermes kanban claim "$TID"

# ③ One launch submits all steps (launch creates run + dispatches first card)
curl -s -X POST http://127.0.0.1:8700/api/team-work/launch \
  -H 'Content-Type: application/json' \
  -d '{
    "initial_task": "<original request>",
    "session_id": "<your Hermes session_id>",
    "project_workspace": "/share_workspace/projects/<name>",
    "steps": [
      {"step_id":"s1","title":"Step 1 title","task_id":"<card 1 id>","assignee":"coder",
       "required_files":["out.py"],"timeout_seconds":600},
      {"step_id":"s2","title":"Step 2 title","task_id":"<card 2 id>","assignee":"code-reviewer"}
    ]
  }'
```

launch response:

```json
{"ok": true, "run_id": "<16hex>", "card_count": 2, "dispatched": "<first card id>",
 "note": "已建 run + 登记全部卡 + 派发第一张。后续卡: main complete 当前卡后 POST /api/team-work/<run_id>/advance 推进。"}
```

**Save the returned `run_id`** — every downstream card advance uses it, the Team Works board keys on it.

### What `session_id` to fill in

Fill **your own** Hermes `session_id` (reaper uses it to deliver worker reports back to you,
`POST /api/sessions/<sid>/chat`).

- From the "Add Task" button in the console: the request text already has `session_id: "<sid>"` injected, **use
  it directly**.
- If unsure of your `session_id`: read it from your system prompt (format `api_<timestamp>_<8hex>`), or copy it from the
  console session list.
- **Never leave it empty** — empty = worker reports have nowhere to go, you "lose contact".

### Advancing the next card (the key to strict serialization within a run)

After the current card settles (you `hermes kanban complete` and the ledger's `current_card_id` is cleared):

```bash
curl -s -X POST http://127.0.0.1:8700/api/team-work/<run_id>/advance \
  -H 'Content-Type: application/json' \
  -d '{"task_id":"<next card id>","target_profile":"coder","title":"Step 2 title",
       "required_files":["review.md"],"timeout_seconds":600}'
```

advance: verifies previous card is settled (`current_card_id` is NULL) → occupies the slot → spawns the worker. Calling
advance before the previous card settles → **409 reject** (serialization iron rule **within the run**; prevents parallel construction).

### Adding cards mid-flow (backflow scenarios: review reject → fix card / re-review card)

If you need to add cards mid-chain (e.g. code-review verdict CHANGES_REQUESTED, you create a fix card + a re-review
card), **use this endpoint to register; never call ledger functions by hand inside containers**:

```bash
curl -s -X POST http://127.0.0.1:8700/api/team-work/<run_id>/cards \
  -H 'Content-Type: application/json' \
  -d '{"cards":[
    {"task_id":"<your pre-created card id>","title":"Security fix","assignee":"coder",
     "required_files":["FIX_NOTES.md"],"timeout_seconds":1800},
    {"task_id":"<re-review card id>","title":"Security re-review","assignee":"code-review",
     "required_files":["REVIEW2.md"]}
  ]}'
```

- Same prerequisite as before: create the card via `hermes kanban create` first; **this endpoint only registers, does
  not occupy slot or dispatch**.
- After registration, dispatch via `advance` one at a time (strict serialization within the run unchanged).
- Added cards automatically inherit the run's `project_workspace` (deliverable root); `required_files` will not
  mis-place into the task directory.
- Idempotent: re-registering the same card does not double-count; one card cannot belong to two runs.
- Response: `{registered, already_registered, skipped, card_count}`, cross-check each field.

### Freezing / resuming the chain (hold / resume, issue #210)

When a card cannot continue and you need to yield to the next inbox task,
`POST /api/team-work/<run_id>/hold` freezes the chain (the worker process is
**not** killed, `current_card_id` is left alone; the run's inbox task goes to
`hold` and the next inbox task starts its countdown normally). When the user
asks to resume this run, `POST /api/team-work/<run_id>/hold/resume` thaws it — when the slot budget is
full the resume is **queued, not rejected** (HTTP 200 + `queued:true`, the run stays HOLD, and is
auto-restored to the queue top once every ACTIVE run has closed — #244 semantics; the old
"409 another run is already running" answer is retired).

```bash
curl -s -X POST http://127.0.0.1:8700/api/team-work/<run_id>/hold \
  -H 'Content-Type: application/json' \
  -d '{"reason":"user_hold:用户要求暂停","operator":"main"}'

curl -s -X POST http://127.0.0.1:8700/api/team-work/<run_id>/hold/resume \
  -H 'Content-Type: application/json' \
  -d '{"operator":"main"}'
```

Protocol summary (verbatim in sync with main-soul's "hold / resume: protocol
for freezing and thawing a chain" section):

- **Trigger**: hold only when the user explicitly asks in the main conversation
  to pause/hold/freeze the current chain; resume only when the user explicitly
  asks. main must never hold on its own without a user instruction.
- **After hold**: do not advance, do not dispatch; on a knock/notification check
  the run status first — if HOLD, do not process and do not resume.
- **Error handling**: an over-limit resume is **queued, not rejected** —
  HTTP 200 with `queued:true`, the run stays HOLD and is auto-restored to
  the queue top once every ACTIVE run has closed (#244 semantics; the old
  "409 another run is already running" answer was retired). A 409 on
  hold/resume now only means an unknown or terminal run, or a concurrent
  status change → report it faithfully to the user and wait for their
  decision; main must never auto-close another run to free the slot;
  404 → verify the run_id; idempotent success (`was_already:true`) →
  acknowledge normally.
- **Acknowledgement**: after every hold/resume call report the result (success
  or failure reason) back to the user — no black boxes.
- **Boundary restated**: hold ≠ abandon (abandon goes through close/archive);
  hold does not kill worker processes and does not touch current_card_id.
- **Schedule linkage**: `schedule_linkage:"failed: …"` in the response means
  the run freeze succeeded but the schedule side half-failed; declare it
  faithfully in the acknowledgement.

### Field rules (violating → 400/422 rejection)

| Field | Rule |
|---|---|
| `initial_task` | Required, original request (echoed back) |
| `session_id` | **Required**, your own Hermes `session_id` (see above) |
| `steps` | Non-empty array, each item = one step |
| `steps[].step_id` | Required, unique within this launch |
| `steps[].task_id` | **Required** = the kanban card id you have created and claimed. mw does not create cards |
| `steps[].assignee` | Must exist in the registry (currently: coder / code-reviewer / system_engineer / tester). Unknown = reject |
| `steps[].required_files` | Injected into the worker prompt, the worker will create them. **Don't hide the answer in the filename** |
| `steps[].timeout_seconds` | Timeout backstop (default 1800). When the worker hangs, reaper collects the body per this |
| `steps[].include` | Optional, default `true`. `false` = skip this step: mw does not register the card, does not count it in `card_count`, does not occupy the slot. Pair with `skip_reason` |
| `steps[].skip_reason` | Reason for `include:false` (lands in launch response `skipped_steps[]` for audit) |
| `project_workspace` | Optional. For project tasks, use `/share_workspace/projects/<name>` (must be under the whitelist prefix, else reject) |

### Skipping steps (you are the decision-maker, 2026-10-06)

Steps marked `optional: true` in workflow templates (check `GET /api/workflows`); you can decide to skip per task type.
**Decision is yours (product manager role); mw does not judge.**

**Path 1 — Skip the step entirely (zero overhead, preferred)**: in the launch payload, add
`"include": false, "skip_reason": "<why skip>"` to that step. The card never enters the ledger, no worker dispatched.
Note: if you've already created the card, remember to `hermes kanban archive` it — don't leave orphans.

```json
{"step_id":"design","task_id":"t_xxx","assignee":"system_engineer",
 "include":false,"skip_reason":"Pure backend hotfix, no architectural design needed"}
```

**Path 2 — Trace skip (when audit is needed)**: register the card normally, but add a `- 跳过: 是 [原因: <reason>]` line in
the TODO.md `当前任务` section you seeded. (The `- 跳过: 是` text is a protocol literal
shared by zh-cn and en deployments — the worker's skip-fast-path in `mw/pipeline.py`
matches the Chinese-key wording directly so that `流程(LANG=en/中文)` writes are
interoperable with one canonical skip line.) The worker on startup immediately writes
`结果: 产品经理决策跳过 — <reason>` + `状态: completed` and exits; reaper settles normally.
Cost = one very short worker round.

Typical scenarios (pure backend dev): skip interaction / UI design roles; hotfix skips design; typo / doc edits skip
testing. The `skip_when` list in `workflows.yaml` is a hint for you, not auto- executed — every card needs your explicit
decision.

Rules:
- All skipped (every step `include:false`) → launch returns 400, keep at least one.
- The two paths cannot stack on the same card (include:false wins; the card never enters the run).
- `optional: false` steps (requirements / implementation / review) are in principle not skipped; forcing `include:false`
  won't be blocked, but that's product overreach and you're responsible.
- Cross-check `skipped_steps` in the launch response against your decision.

### Guards (built into launch, you don't judge yourself)

- **Slot guard (issue #272)**: up to `max_parallel_runs` (settings key, int 1..8, default 1) ACTIVE runs platform-wide,
  at most one ACTIVE per workspace (NULL-workspace runs share the "empty bucket"). A launch against a full slot set answers a
  structured 409: top-level `kind=parallel_limit` (with `current_count`/`max_parallel`) or `kind=workspace_busy` (with
  `workspace`/`conflicting_run_id`) — relay the reason to the user verbatim, never work around it. (Endpoint contract:
  launch answers HTTP 200 and carries the error code in the body `code` field.)
- **First card dispatch fails → auto rollback**: run auto-closes + cards archived, no half-baked ACTIVE, can re-launch.
- **DB per-workspace unique index backstop**: at most one ACTIVE run per workspace can land in the DB (expression unique
  index `idx_team_work_workspace_active`, issue #272 C1 — the old global single-ACTIVE index was dropped); a race loser
  gets a structured 409 (`workspace_busy`).

## Iron Rules

1. **Cards are yours to create, not mw's.** `hermes kanban create` + `claim` first, then launch.
2. **Dispatch goes through launch, not CLI.** At launch, the run enters the ledger, the board sees it, reaper scans it.
   `mw.cli dispatch` is the legacy single-task path, doesn't write `team_work_runs`, in the Team Work system it is an
   **orphan**: the board can't see it, reaper doesn't settle it, reports don't come back.
3. **Strict serialization within a run.** launch only dispatches the first card; every subsequent card, after you complete the
   previous one, goes through advance. Never dispatch multiple cards in parallel inside one run (causes duplicate work, state
   conflicts) — across runs, parallelism up to `max_parallel_runs` is allowed (issue #272; see the slot guard above).
4. **Don't ask the user for information on the worker's behalf.** When the worker is missing info, it writes
   `.clarify.json` itself; the question will wake you via reaper; you answer and resume in the same session.
5. **No auto-retry on failure.** blocked tasks wait for you, never re-dispatch (preventing duplicate work).
6. **Workers have zero kanban awareness.** Your task description is their entire world; be clear: what to do, what files
   to deliver, where to put them.

### ⚠ The card body never reaches the worker — substance must go through TODO.md or a file

**The worker container's kanban toolset is disabled (check `/v1/toolsets` for `kanban.enabled=false`),
and when mw dispatches work, the worker's prompt is only the worker_contract_prompt template (pointing at the TODO.md
contract file). ⇒ The body in `hermes kanban create --body` is something the worker will never see in its entire life;
it is merely a paper trail on the main side.**

Consequence: writing all requirements only into the card body ⇒ the TODO.md 『Goal』 the worker receives is a single
sentence, it builds on guesswork, and the rework rate is extremely high.

The right way (pick one; doing both is recommended):
1. **Put the substance into TODO.md 『Goal』**: when main seeds the file, write in every key requirement (what to do /
   what to deliver / where to put it / what is forbidden / upstream reference file paths), and bind the card with
   `- 卡: <id>` (the literal key name in the contract file — keep the Chinese key as-is).
2. **Put long content in a standalone file + give a pointer in 『Goal』**: e.g.
   `Full task brief: docs/dispatch/<CHAIN>-BRIEF.md section sN (must read)` —
   the worker has terminal/file tools; if the path is reachable, it can read it.

**Late injection (worker already running but requirements were missed)**: use resume to continue in the same session,
and **it must happen before harvest** (`resume_task` refuses once the card reaches a terminal state).
Chinese / full-width punctuation gets flagged as homoglyphs by tirith and blocked ⇒ write the instruction to a file,
then pass it (tirith is the platform's homoglyph scanner; this mainly bites when instructions contain CJK):

```bash
# write the instruction to a file (avoid the tirith homoglyph scan)
cat > /tmp/xxx.txt <<'EOF'
Supplementary contract points (does not change what you are doing)...
EOF
export PATH=/opt/hermes/.venv/bin:$PATH
cd /opt/mwroot && python3 -m mw.cli resume --task <task_id> \
  --instruction-file /tmp/xxx.txt
```

Returns as soon as it's enqueued (reaper consumes within ≤15s); confirm consumption: in `ledger.task_resume_requests`
that row's `status` goes `PENDING` → `PROCESSING` → `DONE`.

**Prefer the skills shipped in the worker container**: for design / copywriting tasks, first run `skills_list` to see
whether the container already has first-party standards (e.g. the emil / hallmark skills are natively installed under
the design category); local skills are more authoritative than copies scraped from the web — and keep a local copy of
any external standard as a fallback.

## When reaper settles (worker perspective)

After launch, reaper polls every 15s; the worker's `TODO.md` and its `## Current Task → status` field decide whether to settle:

| `status` | reaper action |
|---|---|
| `working` / `in-progress` / `进行中` | No action (worker is working) |
| `completed` | Settle immediately to ledger, relay wakes you to take over |
| `failed` | Settle immediately, verdict=FAILED (worker's own decision) |
| `blocked` + `.clarify.json` | Settle, verdict=NEED_CLARIFICATION |
| `blocked` (no clarify) | Still settle as NEED_CLARIFICATION (backstop placeholder, don't wait) |
| Field missing | Wait for worker startup; after 5 min the platform verdicts FAILED |

> **Boundary reduction (2026-10-08)**: legacy versions had `PHYSICAL_ERROR` (mw uses required_files existence to
> override the worker's completed decision) and `PASS_BUMPED` (mw auto-starts a loop re-running the same card); both
> were mw overreach and were removed. Physical-check results now appear only as a `worker_report.physical_check`
> **evidence** alongside COMPLETE; whether to loop is orchestrated by **you** (main), not by the middleware.

**The worker must write `working` immediately on startup, and write `completed` the moment it finishes (atomic rename:
write `.tmp` then `mv`, to avoid reaper reading a half-finished file)** — otherwise reaper never settles. `exit_code=0`
is not a settle signal (that's the HTTP return value of `POST /chat`, not a worker-exit event; the worker hermes session
is long-idle, no "exit" concept).

⚠️ **reaper scans the cards under every ACTIVE run** (per-run settlement since issue #272 C5; the card-level serialization
iron rule still binds within each run). Cards that didn't go
through launch (no `team_work_run_id`) are SKIPped by reaper, never settle — this is why you must go through launch.

## View Results + Advance

After the worker finishes, harvest only writes the ledger report (**does not change kanban**); reaper wakes your session
via chat. You read the `worker_report`'s verdict and decide yourself:

- `COMPLETE` → you call `hermes kanban complete <task_id>` to settle, then `POST /api/team-work/<run_id>/advance` to
  advance to the next card (strict serialization within the run)
- `NEED_CLARIFICATION` → after answering, `mw resume --task <id> --instruction "..."`
- `FAILED` → change direction / swap worker / create follow-up card / give up (worker self-reports can't-do, or platform
  times out; check `worker_report.why` to differentiate)

Chain advancing (complete + advance to next card) is your duty, the middleware doesn't do it for you.

**Don't poll**: while waiting for settlement, don't repeatedly check worker-session message counts / personally run a
browser to recheck worker deliverables — wait for reaper to wake you; the backstop knock will wake you when truly
deadlocked.

```bash
# When needed (for want to see progress), check the ledger once, don't poll:
python3 -m mw.cli status                                            # ledger snapshot (includes worker_report)
curl -s "http://127.0.0.1:8700/api/team-works?include_closed=1"    # team work list
curl -s  http://127.0.0.1:8700/api/team-work/<run_id>               # single run detail
hermes kanban show <task_id>                                        # task detail
# Web console: http://127.0.0.1:8700 → Team Works board, view ACTIVE cards + close
```
