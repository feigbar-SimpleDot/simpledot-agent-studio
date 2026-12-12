# SimpleDot Agent Studio — Architecture Design Document

> **Positioning**: a multi-agent long-running task management tool built
> on Hermes' native Kanban system.
>
> **Solves two core problems**:
> 1. Incomplete isolation between multiple profiles in a single-process
>    Hermes (shared filesystem / environment / runtime state contaminate
>    each other) -> one container per Worker, Main owns the bus exclusively,
>    physical isolation.
> 2. Hard cross-process multi-agent collaboration, hard long-task tracing
>    -> Kanban ledger + session anchors + deterministic reaper, hour-long
>    tasks are fully traceable, recoverable, auditable.
>
> **Version: the 1A boundary (set 2026-10-03)**. This document reflects the
> current implementation.
> **Architecture in one line: main drives Kanban which moves the workflow;
> `mw` is only a communication pipe, passively notifying main when to step
> in.**
>
> History: v1 "hijack the kanban binary" -> v2 "mw creates cards + active
> verdict" -> **1A "main creates the card, mw only launches workers"**.
> v2 overloaded `mw` (create card + claim + seed + run validation scripts),
> and every extra responsibility added a new class of incident — the root
> cause of repeated rework. 1A takes create / claim / complete all back to
> main; `mw` shrinks back to a pure communication middleware. Old audit
> records (DESIGN_AUDIT, etc.) have been merged into this document, and
> the originals removed.

---

## 1. Goals and principles

**Goal**: multiple isolated container Subagents share one Kanban task
bus, bus ownership is one-way:

1. **Main Agent exclusively owns Kanban**: `kanban.db` lives only on the
   Main side. Create / claim / complete are all explicitly initiated by
   main's LLM; Subagents have **zero permission, zero awareness** of
   Kanban (they don't even need to read it).
2. **`mw` is a communication pipe, not a coordinator**: `mw` does not
   create cards, claim, complete, run external commands (the old
   `check_script` is deleted), or write project files. It only: validates
   (registry / whitelist / guards) + ledgers + launches workers + relays
   messages.
3. **Deterministic reaping (Harvest)**: task reaping does not depend on
   any single LLM self-report. The verdict relies only on physical
   evidence — TODO.md protocol status field (see §11.4 for
   the exact literal) + product files + real tool calls in the transcript.
4. **Session ID anchor**: the worker's session ID is pre-created by the
   middleware and recorded as a `task_id <-> session_id` mapping. On
   abnormal reaping, return to the worker session via the ID to resume,
   maximising the avoidance of duplicate work / error overwrite / task
   chain collapse.
5. **TODO.md as the single source of truth**: task content lives in the
   shared volume's TODO.md, the worker reads it directly, not through the
   launch->kanban->spawn->prompt code chain (if any link in that chain
   breaks, the worker gets a `continue task` placeholder).

**Iron rules**:

- Worker self-reports are never used as state input.
- Harvest failure != auto re-execute. Re-dispatch must be Main Agent's
  explicit decision.
- `mw` never touches Kanban (create / claim / complete are entirely
  main's business).
- Strictly serial: only claim + dispatch the next card after the previous
  one is completed.

---

## 2. Topology

```
+--------------------------------------------------------------------------+
| Main Agent container (sole owner of kanban.db + middleware ledger)       |
|                                                                          |
|   LLM (Main Agent)                                                       |
|     | 1. hermes kanban create/claim/complete (card lifecycle, main        |
|     |    direct)                                                         |
|     | 2. Write <project>/TODO.md to seed the current task (task truth,    |
|     |    main writes directly)                                           |
|     | 3. POST /api/dispatch {task_id,...} (launch worker, via mw)        |
|     v                                                                    |
|   Middleware (mw, deterministic Python)                                  |
|     1. Pydantic validates the manifest (fail -> 422, main fixes and      |
|        resubmits)                                                        |
|     2. Validate target_profile against registry / workspace whitelist /  |
|        duplicate-dispatch guard                                          |
|     3. Ledger registers the harvest contract + pre-create session anchor |
|     4. Write spawn marker -> POST worker gateway /chat to launch worker  |
|     5. Grab session_id, ledger task_id <-> session_id                    |
+--------------------------------------------------------------------------+
                    | one-way: mw -> worker (inject); worker -> file (report)
                    v
+--------------------------------------------------------------------------+
| Worker container (stateless compute unit)                                |
|  - no kanban.db, no kanban toolset, no HERMES_KANBAN_TASK                |
|  - reads TODO.md protocol status field, works; only edits two protocol   |
|    fields (status / result - see §11.4)                                  |
|  - HERMES_HOME mounted as a persistent volume (session transcript         |
|    archive; container dies but the site survives)                        |
|  - missing info: write .clarify.json + status blocked; on completion     |
|    write completed + result                                              |
+--------------------------------------------------------------------------+
                    | worker writes TODO.md status
                    v
+--------------------------------------------------------------------------+
| Reaper (middleware, deterministic, re-entrant)                          |
|  Every 15s scans the PENDING task's TODO.md protocol status field:       |
|    completed  -> harvest ledgers (physical check + transcript cross-      |
|                  check)                                                  |
|    blocked + .clarify.json -> harvest, verdict=NEED_CLARIFICATION       |
|    working times out -> physical reaping PHYSICAL_ERROR                  |
|  After ledgers, relay: chat POST the worker_report to the main session,  |
|  waking main (reaper does NOT modify kanban, only notifies; decision     |
|  power lives with main)                                                  |
+--------------------------------------------------------------------------+
                    | chat wake
                    v
        Main LLM starts a turn, reads the report -> itself completes the
        current card + dispatches the next
```

**Shared volume**: `/share_workspace` is mounted at the same path on
main and every worker. Task directories, project directories, TODO.md,
and product files all live here, visible to both ends.

---

## 3. Task-start determinism (1A)

### 3.1 The problem

Kanban cards are created by the LLM. If flow correctness depends on the
LLM "remembering" to dispatch to the right agent, "remembering" to let
the middleware record sessionId, "remembering" to configure the recovery
mechanism — i.e. depending on keyword / prompt compliance — then the
starting point is non-deterministic, and the whole chain inherits that
uncertainty downstream.

### 3.2 Empirical facts (where the holes are)

- `hermes kanban create --assignee ghost_agent_999` **succeeds**, the
  card enters the ready state. Hermes does NOT validate whether the
  assignee is a real profile. If the LLM writes / invents a wrong
  assignee, the task silently stalls.
- v2 let `mw` create cards on the LLM's behalf, which overloaded `mw`
  (create card + claim + seed + run scripts), and every extra
  responsibility added a new class of incident — the root cause of
  repeated death loops. 1A takes card creation back to main; `mw` only
  launches workers.

### 3.3 Solution: main creates cards, `mw` launches workers — a deterministic split

**main owns "what cards to create, for whom" (business decision); `mw`
owns "launch the worker and guarantee reaping" (deterministic
mechanism).**

1. **main creates + claims the card**: main's LLM itself does
   `hermes kanban create` + `claim`. main is the holder, trustworthy;
   card creation is its day job, not via `mw`.
2. **`mw` dispatch is the only entry to launch a worker**: main calls
   `POST /api/dispatch` (or the `mw dispatch` CLI); after validating
   the manifest, `mw` only launches a worker for an **already-existing**
   card.
   - Pydantic hard contract (`extra="forbid"`): extra fields are
     rejected outright, prevents smuggling.
   - registry validation: profile does not exist -> 422.
   - workspace whitelist: `project_workspace` out of bounds (e.g. /etc)
     -> 422.
   - duplicate-dispatch guard: same task already has an active session
     -> rejected already_running, returns the existing session for main
     to resume, does not start a second worker duplicating work.
3. **Bind at creation**: after dispatch succeeds, the harvest contract,
   session-recording rules, and recovery policy are all registered in
   the middleware ledger and welded to the `task_id`. Subsequent
   reaping **does not need to ask any LLM** "how to verify this task" —
   the answer is fixed at dispatch time and written to the ledger.
4. **Idempotent**: `idempotency_key` prevents main from going haywire
   and dispatching the same thing twice.

**Manifest is a Pydantic hard contract** (replacing "keyword
compliance"):

```python
class WorkerTarget(BaseModel):
    profile: str                      # must exist in registry; middleware validates

class HarvestContract(BaseModel):
    required_files: List[str] = []
    timeout_seconds: int = Field(default=1800, ge=60, le=86400)
    # 1A: no check_script -- mw runs no external command
    # 1A: no auto_retry -- re-dispatch is outside what LLM can express

class TaskManifest(BaseModel):
    task_id: str                      # 1A required: the kanban card main already created and claimed
    title: str
    target: WorkerTarget
    input_spec: InputSpec             # task content injected into worker directly, not via Kanban
    harvest: HarvestContract
    idempotency_key: str              # prevent duplicate worker launches
    project_workspace: Optional[str]  # for project tasks
    model_config = ConfigDict(extra="forbid")   # reject extra fields outright, prevents smuggling
```

Schema validation failure -> middleware exit code 422 + error details
back to main -> main fixes and resubmits. This is the **only** feedback
loop between main and the flow, and it is a deterministic "fail-reject"
loop.

### 3.4 Responsibility split summary

| Decision | Owner | Determinism guarantee |
|---|---|---|
| What to do, who does it, which card to create | main LLM (business intent) | main is the holder, trustworthy |
| Launch worker / validate / bind / record session | `mw` code | dispatch is the only entry, no bypass |
| Do the work | worker LLM | fully decoupled from the bus, recoverable on failure |
| Verdict | `mw` (physical evidence: TODO status + product + transcript) | does not trust LLM self-report |
| Advance / re-dispatch / clarify | main LLM explicit decision | harvest only reports, does not edit kanban; main decides |

### 3.5 Trigger mechanism

**`mw` is NOT an "externally triggered" service — it is the tool in
main's hand.**

Dispatch side (main active):

```
User gives main a goal -> main LLM decomposes -> creates + claims the card
  -> POST /api/dispatch
  -> mw validates / ledgers / launches worker -> returns "task t_xxx accepted, session anchored"
```

Reap side (main's conversation may have long ended; cannot depend on
main being online):

| Mode | Mechanism |
|---|---|
| **Background reaper loop (production shape)** | Resident process every 15s scans TODO.md status -> on change harvests to ledger -> relay chat wakes main. The reaping trigger itself is deterministic code, does not depend on main remembering to reap |

**The nature of LLM-trigger dependence (irreducible but harmless)**:

"Whether to dispatch" is decided by the LLM — that is a function, not a
defect. All its failure modes are clean:

| LLM behaviour | Consequence |
|---|---|
| Calls and fills correctly | Content locked by schema, flow locked by pipe |
| Calls and fills wrong | Content revealed; 422 rejects, zero side-effects, retryable |
| Does not call | Zero tasks produced, system stays at a clean visible state |

Escape hatch: non-LLM trigger sources (cron / webhook) can feed dispatch
directly, same pipe. The pipe does not care whether the doorbell was
rung by a human, an LLM, or a timer.

### 3.6 Binding: Kanban = ledger, registry = sole route

**Kanban cards do NOT "bind" executors.** The `assignee` field stores
the string `"coder"`, semantically inert in Kanban — the native
dispatcher is disabled (`dispatch_in_gateway=false`); Kanban does
nothing with that name. It is just a record for humans and main to look
at ("who owns this work").

What actually turns `"coder"` into a living worker container is the
middleware registry's lookup:

```
Kanban card:        "this work is coder's"           <- record (ledger, no execution power)
Middleware registry:"coder = http://hermes_<name>:8642"  <- route (the only mapping with execution power)
Inside image:       preset Hermes profile "coder"     <- worker's persona config
```

**Profile location clarification**: you don't need to create a coder
profile locally; locally there is only the registry. The binding chain
= registry (local) -> worker gateway -> profile inside the image ->
worker LLM behaviour.

### 3.7 Clarification protocol (worker requests clarification, full chain validated)

When a worker lacks critical info it **does NOT guess, does NOT ask in
the output text** (the output-text-not-trustworthy principle); it uses
the pause-resume protocol, reusing the BLOCK->resume chain, all
communication goes through main:

```
worker lacks info
  -> write .clarify.json {"question": "..."} to the task directory + change TODO status to blocked, exit normally
  -> reaper detects -> harvest verdict=NEED_CLARIFICATION
  -> relay chat wakes main
  -> main answers: ask the user, or launch a "consulting task" at another worker
     (answer also comes back via harvest)
  -> mw resume --task <id> --instruction "<answer>"
  -> worker wakes in the same session via the session anchor, continues with the answer, zero context loss
```

Three-stage latency: **detect** = reaper period (default 15s);
**wait for answer** = unlimited (persistent suspension); **resume** =
instant (API direct, no poll).

### 3.8 `project_workspace`: project-directory sync model

Answer "main created a new project workspace, how does the worker
know": **the worker doesn't need to know; the middleware tells it**.
Single fact chain:
  main creates project: /share_workspace/projects/<name>/ (clone/init + write TODO.md)
  manifest carries:    "project_workspace": "/share_workspace/projects/<name>"
  middleware validates: 1. under MW_ALLOWED_WS_PREFIX (blocks out-of-bounds, e.g. /etc -> 422)
  inject:              worker prompt uses the absolute project path; task workspace = <project>/.tasks/<id>

The worker never does "discovery" actions — discovery is main and
middleware's job. Whether the worker switches image or machine, as long
as the mount path is consistent, the manifest is the entire world info
it needs.

> **1A path convention**: the TODO.md for project tasks lives at the
> **project root** `<project>/TODO.md`; the worker's scratch directory
> is `<project>/.tasks/<task_id>`. The reaper slices the project root
> from `/.tasks/` to read TODO.md (a pitfall from the drill, fixed).

### 3.9 Main Agent dispatch SKILL

Main agent "knows to use `mw`" via **skill, not memory**:
`deploy/skills/mw-task-dispatch/SKILL.md`, deployed to the main
container at `/opt/data/skills/agent-matrix/` (Hermes native skill
mechanism, enabled means active).

- **Trigger**: description covers delegate / assign / dispatch /
  decompose / delegate / multi-agent etc.
- **Content**: create + claim + dispatch three-step template + field
  rules + strict serial iron rule.
- **Enforcement is still architecture**: the skill is just a "manual";
  `mw`'s validation / guardrails are the hard constraints.
- Pitfall: main's chat terminal session PATH does not include the venv,
  the skill explicitly states you MUST
  `export PATH=/opt/hermes/.venv/bin:$PATH`.

---

## 4. Data structures

### 4.1 Native reuse (don't reinvent)

- `tasks` / `task_runs` / `task_events`: Hermes Kanban native tables.
  `task_runs` auto-ledgers every claim (profile / outcome /
  started_at / error), i.e. attempt history.
- Native `VALID_STATUSES = triage/todo/scheduled/ready/running/blocked/review/done/archived`.

### 4.2 Middleware ledger (self-built, `/mw_data/ledger.db`)

```sql
-- task <-> session anchor map (the only index for reaping / resuming)
CREATE TABLE task_sessions (
    task_id        TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    profile        TEXT NOT NULL,
    runner_kind    TEXT,
    container_id   TEXT,
    workspace      TEXT,
    worker_hermes_home TEXT,
    updated_at     TIMESTAMP
);

-- harvest contract (bound at creation, zero questions at reaping)
CREATE TABLE harvest_contracts (
    task_id           TEXT PRIMARY KEY,
    contract_json     TEXT NOT NULL,
    harvest_status    TEXT NOT NULL DEFAULT 'PENDING',  -- see ledger.py:_STATE_TRANSITIONS for the complete state machine
    harvest_log       TEXT,
    worker_report     TEXT,        -- structured report for main (verdict + evidence)
    exit_code         INTEGER,
    last_notified_at  TIMESTAMP,   -- relay dedup
    notify_attempts   INTEGER,     -- failure backoff
    notify_dead_until TIMESTAMP,   -- dead-letter
    last_progress_at  TIMESTAMP,   -- stuck-knock baseline
    created_at        TIMESTAMP
);

-- initiator session routing table (which main session relay sends the report to)
CREATE TABLE task_initiators (
    task_id     TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL
);

-- dispatch idempotency log
CREATE TABLE submit_log (
    idempotency_key TEXT PRIMARY KEY,
    task_id         TEXT,
    manifest_json   TEXT,
    created_at      TIMESTAMP
);

-- main->worker resume-request queue (consumed by reaper)
CREATE TABLE task_resume_requests (
    id          INTEGER PRIMARY KEY,
    task_id     TEXT,
    instruction TEXT,
    status      TEXT,   -- PENDING/CLAIMED/DONE/FAILED
    created_at  TIMESTAMP
);

-- Team Work top-level object (one row = one run; run_id is generated at
-- launch, never derived from the manifest). Since issue #272 up to
-- max_parallel_runs (settings key, default 1) ACTIVE runs coexist
-- platform-wide: the per-workspace expression UNIQUE index below is the
-- DB-level backstop (at most one ACTIVE per workspace; NULL-workspace
-- runs share one "empty bucket"), and the application-level slot check
-- must exist alongside it — with neither one alone, a race lets two
-- into the same workspace. (The pre-#272 global single-ACTIVE index
-- idx_team_work_one_active was dropped by the issue #272 migration —
-- see DEPLOY.md §5.5.) current_card_id is the single dispatchable card
-- of each ACTIVE run; it must be NULL before advance. Orphan PENDING
-- cards (no team_work_run_id) are SKIPped by the reaper; the operator
-- archives them via the close endpoint.
CREATE TABLE IF NOT EXISTS team_work_runs (
    run_id              TEXT PRIMARY KEY,
    initiator_session   TEXT NOT NULL,
    initial_task        TEXT NOT NULL,
    project_workspace   TEXT,
    current_card_id     TEXT,
    status              TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK(status IN ('ACTIVE','HOLD','CLOSED','ABORTED','ARCHIVED')),
    card_count          INTEGER NOT NULL DEFAULT 0,
    created_at          REAL NOT NULL,
    closed_at           REAL,
    closed_reason       TEXT,
    -- issue #210 run hold: three audit columns (reason / actor / moment).
    -- hold semantics = frozen, no longer advancing (the boundary rulings
    -- below: the worker process is not killed, current_card_id is left
    -- alone). These three columns only record "who froze it, when, and
    -- why" — they take part in no scan-surface decision.
    hold_reason         TEXT,
    hold_actor          TEXT,
    hold_at             REAL
);
-- issue #272: per-workspace expression unique index. Created by the
-- store-init migration (mw/ledger.py Ledger.__init__), NOT by the
-- SCHEMA constant; COALESCE folds NULL workspaces into one "empty
-- bucket". The pre-#272 global index idx_team_work_one_active(status)
-- WHERE status='ACTIVE' is dropped by the same migration.
CREATE UNIQUE INDEX IF NOT EXISTS idx_team_work_workspace_active
    ON team_work_runs(COALESCE(project_workspace, '')) WHERE status='ACTIVE';
```

> On an existing database four operational columns
> (`last_null_slot_knock_at` / `current_card_cleared_at` /
> `current_card_handoff_at` / `last_waiting_at`) are added by
> `ADD COLUMN` migrations, and the issue #210 CHECK migration rebuilds
> the table to the full 17-column shape — see §4.5 and DEPLOY.md §5.4.
> The rebuild copies rows through an **explicit intersection** of the
> old and new column sets (never `INSERT ... SELECT *`, which breaks
> silently on column drift — issue #214), and a failing migration is
> **fail-loud**: it raises and rolls back instead of leaving a
> half-migrated schema (issue #214).

**Run state machine (issue #210 added `HOLD`):**

| From | To | Trigger |
|---|---|---|
| `ACTIVE` | `HOLD` | `POST /api/team-work/<run_id>/hold` — freeze the chain (§11.7) |
| `HOLD` | `ACTIVE` | `POST /api/team-work/<run_id>/hold/resume` — thaw; when the global slot budget is full (or the target workspace already has an ACTIVE run) the resume is **queued, not rejected**: HTTP 200 + `queued:true`, the run stays HOLD and is auto-restored to the queue top once zero ACTIVE runs remain (#244 semantics, issue #272; the per-workspace expression unique index still backs the race); `409` only for terminal runs / concurrent status changes |
| `HOLD` | `CLOSED` \| `ABORTED` | close is allowed on a HOLD run — a frozen chain can still be terminated (`close_team_work` idempotency gate accepts `ACTIVE` and `HOLD`) |
| `HOLD` | `ARCHIVED` | archive is allowed on a HOLD run (the terminal UPDATE gate is `IN ('ABORTED','CLOSED','HOLD')`) |

Two hard rulings for `HOLD` (issue #210, PLAN-U §1.3):

- **hold does not kill the worker process and does not clear
  `current_card_id`** — freezing means "stop advancing": a worker that
  finishes naturally still settles into the ledger, and the relay
  delivers after the resume (a HOLD run is not ACTIVE, so the relay
  holds the report back).
- **a HOLD run does not count as "the one running task"** in any
  uniqueness check — the reaper's ACTIVE scan surface, the relay JOIN
  and the knock gate all skip it with zero code change, and a second
  ACTIVE run may be launched while one is held.

> 1A subtraction: the old `contract_hash` / `ContractTampered` tamper-
> proof fields are removed — the worker-prompt hard constraint ("only
> edit status / result two lines") replaces cryptographic verification,
> to avoid the ContractTampered deadlock.

### 4.3 Inbox task queue store (self-built, `/mw_data/schedule.db`)

**Positioning (issue #242, RULING R-1): the inbox is the platform's single
source of truth for tasks at run level.** Every Team Work run has exactly
one inbox row (`schedule_tasks`): created by the queue itself or
backfilled at launch (`ensure_run_row`), with `current_worker` /
`takeover_at` / `current_card_id` written at dispatch acceptance and
`current_card_id` cleared at settlement. The kanban DB is hermes'
internal card store (cards are 1:N under a run and have no inbox row of
their own — orphan cards outside any run are only reconciled with a
warning, never inserted); the ledger remains the execution ledger
(routing/settlement state), not the task truth source.

Second self-built store, introduced by issue #164. It holds the
cross-restart state of the inbox task queue — the console tab was
renamed from "Task schedule" to "Inbox" on 2026-10-31 (issue #141 /
the O-batch rename), and the store itself is unchanged by that rename
(the countdown itself stays in engine memory and is recomputed after a
restart — see §4.4).

Path: `${MW_HOME}/schedule.db`; `MW_SCHEDULE_DB` overrides it (same env
style as `MW_LEDGER_DB`, both optional). The store is created
idempotently by `ScheduleStore` (mkdir of the parent directory plus a
one-time `ensure_schema()` that runs the DDL below and seeds the switch
row), so no deployment step is required — the file and its tables appear
on first use. The schema is created **once**, not on every connection:
read and write connections are separate (issue #183 — see the connection
discipline below).

```sql
-- one queued schedule task
CREATE TABLE IF NOT EXISTS schedule_tasks (
    id           TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    detail       TEXT NOT NULL,
    priority     TEXT NOT NULL DEFAULT 'normal'
                 CHECK(priority IN ('urgent','high','normal','low')),
    status       TEXT NOT NULL DEFAULT 'pending'
                 CHECK(status IN ('pending','paused','running','done','cancelled','hold')),
    added_at     REAL NOT NULL,
    executed_at  REAL,
    finished_at  REAL,
    added_by     TEXT NOT NULL DEFAULT '',
    workflow     TEXT NOT NULL DEFAULT 'auto',
    workspace    TEXT NOT NULL DEFAULT '',
    session_id   TEXT,
    run_id       TEXT,
    last_error   TEXT,
    updated_at   REAL NOT NULL,
    current_worker   TEXT,   -- issue #242 R-1 (v4): current card's worker
    takeover_at      REAL,   -- takeover time (same instant as marker.started_at)
    current_card_id  TEXT    -- current card of this run (cleared at settlement)
);
CREATE INDEX IF NOT EXISTS idx_sched_status_added
    ON schedule_tasks(status, added_at DESC);

-- key/value settings (keys: auto_execute_enabled / schema_version)
CREATE TABLE IF NOT EXISTS schedule_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
```

Connection discipline matches the ledger store on the shared pragmas
(`timeout=30`, `PRAGMA busy_timeout=30000`), but the schedule store
separates reads from writes (issue #183). `ensure_schema()` applies the
DDL and the seed row idempotently **once**, guarded by an in-process
lock with a double check, so a concurrent first use (the ticker thread
and an API thread in the same process) creates the schema exactly once;
a read-only probe (`sqlite_master` plus the seed row) decides whether
the schema is ready. A **read connection** issues only `SELECT` plus the
read-only busy-timeout pragma — no DDL, no seed insert, no commit, and
no `PRAGMA journal_mode=WAL` (that pragma is itself a write). A **write
connection** ensures the schema first, then sets the busy timeout and
WAL; WAL is fixed when the database is first created, so read
connections never set it. The seed row `auto_execute_enabled='1'` is
inserted with `INSERT OR IGNORE`, so the auto-execute switch defaults to
**on** and survives restarts.

State machine (every transition is a conditional `UPDATE` with the
expected source status in the `WHERE` clause, so a concurrent change
loses the race instead of corrupting the row — the API then answers
`409`):

- `pending -> paused` (pause)
- `paused -> pending` (resume)
- `pending|paused -> cancelled` (cancel)
- `running -> cancelled` (cancel — issue #234; the store guard was widened to
  `status IN ('pending','paused','running')`, so a `running` row with no
  `run_id` (main was interrupted before the run row was created) finally
  has an operator-driven recovery path; the cancelled row also gets
  `finished_at` like every other terminal transition. The service layer
  refuses this transition with a `409` when the row is linked to an
  **ACTIVE** Team Work run — a run's lifecycle goes through the board's
  close / hold channel, never through a task-side cancel bypass)
- `cancelled ->` deleted (delete; only a cancelled row may be deleted)
- `paused ->` paused (the update endpoint rewrites the fields and
  **keeps** the row paused)
- `pending -> running` (the engine takes the head of the queue; the
  queue order is `added_at ASC`, i.e. the **earliest** added pending
  task goes first — issue #197 replaced the older `added_at DESC`
  decision — and the take is a two-step select + conditional
  update, so two engines cannot take the same row)
- `running -> done` (the run finished; the **completion moment** is
  written to `finished_at`)
- `running -> pending` (the trigger failed; `last_error` is recorded)
- `running -> hold` (a Team Work run was frozen; issue #210 — the inbox
  task of a held run leaves the "running" set, so the next task starts
  its countdown normally)
- `hold -> pending` (the run was resumed; issue #210 — the task returns
  to the head of the pending queue, `added_at = min(pending.added_at) − 1`)

Editing a task is allowed **only** in the `paused` state; a delete is
allowed **only** in the `cancelled` state — both rejected with `409`.

### 4.4 Schedule countdown state (in memory, not persisted)

The countdown is deliberately **not** in `schedule.db`: it is engine
state (`ScheduleEngine.countdown_ends_at`) guarded by an in-process
lock, so it disappears on restart while the queued tasks themselves
survive (§4.3).

The ticker (a daemon thread, one tick per second) starts the countdown
only while the trigger condition holds: auto-execute **on** ∧ at least
one `pending` task ∧ no in-progress inbox task (no `running` row in
`schedule_tasks` — issue #206) ∧ no active Team Work run ∧ the gateway
probe reports itself free. The inbox-running criterion comes first
(issue #206): a task delivered to main but not yet expanded into cards
has no ledger run row, so the ACTIVE-run check alone leaves a blind spot
through which the next task's countdown would keep ticking; the
`running` row spans that whole window (set by `take_pending`; cleared when
the run closes or the fire fails back to `pending`). One case does not
converge on its own: if the run row never appears (main has not expanded
the task into cards, or a process restart left the row behind), the row
stays `running` and keeps the countdown blocked — the engine logs a
warning once the row has been un-converged for 2x the stream hard cap
(`_ZOMBIE_RUNNING_WARN_S`, `mw/schedule.py`) but does **not** auto-revert it
to `pending`; automatic reversion is an open decision. **Issue #234 added
an operator-driven exit for exactly this shape**: the `running` row can now
be cancelled from the inbox (`POST /api/schedule/tasks/<id>/cancel`, §4.3),
so a `running` row with **no** `run_id` — the "main was interrupted before
the run row was created" deadlock — has a way out instead of blocking the
`inbox_running` criterion forever. A `running` row that *is* linked to an
ACTIVE run is refused with a `409`: that run's lifecycle belongs to the
board's close / hold channel. The zombie warning now names the `run_id` in
its text (`run_id=NULL` identifies the cancellable shape) and points at the
inbox's cancel button.
When the condition stops holding the countdown is
cancelled (not paused); when it holds again a **new** countdown starts.
The length is five minutes (`COUNTDOWN_S = 300`).

The gateway probe result is cached for three seconds so a blocked probe
cannot stall the ticker; the cache timestamp is taken **after** the probe
returns, not before it starts (issue #180), so a probe that takes longer
than the TTL still fills the cache instead of leaving it permanently
stale. The probe reports three distinct busy reasons — `gateway_busy`
(the gateway is busy **or** reports active agents), `gateway_probe_unavailable`
(the probe itself failed) and "not busy" — and they never overwrite each
other (issue #181); the `busy_reason` enumeration is registered in
§11.7. The full busy-reason precedence depends on the parallel budget
N = `max_parallel_runs` (issue #272): with N=1 it is `inbox_running`
(issue #206) first, then `active_run`, then the probe reasons; with N>1
a running inbox row or an ACTIVE run no longer blocks the schedule on
its own — the only run-level block is the slots being full
(`parallel_limit`, `slots_used` ≥ `slots_max`) — and the probe reasons
are unchanged.

Turning the auto-execute switch off cancels the countdown; turning it
back on explicitly zeroes it (`restart_countdown`) so the next tick
starts a **full** five-minute countdown instead of resuming the
remaining time of the previous one. A process restart therefore
restarts the countdown from the beginning.

Two trigger sources exist — the countdown expiring and the run-now
button — and they share one fire lock (`_fire_lock`), so exactly one run
can be started per countdown even when both fire at the same moment.

### 4.5 Schedule queue order and the countdown holder (issue #197)

Issue #197 changed the queue semantics: a pending task is executed in
**creation order** (`added_at ASC`), the inbox shows the same order
(display order = execution order), and the completed group is sorted by
**completion moment** (`finished_at DESC`), not by creation time.

The completed group needs a dedicated column because `updated_at` is
refreshed by every conditional update, so any later edit of a finished
row would silently reorder the group. `schedule_tasks.finished_at` is
written when a task reaches `done` or `cancelled`. The column is
migrated automatically: the schema carries a `schema_version` row in
`schedule_settings`, and the first **write** connection on an older
database adds the column, backfills the terminal rows with their
`updated_at` (the closest available approximation) and records the new
version. Read connections never write, so the migration never runs on
the read path.

The same auto-migration discipline covers the later versions: the
`schedule_tasks` v2 → v3 rebuild (the `hold` status, issue #210) and
the `team_work_runs` status-CHECK rebuild (the `HOLD` status plus the
three `hold_*` audit columns, issue #210) both run on the first write
connection as table rebuilds — new table, copy, drop, rename — each
guarded by a content check on the stored DDL and a row-count
verification that rolls back on a mismatch (operator's view:
DEPLOY.md §5.4). Failure posture (issue #214, same wording as
DEPLOY.md §5.4): a sqlite-level error in the migration is not
swallowed — it raises `RuntimeError`, the `Ledger()` construction
fails and the transaction rolls back with no half-migrated schema;
the console process keeps running and the affected endpoints answer
`500 internal_error` with the failure logged.

Concretely, a read connection only creates the database when the core
tables (`schedule_tasks` and `schedule_settings`) do not exist yet (a
brand new database, or a zero-byte file left by an interrupted first
build). When those tables exist but the schema version is too old, the
read path degrades to a read-only view instead of migrating: the sort
key for the terminal group is chosen from the columns that actually
exist (`COALESCE(finished_at, updated_at)` when `finished_at` is
present, `updated_at` otherwise). The migration still runs on the
first write connection, so an older database converges to the current
schema as soon as anything writes to it.

The countdown is **bound to a holder** (`ScheduleEngine.countdown_task_id`):
the task the countdown belongs to, kept in memory next to
`countdown_ends_at` and cleared together with it. The holder is the
queue head when the countdown starts. If the holder is paused, cancelled
or completed, the countdown is withdrawn and the **next** pending task
starts a **full** new five-minute countdown — the remaining time is never
inherited. Resuming a paused task does **not** take over a running
countdown: the resumed task returns to the head of the pending list (by
creation time), but the countdown keeps pointing at its holder, and when
it expires it triggers that holder. There is at most one countdown, so a
resume can never create a second one.

A `hold` row does **not** count as "the one running task": the first
busy criterion reads `list_by_status('running')`
(`mw/schedule.py:_busy_reason`), which never returns `hold` rows, so
the next pending task starts its countdown normally while a task is
held (issue #210).

### 4.6 Inbox frontend presentation (issues #213 / #214)

**Task-detail expand/collapse (#213).** Each inbox row's content area
is a click target (`role="button"`, `tabIndex=0`, `aria-expanded`
carries the state; Enter/Space toggle it) that expands the task's full
`detail` in place below the row — a chevron marks the state, the text
keeps its newlines (`whitespace-pre-wrap`), details longer than the
panel scroll inside a 240px box instead of being cut off, and an empty
`detail` renders an explicit empty state. The row's action buttons
(pause/cancel/…) sit in a container that stops event propagation, so
opening a detail can never fire a state-changing action — the
mis-click the issue was filed about. The expanded set is keyed by task
id and survives the polling refreshes.

**HOLD presentation (#214; board operating surface added in the #210
Z batch).** The inbox renders held tasks in their own `hold` group
placed directly above the pending group (five frontend groups total,
see §11.7 `/api/schedule/tasks`), with the state badge
`schedule.state.hold` in yellow — a held task is visibly neither done
nor queued, and it gets **no** action buttons (it never enters the
execution queue). On the Team Work board a `HOLD` run shows in the
history list with a yellow, non-pulsing "On hold" badge
(`tboard.run_status_hold`) **and a Resume button**: it goes through the
shared second-confirmation dialog and then calls
`POST /api/team-work/<run_id>/hold/resume` (§11.7). The API/LLM path
remains available alongside the button — the main-side hold protocol is
written down in `docs/main-soul.{en,zh-cn}.md`.

**Board hold/resume buttons (#210 Z batch).** The Team Work console
carries the hold feature's operating surface: ① the current-task card
(the ACTIVE run) has a **Hold** button (`tboard.hold_btn`) that goes
through the same `setConfirm` second-confirmation dialog and then calls
`POST /api/team-work/<run_id>/hold`; ② every `HOLD` row in the history
list carries the **Resume** button described above; ③ both buttons are
user-initiated only — neither ever fires from the 5s polling refresh —
and each disables itself while its request is in flight, so a physical
double click produces exactly one POST; the board refreshes after the
result, the response is classified into three toasts (idempotent
`was_already` / schedule half-failure `schedule_linkage:"failed: …"`
warned rather than dressed up as success / plain success), and a 409
passes the server's business message through verbatim; ④ all copy goes
through 17 new bilingual locale keys (`tboard.hold_*` /
`tboard.resume_*` / `tboard.confirm_hold_*` / `tboard.confirm_resume_*`).

### 4.7 The active-run summary is a bounded-payload surface (issue #235)

`GET /api/tasks?fields=active` exists to keep the console's 5 s poll
**light**: it returns the `team_work_active` segment only (issue #75 s6 —
the full `/api/tasks` list was ~122 KB per poll, the lightweight segment
was ~1 KB), and it is consumed by both the dashboard's Z1 zone and the
board's active card. Two independent disciplines keep that surface small:

- **Key-set discipline** — the lightweight and the full endpoint emit a
  byte-identical `current_card_*` key set, with every key assigned
  unconditionally and a `None` default, so a consumer never has to
  distinguish "missing" from "null" (issues #178 / #190). Issue #235 added
  two keys to that set, `current_card_started_at` and `current_card_result`.
- **Field-content discipline** — a key may exist and still be unbounded.
  `current_card_result` originally carried the current card's **full**
  `result` text (the dashboard truncates it to 160 characters in the
  frontend), so the response body scaled with the size of that card's
  result rather than staying at the ~1 KB the endpoint was designed for.
  A card whose result is a long report therefore inflated every 5 s poll
  of every console client that has the dashboard open. The `result` text
  was deliberately kept **out** of the list projection (reduced to a
  `has_result` boolean, issue #75) precisely to avoid this class of
  payload; adding it back under a different key reintroduced it on the
  polling path. **Fixed (s7b):** both endpoints now pass
  `current_card_result` through a server-side truncation —
  `mw/console.py` `ACTIVE_RESULT_MAX_CHARS = 500`, values longer than
  500 characters are cut to 500 characters plus a `…` ellipsis; `None`
  defaults and the byte-identical key set are unchanged. The rule stands
  for the future: any unbounded field on this segment must be truncated
  or bounded **server side** — the frontend's 160-character truncation
  only bounds what is rendered, not what is transferred.

---

## 5. Reaping flow (session anchor + TODO.md status driven)

> **Revised 2026-10-04: reaper upgraded from "polling" to "fsnotify
> primary path + 15s polling fallback"**. The original "every 15s scan
> TODO.md status field" had up to 30-second latency in long chains,
> significantly lagging behind main LLM's self-started watchdog — this
> is a project-level collapse surface (main stalls waiting for the
> notification -> the whole chain halts). This section records the
> real-time channel architecture.

```
worker writes TODO.md protocol status = completed / blocked / failed (atomic rename)
  |
  +-- fsnotify primary path (ms-level) - <project_workspace>/TODO.md mtime subscription
  |     +-- on_modified -> _reap_one_task() -> harvest()
  |        +-- completed -> harvest -> write worker_report -> only true 200 mark_notified
  |        +-- failed    -> same
  |        +-- blocked + .clarify.json -> harvest, NEED_CLARIFICATION
  |        +-- still working -> skip (worker hasn't actually finished)
  |
  +-- polling fallback (15s) - fsnotify miss / file delete-rebuild repair path
  |     +-- reap_once() full logic retained (unchanged)
  |
  +-- stuck detection (deployment env MW_REAPER_STUCK_MIN; main_entry.sh
  |     default 10min) - replaces the original 30min threshold
  |     +-- PENDING hanging beyond the threshold -> actively chat-wake main
  |
  |     Threshold sources (three built-in defaults, do NOT assume they agree):
  |       deploy/main_entry.sh  -> MW_REAPER_STUCK_MIN default 10 (deployment)
  |       mw/cli.py             -> setdefault 5 (CLI-only launch path)
  |       mw/reaper.py          -> built-in fallback 30 (no env at all)
  |     The deployment value is authoritative: 10min.
  |
  +-- relay: chat POST worker_report to task_initiators.session_id
       -> wake main LLM to start a turn
       -> main reads the verdict and decides:
           COMPLETE            -> self kanban complete + claim/dispatch next
           NEED_CLARIFICATION  -> answer then mw resume
           PHYSICAL_ERROR      -> change direction / swap worker / give up
```

**Key: reaper only notifies, does not decide, does not edit Kanban.**
Verdict is `mw`'s (physical evidence), advance is main's (LLM). The two
are separated; `mw` never decides for main.

### 5.0 Real-time design: fsnotify primary path + polling fallback

**Motivation**: the original design treated the reaper as a "real-time
channel" but it was actually 15s polling + 30min stuck fallback — in
long chains main stalled waiting for the notification, the whole
project collapsed. The fact that LLM self-started watchdogs were even
faster exposed the fundamental flaw of the original design:
**real-time notification cannot be implemented by polling**.

**Architecture**:

| Path | Latency | Responsibility | NOT |
|---|---|---|---|
| **fsnotify primary path** | 100ms-level | mtime change triggers reap+relay | not stuck fallback |
| **Polling fallback** | 15s | fsnotify miss-event fix / file rebuild | not real-time notification |
| **stuck detection** | `MW_REAPER_STUCK_MIN` fallback (deployment default 10min; `mw/cli.py` setdefault 5; `mw/reaper.py` built-in 30) | PENDING hang wakes main | not completion notification |

**Dependency**: `watchdog` Python package (Linux `inotify` / macOS
`FSEvents`). Add to the main container image's dependency list;
`deploy/install.sh` §8.5 hash-check covers `mw/realtime.py`.

**Event source**: `<project_workspace>/TODO.md`. The
`team_work_runs.project_workspace` is the fsnotify subscription root
(only ACTIVE runs have a watcher). Release the watcher when the run
closes.

> **TODO.md path resolution (issue #174 + REVIEW-O F-1 ruling,
> 2026-10-31)**: reaper and harvest resolve a card's TODO.md through
> the single implementation `mw/harvest.py::todo_path_for`. Project
> cards (workspace path contains `/.tasks/` after `_map_path`) take
> `product_workspace/TODO.md` first; **non-project cards take the
> workspace-root TODO.md as the authoritative source, with
> `product_workspace/TODO.md` only as a fallback** — the reaper's
> status source for non-project cards is deliberately unchanged from
> the pre-#174 behaviour (the "shape D" state flip introduced by the
> first #174 landing was reverted by the F-1 ruling; do not re-promote
> `product_workspace` to unconditional priority).

**Threading model**: the fsnotify Observer + three daemon threads
(harvest / relay / stuck) share one `Ledger` connection
(`busy_timeout=30s` + WAL), lock-free — SQLite's single-writer
serialisation is naturally sufficient.

### 5.0.1 Relay dedup (revised: only mark_notified on real 200)

**Fixed 2026-10-04**: the original design "optimistically mark
`last_notified_at` before sending" did **not** retry on send failure
(timeout / 401 / session end) — the ledger said "sent" but the message
was actually lost. This is **one of the real killers of project
collapse**.

**Fix** (the three-state model finalised on 2026-10-04):

The dedup gate upgraded from "`should_notify` + `mark_notified`" to an
**explicit three-state model**:
- **Pending send**: `notify_confirmed_at IS NULL` — relay scans WHERE
  confirmed_at IS NULL
- **Awaiting confirmation**: `claim_for_relay` atomic claim +
  `last_notified_at=now` (thread-crash fallback 660s)
- **Confirmed delivered**: `notify_confirmed_at=now` (set on real HTTP
  200, and also settable explicitly via `POST /api/relay/confirm`, issue
  #119) + `claim` release

Three-state field meaning: "optimistic mark vs real delivery" fully
decoupled — `last_notified_at` is an **in-transit signal**, NOT a dedup
basis; `notify_confirmed_at` is the **delivery proof**. Relay scan only
looks at the delivery proof; without proof it is treated as pending.
`should_notify`'s default `min_interval_s=0` — the time gate only takes
effect when callers like `stuck_notify` explicitly pass an interval
(the 120s gate capability is retained, but is no longer the default).

**Fix history (superseded by three-state)**:
- Initial (2026-10-03): only `mark_notified` after receiving main
  gateway HTTP 200. Send exception -> not mark -> next fsnotify trigger
  / next reap round retries. `should_notify`'s `min_interval_s` dropped
  from 120s **to 0** (fsnotify event uniqueness replaces time dedup).
- Follow-up (2026-10-04): discovered 429 avalanche — halogen reasoning
  is slow, relay retries the same report every 15s, the run piles up 10
  concurrent -> 14-minute backoff. Three-state solves it:
  `claim_for_relay` atomic grab + relay marks `confirm_delivered` only on
  true 200 (an explicit main-side receipt via `POST /api/relay/confirm`,
  issue #119, is the second legal setter) +
  on failure rollback `last_notified_at=NULL` so backoff can re-dispatch.
- `notify_dead_until` dead-letter backoff retained. Two dead-letter paths
  exist, and they differ in **how many retries** they allow:
  - **Transient failures** (network jitter / 5xx / 429) dead-letter after
    **at most 8 retries** (`notify_dead_until` = now + 1 year); this is a
    **retry-count gate**, not a real-time gate.
  - **Permanent failures** (HTTP 404 — the target session does not exist:
    derived sid / reclaimed / closed session) dead-letter on the **first
    failure** (`notify_attempts` = 1) and additionally emit the
    `relay.notify_permanent_failure` event with the machine-readable reason
    `session_not_found` (issue #167). Re-sending to a dead address is
    pointless, so the retry loop is skipped entirely on this path.

**Second edge check**: the sending thread, after receiving the
response, **re-queries `should_notify`** — if in the meantime it was
silenced by `kill reaper` or `archive`, it proactively rolls back
`last_notified_at` so the next fsnotify event re-dispatches. This edge
check fixed the race window of "marked then silenced".

### 5.0.2 Verdict scope: `current_card_id` single card (option 2)

**Invariant (user-set)**: at any time there can only be 1 ACTIVE team
work run, and within it only 1 ACTIVE task. The ledger's
`current_card_id` field is the sole authority for "who to look at now".

**TODO.md's role**: the sole answer to "is it finished". No separate
`completed` file. The ledger does NOT rely on a "completed" flag to
decide who to verdict — it is decided by `current_card_id`.

**Implementation iron rules (user-set 2026-10-04)**:
- reaper `reap_once` scan scope = `current_card_contract(run_id,
  current_card_id)` single card, **no longer** scans all
  `pending_in_team_work(run_id)` pending cards.
- `current_card_id` is NULL (main hasn't advanced yet) -> this round
  does not verdict any card.
- Queued cards' TODO.md **is not read at all** — stale state cannot
  trigger false verdicts.
- stuck-knock also narrowed to the current card: non-current cards are
  "queued waiting for dispatch", not "stuck"; knocking on them would
  mislead main away from the current task.

**Validation (170 reproduces the original failure scene)**: the second
card's workspace retains stale TODO.md status=completed -> old version
immediately false-verdicted; new version keeps PENDING, first card
advances normally.

### 5.1 Completion detection: TODO.md status field, not exit_code

**`exit_code` is not trustworthy**: it is the HTTP return value of
`POST /chat`, not a worker-exit event. The worker Hermes session sits
idle forever; there is no "exit" concept. The verdict signal is
**only** the TODO.md protocol status field (see §11.4 for
the exact literal):

| TODO status | reaper action |
|---|---|
| `completed` | harvest immediately (trigger: todo_completed) |
| `failed` | harvest immediately (trigger: todo_failed) |
| `blocked` + `.clarify.json` | harvest, NEED_CLARIFICATION |
| `blocked` without clarify | wait (worker may be writing) |
| `working` (and other in-progress forms) | no action; on timeout physical reap |
| missing | wait for start; physical reap after 5min (hardcoded 300s in `mw/reaper.py` — a separate timeout from the stuck-detection threshold, which follows the deployment env `MW_REAPER_STUCK_MIN`) |

**Physical acceptance has a freshness dimension (issue #170)**: the
physical check returns one of three states, not two:

| Physical state | Meaning |
|---|---|
| `physical_ok` | every required file exists **and** its mtime is not older than this card's dispatch baseline |
| `physical_missing` | a required file does not exist |
| `physical_stale` | the file exists but its mtime predates this card's dispatch baseline (the leftover of an earlier round, or a late write) |

`physical_stale` is strictly distinguished from `physical_missing` (a
separate i18n reason key, plus `physical_check.stale` / `baseline` /
`baseline_source` in the worker report). The physical check stays pure
**evidence** — it never overrides the worker's own `completed` verdict
(the verdict is still `COMPLETE`, the harvest status is still
`HARVESTED`); main decides what to do with a stale report.

**Reuse carve-out (F-M-4, issue #170 pitfall 1)**: a stale output file is
downgraded from "failure" to "warning" when the worker explicitly declares
the reuse source in the TODO.md `result` field (`复用来源: <path>` /
`reuse source: <path>`). The declaration is read at harvest time; the
stale fact is still recorded (`physical_check.stale` stays true) but
`physical_check.passed` stays true, so a continuation round that reuses the
previous round's product no longer trips a stable false failure. The
preferred path is still to refresh the product's mtime before reuse
(`touch` / rewrite) — the declaration only covers the "the product lives
elsewhere and cannot be touched" case.

Worker MUST write `working` at start, and `completed` immediately on
completion (atomic rename: write `.tmp` then `mv`, avoid reaper seeing
half-written). Not writing = reaper never verdicts.

**Verdict leaves the queue, no repeated requests**: regardless of
result, harvest writes `harvest_status`, while `pending()` only
queries `='PENDING'`. A task's transcript read count = verdict count
(usually 1), independent of reaper polling frequency. ERROR does not
auto-retry — consistent with the "failure only BLOCKS" principle.

### 5.2 Transcript reading: worker API preferred

| Priority | Path | Note |
|---|---|---|
| 1 | **worker Hermes API** `GET /api/sessions/{id}/messages` | gateway owns state.db as authority; reading via it avoids concurrency / WAL problems; same channel and key as dispatch; **no need to mount worker hermes_home** |
| 2 | state.db read-only direct query | optional optimisation |
| 3 | `docker exec sessions export` | last fallback |

Read count = verdict count (O(task count)), not O(polls), same-host
HTTP overhead negligible. Transcript parsing of real tool calls (which
files changed, which commands ran, each exit_code) is zero-LLM and is
the primary verdict basis.

### 5.3 Don't lose the anchor on timeout: pre-create session

Before dispatch, `POST /api/sessions` pre-creates the session and writes
it to the ledger. The anchor exists before the dispatch HTTP call,
so no matter the timeout / disconnect / process death, it cannot be
lost. Work goes through `POST /api/sessions/{sid}/chat`. **Do NOT**
"after timeout reverse-query the most recent session by time" — workers
may run concurrent tasks; the most-recent-by-time is not necessarily
ours — that is guessing, not determinism.

### 5.4 Relay dedup (the critical pitfall from the drill)

Relay chat-POSTs the report to main, dedup relies on `should_notify` +
`mark_notified` (optimistic mark before send).

> **1A fix (drilled 2026-10-03)**: the old `_should_deliver`'s "contract
> already HARVESTED -> drop" gate was **mutually exclusive** with
> report relay — relay's trigger condition is exactly
> harvest_status=HARVESTED, that gate drops even the **first**
> delivery, so the report never reaches main. Remove that gate;
> dedup is entirely `should_notify` + `mark_notified`'s job. DISPATCHED
> log changed to: only record on true delivery; blocked = SUPPRESSED.

### 5.5 Worker message routing: main = entry + project manager

**Role model**: do NOT add a "PM worker". main takes the **entry**
(receiving requirements) and the **PM** (sole kanban owner: decompose,
dispatch, supervise, verdict). workers are pure executors; for
everything they cannot do it **only goes to main**. workers never
connect to each other directly.

```
worker A lacks info -> .clarify.json -> NEED_CLARIFICATION -> relay wakes main
  1. main can answer itself (full global context in hand) -> directly resume A
  2. registry has a worker who knows -> main creates a Q&A card for B ->
     reads the answer -> passes back verbatim to resume A
  3. Neither can answer -> escalate to human (keep NEED_CLARIFICATION,
     relay to the user)
```

A and B have zero awareness throughout: A just thinks "the coordinator
answered me", B just thinks "got a Q&A task". Protection iron rule: one
question forwarded at most once (prevent A->B->C routing loop);
forwarding preserves fidelity; Q&A cards do not require code product;
failure escalates don't redispatch.

**Why no plan-file / DAG / PM-worker**: that would re-invent an
orchestration system, violating the original intent of "maximally reuse
Hermes native Kanban, we only solve information flow between agents".
Decomposition is naturally main's (the holder) LLM duty; supervision is
naturally reaper + Kanban; the only missing piece is "how do worker
questions flow to whoever can answer" — one skill fills that gap.

---

## 6. Deployment constraints (hard requirements in container scenarios)

1. **`kanban.db` only lives on the Main container's local disk**. Worker
   containers do NOT mount it at all. SQLite WAL does not work on
   network filesystems (NFS); sharing a DB volume across containers is
   an incident source and violates the isolation principle.
2. **Worker's `HERMES_HOME` MUST be on a persistent volume** (fixed
   per profile). The session transcript lives in the worker's
   `state.db`; container destroyed = site destroyed = anchor lost. This
   volume is physically separate from `kanban.db`; isolation is not
   broken.
3. **Middleware runs inside the main container** (mounts code + ledger
   volume), NOT on the host. Host-side middleware causes cross-UID
   permission drift on the shared volume.
4. **`share_workspace` mounted at the same absolute path**: both main
   and workers mount `/share_workspace`; the prompt gives both ends a
   valid absolute path.
5. **Disable the native dispatcher**:
   `hermes config set kanban.dispatch_in_gateway false`, otherwise the
   native dispatcher and main's LLM fight for driving rights.
6. **One kanban.db**: `mw`'s `MW_HERMES_HOME` MUST point at main's
   `HERMES_HOME`; otherwise a second `kanban.db` silently forks (dual
   ledger, tasks disappear from one side). The hermes CLI resolves the
   kanban DB as `HERMES_KANBAN_DB` > `HERMES_KANBAN_HOME` > default
   hermes root, and the last one falls back to `~/.hermes/kanban.db`
   when `HERMES_HOME` is unset — a trimmed-env subprocess then writes
   to that shadow DB with zero errors (issue #191). `deploy/main_entry.sh`
   therefore also exports `HERMES_HOME` alongside `MW_KANBAN_DB`, and
   the console's task-404 message carries a shadow-DB troubleshooting
   hint.
7. **main's entry is loader-managed**: gateway (foreground) + reaper
   loop + console — the two mw loops under watchdogs — plus a
   one-shot plugins loader (`python3 -m mw.plugins`, run once per
   container lifecycle before the watchdogs; it scans
   `plugins/enabled.json` and starts each enabled plugin's start
   script, always exiting 0 so no plugin can block platform startup;
   see §12). Plugin processes have **no dedicated watchdog of their
   own**: a plugin that dies at process level leaves its traceback in
   `${MW_HOME}/logs/plugins/<name>.log` and recovers only on a
   container restart. Deploy new code for reaper / console by
   `pkill`ing the child process (watchdog restarts), zero container
   restart; enabling/disabling plugins or changing plugin code needs
   a container restart.
   (Since image v2026.9.24 the gateway is hosted by the image's s6
   `gateway-default` slot — the image's own
   `_maybe_redirect_run_to_s6_supervision` rewrites the entry's
   `exec hermes gateway run` into `s6-svc -u gateway-default` +
   `sleep infinity`, so the gateway is not the container's foreground
   process; see the CHANGELOG issue#82 entry.)
8. **Bind-mount inode can become invalid**: after the host-side
   `share_workspace` is rebuilt, the worker container still mounts the
   old inode (mountinfo shows `//deleted`) -> the worker sees an empty
   shared volume. Diagnose with
   `docker exec <c> cat /proc/self/mountinfo | grep share_workspace`,
   and fix with `docker restart` of the worker container to rebind.
9. **Project directory ownership**: drill directories are created by
   the host user (1000); the worker is uid 10000 and cannot write ->
   the worker reports BLOCKED. Fix: `chown -R 10000:10000 <project>`.
10. **Worker is unattended**: `approvals.mode: off` +
    `HERMES_WRITE_SAFE_ROOT=/share_workspace` (see DEPLOY.md §2.5).

---

## 7. Empirical evidence (1A full-chain drill, 2026-10-03, real containers on 170)

main creates + claims the card -> `POST /api/dispatch` -> coder reads
TODO, works, writes `completed` -> reaper scans TODO, harvests ledger
`HARVESTED` -> relay chat wakes main -> **main itself does
`kanban complete` + rotates TODO.md**. All four signals arrive:

| Signal | Verification |
|---|---|
| (a) TODO.md end state | `completed` + result summary |
| (b) ledger worker_report | non-empty, verdict=COMPLETE, physical OK (`physical_ok` / `physical_missing` / `physical_stale` — the freshness dimension of issue #170; the physical check is evidence only and never overrides the worker's verdict) |
| (c) kanban card | `done` (main itself verdicts) |
| (d) main session received relay | chat message delivered, main starts a turn and reads the report |

The 4 silent killers fixed in the drill (bind mount / dir ownership /
reaper TODO path / relay dedup gate mutual exclusion) are detailed in
the `agent-matrix-middleware` skill — a dev-machine asset relocated out
of the repo to the project workspace at
`/share_workspace/projects/simpledot-agent-studio/devops-skills/agent-matrix-middleware/`.

Historical empirical evidence (v2 era, mechanisms still valid):
session anchor same-session recovery, transcript programmatic parsing,
kill-interruption half-written without false-positive, clarification
full chain, chat-page native multimodal / steer — these underlying
mechanisms are unchanged in 1A, only "who creates the card" moves from
`mw` to main.

---

## 8. Open issues / next steps

- `tests/test_repeat_notify_dedup.py` is a script-style check (a `main()`
  with `check()` helpers — it carries no pytest cases, so the earlier note
  here about "7 pre-existing pytest failures" described a set that does not
  exist in this repo; corrected by the 2026-11-02 document audit). Its
  backoff / dead-letter assertions have not been re-verified against
  current ledger behaviour (running it needs the `hermes` CLI); pending
  alignment.
- Multi-worker parallel orchestration (currently strictly serial): if
  DAG parallelism is needed in the future, the dispatch concurrency
  guards must be redesigned; not in the current 1A scope.
- Transcript compression lineage (structure after long-session
  compression) not covered.

---

## 9. Computer Use deployment strategy (deploy on demand, not a code problem)

**Background**: all Hermes agents run in headless Docker containers; the
image does not include a browser / desktop environment. When a task
needs computer use (especially "observe the rendered page"), wire it
on demand at deploy time per the strategy below, no code changes —
Hermes natively has all channels ready.

**Empirically verified (170 environment)**:
- The worker image (nousresearch/hermes-agent) has no
  chromium / chrome / playwright / selenium inside.
- Hermes natively supports remote CDP attach: `config.yaml`'s
  `browser.cdp_url`, discovered via
  `HTTP /json/version -> webSocketDebuggerUrl` standard, not
  limited to localhost.
- Cross-container connectivity PoC passed: a browserless/chrome
  container maps :3000, the worker container connects directly and
  receives `HeadlessChrome` + WS endpoint ✓.
- Hermes natively supports remote MCP (`mcp_servers.<name>.url`,
  streamable_http).

### 9.1 Only need a browser -> dedicated Chromium CDP container (recommended)

```
worker container (hermes)  --browser.cdp_url--> Chromium/browserless container (:3000)
                                              real Chromium, real render, CDP over TCP
```

- Worker side adds only one config line:
  `browser.cdp_url: http://<host>:3000`; browser_exec's js() /
  page_info() / screenshots all work out of the box, zero code.
- **Real Chromium render fidelity** — satisfies "observe the rendered
  page" type acceptance.
- Start one instance and share among multiple workers; isolate one
  container per worker when needed.

**Security red line**: the CDP port is **unauthenticated** by default;
connecting to it grants full control of the browser. MUST bind to a
Docker internal network or firewall whitelist; forbidden to expose to
the LAN raw.

### 9.2 Other computer use (desktop GUI) -> bare-metal / desktop-enabled VM + forward

| Channel | Form | Use |
|---|---|---|
| **Hermes peer forward** | Bare-metal machine runs Hermes, bot-to-bot DM / SSH trigger | Real desktop GUI, human-takeover demo |
| **peekaboo MCP** | On Mac, peekaboo is exposed to the container via `mcp_servers.url` | Operate macOS native apps |

Note: peekaboo is macOS-only (Accessibility API); its essence is **desktop
automation** — getting DOM / network / console relies indirectly on
screenshots, cruder than CDP; do NOT use it for browser page observation.

### 9.3 moli's positioning (lightweight alternative, render-fidelity risk)

moli (Rust self-developed kernel, Servo family) is **NOT Chromium**:
can accept CDP, light, fast, but the real-page (especially
Vue2+eladmin-style enterprise frontends) render result is **not
guaranteed to match the user's Chrome**.
- ✅ Pure structured scraping, lightweight alternative when you care
  about resource usage
- ❌ **NOT usable for pixel-level render acceptance** — "normal in moli
  ≠ normal in the user's Chrome"

### 9.4 Selection cheat-sheet

| Need | Solution |
|---|---|
| Browser page observation / interaction / render acceptance | §9.1 Chromium CDP container (main force) |
| macOS desktop / native-app automation | §9.2 peekaboo MCP or peer forward |
| Light structured scraping (no render check) | moli (optional) |

For Hermes, all three are one config line (`cdp_url` /
`mcp_servers`); they don't conflict, stack on demand.

---

*Deployment operations are in `DEPLOY.md`. Team Work flow design,
launch / dispatch endpoint boundaries, workflow schema, step skip and
worker registry schema are in §11 below. Main SOUL is in
`docs/main-soul.en.md` (Chinese at `docs/main-soul.zh-cn.md`); the
Worker SOUL runtime template is `mw/soul_template.en.md` /
`mw/soul_template.zh-cn.md`.*

---

## 10. i18n v1.0 — template family & language selection

The 1A boundary above is language-agnostic; v1.0 layers bilingual
support on top without changing any of the boundary semantics.

### Deployment-time language (`LANG` → `MW_LANG`)

A single deployment-wide language is selected at install time. The
selection lives in `.env` as `LANG=en|zh-cn` (default `en`); the value is
hard-validated by `install.sh` (`i18n_validate` in `deploy/lib/i18n.sh`)
and written into `data/mw_data/deploy_lang`. The main container's entry
script (`deploy/main_entry.sh`) reads that file once at start and exports
`MW_LANG` for the running process — this is the server-side locale used
by:

- console `api_lang` lookups
- `mw/console.py api_soul_template()` (returns the language-matched
  `mw/soul_template.<lang>.md` content; an explicit `MW_SOUL_TEMPLATE`
  env override still wins)
- `mw/console.py api_worker_soul_init()` (SOUL-init instruction body and
  all error strings go through `mw/i18n.t()`; the handshake marker
  `【平台 SOUL 初始化指令】` stays Chinese verbatim in both languages)
- `mw/todo.py` TODO.md rendering (field/section keys are emitted in the
  deployment language; the parser accepts both languages — I18N-R3)
- the Workflows "Copy LLM template" output (English example data and
  field semantics under `en`; the `zh-cn` output is byte-identical to
  the pre-R3 baseline)
- `mw/i18n/__init__.t()` resolution (Chinese-keyed `zh-cn.json` vs
  English-keyed `en.json` for server-rendered note strings)
- `verify.sh` / `install.sh` terminal output (via `deploy/lib/i18n.sh`
  `say` / `fail` double-param form)

The POSIX `LANG` environment variable inside the container is **not**
changed — gateway, hermes, and pixel-agents process locale are not
affected. This is deliberate: the hermes image runs with a UTF-8
(`C.UTF-8`-class) locale, and forcing POSIX `LANG=en` inside the main
container would risk ASCII-locale side effects on the gateway, terminal
encoding, and third-party processes; those processes also have their own
i18n concerns unrelated to the platform's bilingual layer. The i18n
feature therefore never touches the process locale — the config name
`LANG` (operator-facing, in `.env`) crosses into runtime only as
`MW_LANG`, matching the existing `MW_*` namespace.

### The `GET /api/lang` endpoint (deploy-language discovery)

A read-only, additive endpoint lets a browser with no stored preference
pick up the deployment language at boot:

| Aspect | Contract |
|---|---|
| Method / path | `GET /api/lang` (sibling of `/api/gwconfig` in `console.py`) |
| Auth | None — same as `/api/gwconfig` / `/health` (console is a LAN ops tool; the value is non-secret) |
| Success | `200`, `Content-Type: application/json`, body exactly `{"lang": "en"}` or `{"lang": "zh-cn"}` |
| Semantics | Returns `mw.i18n.resolve_lang()` — the validated deployment value (`MW_LANG`; missing / invalid -> `en`). Never returns any other string; never 404s. |
| Caching | `Cache-Control: no-store` — changing LANG requires re-install + console restart, so instant freshness beats a cached default |
| Failure handling | The frontend treats any non-2xx / unparseable / unexpected-value body as absent and falls back to `en` |

Frontend boot chain: `localStorage['sas-lang']` -> (if absent) `GET
/api/lang` with a 1 s bounded timeout -> `en`. The fetch must not block
first paint. `sas-lang` is written **only** on explicit user switch; the
endpoint value is never persisted. Hard-defaulting the frontend to `en`
(the rejected alternative) would show English on first boot to every user
of a `zh-cn` deployment until each one manually switches — a worse default
for the platform's primary audience.

The whole i18n API surface is additive: no route removed, renamed or
re-verbed; no response JSON key renamed or removed; only user-visible
string **values** (`message`, `note`, `error`, workflow display names)
follow `MW_LANG`, and `/api/workflows` gained extra keys
(`name_en` / `description_en`) while the originals always stay present.
Protocol payloads (status enums, DB schema, workflow match keys) are
never i18n'd. TODO.md contract parsing is machine-side but bilingual
since I18N-R3: the parser accepts Chinese and English keys
interchangeably; only rendering follows `MW_LANG`.

### Template family layout

The platform SOUL and four dispatched skills ship as language-paired
files. Each pair carries `<basename>.en.md` + `<basename>.zh-cn.md`; at
deploy time, `install.sh` selects the right pair by the validated
`LANG` and bind-mounts the chosen template to the language-neutral name
(`SOUL.md`, `SKILL.md`) that the runtime expects.

| Asset | Source-of-truth files | Layout target |
|---|---|---|
| Main SOUL | `docs/main-soul.en.md` / `docs/main-soul.zh-cn.md` | container `/opt/data/SOUL.md` (or `data/main/SOUL.md` before image build) |
| Worker SOUL template (runtime) | `mw/soul_template.en.md` / `mw/soul_template.zh-cn.md` | runtime-only, read in-process by `console.py api_soul_template()` (no deploy copy) |
| Dispatched skills ×4 | `deploy/skills/<skill>/SKILL.en.md` / `SKILL.zh-cn.md` | container `/opt/data/skills/agent-matrix/<skill>/SKILL.md` |

Each `verify.sh` run recomputes a SHA-256 fingerprint over the host
template files and compares it with the deployed container's copy; a
mismatch surfaces as a red item with a clear remediation
("re-run `install.sh` to refresh the template pair"). This is what
keeps i18n drift between host and container from silently breaking
the deployed worker prompt.

### End-user language switch (`Settings` view, persistence model)

Inside the deployed console, end users may switch languages without
re-deploying. The interaction design decisions in this section carry the
design-layer conclusions for the user-facing switch: `D1/D2/D3/D7/D9`
summarised below; `D4/D6/D8` (default key fallback chain, `<html lang>`
bootstrap ownership, English text overflow rule) are codified in the
`Hard guarantees` subsection of §10 together with the machine-side
contract, since they are runtime invariants rather than per-screen UX
decisions.

- D1: switch entry is `Settings` -> `外观与语言` (no top-bar toggle).
- D2: instant re-render, no reload, no chat-tab loss.
- D3: resolution chain `localStorage['sas-lang']` -> `GET /api/lang`
  (the deploy-time value) -> `en`. The `GET /api/lang` endpoint
  returns only the resolved language value, with no-store cache so it
  does not interact with the i18next in-memory state.
- D7: locale-sensitive dates and numbers all go through `Intl` in a
  single shared module (`ui/src/i18n/fmt.ts`); no component hardcodes
  a locale string.
- D9: server-side strings (note values, ledger messages, console
  fallback HTML) follow the deployment-time `MW_LANG` and ignore
  Accept-Language. User preference only steers the client i18next.

A user who picks `中文` in `Settings` on a `LANG=en` deployment sees the
client side switch to Chinese immediately; the server-rendered
fallback (when the SPA bundle is missing or stale) keeps English. This
asymmetry is deliberate — the server locale is a deployment invariant,
and the client locale is a user invariant.

### Hard guarantees

- i18n v1.0 is **not** a refactor of the 1A boundary; the sections
  above (§1 through §9) describe an unchanged design. Bilingualization
  is additive.
- Business-logic invariants — status machine, dispatcher, reaper,
  ledger — have `git diff main b72ee6b..feat/i18n-v1.0 -- mw/ deploy/ tests/`
  showing **zero** functional-line changes (verified by the protocol
  guard, G1–G13, and the AST diff tool `tools/ast_diff_i18n.py`).
- The TODO.md contract fields are protocol, not copy (G13). I18N-R3
  (2026-10-16) keeps the protocol machine-safe across languages: parsers
  (`mw/todo.py` → reaper) accept **both** key languages via
  `BILINGUAL_HEADER_ALIASES` / `BILINGUAL_FIELD_ALIASES` (e.g.
  `当前任务|Current Task`, `状态|status`, `产物目录|product_workspace`),
  while the renderer emits keys in the deployment language (`MW_LANG`).
  Status **values** are never translated (`working` / `进行中` /
  `in-progress` all parse as in-progress). Legacy Chinese TODO.md files
  (in-flight tasks included) parse unchanged.
- Cross-language protocol literals stay Chinese **verbatim in both
  deployments**, because consumers match them literally: dispatch marker
  `【Team Work 多智能体任务】` (`parseDispatchCard`), SOUL-init marker
  `【平台 SOUL 初始化指令】` (console↔worker SOUL §7 handshake), skip
  fast-path line `- 跳过: 是` (`mw/pipeline.py`), attachment-list section
  marker `【附件】` (the Team Work dialog's detail section separator,
  issue #211 — produced by `buildTeamWorkDetail` in
  `ui/src/views/ChatView.jsx`, byte-identical to the backend contract
  constant `ATTACH_DETAIL` in `tests/test_issue211_upload_contract.py`;
  consumers parse the `- <absolute path>` lines, never the marker's
  language). English-language docs and templates quote these literals
  and label them as protocol tokens.
- Protocol literals inside code blocks (e.g. LLM dispatch prompts)
  retain these shared literals; everything else in the `en` template
  family is English (user-visible copy, field keys, example data).

---

## 11. Team Work flow — boundaries, schemas, step skip

> Absorbed from the former living flow documents at the release
> convergence (2026-10-15); this section is now the authoritative
> description. Core principle (1A boundary, 2026-10-03): **main drives
> Kanban to push the workflow forward; `mw` is only a communication pipe
> that passively notifies main when to step in.**

### 11.1 The 1A boundary matrix

| Action | Owner | Channel |
|---|---|---|
| Create / claim / link / complete cards | **main** | `hermes kanban ...` (inside main's container) |
| Seed / edit TODO.md | **main** | writes the shared-volume file directly |
| Spawn worker | mw | `POST /api/dispatch` -> worker gateway |
| Scan TODO.md status | mw (reaper) | read-only polling, no decisions |
| Settlement judgement + wake up main | mw (harvest) | chat POST into main's session |
| Decisions (advance / clarify / swap owner) | **main** | acts itself after receiving the notification |
| Relaying clarification back to worker | mw | `POST /api/resume`, same-session continuation |

mw **never**: creates/claims/completes cards, executes external commands
(the old `check_script` gate was removed), writes project files, seeds
TODO.md, or performs contract-validation sums.

### 11.2 The full chain (strictly serial)

```
User -> [Enable Team Work] -> createSession -> main session
  |
  v
Main LLM:
  1. GET /api/workflows        (pick a reference workflow)
  2. clarify with the user
  3. decompose into N steps, semantically match assignees
  4. create its own cards: hermes kanban create x N -> record task_id
     hermes kanban claim <first card>
     seed <project>/TODO.md (current task + pending queue)
  5. POST /api/team-work/launch {steps: [...]}
     -> mw validates + registers initiator + dispatches ONLY the first card
  |
  v
mw dispatch: validate (registry / whitelist / guardrails) -> ledger -> marker -> spawn worker
  |
  v
Worker: read TODO.md current task -> status=working -> work -> write artifacts
        -> status=completed + result   (or blocked + .clarify.json)
  |
  v
mw reaper (15s poll): scan TODO.md status -> on change, harvest
  -> write ledger worker_report -> chat wakes the main session
  |
  v
Main LLM reads the notification and decides:
  - COMPLETE -> kanban complete current card -> claim next -> POST /api/dispatch
  - NEED_CLARIFICATION -> judge / ask user -> POST /api/resume back to worker
  - FAILED -> change direction / swap worker / create a follow-up card
  - chain end -> summarize "done" to the user + POST /api/team-work/<run>/close
```

> **Schedule entry note (issue #164)** — the chain above is unchanged, but
> the **entry edge** now has one more hop. The Team Work dialog no longer
> calls `createSession` + a run directly: it posts the requirement to
> `POST /api/schedule/tasks` (queue), and the schedule engine creates the
> gateway session and streams the first message when the countdown
> expires (or when the operator hits run-now). From the main session
> onwards the chain is identical — same `launch` payload, same cards,
> same `sid` binding, and the dispatch message is built line by line
> equivalent to the old direct one. In short:
> `User -> [Enable Team Work -> queue the schedule] -> (countdown
> expires / run-now) -> createSession -> main session`. The engine
> never calls `/api/team-work/launch` itself: main still owns the
> decomposition, the cards and the launch call — only the *timing* of
> the session creation moved earlier.

Only the shared protocol literals (`- 跳过: 是` and the `【…】` markers
listed in §10) stay Chinese verbatim in every deployment — they are
protocol, not copy (see §10 hard guarantees). TODO.md field keys follow
the deployment language and parse bilingually (I18N-R3).

#### Team Work dialog attachments (issue #211)

The Team Work dialog (the queue entry above) has four user-fillable
fields: requirement (the task text), workflow, workspace, and
attachments. Attachments reuse the chat-attachment endpoint
`POST /api/upload` (see §11.7): files upload **on selection** (before
submit), capped at **5 files / 20 MB each** (types unrestricted), with
uploading / upload-failed / over-limit feedback in both locales. On
submit the queued `detail` keeps the raw requirement text and appends
the attachment section as a protocol block — `<requirement text>` /
blank line / `【附件】` / one `- <absolute path>` line per file — built
by `buildTeamWorkDetail` (`ui/src/views/ChatView.jsx`), locked
byte-identical to the backend contract constant `ATTACH_DETAIL`
(`tests/test_issue211_upload_contract.py`). The schedule engine
forwards `detail` verbatim into the first dispatch message, so the
receiving worker reads the listed paths with `read_file`. Files land
under `MW_UPLOAD_DIR` (default `/share_workspace/uploads`) on the
shared volume — a worker container must mount that same volume to read
them (see DEPLOY.md). Cancelling the dialog does **not** reclaim
already-uploaded files: orphans stay in the uploads directory (same
posture as chat attachments — disk usage only grows; cleanup was
deliberately not invented here).

#### Team Work dialog voice input (issue #232)

The same dialog carries a **voice input** mode alongside the text mode.
It is an additive, capability-gated mode — the text path is unchanged and
remains the default.

- **The gate.** Opening the dialog probes `GET /api/audio/voice-status`
  (§11.7). Only `available: true` renders the `[Text / Voice]` segmented
  control and the record button; `available: false` renders **no** voice
  entry point at all, only a dim "voice input is not enabled" line that
  re-probes on click. The probe result is cached server-side for 30 s
  (`?force=1` bypasses it), so opening the dialog repeatedly costs one
  upstream probe, not one per open.
- **The path.** The browser never talks to the ASR directly — it records
  PCM through the Web Audio API, wraps it as a WAV in the browser
  (`ui/src/components/VoiceRecorder.jsx`, 16 kHz mono, 60 s hard cap, 50 s
  warning, a 40 px upward slide to cancel, a sub-0.5 s tap discarded as a
  mis-touch) and posts the base64 WAV to `POST /api/audio/transcribe`
  (§11.7); the console proxies it to the upstream ASR. This keeps the
  browser free of CORS and of any ASR credential, and it means the ASR
  only has to be reachable from the console's host — **no extra host port
  is published for it** (the same deployment posture as the console's own
  single `:8700` entry).
- **The degradation.** A `503` / `asr_unreachable` answers "voice service
  unavailable, use text" and forces a capability re-probe; a microphone
  refusal (a non-secure context, or a denied permission) answers the
  generic failure line; an empty transcript is a normal `200` with an empty
  text and reads as "no speech detected". Every one of these paths leaves
  the text mode fully usable — the voice mode is never the only way in.
- **The fill-back.** A successful transcript is **appended** to the
  requirement textarea (the existing text is preserved, the transcript
  goes on a new line) and the dialog switches back to text mode, so the
  operator can edit before submitting; the submit button stays disabled
  while a transcription is in flight.
- **The upstream is external and optional.** The ASR base URL, model id
  and key resolve through a three-tier chain: the settings page `asr_*`
  keys (`asr_base_url` / `asr_model` / `asr_key`, empty string = not set,
  read live on every call so a save takes effect without a restart) win
  over the deployment-time env vars (`MW_ASR_BASE_URL` / `MW_ASR_MODEL` /
  `MW_ASR_KEY` — see DEPLOY.md §3), which in turn win over the built-in
  defaults held solely by `mw/audio_proxy.py`. With no ASR reachable the
  whole feature is inert and the console behaves exactly as it did before
  issue #232.
- **The plugin configuration section (dynamic).** The notify-specific
  settings group (`settings.group.notify`, four `notify_*` keys) was
  removed with the plugin migration; the settings page instead carries
  a dynamic plugin section that renders each discovered plugin's
  `plugin.json` config section (one card per plugin, controls inferred
  from the JSON value type, per-card save writing back to the same
  file). The platform recognises zero plugin keys — see §12.7. The
  reference plugin notify resolves its config as plugin.json > env >
  built-in default, re-read every tick; its scan cursor, logs and env
  surface are documented in DEPLOY.md §3/§4.

### 11.3 `POST /api/team-work/launch` boundary (1A)

Accepts: `initial_task`, `session_id`, optional `project_workspace`, and
`steps[]` where each step carries `step_id`, `title`, `task_id` (the
kanban card id **main already created** — required),
`task_description`, optional `required_files`, and `assignee` (the
worker profile main picked by semantic match).

What mw does: validates required fields / assignee exists in the
registry / `excludes` red lines / `must_split`; registers the initiator
for all cards (report-relay routing table); dispatches **only the first
card**. What mw does NOT do: create/claim/link cards, seed TODO.md,
decompose or make routing decisions, dispatch more than one card at a
time.

Subsequent cards are dispatched one at a time via `POST /api/dispatch`
(`task_id`, `title`, `target.profile`, `input_spec.task_description`,
`harvest.required_files` / `timeout_seconds`, `idempotency_key`,
`project_workspace`).

### 11.4 TODO.md ownership (unified format, no checksum)

| Field | Who may change it |
|---|---|
| File structure / goal / assignee / artifact directory | main |
| **status** (`working` / `waiting_sub` / `blocked` / `completed` / `failed`) | the current owning worker |
| **result** | the current owning worker |
| pending / done / abandoned queues | main |

The reaper recognises only the status line inside the current-task
section. A worker that does not write its status is never settled.

`waiting_sub` is the non-terminal status a worker writes while it waits
for its own background subagent (issue #13). The reaper gives that state
its own threshold (`MW_REAPER_SUBAGENT_MIN`; the default lives in
`mw/reaper.py::_subagent_wait_min`) and its own
knock text, instead of treating the card as a stuck one.

The card-binding-mismatch alarm has its **own** dedup window
(`MW_BINDING_EVENT_DEDUP_MIN`; default 30 min, defined in
`mw/reaper.py::_binding_event_dedup_min`). It deliberately does **not**
reuse `MW_REAPER_STUCK_MIN`: the stuck threshold has three different
built-in defaults (deployment `deploy/main_entry.sh` 10 / `mw/cli.py`
setdefault 5 / `mw/reaper.py` built-in 30), so tying the alarm cadence to
it made the two drift apart (F-L-hist-1).

### 11.5 Workflow schema (v2) and registry schema

`mw/workflows.yaml` is written for two readers — the LLM
(`GET /api/workflows` assists decomposition) and humans (visualisation).
The backend does **not** read it for business validation: the workflow is
a reference layer, not a hard constraint. The repo file is the source of
truth (bidirectional sync with the deployed copy).

```yaml
workflows:
  <workflow_id>:
    name: str
    description: str
    steps:
      - id: str                    # required, ^[a-z0-9][a-z0-9-]{0,62}$
        name: str                  # required
        description: str           # optional (recommended), <=500 chars;
                                   # fallback source for task_description
        input: []                  # optional, input docs (usually upstream output)
        output: []                 # optional, suggested output docs (not a hard gate)
        required_role_tags: []     # required, matched against registry scope.tags
        split_policy: str          # optional: allow_same | prefer_split | must_split
        optional: bool             # optional, default false; when true main may
                                   # skip via include:false or TODO.md 跳过: 是
                                   # (see §11.6).
        skip_when: str             # optional, runtime condition expression
                                   # (resolved by main when seeding TODO.md);
                                   # a non-empty value flips the same step to
                                   # optional=true at launch time.
        depends_on: []             # optional, upstream step_ids (no self-reference)
        loops: []                  # optional, failure rework step_ids (must exist)
        # pass_threshold is deprecated (2026-10-08 subtraction): mw no longer
        # counts passes, no longer gates settlement, no longer reports pass_count.
        # "Run the tests 3 times" is realized by main creating 3 cards.
```

Worker registry (`mw/registry.json`) per profile: `runner: "api"`,
`api_url`, `api_key`, and `scope.tags` (semantic reference for the LLM
when picking an assignee; mw does not do literal-intersection rejection)
plus `scope.excludes` (a **hard** red line enforced by mw: a step's
`required_role_tags` hitting excludes -> 422).

Optional `avatar` field (Issue #51, 2026-10-17): `PUT /api/workers`
accepts either a `data:image/...;base64,` URL or a bare filename. On a
data URL the server decodes it, sniffs the magic bytes against a
whitelist (png/jpg/webp/gif), enforces a 200KB byte cap, writes the file
to `<REGISTRY_DIR>/avatars/<name>-<8hex>.<ext>` and stores only that
bare filename in the registry — the registry JSON never holds base64
payloads. A bare-filename value must match a strict whitelist regex
(no path separators, <=128 chars) or the save is rejected with 422
before anything is written. Bytes are served back via
`GET /api/workers/<name>/avatar` (see §11.7).

### 11.6 Workflow step skip (2026-10-06)

Main / the product manager may skip a step marked `optional: true`;
decision authority is entirely main's side — mw, reaper and workers only
recognise the signal, never judge. Path 1 (zero overhead, recommended):
add `"include": false` + `"skip_reason"` to the step in the launch
payload — no kanban card is created, the step does not enter
`team_work_runs.card_count`, and the launch response's `skipped_steps`
field records it for audit. Path 2 (audit-friendly): when seeding
TODO.md, add a `- 跳过: 是 [原因: <reason>]` line to the current-task
section — the literal is protocol (matched verbatim by
`mw/pipeline.py` in every deployment, en included). The worker recognises
it and exits immediately with `completed` (result line
`产品经理决策跳过 — <reason>`),
leaving the card and a one-turn audit trail. The two paths cannot be
stacked on the same card; steps with `optional: false` may still be
force-skipped by main as an explicit product decision.

### 11.7 Backend endpoint surface

| Endpoint | Method | Purpose | Called by |
|------|------|------|--------|
| `/api/workflows` | GET | list workflow templates | LLM / frontend |
| `/api/workflows/<id>` | PUT / DELETE | create/update/delete workflow | frontend |
| `/api/decision-paths` | GET | decision-path routing table (issue #70): each path carries `match.any_of` / `none_of` / `route_to` / `role_tags` / `forbidden_for_main`; `route_to` is a semantic role name, never a profile name (worker selection stays a main-side runtime match against `/api/workers` scope tags); a missing or broken yaml degrades to `{"paths": []}` and never 500s | LLM (main, before splitting the first card) |
| `/api/decision-paths/classify` | GET | coarse classification verdict for one raw input text (`?text=`; the parameter is required — absent is a 400, an empty string is valid and yields `path_id: null` + fallback `ask_user`): answers `path_id` / `label` / `matched_signals` / `vetoed_signals` / `score` / `fallback`; a pure function over the same word lists as `/api/decision-paths`, so the classification rule lives in exactly one place — issue #95 | LLM (main SOUL decision entry) |
| `/api/workers` | GET / PUT | list / register worker registry entries | LLM / frontend |
| `/api/workers/<name>` | GET / DELETE | worker detail (api_key redacted) / delete | frontend |
| `/api/workers/<name>/avatar` | GET | serve worker avatar bytes (file on disk, routed before the worker-detail fallback; see §11.5) | frontend |
| `/api/workers/live` | GET | worker live snapshot (`live[]` + `active_run_ids`; read-only view of sse_bridge in-memory state; zero health probes — deliberately not reusing `/api/workers`; the route must be registered before the `/api/workers/` prefix match) | frontend (DashboardView worker live card) / reaper knock path |
| `/api/workers/token-usage` | GET | per-worker token aggregation over a rolling window (`?window_s` default 86400, invalid/non-positive falls back): `harvest_contracts` JOIN `task_sessions` on `task_id` for the worker identity, a card counts when `tokens.captured_at` (fallback `updated_at`) falls inside the window; captured/missing discipline mirrors `_aggregate_run_tokens` (only `source=="api"` snapshots contribute); per-profile `source` = `api` / `partial` / `none` (`none` = nothing captured, the frontend shows a placeholder, never a fake zero); the route must be registered before the `/api/workers/` prefix match (same discipline as `live`) — dashboard-ui-20261105 R4 | frontend (DashboardView worker token bar chart, dashboard-fix-20261105 R-C) |
| `/api/workers/subscribe_sse` | POST | tells the console process to start an SSE bridge daemon thread subscribing to a worker gateway's `/v1/runs/<run_id>/events` (`run_id` / `profile` / `session_id` required; `api_url` / `api_key` default from the registry); the caller is the `mw.cli __spawn-bg` subprocess, which exits right after `Popen`, so the console owns the thread lifecycle decoupled from the spawner — v9 | internal (`mw.cli` spawn path; not frontend / LLM) |
| `/api/soul-template` | GET | worker SOUL generic template content, used to prefill the UI SOUL dialog; the language is resolved by `mw/i18n.resolve_lang()` (`soul_template.en.md` / `soul_template.zh-cn.md`) | frontend |
| `/api/team-work/launch` | POST | register all cards + dispatch the first | LLM |
| `/api/team-work/<run_id>/hold` | POST | freeze one ACTIVE run: ACTIVE→HOLD, records hold_reason/actor/time; does not kill the worker and does not clear current_card_id; idempotent on an already-HOLD run (200, was_already:true); 404 unknown run / 409 on a non-ACTIVE run; the run's running inbox task is set to `hold` (schedule_linkage reports the outcome) — issue #210 | frontend (TasksBoardView) / LLM / operator |
| `/api/team-work/<run_id>/hold/resume` | POST | thaw one HOLD run: HOLD→ACTIVE; slot-full or workspace-conflict ⇒ queued acceptance (HTTP 200 + `queued:true`, the run stays HOLD, auto-restored to the queue top once zero ACTIVE runs remain — #244 semantics, issue #272); 409 only for terminal runs / concurrent status changes; the run's held inbox tasks return to `pending` at the queue head (added_at = min(pending.added_at) − 1); idempotent on an already-ACTIVE run — issue #210 | frontend (TasksBoardView) / LLM / operator |
| `/api/team-works` | GET | list Team Work runs (`mw/ledger.py:list_team_works`, newest first by `created_at DESC`) with a status whitelist that depends on the query flags: default (no flags) = `ACTIVE` only — since issue #272 this can list several runs at once (up to `max_parallel_runs`, at most one per workspace; the old "one current run" assumption is retired); `?include_closed=true` = `ACTIVE`/`HOLD`/`CLOSED`/`ABORTED`; `?include_archived=true` = the above plus `ARCHIVED`. `HOLD` became visible under both flags in issue #214 (the board pulls with `include_closed=true`, so a frozen run shows in its history list); the default ACTIVE-only projection never includes `HOLD` | frontend / LLM |
| `/api/team-work/rotate` | POST | deprecated stub — always `410` with a fixed message: the endpoint was removed in the 2026-10-02 revert and TODO.md advancement is done by main editing the file directly; the route is kept only so legacy callers get an explicit gone-answer | legacy callers (deprecated) |
| `/api/dispatch` | POST | spawn a worker for one claimed card | LLM |
| `/api/resume` | POST | relay a clarification answer to the worker's same session | LLM |
| `/api/relay/confirm` | POST | explicit main-side receipt of a delivered report (`{"task_id": ...}`); idempotent, a dead-lettered card recovers on one receipt (issue #119) | LLM |
| `/api/workspaces` | GET / POST | list / create project workspaces (allowlist) | frontend |
| `/api/fs/list` | GET | list one directory level under a project workspace (read-only, allowlist-anchored, 1000-row cap) | frontend |
| `/api/fs/file` | GET | stream a project file (mode=embed\|open\|download, read-only, symlinks blocked) | frontend |
| `/api/fs/upload` | POST | upload one file into a project workspace (base64 JSON body, ≤20 MB, same-name is a 409 reject, `O_EXCL` atomic create; path anchored through the same `_fs_resolve` five-layer chain — see issue #158) | frontend |
| `/api/fs/delete` | POST | permanently delete one file (not a directory) from a project workspace; requires `"confirm": true` (strict boolean) in the body; hard delete, not recoverable (issue #158) | frontend |
| `/api/tasks` | GET | task status (kanban + ledger); the list is a whitelist projection (`result` reduced to a `has_result` boolean, `harvest_log` / `workspace` / `exit_code` / `question` / `options` stripped, `block_kind` kept); `?fields=active` returns the active-run summary only and carries the derived boolean `current_card_delivery_failed` (same criterion as the detail `delivery.delivery_failed`, issue #178); each entry additionally carries the two derived delivery booleans `delivery_failed` / `delivery_dead` (auxiliary surface only — issue #167); the active-run summary additionally carries the derived run-level keys `state` / `holder_state` (issue #141 — fail-open `null` when derivation fails, the key is always present) and the `current_card_*` keys are always present with defaults when the current card has no contract row (issue #190). **Issue #235 added two more `current_card_*` keys**: `current_card_started_at` (the current card's `started_at`, epoch seconds — the dashboard's "Duration" line) and `current_card_result` (the current card's `result` text — the dashboard's "last output" line, truncated **server side** to 500 characters + ellipsis per §4.7, then to 160 characters in the frontend for rendering). Both are assigned unconditionally with a `None` default, so the two endpoints keep a byte-identical key set (#178) with and without a kanban row; the server-side truncation keeps the active segment inside its ~1 KB payload budget — see §4.7 | frontend |
| `/api/tasks/<id>` | GET | single task detail with the full record (`result` / `harvest_log` / `workspace` / `exit_code`); plus the `delivery` dictionary (`notify_attempts` / `notify_confirmed_at` / `notify_last_failed_at` / `notify_last_error` / `notify_dead_until` / `last_notified_at` + the derived booleans `delivery_failed` / `delivery_dead`); 404 when the task does not exist. **The detail endpoint remains the full delivery-observability surface** (the 5s console polling goes through `?fields=active`, which since issue #178 carries only the derived `current_card_delivery_failed` boolean — the badge surface) — issue #167 | frontend |
| `/api/heartbeat` | GET | reaper liveness heartbeat (`reaper_alive` + `reaper_heartbeat_age_s`); the liveness rule is identical to the one in `/api/workers` | frontend |
| `/api/task/cancel` | POST | cancel one task: kills the mw-side `spawn-bg` process and marks the ledger row `CANCELLED` so the reaper stops settling and knocking; `task_id` is required (422 when missing); mw only stops its own driver — the kanban card lifecycle belongs to main (1A boundary) | frontend (TasksBoardView cancel) |
| `/api/task/archive` | POST | archive a leftover / historical task: marks the ledger row `ARCHIVED` and also kills the spawn wrapper — issue #104 root cause 4 aligned this path with `/api/task/cancel` so an archived card's worker stops producing commits; `task_id` is required (422 when missing) | frontend (TasksBoardView archive) |
| `/api/reaper/status` | POST | reaper liveness diagnostics without ssh: `pgrep` lines for `mw.cli reaper` processes, the spawn dir and recent spawn-marker mtimes — call this first to decide whether a manual reap is needed | operator / LLM (ops diagnostics) |
| `/api/reaper/reap-once` | POST | drive one reap cycle immediately through a `mw.cli reaper --once` subprocess (60s cap; answers `ok` / `returncode` / `stdout_tail` / `stderr_tail`) — the manual settlement trigger for when the reaper looks dead and ssh is unavailable | operator / LLM |
| `/api/reaper/debug-todo-scan` | POST | deep diagnostics for stuck cards: per pending/errored ledger row shows the state, the TODO.md result-field parse result and which gate blocked the result scan (read-only, no harvest side effects) — diagnoses the reap-once-returns-empty-but-cards-stay-stuck case | operator / LLM |
| `/api/events` | GET | SSE long connection (`text/event-stream`, one JSON per event line) streaming ledger task events; `?after=<id>` replays missed rows and the client's EventSource auto-reconnects carrying `last-event-id`; chat streaming deliberately does not use this surface — it carries task events, not chat messages (the chat stream goes through the gateway session surface) | LLM / external consumer (not the frontend chat) |
| `/api/webhooks` | GET / POST | list the registered webhook callbacks (`has_secret` boolean only — the secret is never echoed) / register one (`{url, events[], secret}`; the url must be http(s), a non-list `events` is a 422; 201 on success); matched events are delivered on a daemon thread and delivery failures are logged only; deletion goes through `DELETE /api/webhooks/<id>` | LLM / operator |
| `/api/settings` | GET / PUT | public settings | frontend |
| `/api/plugins` | GET | plugin discovery + read-only config projection: walks `plugins/` (validity per plugin — manifest object / `name` == dir name / `config` an object — a bad plugin lands in `skipped[]` with a reason, never a 500), the `enabled` flag mirrors `plugins/enabled.json` (unusable manifest ⇒ all false), sorted by directory name; always read-only, never writes (§12.7) | frontend (SettingsView plugin section) |
| `/api/plugins/<name>/config` | PUT | write back one plugin's `config` section: `{"config": {…}}` body, validation gates (full gate table in §12.7 — name whitelist, body shape, existence, unknown keys, value-type family, composite read-only; all rejections ride the existing 422 channel), lock-guarded fresh read + merge + `mkstemp`/`os.replace` atomic write, only the `config` section is touched (`name`/`depends`/`start` and unknown top-level fields preserved) | frontend (SettingsView plugin card save) |
| `/api/plugins/<name>/enabled` | PUT | enable/disable write channel (PLUGIN-UI): `{"enabled": true\|false}` body (strict boolean — int/`"true"`/null/missing are 422), name whitelist + existence gates, lock-guarded fresh read of `enabled.json` + dedupe/append-or-remove + `mkstemp`/`os.replace` atomic write; the success response carries the full post-write projection `{ok, name, enabled, plugins, skipped, note}` so the UI needs no second GET; only `enabled.json` is ever written — `plugin.json` bytes are untouched, so disabling never loses saved config; process start/stop still takes effect after a container restart (no runtime hot switch, §12.3) | frontend (SettingsView plugin card enable/disable) |
| `/api/compose/generate` | POST | generate worker compose | frontend |
| `/api/upload` | POST | upload one file to the shared volume (base64 JSON body `{"name", "data"}`, data-URL prefix or bare base64; ≤20 MB per file; the name is sanitised to `[A-Za-z0-9_.-]` and the stored file is `<ts>_<token>_<name>` under `MW_UPLOAD_DIR` (default `/share_workspace/uploads`), so a worker container mounting that same volume can read it by absolute path); answers `{ok, path (absolute), name, bytes}`; over-limit / missing-data / bad-base64 are `422` with a fixed message (no exception echo) — issue #211 (the Team Work dialog attaches files this way and appends the absolute paths to the queued task detail, see §11.2) | frontend (chat attachments; the Team Work dialog) |
| `/api/attachments/image` | POST | server-side image compression for chat attachments (base64 in, compressed data URL + metadata out; long edge 2048 / JPEG q82 / ≤2 MB target, `413` when still too large — never falls back to the raw image; `503 pillow_unavailable` when Pillow is missing — issue #159) | frontend |
| `/api/gwconfig` | GET | gateway config | frontend |
| `/api/lang` | GET | deployment language (see §10) | frontend |
| `/api/audio/voice-status` | GET | voice-input capability probe for the Team Work dialog: two-stage short-circuit check of the external ASR upstream (`GET {base}/models`, 2 s timeout) and whether the configured model is in the returned model list; the upstream base/model come from the three-tier chain — settings page `asr_base_url`/`asr_model` (live read, no cache) > env `MW_ASR_BASE_URL`/`MW_ASR_MODEL` > built-in default (issue ASR-SET); answers `{ok, available, reason, checked_at}` where `reason` is `ok` / `asr_unreachable` / `asr_model_missing`; the result is cached in-process for 30 s and `?force=1` bypasses the cache (the frontend re-probes on demand; saving an `asr_*` key on the settings page clears the cache so a new upstream shows up immediately); no real transcription is performed, so a wrong model id only surfaces later as a `503` on the transcribe endpoint — issue #232 | frontend (the Team Work dialog's [Text / Voice] gate) |
| `/api/audio/transcribe` | POST | speech-to-text proxy: the browser never talks to the ASR directly, it posts a base64 WAV data URL (`{"data_url": "data:audio/wav;base64,…"}`) and the console forwards it to the upstream ASR as `multipart/form-data` (`file=audio.wav` + `model=<configured model>` — base/model/key resolved per call through the three-tier chain: settings page `asr_*` > env `MW_ASR_*` > built-in default, issue ASR-SET); only WAV (PCM RIFF/WAVE) is accepted (the local magic-number pre-check rejects anything else with `400 not_wav`), the decoded audio is capped at 8 MB and the request rides the global 64 MB body gate; answers `200 {ok, text}` on success, `200 {ok, text: ""}` for an empty transcript (silence is a normal answer, not an error), `400 bad_payload` / `400 not_wav` for an illegal body, `413 audio_too_large`, `503 asr_unreachable` when the upstream cannot be reached, `502 asr_error` on an upstream non-200 — issue #232 | frontend (the Team Work dialog's voice mode) |
| `/api/w/<path>` | GET/PUT/POST | passthrough to worker gateway | frontend |
| `/api/pixel/status` | GET | pixel-office availability (`enabled` from the settings/env switch, `running` from the proxy probe) — the frontend decides whether to show the pixel tab and whether the `/pixel` iframe proxy is usable | frontend |
| `/api/webui/status` | GET | webui same-origin proxy availability (`enabled` from the `webui_proxy_enabled` settings key > env `WEBUI_PROXY_ENABLED` > auto-detect), so the frontend entry auto-points at `/webui/`; deliberately kept out of `SETTINGS_DEFAULTS` — a read-only probe that must not be pinned from the settings page — issue #196 | frontend |
| `/webui` (+ `/webui/<path>`) | GET/POST/PUT/PATCH/DELETE | same-origin reverse proxy to the container-internal hermes-webui (prefix stripped; 302 never followed; a `3xx` `Location` whose `next=` is exactly the root (`/` or `%2F`) is rewritten to `next=/webui/` so a login round-trip lands back under the proxy — issue #199; SSE passed through line by line; enabled by the `webui_proxy_enabled` settings key > env `WEBUI_PROXY_ENABLED` > auto-detect of `/webui/start.sh`; answers `404 webui proxy disabled` when off) — issue #131 option B | user's browser |
| `/api/sessions/<sid>/messages` | GET | proxy to the gateway session transcript; with `want`/`before` the console serves a windowed page itself (tail-anchored, cursor `o:<n>`), without those parameters it stays a plain passthrough (the rollback switch) | frontend |
| `/api/cron/jobs` | GET | list cron jobs plus ticker liveness; the data plane is a JSON bridge to a venv subprocess (the console interpreter cannot import `cron.*`), and `state` is the derived `effective_job_state` | frontend |
| `/api/cron/jobs/<id>/runs` | GET | recent executions of one job (`?limit=`, clamped to 1..10, default 3) | frontend |
| `/api/cron/jobs/<id>/pause` | POST | pause one job (action whitelist; 404 when the job is gone, 409 on a state conflict) | frontend |
| `/api/cron/jobs/<id>/resume` | POST | resume one paused job (action whitelist; 404 when the job is gone, 409 on a state conflict) | frontend |
| `/api/cron/jobs/<id>/trigger` | POST | queue one job for the next scheduler tick (action whitelist; next-tick semantics, not a forced fire; 409 on a terminal job) | frontend |
| `/api/schedule/tasks` | GET / POST | list the schedule queue (GET), pre-ordered server-side in **four bands** (running first, then `pending`, then `paused` — `hold` rows share the `paused` band server-side, issue #210; `mw/schedule.py` is unchanged on this axis), then finished+cancelled — issue #197 split `paused` into its own group; the **frontend** renders the queue as **five groups** (running → hold → pending → paused → done+cancelled): `hold` is an independent group rendered directly above the pending group, not a member of the paused band — issue #214 (UX-V OQ-V-2), §4.5), each group ordered `added_at ASC` with the terminal group ordered by completion moment `finished_at DESC` (§4.5), plus `next_task_id` (the head of the pending queue — **not** the countdown holder, which `/api/schedule/state` exposes as `countdown.next_task_id`; the two differ after a resume, §4.5) — the only schedule read surface that carries the whole list; and queue one schedule task (POST, 201): `detail` is required (400), `priority` must be one of `urgent`/`high`/`normal`/`low` (400), the title is derived from the first non-empty line of `detail`, and the write triggers an immediate re-evaluation of the engine — issue #164 | frontend |
| `/api/schedule/state` | GET | the schedule engine snapshot: the persisted `auto_execute` switch, the countdown block (`active` / `ends_at` / `remaining_s` / `total_s` / `next_task_id` / `next_task_title`, `null` when no countdown is running; `total_s` = the full countdown length, the progress-bar denominator added in dashboard-ui-20261105 R5; since issue #197 `next_task_id` is the countdown **holder** per §4.5, not necessarily the head of the queue), the `busy_reason` (`inbox_running` / `active_run` / `gateway_busy` / `gateway_probe_unavailable` / `parallel_limit` / `null`; `inbox_running` means an inbox task is in `running` state — issue #206; `parallel_limit` means the slot budget is full, `slots_used` ≥ `slots_max`, and occurs only when `max_parallel_runs` > 1 — issue #272 C4), the slot counters `slots_used` / `slots_max` (`slots_max` = the effective `max_parallel_runs` budget; `slots_used` = max(ACTIVE runs, running inbox rows) — the two stages of one task occupy one slot, never summed; consumed by the ScheduleView top bar as the persistent slots chip and interpolated into the `parallel_limit` busy hint since the console-multi-parallel-3bugs fix) and the `running_task_id` — issue #164; the `gateway_busy` reason covers both a busy gateway and a gateway reporting active agents, and the probe-unavailable case is kept distinct (issue #181) | frontend |
| `/api/schedule/settings` | POST | persist the `auto_execute` switch; turning it **off** cancels the running countdown (the ticker drops it within its next tick, because the trigger condition no longer holds); turning it **on** again explicitly zeroes the countdown and starts a **full** five-minute countdown — it does not resume the remaining time of the previous one — issue #164 | frontend |
| `/api/schedule/tasks/<id>/update` | POST | edit a queued task; only a `paused` task may be edited (409 otherwise) and the row stays `paused` after the edit; `detail` (400 when blank) and `priority` (400 when invalid) are validated — issue #164 | frontend |
| `/api/schedule/tasks/<id>/pause` | POST | `pending -> paused`; a task that does not exist is a 404, an illegal transition is a 409 — issue #164 | frontend |
| `/api/schedule/tasks/<id>/resume` | POST | `paused -> pending` and re-arms the countdown; 404 when the task is gone, 409 on a state conflict — issue #164 | frontend |
| `/api/schedule/tasks/<id>/cancel` | POST | `pending`/`paused`/`running -> cancelled`; 404 when the task is gone, 409 on a state conflict — issue #164. **Widened in issue #234**: the store guard now also accepts `running`, so an operator can cancel a `running` inbox task that has no `run_id` (the deadlock shape: main was interrupted before the run row was created, and such a row blocks the `inbox_running` busy criterion forever); the service layer answers `409` with `schedule.err_run_busy` when the `running` row is linked to an **ACTIVE** Team Work run — that run must be closed or held on the board first, so a task-side cancel never bypasses the run lifecycle; a `running` row whose run row is missing or no longer `ACTIVE` is cancellable (the observation layer converges it to `done` in the same direction). The frontend shows a dedicated `409` toast on this path | frontend |
| `/api/schedule/tasks/<id>/delete` | POST | permanently delete a task; **only** a `cancelled` task may be deleted (409 otherwise, 404 when the task is gone) — issue #164 | frontend |
| `/api/schedule/run-now` | POST | run the countdown holder right now instead of waiting for the countdown (§4.5; issue #197: the holder, not the head of the queue); the server re-checks every condition inside the fire lock (auto-execute off / an in-progress inbox task (issue #206) / an active Team Work run / a busy gateway / an unreachable gateway / no active countdown / no pending task — each a 409 with its own reason) so the button cannot double-fire against the ticker — issue #164; the no-pending case carries its own message instead of a generic "operation not allowed" one (issue #179) | frontend |
| `/api/model/options` | GET | **worker gateway endpoint — not a native console route** (the console never serves this path; it only calls it as a client): returns the worker's real effective model/provider (the worker config.yaml `model.default` — `/v1/models` only echoes the request alias) — issue #236 | console `api_worker_detail` (`mw/console.py:2565`) / frontend worker detail modal (via the `/api/w/<path>` passthrough) |
| `/health` | GET | health check | monitoring |
| `/` | GET | serve React UI | user's browser |

---

## 12. Plugin system (plugins/)

A plugin is a self-contained unit that can be started independently at
platform boot, and whose failure to start must never drag
the platform down. Three things and only three things follow from that: a
**directory** (the carrier), **two JSON files** (self-description +
activation switch), and **one loader** (the starter). Beyond those
there is deliberately no registry, no database, no index, no SDK, no
plugin sandbox — the manifest file *is* the registry, the start script
*is* the lifecycle, and the only contract between a plugin and the
platform is the directory structure plus two env vars (§12.4).

The reference plugin is **notify** (main's message notification
plugin), migrated wholesale out of the platform package (`mw/notify/`
→ `plugins/notify/`, git mv preserving history) so that deleting
`plugins/notify/` leaves zero notify implementation anywhere in the
platform code tree. Its config resolution is
`plugin.json config > env (NOTIFY_*) > built-in defaults`, re-read
every tick.

### 12.1 Directory layout

`plugins/` lives at the **repo root** (inside the container:
`/opt/mwroot/plugins`, with `PYTHONPATH=/opt/mwroot`):

```
repo/
├── mw/                    # platform code (the loader is mw/plugins.py)
├── deploy/
└── plugins/               # the only home for plugins
    ├── enabled.json       # activation manifest (enabled list only)
    └── notify/            # one plugin = one directory
        ├── plugin.json    # plugin self-description
        ├── start.sh       # default start script
        ├── __init__.py    # ┐
        ├── __main__.py    # │
        ├── runner.py      # │ self-contained plugin implementation
        └── …              # ┘
```

### 12.2 plugin.json — plugin self-description

One `plugin.json` per plugin directory, **JSON only** (the whole repo
is stdlib-first; no YAML/TOML for plugin manifests). Minimum field
set — exactly four, no fifth:

```json
{
  "name": "notify",
  "config": {
    "scan_interval_seconds": 60,
    "confidence_threshold": 0.6,
    "llm_model": "",
    "batch_limit": 20
  },
  "depends": [],
  "start": "start.sh"
}
```

| Field | Type | Required | Semantics |
|---|---|---|---|
| `name` | string | yes | Plugin name, **must equal the directory name** (the directory name is the plugin's only identity; mismatch → loader skips + logs) |
| `config` | object | optional (treated as `{}`) | The plugin's own config keys and defaults. **The loader neither parses nor validates the contents** — it is handed to the plugin verbatim (the platform does not understand plugin config semantics) |
| `depends` | string[] | optional (treated as `[]`) | Names (directory names) of other plugins this one depends on; if a dependency did not start successfully → this plugin is skipped + logged |
| `start` | string | yes | Default start script, path relative to the plugin directory. The loader runs it as `sh <script>` (cwd = plugin directory); the executable bit is not required |

Authoring discipline: all four fields should be written. The loader
hard-skips on a missing/broken `name` or `start` (or broken JSON),
and is tolerant of missing `config`/`depends` (defaults apply) — the
tolerant direction is always "do not start this plugin"; the platform
is never hurt. Unknown fields are ignored (forward compatible).

### 12.3 enabled.json — activation manifest

`plugins/enabled.json` records **only the list of enabled plugins and
nothing else**:

```json
["notify"]
```

- A JSON array of strings; elements = plugin directory names; array
  order = start order.
- Missing file / broken JSON / non-array ⇒ treated as an empty list,
  one warning logged, zero plugins started, platform boots normally
  (the outermost fallback layer).
- Plugin directories not in the manifest: the loader never looks at
  them (scanning is driven by the manifest, not by the directory
  listing; a directory existing but not enabled ≠ enabled).
- Enabling/disabling a plugin = edit this file + restart the platform
  container. There is **no runtime hot switch** (a file watcher +
  state machine would be the single largest entity this design could
  add; it is cut on purpose). Since PLUGIN-UI (2026-12-12) the console
  settings page also writes this file through
  `PUT /api/plugins/<name>/enabled` (atomic, lock-guarded — same
  manifest + restart semantics; the UI action only changes the
  manifest, process start/stop still needs the restart).
- Shipped initial content: `[]` (empty list) — preserving the "notify
  off by default" semantics (outbound calls cost money; default-on
  would be a behaviour change).

### 12.4 The loader — mw/plugins.py

`deploy/main_entry.sh` calls the loader **once** per container
lifecycle, after env export and dependency probing and before the
watchdogs:

```sh
# plugins loader: scan plugins/ per enabled.json and start each
# enabled plugin's default start script; any per-plugin problem is
# skipped + logged only, never blocks platform startup.
python3 -m mw.plugins || echo "[entry] plugins loader failed (non-fatal)" >&2
```

Why in the entry script and not inside the console process: the
console has a 5 s watchdog restart loop — a loader inside it would be
re-executed repeatedly → duplicate plugin spawns → lock/pidfile
anti-reentry machinery (a new entity). The entry script runs once per
container lifecycle, so the loader is a one-shot
"scan → start → exit" process with no reentrancy problem by
construction.

- **Path resolution**: plugin root = env `MW_PLUGINS_DIR` >
  `<repo_root>/plugins` (single source of truth — the console's
  config API imports `mw/plugins.py::plugins_root()` rather than
  building a second path logic). The env override is the injection
  point for isolated tests.
- **Start sequence** (the pseudo-code is the spec): resolve the
  manifest; for each name in order — skip duplicates; load
  `<name>/plugin.json` (missing dir / missing file / broken JSON all
  land here); require `name` == directory name and a non-empty
  `start`; skip + log if any dependency did not start; the start
  script must exist; spawn `sh <script>` with cwd = plugin directory,
  env extended with `PLUGIN_DIR=<plugin dir>` and `PYTHONPATH`
  prefixed with the plugins root, stdout/stderr appended to
  `${MW_HOME}/logs/plugins/<name>.log`, `start_new_session=True`
  (detached from the loader's lifecycle, non-blocking); log one
  `started`/`skip <reason>` line per plugin and a summary.
- **Dependency semantics**: single pass in manifest order — a
  dependency must be listed before its dependents; unmet dependency →
  skip. No topological sort, no version resolution: at "a handful of
  plugins" scale, order convention + skip-with-log is complete (the
  only necessary semantics of a dependency is "the depended-upon
  starts first", which one pass satisfies).
- **Fallback = one uniform mechanism** (no per-plugin special
  cases): one `try/except` per plugin whose handler only logs and
  continues; coverage includes missing directory, missing/broken
  `plugin.json`, bad fields, name mismatch, missing start script,
  unmet dependency, spawn failure (`OSError`), and an unopenable log
  file (degrades to DEVNULL + one warning). Four layers of
  degradation stack in the same direction — manifest level (broken
  manifest → zero plugins), plugin level (skip), loader level
  (outermost except → always `return 0`), entry level (`|| echo`) —
  so **platform startup is never affected by plugins**. No retries,
  no auto-restart.
- **Runtime crashes**: the loader does not supervise plugins (no
  watchdog). In-process resilience is the plugin's own responsibility
  (notify already has an internal 5 s business restart loop);
  process-level death stays as a traceback in
  `${MW_HOME}/logs/plugins/<name>.log`, and recovery means restarting
  the container. This is an explicit trade-off, not an omission.

### 12.5 Logging

- Loader decision flow: stdout/stderr → container log (`docker
  logs`), one `started`/`skip` + reason line per plugin.
- Plugin process output: `${MW_HOME}/logs/plugins/<name>.log`
  (append; directory created if missing; creation failure degrades to
  DEVNULL + one loader warning). No rotation in v1 (notify's own
  business logs have their own RotatingFileHandler).
- A plugin's internal log locations are its own business (notify:
  `${MW_HOME}/logs/notify-plugin*.log`).

### 12.6 Adding, removing, disabling, tuning plugins

- **Add**: create `plugins/<name>/` (`plugin.json` + `start.sh`) →
  add the name to `enabled.json` (or click **[Enable]** on the
  console plugin card — PLUGIN-UI, see below) → restart the
  container. Zero platform code changes.
- **Remove**: `rm -rf plugins/<name>/` (optionally remove the name from
  `enabled.json` — leaving it is harmless: the loader skips + logs a
  missing directory) → restart. Platform unaffected.
- **Disable**: remove the name from `enabled.json` → restart. The
  console settings page's plugin section also offers an enable/disable
  action per plugin card (PLUGIN-UI): it writes the same
  `enabled.json` atomically (lock-guarded fresh read +
  `mkstemp`/`os.replace`), and the response carries the full
  post-write projection so the UI updates in place; process
  start/stop still requires a restart (no runtime hot switch).
- **Broken plugin**: any flavour of bad (JSON syntax error / script that
  always crashes / missing dependency) → isolated at startup, platform
  boots normally.
- **Tune config keys**: the console settings page's dynamic plugin
  section (saves write back to `plugin.json`), or edit
  `plugins/<name>/plugin.json` directly — the two entries are
  equivalent, one file is the source of truth. The config editing
  area of a plugin card is only rendered for **enabled** plugins
  (data-driven show/hide — a disabled card shows a read-only note
  instead; saved config values are never lost, disabling only writes
  `enabled.json`). Adding/removing
  plugins themselves stays a manual directory operation (there is no
  management UI).

### 12.7 Dynamic plugin configuration surface (console)

The web console shows each plugin's config keys **dynamically**:
plugins are discovered from `plugins/` + `enabled.json`, the `config`
section of each `plugin.json` is rendered into a settings section
(control types inferred from the JSON value type), and saving writes
back to `plugin.json`.

**Decoupling red line (the highest constraint of this section)**: no
platform code knows any concrete plugin key — zero hard-coded plugin
names or config keys in the console/frontend code. The platform only
recognises **JSON value-type families** (bool/int/float/str/composite)
and the **four-field `plugin.json` contract**; it recognises zero
config semantics. Value-range clamping stays with the plugin itself
(the loader's "does not parse `config` contents" rule is unchanged;
the config surface adds only JSON value-type validation and an
existing-keys whitelist — no semantics, no ranges).

**`GET /api/plugins`** — discovery + read-only projection (always
read-only, never writes): for every subdirectory, per-plugin
try/except absorbs any single bad plugin into `skipped[]`
(`{name, reason}`), so one bad plugin never sinks the list.
Validity here is **config-file level** (manifest is an object /
`name` == directory name / `config` is an object or absent) — it
deliberately does not mirror the loader's start-level checks (start
script existence, dependencies started): this surface means "config
is tunable", not "is running". A plugin with a missing start script
can still have its config pre-set; the `enabled` flag honestly
reflects `enabled.json` and never fakes runtime state. Plugins are
sorted by directory name (deterministic; the manifest order is a
start-order semantic, not a UI semantic). An unusable `enabled.json`
⇒ every plugin reports `enabled: false` (consistent with the loader's
"broken manifest → zero plugins" semantics), reported as no separate
error. Response shape:
`{"plugins": [{"name", "enabled", "config"}], "skipped": [{"name", "reason"}], "note"}`.

**`PUT /api/plugins/<name>/config`** — write-back with validation
gates. Request body: `{"config": {<key>: <value>, …}}` (a wrapped
section, not flat — `plugin.json`'s top level also carries
`name`/`depends`/`start`, so the explicit `config` wrapper removes
ambiguity). Response 200:
`{"ok": true, "plugin": <name>, "config": <the written config section>}`.

All rejections are `ValueError` → the existing 422 channel (no new
error machinery). Gate table (as implemented):

| # | Gate | Rejects when | Note |
|---|---|---|---|
| 1 | name whitelist | name does not match `^[A-Za-z0-9_.\-]+$` or is `.`/`..` | path-traversal defence, first and always |
| 3 | body shape | payload not an object / `config` section missing or not an object | **implemented ahead of gate 2 on purpose**: a malformed request body is rejected before touching disk / entering the critical section |
| 2 | existence | plugins dir missing / `<name>/` dir missing / `plugin.json` missing, broken, or name-mismatched | checked inside the lock, against fresh disk state |
| 4 | unknown keys | any submitted key not in the **current file's** `config` section (whitelist = existing keys; adding a key via the UI is not supported — a new config key = hand-editing `plugin.json`) | unknown-key gate precedes the type gate (same discipline as the settings type gate) |
| 5 | value-type family | see the table below | expected type is anchored to the **current file value's** JSON type — `plugin.json` is the schema; the platform keeps no separate schema file |
| 6 | read-only values | current value is object/array/null (composite values render no edit control; the backend rejects them too = defence in depth) | |

Because gate 3 runs before gate 2, the gate *numbers* are not the
runtime order; the only observable difference is in the **compound
failure** case (plugin missing/broken **and** body also malformed):
the answer is the body-shape message rather than the existence
message. Both ride the same 422 channel, there is no write-side
difference, and gate 1's path-traversal defence still runs first —
no security impact. This is a deliberate design choice recorded here
so the order is not "corrected" back by mistake.

Type-family gate:

| Current value type | Accepts | Stored as | Note |
|---|---|---|---|
| bool | bool only | bool | int 1/0 rejected (bool checked first) |
| int | int only (not bool) | int | float 2.5 and string "60" rejected — type pollution is rejected at the entry |
| float | int or float (not bool) | **float** (an int submission is coerced to float) | deliberate widening: a 0.6 key accepts 1 ⇒ stores 1.0, the file's type stays stable |
| str | str only | str | empty string is legal |
| object/array/null | rejected | — | gate 6 |

**Write-back protocol** (concurrency/atomicity, mirroring the
settings-save fix): under a module-level singleton lock — re-read
`plugin.json` **inside the lock** (a hand edit that happened before
the save is merged, not lost), run gates 4/5/6 against the fresh
config (not against the copy served by GET), merge only the
`config` section (`name`/`depends`/`start` and any unknown top-level
fields are preserved verbatim — forward compatible), then
`mkstemp` + `os.replace` in the plugin directory for an atomic
publish; on any exception the temp file is unlinked and the error
re-raised. Residual cross-process exposure: a host-side hand edit
concurrent with a console save is last-writer-wins — the same
exposure class as `settings.json` (the only runtime writer is the
console process; hand editing is an ops action), so no fcntl/etag
entity is introduced. No separate size gate — the existing global
body-size pre-read gate applies, and the closed key set (gate 4)
already confines writes to existing keys. No new auth entity — the
console's existing trust posture is unchanged; the defences are gate
1/2 (name whitelist + the directory must really exist under the
plugins root), config-section-only writes, and existing-keys-only
writes. Idempotent: replaying the same payload yields the same
result.

**Frontend — the SettingsView plugin section** (reuses the existing
structure; no new page/route/navigation entity): a "Plugin
Configuration" section after the platform settings groups. Loading
failures are isolated — one dim failure line in that section, the
platform settings area keeps working (the same isolation philosophy
as the loader). One card per plugin: title = plugin name (mono) +
enabled/disabled badge (from the GET `enabled` flag); one row per
config key reusing the existing row layout (for **enabled** plugins
only — PLUGIN-UI gates the config area by `enabled`; a disabled card
renders zero config rows + a read-only note and an [Enable] action
only, see **Frontend — enable/disable on the plugin card** below),
labels rendered as the
raw key name (plugin keys have no i18n entries — data, not copy).
Control type is inferred from the value's JS type, same families as
the backend gates: boolean → checkbox (submitted as `!!checked`);
integer (`Number.isInteger`, by **value**, never by key name) → text
input (`parseInt`, NaN → inline error); float → text input
(`Number`, !isFinite → inline error); string → text input (any
string legal); object/array/null → read-only dim text
(`JSON.stringify`), never submitted. Each **enabled** card has its
own save button (platform settings and plugin configs are two
independent resources — `settings.json` vs `plugins/<name>/plugin.json`
— and independent submits avoid cross-resource partial-failure
ambiguity; a **disabled** card has no save button at all — PLUGIN-UI
gates the config area by `enabled`, see **Frontend — enable/disable
on the plugin card** below);
the sticky bottom save bar keeps owning platform settings only.
Empty config ⇒ one "no config keys" dim line; empty plugin list ⇒
"no plugins found"; non-empty `skipped` ⇒ one dim "skipped:
name (reason)" line. All new UI strings live in the
`settings.plugins.*` i18n subtree (20 keys as of PLUGIN-UI — the
original 12 + 8 enable/disable keys; en + zh-cn in sync);
plugin key names / values / reasons never pass through i18n.

**`PUT /api/plugins/<name>/enabled`** — enable/disable write channel
(PLUGIN-UI, 2026-12-12). Request body: `{"enabled": true|false}`
(**strict boolean** — int 1/0, `"true"`, null, missing are all 422;
bool is an int subclass, so `isinstance(v, bool)` is checked
explicitly). Response 200:
`{"ok": true, "name": <name>, "enabled": <bool>, "plugins": [...],
"skipped": [...], "note": "..."}` — the **full post-write
projection** (re-projected via the GET surface), so the UI calibrates
from the response alone with no second GET. Gates (all `ValueError` →
the existing 422 channel): 1 name whitelist (same regex + reserved
names as the config write), 2 body shape (strict boolean), 3
existence + sanity (directory present + `plugin.json` readable,
lock-internal fresh check — a junk directory never lands on the
manifest). Write protocol: under the same `_PLUGIN_CFG_LOCK`
critical section as the config write, fresh-read `enabled.json`
(missing / broken JSON / non-array ⇒ treated as `[]` and rebuilt —
same semantics as the loader and the GET projection), filter
non-string entries, dedupe preserving order, then **append at the
tail** when enabling (idempotent — already-enabled is a no-op) or
**remove all occurrences** when disabling, then `mkstemp` +
`os.replace` atomic publish (temp-file failure ⇒ unlink + re-raise ⇒
the outer 500 `internal_error` channel, no echo). Only
`enabled.json` is ever written — `plugin.json` bytes are untouched
(guard test G16 asserts byte-identity), so disabling never loses
saved config; re-enabling shows the saved values again. The platform
does **not** interpret `depends` (zero semantic recognition — the
red line): enabling appends at the tail; if a dependency is not yet
enabled, the loader skips + logs on the next start (existing
degradation). Process start/stop takes effect after a container
restart — no runtime hot switch (§12.3). Concurrency: last-writer-
wins under the lock (the manifest is a set; no etag entity, same
posture as `settings.json`).

**Frontend — enable/disable on the plugin card** (PLUGIN-UI): each
card's action area now renders `[Disable]` (ghost, outlined) +
`[Save]` for enabled plugins, or `[Enable]` (primary) for disabled
ones; while a toggle request is in flight both actions disable and
the target button shows the existing `.spin` spinner. Success ⇒ the
card recalibrates from the response projection (badge flips, config
area shows/hides instantly per the new `enabled` value — a disabled
card renders **zero** config rows, removed from the DOM, plus a
read-only note) and an inline confirmation line appears (✓ Enabled /
✓ Disabled · takes effect after service restart — the `_a` i18n
group; a `_b` group without the restart clause is also shipped for
a future hot-switch decision, currently unreferenced). Failure ⇒ no
state change (the badge keeps its value — no false success), an
inline error line appears next to the action, retryable. The
confirmation line persists until the next action or reload (no
toast timer). The plugin-section shell (title / hint / load-failed /
empty / list / skipped) is unchanged.

**When a save takes effect is decided by the plugin itself**: notify
re-reads its config every tick ⇒ the next scan cycle picks changes up
hot, no restart; a plugin that only reads config at startup ⇒ needs
a container restart. The UI hint is the generic "when a change takes
effect is up to the plugin itself" — the platform makes no
effectiveness promise for any plugin (zero semantic recognition).
The platform does not validate value ranges (out-of-range thresholds
are clamped on the plugin's read side — the notify precedent), and
the UI never shows a plugin's private ranges.

**Explicitly not built** (entity additions considered and rejected):
enable/disable management UI/API **is built** (PLUGIN-UI, 2026-12-12:
`PUT /api/plugins/<name>/enabled` writes `enabled.json` atomically —
gates + lock + `mkstemp`/`os.replace`, full post-write projection in
the response; the settings page renders enable/disable buttons per
plugin card); activation semantics are unchanged (manifest + restart
for process start/stop — no runtime hot switch); no add/remove/rename
plugin UI (directory
operations *are* the management; a delete API surface would be a
dangerous entity); no adding config keys via the UI (new keys are
written by the plugin author into `plugin.json`; the platform does
not invent schemas); no composite-value edit controls (a JSON
editor is a big entity at handful-of-plugins scale); no config
history/version/rollback UI (`plugin.json` lives in the git
worktree — git is the history); no etag/If-Match optimistic locking;
no auth (existing console trust posture); no hot-reload push/SSE (the
save response already carries the new config section and the
frontend updates in place).

### 12.8 Deployment mounts — the plugins tree is writable (rw)

The config surface writes back to `plugin.json`, and the console
process runs inside the main container, so the plugins mount **must
be writable** — the earlier read-only premise ("plugins never write
to their own directory") is superseded:

- `deploy/main.compose.yaml`: `./plugins:/opt/mwroot/plugins`
  **without** `:ro` (rw). Precedent: the `./data/mw_data` bind mount
  (also no `:ro`) — no new trust posture or uid semantics.
- `deploy/k3s/manifests/03-main-deployment.yaml`: the plugins volume
  mount keeps `subPath: plugins` but drops `readOnly`. **Empirical
  correction**: dropping the mount-level `readOnly` alone is *not*
  enough — `pvc-code`'s `accessModes: ReadOnlyMany` makes kubelet
  force read-only at the **volume** level, so the PV and PVC
  `accessModes` must both change to `ReadWriteOnce`
  (`01-persistent-volumes.yaml`). RWO holds under single-node
  hostPath deployment semantics (every other PVC in the file is RWO);
  the worker template does not mount the code volume at all.
- Worker containers do **not** mount `plugins` (unchanged).
- Acknowledged side effect: a console config save produces an
  uncommitted diff in the host repo worktree (config values are user
  data; writing them back to the source of truth is the point). Git
  hygiene is ops' business; the platform does not manage it.
- `tests/test_plugin_deploy_mounts.py` pins all of the above (rw
  assertions + the RWO accessModes guard + the worker-does-not-mount
  guard), so a regression back to read-only fails the suite.

---

> **i18n note (v1.0)**: Platform runtime bilingual support is selected at
> install time via `LANG` -> `MW_LANG` (§10). The SOUL templates live at
> `docs/main-soul.en.md` / `docs/main-soul.zh-cn.md`.
