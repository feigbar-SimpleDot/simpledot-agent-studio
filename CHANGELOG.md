# Changelog

Release-policy note: this file records merged changes against `main`, newest
first. Prose is English per the repo root-doc convention (see
`tools/i18n_docs_sync.py` F1); commit subjects are quoted verbatim in code
spans. Process/review/test notes live outside the repo under the task
workspace `docs/` and are referenced by card id, not duplicated here).

## Unreleased — Plugin settings closed loop + a dedicated Files browser TAB (2026-12-12): console enable/disable per plugin card, and a standalone Files tab

Range: one commit `f55c1e1` on `main` (subject: `feat(console): PLUGIN-UI s4 — 插件设置闭环 + 文件浏览器独立 TAB`) — 20 files changed, +1009/−185 — plus this s8 documentation close (this entry + the s7 doc-audit DA-1..DA-4 fixes). The requirements of record are `docs/REQ-PLUGIN-UI.md` + `docs/AC-PLUGIN-UI.md` in the task workspace (card s1), the interaction spec `docs/INTERACTION-PLUGIN-UI.md` (s2), and the design of record `docs/ARCH-PLUGIN-UI.md` (s3, rulings A-01..A-12); the delivery ran through an implementation card (s4), a code review (s5, verdict PASS), a test round (s6, verdict conditional pass), a documentation audit (s7, changes requested — its four findings are fixed by this close) and this close (s8). This entry is the release-facing summary.

### Added

- **An enable/disable write channel — `PUT /api/plugins/<name>/enabled` (R1)** — three gates in order (name whitelist → strict boolean `enabled` → plugin existence; int / `"true"` / null / missing all ride the existing 422 channel via three new i18n keys `console.err.plugin_name_invalid` / `console.err.plugin_enabled_bool` / `console.err.plugin_unreadable`), then a lock-guarded fresh read of `enabled.json` with dedupe/order-preserving semantics — enable appends at the tail, disable removes every occurrence — published with `mkstemp`/`os.replace` atomic write. The success response carries the full post-write projection `{ok, name, enabled, plugins, skipped, note}`, so the UI calibrates in place with **zero second GETs** (network-count guarded, W3). Only `enabled.json` is ever written; `plugin.json` bytes are untouched (byte-identity guarded, W5/G16), so disabling never loses saved config.
- **Per-plugin-card enable/disable UI (R1)** — each card's action area renders `[Disable]` (ghost) + `[Save]` for enabled plugins, or `[Enable]` (primary) for disabled ones; while a toggle is in flight both actions disable and the target shows the existing spinner. Success recalibrates the card from the response projection (badge flips, config area shows/hides instantly); failure never fakes success — the badge keeps its value and an inline error line appears, retryable. **The config editing area is rendered only for enabled plugins** (data-driven by the `enabled` value, zero plugin-name special-casing): a disabled card shows zero config rows + a read-only note + the `[Enable]` action only.
- **A standalone Files browser TAB (R2)** — a new `files` nav entry directly after `chat`; `FilesView.jsx` is a thin container composing the existing `FileTree` / `FilePreview` / `ActionBar` / `DeleteConfirmDialog` (zero duplicated file logic, zero behaviour change to the chat drawer path). Project selection is a native `<select>` with `filesTab.project` localStorage memory (validated on load, auto-fallback when the remembered or selected project disappears); desktop renders tree + preview side by side, mobile switches tree/preview exclusively via pure CSS. Workspace loading goes through a new strict `workspacesStrict` API wrapper — fail-faithful three-state (load failure shows an error line + retry, never a fake empty list).

### Changed

- **i18n** — ui leaf keys 934 → 951 (+17: `nav.files` + 8 `settings.plugins.*` enable/disable keys + 8 `files.*` keys, en/zh-cn symmetric); mw keys 235 → 238 (+3 error keys, both language tables symmetric); `console.note.plugins_get` copy updated in both languages to the console-operation semantics (enable/disable happens in the console settings page; plugin process start/stop still takes effect after a container restart).
- **Tracked bundle** — `ui/dist/index.html` rebuilt in the same commit as the source change (md5 `2e1ac1fd21a85340fe2561f1daae5a45`, `check_dist_sync` C1/C3/C4 green; C2 red is the pre-existing runtime-copy drift).

### Unchanged (invariants, guarded)

- Activation semantics: a plugin's process start/stop still takes effect only after a container restart — **no runtime hot switch** (the `_b` i18n group without the restart clause is shipped but unreferenced, reserved for a future hot-switch ruling). `enabled.json` remains the single source of truth; no migration.
- The chat entry's file drawer is behaviour-identical: `ChatView.jsx` diff = 0 bytes; `FileDrawer.jsx` diff = two `export` keywords only; `FileTree.jsx` diff = an optional `onError` prop only (the drawer passes none).

### Notes

- **Implementation deviations D1–D6** (transcribed verbatim from `docs/IMPL-NOTES-PLUGIN-UI.md` §3 in the task workspace): **D1** the guard literal `disabled={!cardDirty || cardSaving}` is preserved in code; the pending state is realised by folding `pcBusy` into the `cardSaving` local. **D2** the `files.*` keys land in a new top-level nested `files` object (13 view-level namespace precedents), deviating from the s2 flat-dot wording per ruling A-04. **D3** the `test_s4fix` B1b fixture flip `enabled:false→true` is an intentional adaptation forced by AC-B3 (ruling A-08); new test B4 guards the disabled-card behaviour. **D4** `console.py` takes a module-level `import tempfile` per the ARCH §3.2 pseudocode (the file's existing precedent is function-local imports). **D5** the FilesView preview back button is `md:hidden` + `setSelection(null)` per the s2 §5.2 spec. **D6** the G20 bad-payload fixture carries `# type: ignore[arg-type]` (intentionally non-dict inputs, not a defect).
- **Review / test disposition** — s5 review PASS (0 P0 / 0 P1 / 1 P2 / 1 P3): F-1 (FilesView missing a POSIX trailing newline, P3, non-blocking) is deferred to a lint round per main's ruling; F-2 (three reference drifts in the IMPL-NOTES workspace doc) was corrected by this close. s6 test verdict conditional pass: behaviour-level 29/29 AC PASS (real Chromium + API probes + on-disk verification), API-level 23/23 PASS, full pytest 1549 passed / 1 failed (the single failure being the pre-existing `test_issue109` G6 guard, independently reproduced at baseline `7771486`), `npm test` 42 `.mjs` suites green. The 66.1 live E2E is **not proven — environment limit** (worker containers have no host key and the live instance runs a pre-chain build; AC-F3 is capped, the re-run recipe is in `docs/TEST-REPORT-PLUGIN-UI.md` §6.3 of the task workspace).
- **Documentation-audit close (s7 → s8)** — the s7 audit verdict was changes-requested with four sync findings, all fixed by this close commit: **DA-1** an unescaped literal pipe in the new API-table row (`design.md` §11.7); **DA-2** unqualified "one row per config key" / "each card has its own save button" wording in `design.md` §12.7 and `docs/PLUGIN-DEV.md` §5.4 (now gated on `enabled`); **DA-3** the stale "12 keys" `settings.plugins.*` subtree count in `design.md` + `docs/PLUGIN-DEV.md` (now 20 = the original 12 + 8 enable/disable keys); **DA-4** the missing console-path mirror note in `docs/PLUGIN-DEV.md` §3 and the `design.md` §12.6 Add item. The audit's remaining items (OS-2 trailing newline, HR-1..HR-3) are dispositioned outside this chain per main's ruling.
- **Deployment** — this changes `mw/` and the tracked frontend bundle: `git pull` + `./deploy/install.sh` + container restart. A console enable/disable surfaces as an uncommitted diff in the host repo worktree (`enabled.json` is user data — git hygiene is ops' business).

## Unreleased — Plugin system (2026-12-11): a `plugins/` directory with a one-shot startup loader, notify migrated out of the platform package, and a dynamic console config surface

Range: six commits `20dd031` / `1a811f8` / `361e502` / `b46f804` / `6e0df3b` / `27f2498` on branch `plugin-arch-s2` — 48 files changed, +2180/−420. The design of record is `docs/PLUGIN-ARCH.md` in the task workspace (design card s1, r2 after the s2b dynamic-UI supplement); the delivery ran through an implementation card (s2), a deploy-mount supplement (s2), the dynamic-config UI cards (s2b design + s2c implementation), a code review (s3, verdict PASS), a test round (s4, verdict PASS), a narrow fix card (s4fix) and this documentation close (s5). This entry is the release-facing summary.

### Added

- **A `plugins/` directory at the repo root — one plugin, one self-contained directory** (`plugins/notify/` is the first: the whole `mw/notify/` package was git-mv'ed out of the platform, so deleting the plugin directory leaves zero notify implementation in the platform code tree). Each plugin carries a four-field `plugin.json` self-description (`name` — must equal the directory name; `config` — the plugin's own keys and defaults, which the platform never parses; `depends`; `start` — the default start script) and is activated solely through `plugins/enabled.json`, a plain JSON array of directory names (array order = start order). The shipped manifest is `[]` — notify stays off by default.
- **A one-shot plugins loader (`mw/plugins.py`)** — `deploy/main_entry.sh` runs `python3 -m mw.plugins` once per container lifecycle, before the watchdogs; it scans the manifest and spawns each enabled plugin's start script (`sh <script>`, cwd = plugin dir, `PLUGIN_DIR` + plugins-root `PYTHONPATH` injected, output appended to `${MW_HOME}/logs/plugins/<name>.log`, detached session). Fallback is one uniform mechanism: a per-plugin try/except that only logs and continues, stacked with manifest-level, loader-level and entry-level degradation — the loader **always exits 0**, so no plugin (missing dir, broken JSON, name mismatch, unmet dependency, spawn failure, …) can ever block platform startup. Plugin root = env `MW_PLUGINS_DIR` > `<repo_root>/plugins` (single source of truth, also imported by the console API).
- **A dynamic plugin configuration surface in the console** — `GET /api/plugins` discovers plugins from `plugins/` + `enabled.json` and projects each `plugin.json` config section read-only (a broken plugin lands in `skipped[]` with a reason, never a 500; the `enabled` flag mirrors the manifest); `PUT /api/plugins/<name>/config` writes a submitted `config` section back through validation gates (name whitelist → body shape → existence → unknown keys → JSON value-type family → composite-read-only; every rejection rides the existing 422 channel) with a lock-guarded fresh read + `mkstemp`/`os.replace` atomic publish that touches only the `config` section. The settings page gained a dynamic "Plugin Configuration" section (one card per plugin, control type inferred from the JSON value type, per-card save button, 12 new `settings.plugins.*` i18n keys, en + zh-cn). **Decoupling red line: the platform recognises zero plugin names or config keys** — only JSON value-type families and the four-field contract; value-range clamping stays on the plugin read side. The plugins mount became writable (compose without `:ro`; the k3s manifest drops the mount-level `readOnly` **and** flips `pvc-code` PV/PVC `accessModes` ReadOnlyMany→ReadWriteOnce — volume-level read-only would override the mount-level switch), pinned by `tests/test_plugin_deploy_mounts.py`.

### Changed (behaviour changes users must know — PLUGIN-ARCH §4.4)

- **The `notify_plugin_enabled` hot switch is gone.** Activation is now single-source: edit `plugins/enabled.json` + restart the container. There is no runtime on/off settings key any more; the four `notify_*` settings-page keys were removed from `SETTINGS_DEFAULTS` and the UI (stale `notify_*` keys left in an existing `settings.json` are no longer read by anything — harmless, no migration code).
- **The tuning entry changed.** The hard-coded "Message notification plugin" settings group is gone; tuning = the console's dynamic plugin section (saves write back to `plugins/notify/plugin.json`) or editing that file directly — the two entries are equivalent, one file is the source of truth. When a save takes effect is decided by the plugin itself (notify re-reads its config every tick ⇒ hot on the next scan cycle; a startup-only reader needs a container restart). Adding a *new* config key = hand-editing `plugin.json` — the UI only edits existing keys.
- **Process-level crash recovery changed.** The shell watchdog that used to restart `python3 -m mw.notify` every 5 s is gone; the loader does not supervise plugins. A plugin that dies at process level leaves its traceback in `${MW_HOME}/logs/plugins/<name>.log` and recovers only on a container restart (notify's internal 5 s business restart loop is untouched, so process-level death was already rare).
- **Unchanged:** the default-off state (`enabled.json` ships `[]`), and all runtime data (the `state.db` read-only scan, the `notify_state.json` cursor, the read-only ledger resolution).

### Fixed

- **s4fix (narrow authorisation, two named defects in the new plugin config UI)** — **F-A**: boolean config keys were silently skipped by the card save loop, so a checkbox flip never reached the PUT body while the toast claimed success; booleans are now submitted as `!!checked` (number/string paths byte-identical). **F-B**: `null` values leaked out of the composite read-only branch (`typeof null === 'object'` with a null guard excluding them) into an editable input whose keystrokes were dropped; `null` now renders as read-only dim text. Both fixes are +7/−3 lines in `SettingsView.jsx` with zero other logic change; the guard suite was upgraded from source-string assertions to behaviour-level tests (`ui/tests/test_s4fix_plugin_card_behavior.mjs`, 336 lines — esbuild-bundled real source + jsdom mount + fetch-level PUT-body assertions; the pre-fix arm reproduced 4 failures, post-fix 18/18 green), and the tracked bundle was rebuilt in the same commit.

### Notes

- **Verification** — test card s4 verdict PASS: loader 15/15, console API 26/26, a real-Chromium UI closed loop, and the deploy-mount pins, all against criteria 1–6; full-suite pytest walked 1540 passed / 2 failed → 1541 / 1 on re-run, the single residual failure being the pre-existing `test_issue109` asterisk-residue guard (its offender set at the s4 test tree b46f804 is baseline-identical; the delivered tree carries one additional citation-level offender line at `docs/fix-notes-s4fix.md:98` introduced by 27f2498 — G6 red state and full-suite counts unchanged; s6 doc-audit DA-2). `npm test` green; `check_dist_sync` C1/C3/C4 green (C2 red is pre-existing environment drift). Carried-over item: the live k3s rw probe of the plugins mount awaits main's close-out (the worker containers have no k3s environment).
- **Documentation close (s5)** — this entry plus `design.md` §12 "Plugin system (plugins/)" (the normative text), the §6 item 7 entry rewrite (loader-managed entry: gateway + reaper + console + one-shot loader, no per-plugin watchdog), the §11.2 settings-page bullet and the §11.7 endpoint-table rows for the two `/api/plugins` routes; `DEPLOY.md` §3 (the four notify settings-key rows replaced by the activation-manifest and config-tuning rows) and the §4 troubleshooting row (now loader-based); the F-4 POSIX trailing-newline fix on three delivered files as a separate commit. The design of record stays `docs/PLUGIN-ARCH.md` in the task workspace.
- **Deployment** — this changes the entry script, `mw/`, the k3s manifests and the tracked frontend bundle: `git pull` + `./deploy/install.sh` + container restart. After the restart, plugins start **only** if listed in `plugins/enabled.json`; a console config save surfaces as an uncommitted diff in the host repo worktree (config values are user data — git hygiene is ops' business).

## Unreleased — Console multi-parallel regression fixes (2026-12-10): the three UI regressions the parallel-runs chain exposed are closed — settings saves no longer 422, every active run's board card renders real steps, and the inbox shows the slot budget

Range: three fix commits `b305b02` / `8d2ad3b` / `3e4088e` on branch `fix/console-multi-parallel-3bugs` (12 files, +674/−148, all under `ui/`; `mw/` untouched) plus the s5 documentation close (this entry, `DEPLOY.md`, `design.md`, one comment-level test-header sync). The plan of record is `docs/bugfix/CONSOLE-BUGFIX-PLAN.md` in the task workspace (investigation card s1); the delivery ran through a fix card (red-first guards), a code review (verdict PASS, zero rejections) and a live test round on an isolated bypass instance (verdict PASS, GO). This entry is the release-facing summary.

### Fixed

- **Saving the settings page always failed with "must be an integer"** — `SettingsView.save()` ran `parseInt` only on keys ending in `_seconds`, so the parallel-runs key `max_parallel_runs` went out as the string `"2"` and the backend's strict int gate (issue #272-C3, reject-at-entry discipline) answered 422 for the **whole** PUT — every settings save failed, not just the parallel one. The save path now converts a declared set of integer keys (`INT_KEYS`) and float keys (`FLOAT_KEYS`, currently `notify_confidence_threshold`, whose default contract is float) before building the body; the backend gate stays strict (zero `mw/` changes). Guard: `ui/tests/test_issue_bugfix_settings_int.mjs` (5 assertions, red-first).
- **The second (and any further) parallel run's step list on the task board was a permanent skeleton** — `TasksBoardView` fetched run detail only for `actives[0]`; every other card rendered `detail=null` forever (three grey skeleton bars, "0 / 1" progress). All active runs now fetch detail per run into the existing `runDetail`/`runErr` maps, each card renders from its own map entry, and a failed detail degrades that single card to an error line + retry (the retry re-fetches only that run). The `closing` flag became a per-run map on the same pass, so ending the second run shows its own busy state (the old boolean only ever fed the first card — double-clicking could fire repeated close calls). Polling cost note: the 5 s poll now issues N `teamWorkGet` calls (N = active runs ≤ 8), the same cadence as the existing history-card expansion. Guard: `ui/tests/test_issue_bugfix_board_multidetail.mjs` (7 assertions, red-first).
- **The inbox gave no way to see why a third task was queuing** — the schedule engine was already correct (with the effective N=3 from settings, two running tasks left a free slot, so the third task legitimately entered the countdown), but the user could not set N=2 (previous bug) and the UI never showed the budget. The ScheduleView top bar now carries a persistent slots chip (`slots_used`/`slots_max` from the existing `/api/schedule/state` snapshot — zero new requests; warn colour when full, dim otherwise) and the `parallel_limit` busy hint interpolates the numbers ("Parallel slots full (2/2); new tasks queue until a slot frees"). One new i18n key `schedule.slots_chip` plus one value change, bilingual in the same commit; the UI locale key-count anchor moved 930→931. Engine: zero changes. Guard: `ui/tests/test_issue_bugfix_inbox_slots.mjs` (5 assertions, red-first).

### Notes

- **Verification** — live verification ran on an isolated bypass instance (real Chromium + real backend, scratch MW_HOME): 13 acceptance criteria across the three fixes (T-1 4 / T-2 5 / T-3 4, plus 2 appendix checks), all passed with zero reproducible defects (task-workspace `docs/bugfix/TEST-NOTES.md`, test card s4). The full gates were re-run independently at HEAD: `npm test` 40 suites green, `vite build` reproduces the committed bundle byte-identically (md5 `b813412364f62f84fc723643f7a85620`), `deploy/check_dist_sync.sh` GREEN C1-C4, `pytest` 1510 passed / 1 failed where the single failure is the pre-existing `test_issue109` asterisk-residue guard (offender a process doc in the task workspace, zero intersection with this change — the baseline is equally red). Code review verdict PASS with zero rejections; its two comment-level nits are dispositioned in the task-workspace closing note (card s5).
- **Deployment** — frontend-only: `git pull` + `./deploy/install.sh` + container restart (the tracked bundle `ui/dist/index.html` was rebuilt in the fix commits; a pull alone does not refresh the deploy-time `mw/ui_dist` copy). Post-deploy canary (3 checks, from the test round's regression advice): the settings page saves the parallel count and echoes it back after reload; with ≥2 active runs every board card renders real steps (no stuck skeletons, second card included); the inbox top bar shows the slots chip (and the numeric busy hint when the budget is full).

## Unreleased — Team-work parallel runs (2026-12-10): up to N team-work chains now run in parallel, one per workspace, capped by a new settings key

Range: 31 commits `bdc9737..0f8eab8` — 31 commits, 42 files changed, 5760 insertions(+), 494 deletions(-) (`mw/` 8 files; `tests/` 13 files; `ui/` 8 files incl. the rebuilt tracked bundle; `docs/` 12 process-note files; `.gitignore` 1). The plan of record is `docs/research/ISSUE272-PARALLEL-RUNS.md` in the task workspace (research card s1); the delivery ran through cards C1-C7r plus a test round (FAIL → D-1), FIX-D1, FIX-R, a code review (15 findings) and FIX-CR, re-verified by a RETEST card. This entry is the release-facing summary.

### Added

- **Parallel team-work runs with a configurable global cap** — issue #272 asked that several tasks be allowed to run in parallel with the cap set in the settings page. A new `max_parallel_runs` settings key (int, valid range 1..8, default **1**) caps how many `ACTIVE` runs exist platform-wide; the default keeps the previous single-run accept/reject semantics (a zero-config upgrade changes no outcome; the rejection response body shape did change — it now carries a top-level `kind` instead of a `blockers` entry, see the structured-409 entry below). Per-workspace mutual exclusion replaces the old global guarantee: the DB guard moved from the unique index `idx_team_work_one_active` (at most one ACTIVE row in the whole table) to the expression unique index `idx_team_work_workspace_active` (`COALESCE(project_workspace,'')` — NULL-workspace runs share one "empty bucket", at most one at a time) under `WHERE status='ACTIVE'`. The migration is idempotent, data-preserving and automatic on the first write connection (see `DEPLOY.md` §5.5); cards inside a run stay strictly serialized — the parallelism granularity is the run, not the card.
- **Structured 409 conflict kinds at launch** — a rejected launch now carries a top-level `kind`: `parallel_limit` (global slots full, with `current_count` / `max_parallel`) or `workspace_busy` (that workspace already has an ACTIVE run, with `workspace` / `conflicting_run_id`), backed by two dedicated ledger exceptions (`ParallelLimitError` / `WorkspaceBusyError`, both subclasses of `sqlite3.IntegrityError` so old callers stay compatible). Endpoint-contract note: launch / add_cards / dispatch always answer HTTP 200 and carry the error code in the response-body `code` field; hold/resume and schedule actions use real HTTP status codes.
- **Queued instead of rejected resumes** — resuming a HOLD run when the slot budget is full no longer forces a second ACTIVE run through: a statement-level atomic count guard (a `COUNT(*)` subquery embedded in the conditional `UPDATE`, race-free by construction) keeps the run HOLD and registers the issue #244 `resume_queued` intent; the queued run is auto-restored to the queue top only once every ACTIVE run has closed — the drain fires at the zero-ACTIVE gate, a partially freed slot does not restore queued runs (the CR-9 conservative ruling). Observed live on the k3s test cluster (RETEST card, step 7c + step 9 drain).
- **Slot-aware schedule engine** — `_busy_reason` gained the `parallel_limit` state (slots used ≥ N) alongside the existing four; the countdown holder must now be *eligible* (head-of-queue workspace busy ⇒ skip down to the next dispatchable pending row, FIFO+eligibility instead of pure FIFO); the schedule snapshot exposes `slots_used` / `slots_max`; a gateway-busy main-turn exemption (issue #241 stale-exemption mechanism reused, mutually exclusive with it) keeps main's own decomposition turns from freezing the queue under parallel load.
- **Per-run reaper settlement** — `reap_once` loops over every ACTIVE run (settlement, late-completion backfill, stuck / session-hang / null-slot knocks are all per-run); the "no ACTIVE run ⇒ skip everything" iron rule is preserved; the resume drain runs only at the zero-ACTIVE gate (per-round cap = the free-slot budget, but a partially freed slot restores nothing — the CR-9 conservative ruling); the pixel-office bridge degrades (skips) while more than one run is active or N > 1.
- **Multi-run realtime subscriptions** — `sync_watcher` now tracks the set of ACTIVE runs (set-diff add/remove, reconciled every ≤15 s pass) instead of a single `_current_run_id`, and `_resolve_current_card` filters events by `run_id`; `sse_bridge` needed zero changes (already indexed by run_id — three new bridge tests prove close-removes-bridge and no leakage).
- **Multi-active UI** — the status endpoint gained a `team_work_actives` list (the legacy `team_work_active` single key is kept for compatibility: first element or null), TasksBoard and Dashboard render one card per active run, ScheduleView shows the explicit queue reason (waiting-for-slot `parallel_limit` vs generic queueing, per user ruling Q6), and SettingsView gained the parallel-scheduling group with the new numeric input.

### Fixed

- **Resume path could break the parallel cap at the default N=1 (review Blocker CR-1)** — after the global unique index was dropped, resuming a HOLD run in a different workspace created a second ACTIVE run with no DB or app-layer guard. Closed by the statement-level atomic count guard above, with two real-assertion tests (red-first, then green) replacing the previous vacuous test body (CR-3).
- **The launch race lock was a no-op (CR-2)** — `_RUN_CREATE_LOCK` was created inside the endpoint function (a fresh lock per call, zero mutual exclusion) and the INSERT ran outside the `with` block; it is now a module-level singleton and the whole check-then-insert sequence runs inside the lock. The concurrent-launch race test now drives the production code directly in two threads (CR-4).
- **The launch guard was not slot-aware (test-round D-1, P0)** — the unconditional "an ACTIVE run exists ⇒ 409" guard made parallel runs unreachable and the structured-409 kinds dead code; the guard was removed and conflict detection delegated to the ledger's triple guard (dedicated exceptions → structured 409 kinds). The orphan-PENDING guard intentionally stays global (conservative). Stale docstrings that still cited the dropped index were rewritten in the same pass (CR-10).

### Notes

- **Guards** — the chain added 81 test cases (per-card counts, cross-checked one-by-one against the diff by the code review: C1 ledger 8, C2 launch guards 8, C3 settings 10, C4 schedule 25, C5 reaper 7, C6 realtime 9, C7 API 5, C7r UI static assertions 9) and rewrote the 5 HTTP-layer launch tests into full real assertions (FIX-R) plus the CR-3/CR-4 test-quality rewrites (FIX-CR). The full-suite count walked 1424 → 1433 → 1441 → 1451 → 1475 → 1482 → 1492 → 1506 → **1511 passed / 0 failed at `0f8eab8`** (RETEST card, exact match to the reference baseline; the two known flaky exemptions never triggered). `npm test` 37 files green; the tracked bundle was rebuilt clean (752 KB, 0 warnings).
- **Review disposition** — the code review filed 15 findings (1 Blocker, 2 Major, 6 Minor, 6 Nit, all with file:line evidence). The four mandatory ones (CR-1/2/3/4) plus the stale-docstring nit (CR-10) are closed by the FIX-CR chain; the remaining ten are explicitly accepted or deferred with reasons recorded in the task workspace (code-review card and the C8 close report). Two plan-level gaps (CR-5 slot used/max UI display, CR-6 worker derived-state endpoint still single-run) are candidates for follow-up issues.
- **Live verification** — on the k3s test cluster the RETEST card observed: dual ACTIVE runs live (`team_work_actives` length 2), both 409 kinds verbatim from real HTTP entries, hot settings reload (1→2→1), resume-queued-while-full plus auto-restore at close-drain, and clean slot release. The worker-side settlement E2E remains **unverified for environment reasons**: the test cluster's coder worker has no AI-provider credentials, so worker runs fail within seconds (tracked as follow-up D-2 — re-verify the full launch→dispatch→settle→relay→close chain once the user configures a provider).
- **i18n** — `mw/i18n` stays symmetric at 234 keys (en = zh; the C4 anchor moved 232→234); UI locales stay symmetric at 930 flattened keys (the C3 +4 keys and the C7r +5 keys moved the npm flat-key anchor 921→930, and the tboard subtree anchor 148→150). Eleven new user-facing keys ship bilingually (nine UI locale keys plus two backend schedule-error keys, `schedule.err_parallel_limit` / `schedule.err_workspace_busy`; verified by the review's programmatic set comparison).
- **Deployment** — this changes both `mw/` and the tracked frontend bundle: `git pull` + `./deploy/install.sh` + container restart. The ledger index migration runs automatically on the first write connection (§5.4 discipline applies); **before any code rollback** ensure at most one ACTIVE run and no cross-workspace concurrency, or recreating the old global unique index will fail on a uniqueness conflict (`DEPLOY.md` §5.5). The orphaned `max_parallel_runs` key left in settings.json after a rollback is harmless.

## Unreleased — Main message notification plugin (2026-12-06): the platform can now surface the four kinds of key event in main's own chat without anyone polling for them

Range: three commits `79fc91b` + `8b820c5` + `c204859`, i.e. `0742d71..c204859` — 3 commits, 26 files changed, 2451 insertions(+), 128 deletions(-) (the new `mw/notify` package, 10 files; `deploy/main_entry.sh` +11/−1; `mw/console.py` +12/−1; the console settings page `ui/src/views/SettingsView.jsx` +11/−2; the bilingual i18n keys `ui/src/i18n/locales/en.json` and `zh-cn.json` +13/−2 each; the rebuilt tracked bundle `ui/dist/index.html` +232/−232; the guard suite `tests/test_notify_*.py`, 8 files). The plan of record is `docs/notify-plugin/PLAN.md` in the task workspace (card t_8074600b); this entry is the release-facing summary.

### Added

- **A new resident process reads main's chat database and turns four kinds of key event into a notification** — `python3 -m mw.notify` is started by the deployment entry (`deploy/main_entry.sh`, a watchdog that restarts it 5 s after an exit) and scans the main chat database read-only (`state.db`, `mode=ro`, short-lived connections). Four categories are recognised: summary / clarification / task report / critical error. The classifier model is fixed to `d3-nano` and is not configurable; a confidence gate suppresses low-confidence judgements; a failed judgement freezes the cursor and backs off exponentially. The notification body is composed by one LLM call over a bounded context gather, and degrades to a minimal notification when composition fails. Delivery goes through the `NotifyChannel` ABC; the only channel implemented today is `LogChannel`. An echo gate skips system-injection messages (the `【mw ` prefix family) so reaper relays never produce echo notifications. The scan cursor lives in `${MW_HOME}/notify_state.json`; on first run the cursor initialises to the current `MAX(id)` and nothing is replayed.

### Notes

- **Guards** — eight new guard files `tests/test_notify_{channels,classifier,composer,config,entry_watchdog,runner,scanner,settings_page}.py`; the two existing settings-key-count guards moved 7→8 string keys (`tests/test_issue237_settings_concurrency.py`, `tests/test_issue238_settings_type_gate.py`). The i18n key-count anchor in `ui/tests/test_issue58_tokens.mjs` moved 912→921 with these 9 new keys (the INV-09 precedent) in the docs-sync follow-up (card t_31644ecd) — the implementation commit itself left the anchor stale and `npm test` red; the audit note is `docs/notify-plugin/DOC-AUDIT.md` R-1 in the task workspace. Verification evidence lives in the task workspace (`docs/notify-plugin/REVIEW.md` verdict PASS; `docs/notify-plugin/TEST-REPORT.md`; `docs/notify-plugin/RETEST-REPORT.md` verdict PASS: the D2 misclassification regression retested 100%/100% over two independent runs).
- **Scope** — the plugin ships **off by default**: `notify_plugin_enabled` defaults to `False`, and off means zero scanning and zero outbound calls. The four settings-page keys are `notify_plugin_enabled` / `notify_scan_interval_seconds` (default 60, clamped to 10–600) / `notify_confidence_threshold` (default 0.6, clamped to 0–1) / `notify_llm_model` (empty = the main model from `config.yaml`). Resolution is settings.json > env > built-in default, re-read every tick, so a settings change takes effect within ~5 s without a restart.
- **Deployment** — this changes the deployment entry and adds a resident process, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. Two new log files appear under `${MW_HOME}/logs`: `notify-plugin.log` (one record per notification) and `notify-plugin-runtime.log` (run log), each rotating at 5 MiB with 3 backups. The scan cursor is `${MW_HOME}/notify_state.json`. **None of this is live until the user pulls, installs and restarts.**

## Unreleased — Unified task database (2026-11-15): the inbox becomes the run-level source of truth for team work

Range: one commit `1602dd2`, i.e. `39cf9f3..1602dd2` — 1 commit, 12 files changed, 698 insertions(+), 6 deletions(-) (`mw/schedule.py` +113/−2, `mw/reaper.py` +166, `mw/pipeline.py` +27/−1, `mw/console.py` +12, `mw/harvest.py` +8, the new guard suite `tests/test_issue242_run_inbox.py` +321, the schema-version anchor `tests/test_issue210_run_hold.py` 3→4 (+3/−2), `design.md` +15/−1, the bilingual `docs/main-soul.*` store-positioning notes (+9/+6) and the bilingual `team-work-chain-orchestration` skill notes (+13/+5)). The ruling of record is `docs/db-unify-242/RULING.md` in the task workspace (card t_a4b59edb, ruling R-1); this entry is the release-facing summary.

### Added

- **The inbox (`schedule_tasks`) is now the platform's single source of truth for team-work runs** — issue #242 asked that every team-work run carry an inbox record tied to its `run_id`, so queue state and execution state stop diverging. Per the user ruling ("is a new table really necessary?"), the run-level model reuses `schedule_tasks` with three nullable columns — `current_worker`, `takeover_at`, `current_card_id` — instead of introducing a card-level table (schema version 3→4, idempotent `ALTER ADD COLUMN` migration following the existing v2 precedent; CHECK constraints, the status state machine and all existing queries are untouched).
- **Three write points keep the run row current** — `launch` creates the inbox row (`status='running'`, `run_id` backfilled) when a run starts outside the queue, or backfills `run_id` onto an existing queue row without touching its state; `dispatch` stamps the takeover triple (`current_worker`, `takeover_at` taken at the same instant as the dispatch marker's `started_at`, `current_card_id`); settlement clears `current_card_id` while `takeover_at` survives until the next dispatch overwrites it. All three are best-effort — a failure logs a warning and never blocks launch, dispatch or settlement.
- **The reaper gained orphan-card reconciliation and a shadow takeover criterion** — each reap pass read-only scans the kanban card store and logs a warning for cards with no run ownership (Q&A/direct cards stay out of `schedule_tasks`, so queue semantics stay clean). A new two-instant criterion (takeover time vs the worker's last response time) runs in shadow alongside the old four-signal criterion and only logs `AGREE`/`DIFF`/`UNKNOWN` diffs — the old criterion's behavior is byte-for-byte unchanged (the diff to `mw/reaper.py` deletes zero lines), and the shadow path fails closed: if either instant is unreadable it skips rather than declaring the worker dead.
- **Store positioning is documented** — `design.md` §4.3, the bilingual main-soul docs and the bilingual chain-orchestration skill now state the three-store roles: inbox = platform source of truth (run level), kanban = hermes-internal card store, ledger = execution log.

### Notes

- **Guards** — 17 new cases in `tests/test_issue242_run_inbox.py` (migration idempotency with data retention, the three launch branches, three-field takeover writes, settlement clearing, orphan reconciliation, shadow verdict arms and log format, plus source-level wiring assertions for all four write points and for the old criterion staying in place); the `test_issue210_run_hold.py` schema-version anchor moved 3→4 in the same commit. Verification evidence lives in the task workspace (`docs/db-unify-242/REVIEW.md` verdict PASS; `docs/db-unify-242/TEST-REPORT.md` verdict PASS: full regression 1322 collected = baseline 1305 + 17 with the failure set contained in the pre-existing baseline flakies, mutation counter-proof 7/7 killed, migration idempotency 4/4, three-field write points 4/4, shadow fail-closed 4/4, old-criterion zero-regression proven by a zero-deletion diff).
- **Known exemptions** — two pre-existing flaky tests (`test_g2_payload_size_bounded`, the `test_sse_bridge` reconnect case) fail intermittently on the baseline as well and are unrelated to this change; three non-blocking review concerns (C1 shadow-probe frequency, C2 silent except mirroring the adjacent ledger precedent, C3 N+1 orphan scan) are deferred to a later iteration; the old four-signal reap criterion is removed next iteration after one version of shadow reconciliation.
- **Deployment** — backend-only change, no frontend bundle involved: production picks this up with `git pull` plus `./deploy/install.sh` and a container restart so the new `mw` code runs and the schema v4 migration applies on next start. The migration is idempotent and backward compatible — old code reads the new nullable columns harmlessly, and re-running the migration is a no-op.

## Unreleased — Inbox queue stale-busy exemption (2026-11-14): a leaked gateway run record no longer freezes the schedule queue forever

Range: one commit `74f8fce`, i.e. `370ac2e..74f8fce` — 1 commit, 8 files changed, 214 insertions(+), 21 deletions(-) (`mw/schedule.py` +62/−6, the guard suite `tests/test_schedule_engine.py` +126, `ui/src/views/ScheduleView.jsx` +4/−1, `ui/src/views/DashboardView.jsx` +3/−1, the new bilingual key `schedule.busy_hint_gateway` in `ui/src/i18n/locales/en.json` and `zh-cn.json` (+1 each), the key-count anchor `ui/tests/test_issue58_tokens.mjs` 893→894, and the rebuilt tracked bundle `ui/dist/index.html` +11/−11). The plan of record is `docs/gw-leak-241/FIX-PLAN.md` in the task workspace (card t_4ff729f0); this entry is the release-facing summary.

### Fixed

- **A leaked gateway run record could freeze the inbox queue forever — a pending task never started, `POST /api/schedule/run-now` always answered 409, and the UI kept claiming a task was running while nothing was** — the gateway (hermes-agent 0.21.5) can leave a non-terminal `queued`/`running` entry in its in-memory run table after an abnormally aborted turn, so `/health/detailed` reports `gateway_busy=true, active_agents=1, active_api_runs=1` indefinitely while the gateway is actually idle. The schedule release probe in `mw/schedule.py` (`_gateway_free`) was purely fail-closed — any busy reading blocked the countdown — with no stale fallback, so one leaked record starved the whole queue until a gateway restart (observed in the field: a task stuck 6+ hours while the gateway sat idle, with no non-restart escape). The old copy "a task is running" also sent users hunting a phantom task. Root cause and evidence: issue #241 and `docs/gw-leak-241/FIX-PLAN.md`.
- **`_gateway_free` now exempts a busy reading that is provably stale, via a four-signal conjunction** — the exemption fires only when all four signals hold together: the busy reading has been frozen for at least `_STALE_EXEMPT_S` (900 s); the leak signature `active_agents == active_api_runs` holds with `readiness.checks.background_queues` present; no active delegations or process completions; and zero live session turn leases in `state.db` (a failed lease query counts as unknown and conservatively refuses the exemption). Any signal missing or mismatched keeps the old busy behaviour; idle readings reset the freeze tracking; an exemption logs once. The fail-closed branch for an unavailable probe is untouched — probe failure still means busy.
- **The UI now distinguishes "gateway reports busy" from "a task is running"** — when `busy_reason === 'gateway_busy'` and no local task is running, `ScheduleView` and `DashboardView` render the new bilingual key `schedule.busy_hint_gateway` (which names the likely cause and the restart remedy) instead of the old "task is running" hint, so the leak scenario no longer masquerades as a real running task.

### Notes

- **Guards** — six new cases G1-G6 in `tests/test_schedule_engine.py` (leak exemption, real-busy-with-live-lease no-exempt, signature-mismatch no-exempt, probe-error fail-closed, signature-change reset, conservative degradation); the i18n key-count anchor moved 893→894 in the same commit (the INV-09 precedent). Verification evidence lives in the task workspace (`docs/gw-leak-241/REVIEW.md` verdict PASS; `docs/gw-leak-241/TEST-REPORT.md`: A1 leak exemption on the factory 900 s threshold, A2 real-busy control hard gate, A3 probe-unavailable fail-closed, and G7 bilingual UI rendering all PASS; the S4 discrimination matrix 6/6 with mutation counter-proof; full pytest 1305 passed).
- **Scope** — issue #241 has two halves. This delivery is the mw side (stale exemption + UI copy split). The gateway-side half — the leaked `_run_statuses` entry inside hermes-agent upstream — lives outside this repo and is tracked upstream; a gateway restart still clears a leak immediately on today's upstream build.
- **Deployment** — this changes the tracked frontend bundle, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. At write time the tracked `ui/dist/index.html` (`fd12393a…`) carries the fix while the runtime copies do not (`mw/ui_dist` is `216da73a…`, `/share_workspace/ui_dist` is `b7c90ab1…`) — the dist gate's C2 copy-consistency check is red for exactly this pre-existing runtime-copy staleness, not anything this commit introduced. **None of the new busy hint is live until the user pulls, installs and restarts.**

## Unreleased — Voice-recording error classification fix (2026-11-13): a browser-blocked microphone no longer reports as a failed transcription

Range: one commit `6b7ebe5`, i.e. `d332e49..6b7ebe5` — 1 commit, 5 files changed, 93 insertions(+), 73 deletions(-) (`ui/src/components/VoiceRecorder.jsx` +12/−2, `ui/src/i18n/locales/en.json` +3, `ui/src/i18n/locales/zh-cn.json` +3, the key-count anchor `ui/tests/test_issue58_tokens.mjs` 890→893, and the rebuilt tracked bundle `ui/dist/index.html` +69/−69). Zero backend changes. The plan of record is `docs/voice-diag/ANALYSIS.md` in the task workspace (card t_f63df5bf); this entry is the release-facing summary.

### Fixed

- **Opening the console over `http://<internal-IP>:8700` made the voice button always answer "Transcription failed, try again" — even though no request was ever sent** — in a non-secure context (anything but `http://localhost` or HTTPS) the browser disables `navigator.mediaDevices.getUserMedia` outright, so recording could never start. The old code funneled every `getUserMedia` failure into a single `fail('generic')` in the `VoiceRecorder.jsx` catch, and the UI rendered `chat.team_work_modal.voice.err_generic` — an ASR-side message ("Transcription failed, try again") for a microphone-side problem. The ASR backend itself was healthy throughout (voice-status `available: true`, upstream reachable, end-to-end transcription round-trip verified), so the message sent users hunting a broken speech service that was never involved. Root cause and evidence: `docs/voice-diag/ANALYSIS.md`.
- **The recorder now checks the environment first and classifies microphone errors** — `onDown` begins with a preflight (`!window.isSecureContext || !navigator.mediaDevices?.getUserMedia` → `fail('insecure')`) before touching any recording API, so a non-secure-context user gets the accurate message instantly and no doomed request is attempted. The catch now splits on `err.name`: `NotAllowedError` → `denied` (microphone permission denied), `NotFoundError`/`DevicesNotFoundError` → `nomic` (no microphone device), everything else → `generic` (the original path B, unchanged). Three new bilingual i18n keys under `chat.team_work_modal.voice.` — `err_insecure`, `err_denied`, `err_nomic` — landed in both `en.json` and `zh-cn.json`; the `err_insecure` text names the actual fix: open via `http://localhost:8700`, an SSH tunnel `ssh -L 8700:localhost:8700`, or HTTPS.

### Notes

- **Guards** — the i18n key-count anchor in `ui/tests/test_issue58_tokens.mjs` moved 890→893 in the same commit (the INV-09 precedent: the anchor rises with legitimate key additions). Verification evidence lives in the task workspace (`docs/voice-diag/IMPL-NOTES.md`, `docs/voice-diag/TEST-REPORT.md`): a BASE-vs-FIXED control group reproduced the original misreport on the base build and confirmed the new copy on the fixed build, with a real fake-microphone end-to-end run proving the secure-context path is untouched.
- **Deployment** — this changes the tracked frontend bundle, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. At write time the tracked `ui/dist/index.html` (`b7c90ab1…`) already carries the fix while both runtime copies do not (`mw/ui_dist` is `216da73a…`, `/share_workspace/ui_dist` is `03199de7…`) — the dist gate's C2 copy-consistency check is red for exactly this reason, a pre-existing runtime-copy staleness rather than anything this commit introduced. **None of the new error copy is live until the user pulls, installs and restarts — an old UI keeps showing the single old "transcription failed" message and the fix will look like it did nothing.**

## Unreleased — Mobile file-browser scroll fix (2026-11-13): the drawer's file list finally scrolls on phones

Range: one commit `db7bdcc`, i.e. `18f126a..db7bdcc` — 1 commit, 2 files changed, 5 insertions(+), 5 deletions(-) (`ui/src/components/filebrowser/FileDrawer.jsx` +2/−2, the rebuilt tracked bundle `ui/dist/index.html` +3/−3). The plan of record is `docs/mobile-scroll/ANALYSIS.md` in the task workspace (card t_3a97fc28); this entry is the release-facing summary.

### Fixed

- **On mobile (<768px) the file browser's file list could not be scrolled — with a long directory, everything below the fold was invisible and unreachable** — the file-tree wrapper at `ui/src/components/filebrowser/FileDrawer.jsx:278-279` carried no height constraint and a `flex-shrink-0`, so under the mobile `flex flex-col` body it was pinned to its content height; the `overflow-y-auto h-full` scroll container in `FileTree.jsx:257` therefore matched its content height and never produced a scroll, and the overflowing content was clipped by the drawer with no scrollable ancestor anywhere above it. Desktop was unaffected because the `md:flex-row` stretch gave the wrapper a definite height. The wrapper's className went from `md:w-[220px] md:border-r md:border-line md:block flex-shrink-0` to `min-h-0 flex-1 md:flex-none md:w-[220px] md:border-r md:border-line md:block` — drop `flex-shrink-0`, add `min-h-0 flex-1`, and restore the desktop behaviour with `md:flex-none`.
- **Desktop behaviour is unchanged** — `md:flex-none` (`flex:none`) combined with `md:w-[220px]` is equivalent to the old `flex-shrink-0` width-protection semantics, and the column height is still driven by the `md:flex-row` stretch. Measured in the shipped CSS: `.md\:flex-none{flex:none}`, `.flex-1{flex:1 1 0%}`, `.min-h-0{min-height:0px}`.

### Notes

- **Mobile layout consequence** — the tree and the preview now split the drawer body in half and scroll independently (measured at 390×844: tree area y=61..431 h=370, preview area y=431..801 h=370). This is the scrollability the fix buys; the cost is that the first screen shows 9 files instead of 20. The layout is a top/bottom split, not a drill-down — the drill-down alternative was rejected in the analysis (ANALYSIS.md §③).
- **Guards** — no new frontend guard ships with this fix: nothing in `ui/tests/` asserts the changed wrapper classes today. The evidence is the verification card (t_55e36380, `docs/mobile-scroll/TEST-REPORT.md`): a BASE-vs-FIXED control group reproduced the defect and confirmed the fix under CDP device emulation (390×844, touch emulation), with a pixel-diff desktop regression at zero difference; real iOS/Android hardware was not exercised.
- **Deployment** — this changes the tracked frontend bundle, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. At audit time the tracked `ui/dist/index.html` (`03199de7…`) already carried the fix while both runtime copies (`mw/ui_dist` and `/share_workspace/ui_dist`, `216da73a…`) did not — this commit is exactly what flipped the dist gate's C2 copy-consistency check from green to red, the `DEPLOY.md` case "if the pull changed the tracked frontend, re-run `./deploy/install.sh`". **None of this fix is live until the user pulls, installs and restarts.**

## Unreleased — ASR settings-page configuration (2026-11-12): the speech-to-text upstream moves from env-only to a settings-page group with a three-tier resolution chain

The user's call was "this belongs in configuration, not env": the ASR upstream
base URL, model id and API key are now first-class settings-page entries (a new
"Speech-to-text (ASR)" / 「语音转写 (ASR)」 group with three rows — `asr_base_url`,
`asr_model`, `asr_key`; the key row renders as a password input). Resolution is
a three-tier chain — settings page (empty string = not set, read live on every
call, no cache) > env `MW_ASR_*` (kept as the deployment-time fallback tier) >
built-in defaults held solely by `mw/audio_proxy.py`. Saving any `asr_*` key
also clears the 30 s voice-status probe cache, so **a save takes effect
immediately, no restart**. `asr_base_url` is validated on both ends (backend
`_clean_asr_base` → 422, frontend pre-check) to accept only `http(s)://`
absolute addresses or empty. Backward compatibility is byte-identical when the
user never touches the group: the `SETTINGS_DEFAULTS` entries are deliberately
empty-string sentinels (the webui_proxy_enabled pinning trap, `#131`, is the
cautionary precedent), so a settings save pins nothing over the env tier.
Guards: `tests/test_asr_settings_page.py` S1-S5 + `ui/tests/test_issue_asr_settings.mjs` U1-U4.
Design: task workspace `docs/asr-config-settings/DESIGN.md`.

## Unreleased — Issue convergence HH batch (2026-11-11): a running inbox task can finally be cancelled, the dashboard's working card shows the task / duration / last output, and the Team Work dialog can take a voice requirement

Range: one commit `cdb9e1f`, i.e. `11001bc..cdb9e1f`
(17 files, +1431/−182). Three user issues in one batch — #234 (a running
inbox task could not be cancelled), #235 (the dashboard's working card
showed too little), and #232 (voice input for the Team Work dialog) —
plus the documentation corrections listed under "Docs corrections".

### Added

- **A running inbox task can be cancelled (#234)** — the store guard for
  `cancel` was widened from `status IN ('pending','paused')` to
  `status IN ('pending','paused','running')`, and the inbox row now renders
  a cancel button in the `running` group. This closes a real deadlock: when
  main was interrupted before the run row was created, the task stayed
  `running` with `run_id = NULL`, nothing ever converged it (the engine
  warns but deliberately does not auto-revert — see `design.md` §4.4), and
  the row permanently held the `inbox_running` busy criterion, so no later
  task could ever start its countdown. A `running` row that **is** linked to
  an ACTIVE Team Work run is refused with a `409` (`schedule.err_run_busy`)
  — a run's lifecycle goes through the board's close / hold channel, never
  through a task-side cancel bypass — and the frontend answers that `409`
  with a dedicated toast pointing at the board. The zombie warning now
  names the `run_id` in its text (`run_id=NULL` identifies the cancellable
  shape) and points at the inbox's cancel button.
- **The dashboard's working card shows three more lines (#235)** — the
  current task's title, its elapsed duration (`started_at` → `42s` / `23m` /
  `1h 23m`, clock-skew clamped to 0) and its most recent output (the
  current card's `result`, truncated to 160 characters with the full text on
  hover). Each line renders only when its data is present, so a card that
  has not started yet, or whose result is still empty, shows no empty row.
  The two new backend keys (`current_card_started_at` /
  `current_card_result`) are assigned unconditionally with a `None`
  default, so the lightweight and the full task endpoint keep a
  byte-identical key set (issue #178's discipline) and no new query is
  added (the existing card query was widened by two columns).
- **The Team Work dialog can take a voice requirement (#232)** — a new
  `[Text / Voice]` mode next to the existing text requirement. The dialog
  probes `GET /api/audio/voice-status` on open; only when the upstream ASR
  answers is the voice entry point rendered at all (otherwise a dim "voice
  input is not enabled" line that re-probes on click), so the feature
  never disturbs a deployment that has no ASR. Recording is a press-and-hold
  button: PCM is captured through the Web Audio API and wrapped as a WAV in
  the browser (16 kHz mono, a 60 s hard cap, a 50 s warning, a 40 px upward
  slide to cancel, a sub-0.5 s tap discarded as a mis-touch), then posted
  to `POST /api/audio/transcribe`. The console proxies it to the upstream
  ASR as multipart (`file=audio.wav` + `model`); the browser never talks to
  the ASR directly, so there is no CORS problem, no ASR credential in the
  browser, and **no extra host port** for the upstream. The upstream is
  OpenAI-compatible and configured by `MW_ASR_BASE_URL` / `MW_ASR_MODEL` /
  `MW_ASR_KEY` (see DEPLOY.md §3). A successful transcript is appended to
  the requirement text and the dialog returns to text mode for review; an
  unreachable upstream answers `503`, a rejected payload `400` / `413`, an
  upstream error `502`, and an empty transcript is a normal `200` with an
  empty text.

### Changed

- The `GET /api/tasks?fields=active` response now carries the current card's
  full `result` text under `current_card_result`. This is a **deliberate
  but non-free** trade: the field is unbounded, so the endpoint that
  `design.md` §4.7 documents as a ~1 KB lightweight polling surface now
  scales with the size of the current card's result. `design.md` §4.7
  records the payload discipline this puts on the surface, and any future
  unbounded field on that segment must be bounded server side.

### Docs corrections

- `design.md` §11.7 registers the two new `/api/audio/*` endpoints; §4.3
  and §11.7 record the widened `running -> cancelled` transition and the
  `409` rule for a task linked to an ACTIVE run; §4.4 records the new
  operator-driven exit for the zombie-`running` shape; §11.2 documents the
  dialog's voice mode (gate, path, degradation, fill-back); §4.7 states the
  bounded-payload discipline of the active-run summary; `DEPLOY.md` §3 adds
  the ASR upstream's env configuration and the secure-context requirement
  for `getUserMedia`.

## Unreleased — Dashboard fix batch (2026-11-05): the desktop navigation returns to the left-sidebar shell, workers split into a working zone (large card, animated border, current-run label) and a one-line idle list, and worker 24h tokens move to a dedicated bar chart

Range: two commits `51b407e` + `6bd2736`, i.e. `9c1d297..6bd2736`
(7 files, +433/−310). Frontend only — **zero backend change**
(`git diff --name-only 9c1d297..6bd2736 -- mw/` is empty). This batch
reverts the previous batch's R1 shell decision (the top tab bar) while
keeping its R2/R4/R5 deliverables.

### Added

- **Worker two-zone display** (`51b407e`) — the two-state equal-weight
  card grid is replaced by two zones. The **working zone** renders each
  working worker as a large card with an animated accent border
  (`wcard-live`: border opacity 0.35↔0.85 + glow, 2.4s loop, pure CSS
  on the existing `--c-accent` token; stopped under
  `prefers-reduced-motion` and by the `.anim-stopped` hook) plus a
  **current-run label** — the run title is `display_title` falling back
  to `initial_task` from the `team_work_active` segment (no new
  endpoint); workers live only via SSE with no active run show no run
  label. The **idle zone** renders each idle worker as exactly one
  line: 24px avatar, name, and a single chat button — no token line,
  no status badge, no card border; the list scrolls inside
  `max-h-[320px]`. The working/idle derivation (`live[]` /
  `team_work_active` hit = working, registry-online otherwise = idle,
  offline hidden) is unchanged.
- **Worker 24h token bar chart** (`51b407e`) — a third chart card in
  the Z2 chart area ("Worker Tokens · Last 24h"), x-axis = worker
  profile (lexicographic), y-axis = 24h token total, fed by the
  existing read-only `GET /api/workers/token-usage` (zero backend
  change). A `source == "none"` profile keeps the missing-data
  discipline: a gray dashed hollow stub with `—`, never a fake zero.
  The run-level token chart from the previous batch is untouched.
  The chart's error state is a placeholder card with a retry button;
  other zones are unaffected.
- Four new dashboard i18n keys, symmetric in both locales
  (`z1_working_title`, `z1_idle_empty`, `r4_run_label`,
  `z2_worker_token_title`).

### Changed

- **The desktop shell returns to the left-sidebar layout** (`51b407e`)
  — the `h-14` three-segment top tab bar introduced by the previous
  batch is reverted: the desktop layout is again `<aside>` (w-60,
  collapsible to w-[68px]) + main, with the chat tabs back in the
  sidebar and the sidebar footer (reaper heartbeat dot + tagline)
  restored. The view title/subtitle block deleted by the previous
  batch stays deleted (main ruling — the header keeps only the
  right-aligned action group). The mobile (<768px) top-tab layout is
  byte-identical to before this batch — zero mobile change.
- **Worker token lines are removed from the cards** (`51b407e`) — the
  per-card 24h token line from the previous batch is dropped from both
  zones; token display is now exclusively the dedicated bar chart.
  The `dashboard.r4_token_24h` i18n key is deleted accordingly.
- **`tokenUsage` state is tri-state** (`51b407e`) — `{data, loading,
  error}` replaces the silent null fallback, so an endpoint failure
  surfaces in the chart card instead of rendering an empty chart.
- **Review follow-ups** (`6bd2736`) — indentation normalization in the
  App.jsx chat-tabs block (whitespace-only) and an optional `ariaLabel`
  prop on the shared bar-chart component so the two charts are
  distinguishable to screen readers.

### Tests

- `npm test` (all ui test files): PASS (exit 0), including the
  dashboard-view anchors and the App shell anchors; the
  `test_issue58_tokens.mjs` key-count anchor moved 858 → 861 (net +3:
  four added, one removed) in the same commit as the locale changes
  (INV-09 discipline).
- `pytest tests/test_i18n_protocol_guard.py`: 16 passed;
  `tools/i18n_docs_sync.py --strict`: exit 0.
- Real-browser acceptance on the deployed instance covered all ACs with
  zero defects (desktop sidebar layout, portrait top-tab layout,
  single-line idle rows, animated border, chart values matching the
  endpoint to the pixel). Notes live under the task workspace
  `docs/dashboard-fix-20261105/` (`REVIEW.md`, `TEST-REPORT.md`,
  `IMPL-NOTES.md`).

### Notes

- Deployment: the console bundle and the locale files changed, so
  `git pull` alone is not enough — run `./deploy/install.sh` and
  restart the container. After deploying, confirm `/api/settings`
  `ui_stamp` `build_md5` equals
  `git show HEAD:ui/dist/index.html | md5sum`
  (`8cb5bead660571d0ccb298adfebed972`, superseding the previous
  batch's `ce00faf7…`).

## Unreleased — Dashboard UI batch (2026-11-05): the console navigation moves from the sidebar to a top tab bar, the dashboard chain card becomes a step-dot strip, worker cards go two-state with a 24h token line, and the countdown zone gains an LCD readout with a run-now button

Range: three commits `625df18` + `d82a827` + `0784ac8`, i.e.
`b89f218..0784ac8` (9 files, +849/−408). The backend adds three read-only
surfaces only — no schema change, no write-path change; the rest is the
console bundle, the locale files and the test anchors.

### Added

- **`GET /api/workers/token-usage`** (`625df18`) — per-worker token
  aggregation over a rolling window (`?window_s`, default 86400; invalid
  or non-positive values fall back to the default). `harvest_contracts`
  is joined to `task_sessions` on `task_id` for the worker identity; a
  card counts when its `tokens.captured_at` (falling back to
  `updated_at` when missing) falls inside the window. The
  captured/missing discipline mirrors `_aggregate_run_tokens`: only
  `tokens.source == "api"` snapshots contribute, summed per bucket
  against dirty `total` fields. Per-profile `source` is `api` (all
  captured), `partial` (mixed) or `none` (nothing captured — the
  frontend shows a placeholder, never a fake zero). The route is
  registered before the `/api/workers/` prefix match, the same
  discipline as `/api/workers/live`, so `token-usage` is never mistaken
  for a worker name.
- **`display_title` on six serialization exits** (`625df18`) — a new
  pure function `derive_run_title(initial_task)` (single-line, leading
  markdown stripped, trim; first line ≤ 24 kept whole, whole line ≤ 40
  kept whole, otherwise truncated to 40 including the ellipsis) adds a
  `display_title` key to the launch response, the session-reuse
  conflict response, `_api_tasks_active`, `api_tasks` active, the
  `/api/team-works` list and the run detail. `initial_task` is kept
  verbatim; nothing is stored and nothing is backfilled — the title is
  derived at read time.
- **`total_s` in the schedule countdown snapshot** (`625df18`) — the
  `/api/schedule/state` countdown block gains `total_s` (= `COUNTDOWN_S`)
  as an added key, the progress-bar denominator, so the frontend no
  longer hard-codes 300.
- **Z0 command zone** (`d82a827`) — an LCD-style countdown readout as
  the visual subject, the next-task line, a progress bar driven by
  `remaining_s / total_s`, and a **run-now** button wired to the
  existing `POST /api/schedule/run-now` (zero backend change): enabled
  only while a countdown is active with no busy reason and
  auto-execute on, disabled with a per-reason hint otherwise, and
  guarded against double-fire with an in-flight flag.
- **Worker two-state cards** (`d82a827`) — working workers first,
  idle after, equal-weight cards in one flex-wrap list; each card shows
  the 24h token line from `/api/workers/token-usage` (`—` when
  `source == "none"`). Offline workers are no longer rendered in the
  dashboard zone.
- **C2 chain card step-dot strip** (`d82a827`) — the Team Work chain
  renders as a compact card with a step-dot strip (pending / current /
  done / dropped sections) instead of the previous full card list.
- Twelve new dashboard i18n keys, symmetric in both locales; the
  flattened key-count anchor moves 846 → 858.

### Changed

- **The sidebar is retired** (`d82a827`) — the desktop layout's
  left `<aside>` navigation is replaced by an `h-14` three-segment top
  bar (brand | horizontally scrollable TABs | action group). The
  default landing view stays `dashboard` with the same stateless
  no-memory semantics.
- **The cockpit batch's dimmed-inactive-worker capsules are superseded**
  — the 32px gray capsule zone from the previous batch is removed from
  the dashboard in favour of the two-state equal-weight cards above
  (the `.worker-dim` class itself stays for the full WorkersView page).
- **Run-now race hardening** (`0784ac8`) — the countdown-zero trigger
  gets an independent `zeroFired` reset latch (dedup ref + unmount
  cleanup) so a re-armed countdown can fire again, and one inbox route
  handler returns directly instead of falling through.

### Tests

- Backend `pytest tests -q`: 1243 passed, 8 skipped — byte-identical to
  the `b89f218` baseline (zero new red); `derive_run_title` unit cases
  and token-usage window/fallback/none/partial semantics verified on a
  temp ledger.
- `npm test`: all 15 files PASS (exit 0), identical to baseline; the
  `test_issue58_tokens.mjs` key-count anchor moved 846 → 858 in the
  same commit as the locale additions (INV-09 discipline).
- Real-browser acceptance on an isolated instance covered all 37 ACCEPT
  criteria with P0 fully passing (run-now really fires, three
  concurrent triggers produce a single run, zero-crossing fired in
  1997 ms measured). Notes live under the task workspace
  `docs/dashboard-ui-20261105/` (`REVIEW.md`, `TEST-REPORT.md`,
  `FIX-NOTES.md`).

### Notes

- Deployment: the middleware (`mw/console.py`, `mw/schedule.py`), the
  console bundle and the locale files all changed, so `git pull` alone
  is not enough — run `./deploy/install.sh` and restart the container.
  After deploying, confirm `/api/settings` `ui_stamp` `build_md5`
  equals `git show HEAD:ui/dist/index.html | md5sum`
  (`ce00faf7f13b8e5f1d0b4be432f06fde`).
- Follow-ups filed, not blocking: the token-usage aggregation scans
  `harvest_contracts` without an index on the join key (same order of
  cost as `/api/team-works` today), and two orphan i18n keys from the
  cockpit batch remain.

## Unreleased — Dashboard cockpit batch (2026-11-05): the dashboard becomes
the console's landing page and turns into a cockpit — a quick-add entry, an
active-worker zoom zone with jump-to-chat, token charts for the last 10
runs, and dimmed inactive workers

Range: two commits `61da854` + `58a8f4c`, i.e.
`214d416..58a8f4c` (11 files, +980/−337). Frontend only — **zero backend
change** (`git diff --name-only 214d416..58a8f4c -- mw/` is empty). This
CHANGELOG entry itself was added by the delivery-closure commit on top
of that range.

### Added

- **Real charts via Chart.js v4** (`4.6.1`, tree-shaken registration —
  `BarController`/`BarElement`/`CategoryScale`/`LinearScale`/
  `DoughnutController`/`ArcElement`/`Tooltip` only, no `chart.js/auto`):
  a token bar chart over the last 10 closed/aborted runs (values from
  `token_total.total_tokens`; runs without token data render as dashed
  stubs instead of fake zeros) and an inbox doughnut. Chart colors read
  the `--c-*` theme variables and re-resolve on theme or locale switch
  through one shared MutationObserver — no canvas remount, no new timers.
- **Quick-add entry** in the top command bar — the page's only solid
  primary button, reusing the 「添加任务」/ "Add Task" i18n key — opening
  the existing team-work modal in place, without switching views.
- **Active-worker zoom zone**: 260x168 cards with 64px avatars and a
  full-width jump-to-chat button wired to the existing chat-tab flow;
  inactive workers collapse to 32px gray capsules (`.worker-dim`
  grayscales the avatar only, name contrast stays >= 4.5:1 in both
  themes).
- Eight new dashboard i18n keys, symmetric in both locales; the
  flattened key-count anchor moves 837 → 845.

### Changed

- The default view is now `dashboard` (was `schedule`), keeping the
  stateless no-memory semantics — no view persistence was introduced.
- The dashboard re-flowed from a uniform grid into four zones (command
  bar / active zone / charts / detail cards); all five legacy cards
  keep their information, `CardFrame` per-card loading/error/retry
  included.
- The full `/api/workers` payload is fetched exactly once at first
  paint and is guarded out of the 5s poll (payload red line).

### Tests

- `ui/tests/test_dashboard_view.mjs`: T1 default-landing sync, T2
  endpoint guard rewritten (exactly one full workers call, absent from
  `refreshAll`), new T13/T14 pure-function guards and T15
  anti-regression for the language-switch fix;
  `ui/tests/test_issue202_ui_pkg.mjs` default-view assertion synced;
  `ui/tests/test_issue58_tokens.mjs` key-count anchor bumped to 845.

### Notes

- Verification: code review PASS (0 blockers; the single NIT — a <= 5s
  bar-chart gap after language switch — was fixed in `58a8f4c` with the
  T15 guard), tester PASS 34/34 criteria with 0 defects and 0 NOT
  TESTED on an isolated instance under real Chromium in both locales
  and both themes; the `npm test` failure set is identical to
  baseline. Notes live under the task workspace
  `docs/dashboard-cockpit-20261105/` (`REVIEW.md`, `TEST-REPORT.md`,
  `FIX-NIT1.md`).
- Deployment: nothing here is live until the user pulls and
  re-installs; after deploying, confirm `/api/settings` `ui_stamp`
  `build_md5` equals `git show HEAD:ui/dist/index.html | md5sum`
  (`2899cb2db6b4c75be2eab57d432c5f25`).
- Known observation filed as a follow-up issue: `/api/workers` echoes
  `api_key` in plaintext and the full bundle sits in frontend memory
  (historical endpoint behavior; this batch converged it to one
  first-paint fetch with a static guard — the thorough fix is backend
  field trimming or a dedicated lightweight endpoint).

## Unreleased — Rename batch (2026-11-05): the console's task-creation
entry stops naming the task type — 「发起多智能体协作(任务)」/ "Start
multi-agent collaboration" becomes 「添加任务」/ "Add Task", because the
inbox is now the single task-creation point and the entry no longer has
to distinguish task types

Range: two commits `d9f8ce1` + `2c8b383`, i.e.
`c319c7f..2c8b383` (9 files, +93/−94). Frontend i18n values, tests,
dist and tracked docs only — **zero backend change**
(`git diff --name-only c319c7f..2c8b383 -- mw/` is empty). This
CHANGELOG entry itself was added by the delivery-closure commit on top
of that range.

### Changed

- **The entry button no longer announces what kind of task it creates**
  — four user-facing i18n keys, `chat.session.start_teamwork_btn`
  (top-bar core-features button + chat empty-state guide button),
  `chat.team_work_modal.title` (modal title),
  `chat.session.empty_hint_intro` (chat empty-state hint) and
  `schedule.empty.hint` (inbox empty-state hint), were reworded from
  「发起多智能体协作(任务)」/ "Start multi-agent collaboration" to
  「添加任务」/ "Add Task" in both locales. Key names are untouched and
  the flattened key-count anchor stays at 837 — values only.
  `chat.multi_agent_card.title` (「🤝 多智能体协作任务」/ "🤝 Multi-agent
  collaboration task") is **kept** per adjudication A5: it labels the
  run's task card in the conversation flow, not the entry button.

### Tests

- The four assertions pinning the old strings —
  `ui/tests/test_issue141_run_badge_inbox.mjs` L56/L65 and
  `ui/tests/test_issue164b_entry.mjs` L224/L228 — were updated to the
  new values in the same commit; `npm test` is green across 33 suites,
  including the 837 key-count anchor and the dist-sync gates.

### Docs

- Eight tracked-document references to the old button name were synced
  to the new name: `docs/main-soul.en.md` and `docs/main-soul.zh-cn.md`
  (1 each) and `deploy/skills/mw-task-dispatch/SKILL.en.md` /
  `SKILL.zh-cn.md` (3 each); `tools/i18n_docs_sync.py --strict` is
  green.

### Notes

- Verification: review PASS, tests READY (T-1..T-5), doc audit PASS
  with zero blockers — old-name residue in user-visible copy is 0
  (A5 exempt), the dist rebuild is byte-reproducible (sha256
  `3aef09bf6d92af2a87fba0a377c68a43855d9336525c747b9f5799d0a12c259b`,
  identical before and after a clean rebuild), real-Chromium rendering
  shows the new name in both locales (top bar / modal / empty states),
  and an end-to-end modal submit against an isolated backend landed in
  the queue. Notes live under the task workspace
  `docs/rename-20261105/` (`REVIEW.md`, `TEST-REPORT.md`,
  `DOC-AUDIT.md`).
- Deployment: nothing here is live until the user pulls and re-installs;
  after deploying, confirm the untracked `mw/ui_dist` copy's stamp
  `build_md5` matches `ui/dist` (TEST-REPORT O-3), otherwise browsers
  may still serve the old UI.
- Known non-issues kept by adjudication: source/test comments still
  naming the old button (O-1, not a violation per ANALYSIS B5/B6/D4)
  and the retained card title (A5).

## Unreleased — Issue batch Z (2026-11-05): the hold feature gets its
operating surface — a Hold button on the active chain, a Resume button
on held rows, and the main-side hold protocol written down

Range: two commits `dd6591b` + `a6a2923`, i.e.
`3719078..a6a2923` (13 files, +510/−156). Frontend only plus docs —
**zero backend change**
(`git diff --name-only 3719078..a6a2923 -- mw/` is empty). The audit
corrections listed under "Docs corrections" and this entry itself were
added by the delivery-closure commits on top of that range.

### Added

- **A chain could be held by the backend but not by anyone** — issue #210
  shipped the `HOLD` state, the `/api/team-work/<run_id>/hold` and
  `/hold/resume` endpoints and the `schedule_linkage` linkage, but the
  console had no button for any of it and no document said how main is
  supposed to hold a chain. The active chain's current-task card now
  carries a **Hold** button (zh「挂起」/ en "Hold") and every held row in
  the history list carries a **Resume** button (zh「恢复」/ en "Resume");
  both go through the existing `setConfirm` second-confirmation dialog,
  disable themselves while the request is in flight (a physical double
  click produces exactly one POST), and refresh the board afterwards.
- **The hold protocol is now written down for main** — `docs/main-soul.en.md`
  and `docs/main-soul.zh-cn.md` gained a `hold / resume` protocol section
  covering the six points the requirements listed: trigger (only on an
  explicit user instruction — main must never hold on its own), post-hold
  behaviour (no advance, no dispatch, check the run status on a knock),
  error handling (409 "another run is already running" is reported
  faithfully and main never auto-closes another run to free the slot;
  404 means check the run_id; `was_already:true` is acknowledged
  normally), acknowledgement (every call is reported back to the user),
  the boundary restated (hold ≠ abandon, hold kills no worker process and
  leaves `current_card_id` alone), and the schedule-linkage half-failure.
  `deploy/skills/mw-task-dispatch/SKILL.{en,zh-cn}.md` carry the two curl
  examples and the protocol summary in the same commit.

### Changed

- **17 new bilingual locale keys** (`tboard.hold_*` / `tboard.resume_*` /
  `tboard.confirm_hold_*` / `tboard.confirm_resume_*`), so the locale
  flatten anchor moved 820 → 837 and the `tboard` anchor 131 → 148, both
  languages in the same commit; the key sets stay symmetric at 837/837.
- **The `fmtApiError` call-site anchor moved 16 → 18** — the two new
  `catch` blocks call it as a fallback; the 409 business message is
  passed through from `e.message` instead, so the server's wording
  ("another run is already running") reaches the user rather than a
  generic client-error template.
- **The hold result is classified into three toasts** — idempotent
  (`was_already`), schedule half-failure (`schedule_linkage` starts with
  `failed`, warned rather than dressed up as success), and plain success.
- **The en `reply_conflict` toast wording was aligned with zh** (declared
  deliberately) — `tboard.reply_conflict` en read "Reply accepted, but ⚠
  {conflict}" while zh read 「已提交，但 ⚠ {conflict}」; en now reads
  "Submitted, but ⚠ {conflict}", a faithful translation of the zh
  wording. The zh string itself is unchanged; the two locales are now
  semantically identical.

### Docs corrections

- **The s6 documentation audit's five findings were fixed in the closure
  commits** — `design.md` §4.6 no longer claims the board has "no resume
  entry point" (the Resume button exists; the paragraph now describes it
  and adds the board hold/resume operating surface: button placement,
  second confirmation, user-initiated-only outside the 5s poll, the
  three-toast classification and the 17 locale keys); the §11.7 endpoint
  table's two hold rows now list `frontend (TasksBoardView)` in their
  Called-by column; the stale `runStatus()` comment in
  `ui/src/views/TasksBoardView.jsx` that still said "no resume action
  entry" was rewritten and folded into `dd6591b` itself — the commit that
  had introduced the contradiction and already carried the `ui/dist`
  rebuild (the minifier strips comments, so the bundle is byte-identical
  either way, md5 `4981db03…`, keeping `check_dist_sync` C4 green); and both
  `mw-task-dispatch` SKILL locales gained the sixth protocol bullet
  (Schedule linkage / 排期联动) their "verbatim in sync with main-soul"
  claim had been missing.

### Notes

- **Verification** — `python3 tools/i18n_docs_sync.py` exits 0; the new
  guard `ui/tests/test_issue210_hold_buttons.mjs` passes 10/10; the
  backend hold guards pass 23 passed / 2 skipped (the skips are the
  environment's missing cron venv, not a defect); `cd ui && npm test` is
  green over 33 suites; `deploy/check_dist_sync.sh` reports C1/C3/C4 green
  and C2 red on a pre-existing local runtime-copy drift unrelated to this
  batch; the tracked `ui/dist/index.html` rebuilds byte-identically
  (md5 `4981db03c8b5181f2941ad40879a505a`).
- **Deployment** — this batch changes the console bundle and the deploy
  skill / SOUL templates: run `git pull`, then `./deploy/install.sh`.

## Unreleased — Issue batch Y (2026-11-04): three doc-sync corrections
close the X-batch audit's historical-legacy items, and one English-only
fix keeps the root-doc language gate green

Range: four commits `c3cd580` + `24c70a5` + `1f02cb4` + `4463864`, i.e.
`9db0edc..4463864` (4 files, +15/−9). Docs only — zero code, zero UI.
This entry and the `DEPLOY.md` §5 trigger-condition addition listed under
"Notes" were added by the delivery-closure commit on top of that range.

### Docs

- **`design.md` §11.7 now registers `/api/workers/live` (#221)** — the endpoint
  has existed since `745b76a` (SSE-FIX-F2) and was never listed in the
  authoritative endpoint table. The new row names the read-only
  `sse_bridge` in-memory snapshot (`live[]` + `active_run_ids`), records that
  it performs **zero health probes** and deliberately does not reuse
  `/api/workers`, and notes that the route must be registered before the
  `/api/workers/` prefix match (`mw/console.py:5167-5170`). Called by: the
  DashboardView worker-live card (`ui/src/views/DashboardView.jsx:184`) and
  the reaper knock path.
- **The orchestration skill's launch request body names the key the API
  actually reads (#222)** — `team-work-chain-orchestration` (both locales)
  wrote `workflow_id / session_id / project_workspace / steps`, but
  `api_team_work_launch` (`mw/console.py:907`) reads `initial_task` (required,
  400 when missing), `session_id` (required), `steps` (non-empty array) and
  the optional `project_workspace` — it never reads `workflow_id`. Both
  locales now say `initial_task / session_id / project_workspace / steps`.
  The two places that describe `workflow_id` as *user input* and as
  *silently ignored by launch* are unchanged: they describe reality.
- **`DEPLOY.md` §5 no longer claims the console upgrade is atomic (#223)** —
  the sentence predated issue #125 and contradicted the same document's own
  "#125 route A" paragraph. `mw/` is a single directory bind mount, so
  `git pull` + restart applies the Python proxy immediately, but the
  frontend bundle is served from a deploy-time copy (`install.sh` copies the
  tracked `ui/dist` build into `mw/ui_dist/`), so new UI only takes effect
  after `./deploy/install.sh` has rebuilt that copy. The stale-browser-cache
  remedy is unchanged.

### Fixed

- **The new endpoint row was written in Chinese and flipped the root-doc
  language gate** — the first draft of the §11.7 row introduced 34 CJK
  characters into `design.md`, turning `tools/i18n_docs_sync.py` from exit 0
  into exit 1 (F1: root docs are English-only outside code blocks). The row
  is now English with identical semantics; `i18n_docs_sync.py` exits 0.

### Notes

- **Verification** — AC-Y1/Y2/Y3 criteria re-run independently (the
  `/api/workers/live` row is present with four columns and matches the
  `mw/console.py:3380` docstring; both locales' launch key lists are
  `initial_task`-based with zero `workflow_id` residue; the old
  "always applies the Python" wording is gone and the stale-browser-cache
  remedy is preserved). `tools/i18n_docs_sync.py` exits 0; `pytest` is
  1251 passed; `cd ui && npm test` is green end to end (32 guard files).
  `deploy/check_dist_sync.sh` still reports C2 RED — a pre-existing local
  runtime-copy drift, unrelated to this batch (the batch touches no `ui/`
  or `mw/` file).
- **`DEPLOY.md` §5 quick path now names the frontend trigger (audit Y-3)** —
  the batch introduced the backend/frontend two-path distinction in the
  explanatory paragraph but not in the operational trigger list, so the
  closure commit adds the third trigger class: a pull that changes the
  tracked frontend artifact (`ui/dist/index.html` / `ui/src`) requires
  re-running `./deploy/install.sh`, because `git pull` + restart does not
  refresh the `mw/ui_dist` deploy-time copy.
- **Deployment** — this batch changes documentation only; no container
  restart is required for it to take effect.

## Unreleased — Issue batch X (2026-11-04): the console grows a read-only
dashboard tab, and the new-task entry is unified on the inbox

Range: four commits `42b71a8` + `422631c` + `8018fc1` + `2f04708`, i.e.
`7dc07e6..2f04708` (12 files, +799/−140). This entry and the `SKILL.en.md`
button-label fix listed under "Notes" were added by the delivery-closure
commit on top of that range.

### Added

- **A read-only dashboard tab (#220 batch requirement)** — the console NAV
  gained a "总览/Dashboard" tab (second position, right after the inbox and
  before the kanban, heroicons chart-bar). `ui/src/views/DashboardView.jsx`
  answers five questions with five read-only cards: **C1** system health (the
  reaper heartbeat tri-state lamp on the real `dot-ok/dot-bad/dot-dim` classes
  + `auto_execute` badge + a countdown that ticks locally each second and
  re-calibrates from the server `ends_at`), **C2** active chains (the ACTIVE
  team-works list with the board's own token-label semantics), **C3** inbox
  queue (frontend aggregation of `schedule/tasks`; done counts only the last
  24h; a yellow badge appears when holds > 0), **C4** worker liveness (a
  direct `/api/workers/live` call inside the component behind an `r.ok` gate —
  deliberately not the full `/api/workers` probe), and **C5** recent closures
  (`include_closed`, filtered to CLOSED/ABORTED, sorted by `closed_at` desc,
  top 5). One 5s timer drives all five cards, paused while `document.hidden`
  and refreshed immediately on `visibilitychange`. 32 new bilingual keys (the
  locale flatten anchor moved 788 → 820, per the INV-09 precedent); the new
  guard `ui/tests/test_dashboard_view.mjs` (T1..T12, wired at the tail of
  `npm test`) pins the five-card contract, including counter-anchors for the
  M-1/M-2/D-1 regressions. The default landing tab is still the inbox.

### Fixed

- **The reaper lamp was invisible (M-1)** — C1 used `bg-green/bg-red/bg-slate`
  classes that have no CSS rules in the bundle, so the lamp rendered as
  transparent dots; it now uses the same `dot-ok/dot-bad/dot-dim` set as the
  top bar, verified in both themes.
- **A failing `/api/workers/live` looked like an empty queue (M-2)** — C4's
  bare fetch ignored the response status, so a 500-with-JSON landed as the
  silent "no live workers" empty state; it now checks `r.ok` and falls into
  the error state with a working retry button.
- **Dashboard interpolations rendered literally (D-1, P0)** — the new locale
  entries used `{{n}}` double braces while this repo's i18next is configured
  for single-brace interpolation (`{x}`), so the countdown, card counts and
  token figures showed as literal `{{n}}` / `{{assignee}}` / `{{status}}`;
  all dashboard entries now use the repo convention (zero double braces in
  both locales and in `dist`, guard anchor T12).
- **C2 token totals always showed 0 (D-2)** — `fmtTokens` was handed the
  `token_total` dict instead of a number and its `typeof n !== 'number'`
  guard returned `'0'` for every run; C2 now uses a local `runTokenLabel`
  following the TasksBoardView dict semantics, showing "—" when a total is
  unavailable instead of a fake 0.

### Docs

- **The skill's new-task entry is now the inbox (X-1, #220)** —
  `deploy/skills/mw-task-dispatch` and `team-work-chain-orchestration` (all
  four bilingual files) now state that the only call point for creating a new
  Team Work task is enqueueing via `POST /api/schedule/tasks` — the same entry
  as the web console's start-teamwork button — with the mainline
  `inbox任务 -> 启动 -> 创建run -> 创建卡片`; `launch` is re-characterised as
  the execution mechanism after a trigger, not the new-task entry. The
  orchestration sections (launch response, steps registration, advance
  rotation, settlement) were left untouched per the zero-deletion rule.

### Notes

- **en skill button label fixed in this closure commit (B-1)** — the two
  sentences `42b71a8` added to `SKILL.en.md` referred to the console button by
  its Chinese name, contradicting the same file's existing English wording and
  the `en.json` label; they now read `"Start multi-agent collaboration"
  button`. `SKILL.zh-cn.md` keeps the Chinese label, matching `zh.json`.
- **Verification** — AC-X1 criteria 1-5 all PASS (static re-run on the batch
  range); the dashboard acceptance turned green after the `2f04708` D-1/D-2
  fixes; `cd ui && npm test` is green end to end (32 guard files, the
  dashboard guard at 12/12), the locale flatten sets are symmetric at
  820/820, and `tools/i18n_docs_sync.py --strict` exits 0.
- **Deployment** — this batch changes the console bundle and the deploy skill
  templates: run `git pull`, then `./deploy/install.sh`. **None of this batch
  is live until the user pulls, installs and restarts.**

## Unreleased — Issue batch W (2026-11-04): the dist gate now catches source
drift, the chat renders every message exactly once, and main confirms relay receipts

Range: six commits `e72bc04` + `be3a0da` + `532bacc` + `f24b469` + `6b886e5` +
`1a73abb`, i.e. `0c2fbc4..1a73abb` (8 files, +444/−108). This entry and the
`deploy/verify.sh` / `DEPLOY.md` gate-wording syncs listed under "Notes" were
added by the delivery-closure commit on top of that range.

### Fixed

- **A chat reply could be rendered two (even three) times (#216)** — fixed in
  two progressive commits. `f24b469` unified the dedup source of truth on
  `seenIdsRef` and added a content-level fallback for the user echo; the
  acceptance run then proved the assistant half was still broken (`D-W-1`): the
  SSE `assistant.completed` registers a gateway string id (`msg_…`) while the
  polling tick filters on console integer ids — two namespaces that never
  intersect, so the registration never hit and the first 4s tick after the turn
  closed re-appended the streamed reply (the first bubble carried the decode
  speed, the duplicate did not). `1a73abb` fixes the root cause by giving the
  assistant echo the same content-level fallback as the user echo inside the
  tick's append updater — namespace-agnostic, one-shot, and it never swallows a
  later same-text message. New guard `ui/tests/test_issue216_dup_render.mjs`
  (T1..T7, wired into `npm test`) pins both fixes, including T6 which replays
  the real 170 id shapes; the guard was verified red on `f24b469` (T6/T7 fail,
  assistant bubbles = 2) and green on `1a73abb`. Retested on the 170 machine:
  user bubble exactly 1, assistant body exactly 1, decode speed exactly 1, no
  duplicates after +22s, a repeated same-text message is not swallowed, reload
  renders history cleanly. Both fix commits rebuild `ui/dist` in the same commit.
- **The dist gate had a blind spot for source drift (#215-1)** —
  `deploy/check_dist_sync.sh` grew from three checks to **four**: new C4 turns
  red when `ui/src`'s last commit is newer than `ui/dist`'s and they are not
  the same commit (the exact shape of DEF-V-1: source changed, artifact not
  rebuilt). A same-commit rebuild stays green, and shallow clones / non-git
  directories are SKIPPED rather than falsely red. C1/C2/C3 logic is untouched.

### Tests

- **The manual runner missed the V-batch cases (#215-3)** —
  `tests/test_team_work_ledger.py`'s `main()` entry gained the three
  `tmp_path`-style V-batch cases via a `tempfile` adapter (18 → 21 cases, all
  executed, not silently skipped); the pytest path stays at 27 passed.
- **The 213/214 inbox guard ran nowhere (#215-4)** —
  `ui/tests/test_issue213_214_inbox_detail_hold.mjs` is now wired into the
  `ui/package.json` `test` chain (13/13 PASS inside `npm test`).

### Docs

- **main's SOUL now instructs a relay receipt (#217)** — both
  `docs/main-soul.zh-cn.md` and `docs/main-soul.en.md` gained a hard
  instruction: right after reading a worker report and ruling on the card,
  `POST /api/relay/confirm` once with `{"task_id": "<task_id>"}` (expects 200
  `{"ok": true, ...}`; idempotent; 400/404 distinguishable). This clears
  `notify_confirmed_at` and the backoff/dead-letter fields, removing the
  avoidable run-level empty-slot knock on the chain-tail card stuck behind a
  fully-synchronous 200 that never arrives (#205 residue).

### Notes

- **Gate wording synced in this closure commit** — `deploy/verify.sh`'s dist-sync
  failure hint now says C1/C2/C3/C4, and `DEPLOY.md`'s gate description lists
  the fourth condition (src↔dist source drift).
- **Verification** — the W-batch acceptance passed AC-1..AC-5 (AC-4 after the
  `1a73abb` fix and the 170 retest); `cd ui && npm test` is green end to end,
  `tests/test_team_work_ledger.py` passes 27/27 under pytest and 21/21 under
  its manual runner, and the static review found 0 MAJOR / 0 MINOR.
- **Deployment** — this batch changes the console bundle and the deploy gate:
  run `git pull`, then `./deploy/install.sh`. **None of this batch is live
  until the user pulls, installs and restarts.**

## Unreleased — Issue batch V (2026-11-04): the inbox shows a task's detail,
and a frozen run is visible as "On hold"

Range: five commits `385bc3c` + `22645ff` + `aea925b` + `e2a50ce` + `bd37e3f`,
i.e. `b2f7e2c..bd37e3f` (`git rev-list --count b2f7e2c..HEAD` = 5). This
entry and the `design.md` / `DEPLOY.md` registrations listed under "Notes"
were added by the delivery-closure commit on top of that range.

### Fixed

- **The inbox never showed what a task actually was (#213)** — clicking a row's
  content area now expands the task's full `detail` in place (a chevron marks
  the state, `aria-expanded` carries it, Enter/Space toggle it, the action
  buttons stop propagation so they never toggle the row by accident). Long
  details scroll inside a 240px panel instead of being cut off, and an empty
  detail renders an explicit empty state.
- **A frozen run and a frozen inbox task were invisible (#214)** — a HOLD run
  now appears in the run list under both the `include_closed` and the
  `include_archived` projections (the default ACTIVE-only projection is
  unchanged), and it carries an "On hold" badge in the board's history. The
  inbox renders held tasks in their own group directly above the "Not
  started" group, so a held task sits at the top of the pending stack without
  ever entering the execution queue.
- **A failed ledger migration was swallowed (#214)** — the ledger's schema
  migration used to discard sqlite errors, which could leave a half-migrated
  database running unnoticed. It now raises instead: the migration is
  transactional, verifies the row count, copies columns by explicit
  intersection, and a failure aborts the console request rather than leaving
  the old schema in place. DEPLOY.md §5.4 and the §4 troubleshooting rows
  were rewritten to this fail-loud posture in the delivery-closure commit
  (a failed migration raises `RuntimeError`, `Ledger()` construction fails,
  the transaction rolls back, and console endpoints answer `500
  internal_error` — the process does not crash). The pre-migration backup
  (`ledger.db.pre-hold-migration`) and the
  verification query are unchanged.

### Notes

- **Five new bilingual keys** (`schedule.detail.*`, `schedule.group.hold`,
  `schedule.state.hold`, `tboard.run_status_hold`); the locale key sets stay
  symmetric at 788/788 and the `tboard` subset at 131.
- **Verification** — the V-batch acceptance run passed all 14 criteria; the
  new frontend guard passes 13/13, `tests/test_team_work_ledger.py` passes
  27/27, and the migration was re-verified against a hand-built legacy
  database (both the pre-HOLD schema and the "schema already current but
  `user_version` still 0" case) with the row count preserved.
- **Deployment** — this batch changes the console server, the ledger store and
  the console bundle: run `git pull`, then `./deploy/install.sh`, and restart
  the container. **None of this batch is live until the user pulls, installs
  and restarts.** The runtime bundle copies (`/share_workspace/ui_dist` and
  `mw/ui_dist`) still hold the previous build until `install.sh` syncs them:
  after deploying, `deploy/check_dist_sync.sh` must report GREEN, and the
  three V-batch acceptance points — inbox detail expand/collapse, the hold
  group above the pending group, and the board's HOLD badge — must be
  re-verified on the deployed instance. The deployment itself is the user's
  action.

## Unreleased — Issue batch U (2026-11-04): a Team Work run can be frozen and thawed, and the chat shows the LLM's decode speed

Range: three commits `9b8a1fb` + `d353158` + `5048815`, i.e. `8293fce..5048815`
(`git log --oneline 8293fce..5048815 | wc -l` = 3).

### Fixed

- **A stuck card could only be escaped by aborting the whole chain (#210)** — issue #210 asked
  for a `hold` state on the run: the chain stops advancing, the reaper stops scanning it, the
  run's inbox task goes to `hold` too, and the next inbox task starts its countdown normally;
  a held run does not count as "the one running task" in any uniqueness check. `team_work_runs.status`
  gains `HOLD` (SQLite cannot ALTER a CHECK ⇒ table rebuild with a backup, a row-count check and
  an explicit transaction), `schedule_tasks.status` gains `hold` (schema v2 → v3, same discipline).
  Two endpoints: `POST /api/team-work/<run_id>/hold` (ACTIVE→HOLD; the worker process is **not**
  killed and `current_card_id` is left alone — freezing means "stop advancing", so a worker that
  finishes naturally still settles into the ledger and the relay delivers after the resume) and
  `POST /api/team-work/<run_id>/hold/resume` (HOLD→ACTIVE; a second ACTIVE run ⇒ 409 via the
  partial UNIQUE index; the held inbox tasks return to `pending` at the queue head,
  `added_at = min(pending.added_at) − 1`). Holding is idempotent; a HOLD run may still be closed
  or archived. The reaper needed **zero** code change — HOLD is not ACTIVE, so every scan surface
  stops naturally.
- **The chat page never showed how fast the model was decoding (#212)** — the console now shows a
  live approximate `tok/s` derived from the arrival intervals of the SSE `assistant.delta`
  events (a three-second sliding window), calibrated after the turn against the session's
  `output_tokens` for the exact figure; reasoning tokens are reported separately. Five new
  bilingual keys (`chat.decode_speed.*`); the backend is unchanged.

### Notes

- **#210 and #212 are implemented but not yet deployed** — production still runs the `8293fce`
  bundle. Post-deployment re-verification points: the two hold endpoints answer, the inbox task
  follows the run into `hold` and back to the head of the pending queue, and the decode badge
  appears next to the assistant's output. Grep-able markers after deployment: `team_work.held`
  and `team_work.resumed` in the ledger event stream; `chat.decode_speed` in the bundle.
- **Migration behaviour on upgrade (issue #210)** — the first write connection on an existing
  `ledger.db` / `schedule.db` runs the table rebuild automatically. `ledger.db` is backed up to
  `${MW_HOME}/ledger.db.pre-hold-migration` beforehand; the rebuild runs in an explicit
  transaction with a row-count check and rolls back on a mismatch. See DEPLOY.md §5.4 for the
  operator's view.
- **Verification** — the re-test report is a pass (0 P0 / 0 P1 / 1 P2, the P2 fixed by the
  third commit): #210 13/13 HTTP cases plus 25/25 reaper-guard cases with the failure-set
  difference against the baseline empty, #212 verified end-to-end in real Chromium with the
  backend untouched, the i18n key sets symmetric at 783/783, and the bundle reproducible from
  source (md5 `1fe462353afd7c08f73d7244f1c6d537`).
- **Deployment** — this batch changes the console server, the schedule/ledger stores and the
  console bundle, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the
  container. **None of this batch is live until the user pulls, installs and restarts.**

## Unreleased — Issue batch T (2026-11-03): the multi-agent collaboration dialog gets an attachment channel, and the #202 UI package closes after production re-verification

Range: two commits `ab95085` + `c9b3526`, i.e. `a1b22d1..c9b3526` (`git log --oneline a1b22d1..c9b3526 | wc -l` = 2). One backend-contract commit (#211 guards, zero production-code change) and one frontend feature commit (#211 dialog attachments + bilingual keys). This entry and the `design.md` / `DEPLOY.md` / allowlist registrations listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `ab95085` — `test(#211): 弹窗附件上传后端契约守护测试 —— /api/upload 落盘+绝对路径+20MB 闸、build_dispatch_message 附件清单原文透传、schedule detail 多行往返零截断 (后端零生产代码改动, 契约锁死)` — the new guard `tests/test_issue211_upload_contract.py` (174 lines, 10 cases, 27 assertion points: upload lands on the shared volume with an absolute path and byte-identical content, bare-base64 compatibility, the 20 MB gate rejects 20 MB + 1 without writing the file, the exact-20 MB boundary passes, fixed error messages, `build_dispatch_message` forwards the attachment list verbatim (200-line detail not truncated), store and API round-trips). 1 file, +174/−0.
- `c9b3526` — `feat(#211): 发起多智能体协作弹窗附件上传前端+双语 —— 选择即上传复用 /api/upload (20MB/5 个前端预检, 上传中/失败/超限三态 t() 文案), detail 按 s4 契约 ATTACH_DETAIL 格式追加附件绝对路径清单 (buildTeamWorkDetail 纯函数), open/close 弹窗清态; i18n 双语 8 键对称 (en/zh-cn); 守护 test_issue211_teamwork_attach.mjs 22 断言挂入 npm test (键数锚 770→778, #202 三字段正则随 detail 取值改拼装函数同步放宽); dist 重建同步` — `ui/src/views/ChatView.jsx` (+133/−2), `ui/src/i18n/locales/{en,zh-cn}.json` (+8 `attach_*` keys each), the new guard `ui/tests/test_issue211_teamwork_attach.mjs` (238 lines, 22 cases), `ui/tests/test_issue58_tokens.mjs` (key-count anchor 770→778, INV-09 precedent), `ui/tests/test_issue202_ui_pkg.mjs` (the AC-R2-5 regex follows the new `detail:` value shape), `ui/package.json` (guard wired into `npm test`, 27→28 suites), `ui/dist/index.html` (rebuilt). 8 files, +560/−164.

Aggregate over the range: `git diff --shortstat a1b22d1..c9b3526` reports 9 files changed, 734 insertions(+), 164 deletions(-) (excluding the rebuilt bundle `ui/dist/index.html`: 8 files, +572/−6).

### Fixed

- **The multi-agent collaboration dialog had no attachment channel (#211)** — the Team Work dialog could only queue a text requirement, so files had to be pasted into chat first. The dialog now has a fourth field: files upload **on selection** via the existing hardened `POST /api/upload` endpoint (zero backend production-code change — `mw/` diff is empty), with a 5-file / 20 MB front-end pre-flight and uploading / upload-failed / over-limit feedback in both locales (8 new symmetric i18n keys under `chat.team_work_modal.attach_*`). On submit the queued `detail` keeps the raw requirement text and appends the attachment section as a protocol block — `<requirement text>` / blank line / `【附件】` / one `- <absolute path>` line per file — built by the pure function `buildTeamWorkDetail`, byte-locked to the backend contract constant `ATTACH_DETAIL` (a cross-language guard extracts the constant from the Python contract file and compares verbatim, so format drift between front and back always turns red). The schedule engine forwards `detail` verbatim into the first dispatch message and the receiving worker reads the listed paths from the shared volume. Guards: `tests/test_issue211_upload_contract.py` (10 cases) + `ui/tests/test_issue211_teamwork_attach.mjs` (22 cases); the re-test ran the full chain on an isolated instance in real Chromium (upload → land → byte-identical → queue → detail round-trip → worker-side read, independent script 16/16 PASS) and all 7 mutation controls turned the guards red as required.

### Changed

- **Test-surface anchors followed the new value shape** — the `test_issue58_tokens.mjs` key-count anchor moved 770→778 (INV-09 chain discipline); `test_issue202_ui_pkg.mjs`'s AC-R2-5 regex relaxed from the literal `detail: task,` to `detail:` because the value is now `buildTeamWorkDetail(task, twFiles)` (the three-field queue-structure assertion keeps its intent; the value shape is guarded by `test_issue211_teamwork_attach` T4 — guard ownership registered in the file comment); `ui/package.json` wires the new guard into `npm test` (27→28 suites).

### Notes

- **#211 is merged but not yet deployed** — production still runs the `a1b22d1` bundle (measured via the read-only `ui_stamp`), so the dialog attachment interaction is **unverified on production**. Post-deployment re-verification points: the attachment section renders in the dialog, `POST /api/upload` lands files under `/share_workspace/uploads`, and a worker container reads an attached file by absolute path (including the `【附件】` block's readability on the English deployment). Grep-able bundle markers after deployment: `attach_too_many`, `【附件】`.
- **#205 was investigated, not fixed** — the S-batch investigation stands; the plain-language answer was posted to the issue and the five fix proposals F1–F5 await the user's per-item decision. No #205 code change in this batch.
- **#210 (run hold): plan delivered, implementation deferred by main's adjudication to the next batch** — rationale: the schema CHECK migration wants its own window and the change surface couples with the pending #205 F-items (plan in the batch's PLAN doc §3). (implemented in the U batch — see the entry above)
- **#192 closed per the user's ruling** — the user answered on the issue (2026-10 comment thread, 2026-11-03): the upstream problem is not to be pursued; everything our side can do is done. Our-side disposition (O-batch workaround) stays; no upstream ticket will be filed.
- **#202 production re-verification passed and the issue closed** — the UI change package (R-batch `2785fcb` + `7655054`) was re-verified on the deployed instance (`a1b22d1`, bundle byte-identical to repo dist): all five acceptance points PASS with real-Chromium behaviour assertions (48 screenshots), zero regressions; two P3 baseline observations (locale emoji residue, one inline svg) are pre-existing and do not block closure.
- **#162 / #133 red lines untouched** — user-deferred items; zero contact this batch.
- **Review P2 observations deferred** — the review passed the batch (0 P0 / 0 P1) with two non-blocking P2s (P2-1 the PLAN whitelist template should pre-list the guard system's inevitable carriers; P2-2 the cross-language contract lock's regex extraction is a brittle coupling to revisit if the contract file moves). Main adjudicated both to later batches; they did not block this merge.
- **Documentation registrations shipped with this entry (doc-audit D1–D9 carried)** — the attachment-list marker `【附件】` is now registered as a shared protocol literal in all three registers (`design.md` §10, `DEPLOY.md` shared-literals list, `tools/i18n_allowlist.txt`, precedent `inbox_running` from the R batch); `design.md` gained a §11.2 subsection for the dialog's four fields, the attachment protocol, the 5-file/20 MB boundaries and the orphan-file posture, and the `/api/upload` row in §11.7 was filled out to neighbour-row spec; the stale "the two `【…】` markers" count became a pointer to the §10 register; the allowlist tail counts were corrected (44→42 console keys, 539→778 UI keys); the SOUL/dispatch-SKILL button labels were aligned to the shipped labels ("Start multi-agent collaboration" / 「发起多智能体协作」); the orchestration SKILL's English side gained the missing "main's root-cause note is a hypothesis" section its Chinese side already had. **Deferred by main's adjudication**: option B for `【附件】` (rendering the marker through bilingual entries instead of a hardcoded protocol literal) is a code change outside this closure's whitelist — scheduled for independent post-deployment evaluation.
- **Verification** — the re-test report is a pass (0 P0 / 0 P1 / 0 P2): #211 end-to-end 16/16 on an isolated instance with real Chromium, full-pytest failure-set diff against the baseline empty (added ∅; counts 1146 passed / 31 failed / 3 collection-errors, the nominal count delta vs the S baseline being the 10 new contract cases plus one known flaky `test_sse_bridge` case), `npm test` 28 suites green twice, the dist-sync gate green (bundle md5 `452b3979…` reproducible from source, no smuggling), and the i18n key sets symmetric at 778/778.
- **Deployment** — this batch changes the console bundle (`ui/dist/index.html`), so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. **None of this batch is live until the user pulls, installs and restarts.**

## Unreleased — Issue batch S (2026-11-03): chat keeps streaming while you switch sessions, the console stops echoing its internals, and the shadow-kanban fork gets a root-cause fix

Range: six commits `c52c27f` + `e1f7478` + `ac0f123` + `17dac94` + `e233da2` + `529e4b0`, i.e. `e7e0359..529e4b0` (`git log --oneline e7e0359..529e4b0 | wc -l` = 6). Two backend commits (#193, #191), two small frontend commits (#208, #198), one frontend focus-identity fix (#207) and one stream-detach feature (#209). This entry and the `design.md` correction listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `c52c27f` — `fix(#193): console.py 500 兜底 str(e) 回显收口 + L-O1-1 PUT/PATCH body 上限闸` — `mw/console.py` (six 500 fallbacks + PUT/PATCH body gate), the new guard `tests/test_issue193_500_leak_and_body_gate.py` (316 lines, 42 assertion points), `tests/test_cron_api.py` (ct1 updated to the new contract). 3 files, +370/−9.
- `e1f7478` — `fix(#191): kanban 影子库回落 —— HERMES_HOME 治本导出 + task 404 影子库排查提示` — `deploy/main_entry.sh` (+8, `export HERMES_HOME`), `mw/console.py` (task-404 hint), the new guard `tests/test_issue191_shadow_db_hint.py` (134 lines, 8 assertion points). 3 files, +147/−1.
- `ac0f123` — `fix(#207): App.jsx WebuiBtn/CoreFeaturesBtn 提升模块级 —— 组件身份稳定, 5s 心跳不再重建子树丢焦点` — `ui/src/App.jsx` (+57/−…), the new guard `ui/tests/test_issue207_module_level_btns.mjs` (70 lines), `ui/package.json`, `ui/dist/index.html` (rebuilt).
- `17dac94` — `feat(#208): inbox 卡片 meta 行显示 workspace/workflow 轻量标识` — `ui/src/views/ScheduleView.jsx` (+5), `ui/src/i18n/locales/{en,zh-cn}.json` (+3 keys each), the new guard `ui/tests/test_issue208_inbox_card_meta.mjs` (100 lines), `ui/tests/test_issue58_tokens.mjs` (key-count anchor 767→770, INV-09 precedent), `ui/package.json`, `ui/dist/index.html` (rebuilt).
- `e233da2` — `chore(#198): test_w10c 断言改正向成员风格 + hermes_webui_url_label 文案对齐可选语义` — `tests/test_issue131_webui_proxy.py`, `ui/src/i18n/locales/{en,zh-cn}.json`, `ui/dist/index.html` (rebuilt).
- `529e4b0` — `fix(#209): 流式中可切换 session —— 视图级摘流 (run 服务端继续)` — `ui/src/views/ChatView.jsx` (+113/−…), `ui/src/gateway.js` (+24), the new guard `ui/tests/test_issue209_stream_detach.mjs` (210 lines, 14 assertions), `ui/package.json`, `ui/dist/index.html` (rebuilt).

Aggregate over the range: `git diff --shortstat e7e0359..529e4b0` reports 18 files changed, 1188 insertions(+), 191 deletions(-) (excluding the rebuilt bundle `ui/dist/index.html`: 17 files, +1064/−67).

### Fixed

- **Switching sessions while a stream was running was impossible (#209)** — `switchSession` short-circuited on `busy`, and three gates (session-list button, workspace selector, new-chat button) were `disabled` while streaming. The browser has long been decoupled from the console–hermes process, so the gates came down and the view now **detaches** the stream instead: a three-layer detach (`gateway.js` event-exit filter on `activeSidRef` + `ChatView` generation guard `streamGenRef` + a local `abort()` that never calls `g.stop`) keeps the server-side run alive (#63 keep-alive semantics — the proxy drains the upstream to completion, logged as `downstream gone; draining upstream to completion`), while no residual token from the old stream can land in the new session's view. The same-session short-circuit stays; the failure path points `viewSidRef` back so a failed switch never self-detaches the still-shown session. Guards: `ui/tests/test_issue209_stream_detach.mjs` (14 assertions: real-import mock-fetch behaviour ×5 + source-shape ×9); the re-test reproduced zero-leak switching in real Chromium against a controllable slow SSE fake gateway, and both the review and the re-test turned the guards red with mutation controls.
- **A focused top-bar button lost focus a few seconds after focus (#207, the R batch's deferred D-2)** — `WebuiBtn` / `CoreFeaturesBtn` were defined inside the `App` component body, so every 5 s heartbeat re-render gave them a new function identity and React remounted the subtree. Both are now module-level with fully props-ified dependencies (`CoreFeaturesBtn` calls `useTranslation()` itself instead of closing over `App`'s `t`); JSX moved verbatim, zero render-semantics change. Guards: `ui/tests/test_issue207_module_level_btns.mjs` (5 assertions); the re-test kept real mouse focus on the trigger across 12 s (>2 heartbeat cycles, 19 real `/api/heartbeat` calls in the window) with `sameNode=true` throughout.
- **The console echoed exception text in 500 responses (#193)** — #176 (O batch) closed only the `do_POST` outer fallback; six same-shape leak sites remained: the `do_GET` / `do_PUT` / `do_DELETE` outer fallbacks (`str(e)` can carry absolute paths and stack fragments) and the three cron handlers' `_cron_assert_home` `ValueError` branches (the message embeds internal home paths). All six now return the fixed `internal_error` payload with the full stack kept server-side via `logging.getLogger("mw.console").exception(...)`. The L-O1-1 leftover also closed: `do_PUT`'s pre-read and `do_PATCH`'s entry (ahead of the `/webui` proxy branch that buffers the whole body) reuse the `POST_BODY_MAX_BYTES` = 64 MB gate — over-limit gets 413 `payload_too_large` with zero `rfile` reads, exactly-at-limit passes (strict greater-than, no boundary false-positive). The 422 `ValueError` branches keep their `str(e)` by design (issue scope is 500 only; a guard pins that they are not over-collapsed). Guards: `tests/test_issue193_500_leak_and_body_gate.py` (42 assertion points, source-level residue grep included) + the re-test's independent real-HTTP script (20/20 PASS).
- **Subprocess-created cards silently landed in a shadow kanban DB (#191)** — the hermes CLI resolves the kanban DB as `HERMES_KANBAN_DB` > `HERMES_KANBAN_HOME` > default hermes root, and the last falls back to `~/.hermes/kanban.db` when `HERMES_HOME` is unset; the deployment entry exported only the `MW_`-prefixed vars the CLI ignores, so a trimmed-env `hermes kanban create` wrote to a second DB with zero errors (real O-batch cases `t_be531e9f` / `t_5904fab3`). Root-cause fix: `deploy/main_entry.sh` now exports `HERMES_HOME=/opt/data` alongside `MW_KANBAN_DB`, inherited by every subprocess in the process tree; the console's task-404 message additionally carries a shadow-DB troubleshooting hint (contract preserved: 404 code, `task_id` echo, "不存在" semantics). Guards: `tests/test_issue191_shadow_db_hint.py` (8 assertion points).

### Changed

- **Inbox cards show a workspace / workflow tag (#208)** — the meta line (same 11.5 px `text-dim` tier as the timestamps, no new badge styling) now renders `工作区/Workspace` (empty workspace shows 「默认」/「default」) and `流程/Workflow` (`auto` de-emphasised at `opacity-60`); data side untouched — `GET /api/schedule/tasks` already returned both fields. Three new i18n keys in both locales (key sets stay symmetric at 770/770); the `test_issue58_tokens.mjs` key-count anchor moved 767→770 per the INV-09 chain discipline. Guards: `ui/tests/test_issue208_inbox_card_meta.mjs` (9 assertions).
- **The hermes-webui URL label says "optional" (#198)** — `hermes_webui_url_label` now reads 「hermes-webui 地址(可选)」 / "hermes-webui URL (optional)", matching the optional-override semantics #196 introduced; the same commit restyles `test_w10c`'s two assertions to the positive membership form (`("status", 302) not in h.headers_sent`) with zero semantics change — a mutation control (re-injecting the bare-`/webui` redirect defect) turns the restyled guard red.

### Notes

- **#205 was investigated, not fixed** — the s5 investigation (`docs/INVESTIGATION-S-205.md`, workspace-side) confirmed the main root cause on the relay side: a card stuck at `attempts=0` can be silently dropped from the delivery surface through three leak paths (429 treated as backpressure and never counted, `reaper.py:946-966`; inflight-claim suppression with no trace, `:857-858`; daemon-thread kill with no record, `:1134`), after which the bounded knock loop (#103/#177) keeps "knocking" on a card that will never be re-delivered. The knock logic itself behaves as designed and needs no fix. Five fix proposals (F1–F5) are registered for the user to confirm before a fix card is scheduled; the batch deliberately ships **no** #205 code change.
- **#206 / #202 fixes are in `main` but await deployment re-verification** — both were fixed and merged in the R batch (this batch's tip contains them); they stay open until the user pulls, installs and restarts, then re-verifies on the deployed instance.
- **Review P2 observations deferred** — the s7 review passed the batch (0 P0 / 0 P1) with three non-blocking P2 observations (P2-1 `do_PATCH`'s Content-Length parse sits outside the outer try, style inconsistency only; P2-2 the #191 404 hint is a static string, registered for the record, not a leak site; P2-3 the #209 generation-guard count assertion is a lower bound). Main adjudicated all three to be handled opportunistically in later batches; they did not block this merge.
- **Documentation corrections shipped with this entry** — `design.md` §6.6's one-kanban.db constraint now records the hermes CLI resolution order, the `~/.hermes/kanban.db` shadow fallback and the `HERMES_HOME` export (issue #191). No `design.md` clause existed for #193's error-response surface (the console's 500 fallback contract is not documented there), so nothing else needed syncing.
- **Verification** — the re-test report is a pass: all six fixes measured green on real Chromium / real HTTP on isolated instances (production untouched), the full-pytest failure-set diff against the baseline is empty (added 0; the single nominal difference is a byte-identical pre-existing flaky case in `test_sse_bridge.py`, red on both sides), `npm test` ran twice all green (27 suites), and the dist-sync gate is green (`ui/dist` md5 `82bf574a…` identical at start and end). The review independently re-ran four mutation controls, all turned red as required.
- **Deployment** — this batch changes the console server (`mw/console.py`), the deployment entry (`deploy/main_entry.sh`) and the console bundle, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. Grep-able markers after deployment: `internal_error` in `mw/console.py`, `export HERMES_HOME` in `deploy/main_entry.sh`, `detachStream` in the bundle. **None of this batch is live until the user pulls, installs and restarts.**

## Unreleased — Issue batch R (2026-11-02): the countdown stops while an inbox task is running, and the console opens on the inbox with a global add-task overlay

Range: three commits `adde233` + `2785fcb` + `7655054`, i.e. `b0fd1cb..7655054` (`git log --oneline b0fd1cb..7655054 | wc -l` = 3). One backend commit (#206, the countdown's "in progress" criterion), one frontend commit (#202, the UI change package R1–R4), and one fix-up commit closing the re-test's only P2 (D-1: the modal's close-focus restore failed on `autoFocus` dialogs). This entry and the `design.md` corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `adde233` — `fix(#206): inbox 倒计时进行中判据改为「有进行中任务」口径 — _busy_reason 第一判据 = schedule_tasks 存在 running 行 (新码 inbox_running)` — `mw/schedule.py` (+32/−2), `design.md` (+13/−5), `tests/test_issue206_inbox_busy_gate.py` (new, 254 lines).
- `2785fcb` — `feat(#202): web 控制台 UI 改动包 R1~R4 — 默认首页固定 inbox + 添加任务弹框全局 overlay 不切 tab (portal) + 走查 P0 全 5 项/P1 白名单 10 项 … + icon 统一 SVG 体系 (icons.jsx, 状态徽章/关闭/加号/emoji 位全换) + 守护套件 test_issue202_ui_pkg 37 断言 + 既有测试锚适配 ×4; dist 同步 md5 恒等` — `ui/src/App.jsx` (+24/−39), `ui/src/components/icons.jsx` (new, 54 lines), `ui/src/components/ui.jsx` (+37/−8), `ui/src/index.css` (+62/−12), `ui/src/views/ChatView.jsx` (+41/−26), `ui/src/views/TasksBoardView.jsx` (+55/−25), `ui/src/views/WorkersView.jsx` (+14/−13), plus touch-ups in `FileDrawer.jsx` / `FilePreview.jsx` / `CronView.jsx` / `ScheduleView.jsx` / `WorkflowsView.jsx`, `ui/index.html`, `ui/tailwind.config.js`, `ui/package.json`, the new guard `ui/tests/test_issue202_ui_pkg.mjs` (123 lines), four existing test-anchor adaptations (`test_issue132_waiting_sub` / `test_issue_l_d1_filedrawer_refresh` / `test_issue_m169_runtime_fs` / `test_q195_toast_autohide`), `ui/dist/index.html` (rebuilt). 21 files, +607/−285 excluding the rebuilt bundle.
- `7655054` — `fix(#202): D-1 回流 — Modal 关闭回焦在带 autoFocus 弹框失效 (AC-R3-4 闭环)` — `ui/src/components/ui.jsx` (+12/−1), `ui/tests/test_issue_d1_modal_focus.mjs` (new, 198 lines), `ui/tests/test_q195_toast_autohide.mjs` (+9/−4, a pre-existing timing flake fixed on the way: the timer assertion now uses the monotonic clock), `ui/package.json`, `ui/dist/index.html` (rebuilt).

Aggregate over the range: `git diff --shortstat b0fd1cb..7655054` reports 25 files changed, 1124 insertions(+), 296 deletions(-) (excluding the rebuilt bundle `ui/dist/index.html`: 24 files, +973/−156).

### Fixed

- **The next task's countdown kept ticking while an inbox task was running (#206)** — `_busy_reason()` only looked at ledger ACTIVE runs and the gateway probe, so during the window between a task being delivered to main and main expanding it into cards — when no run row exists yet — both criteria were blind and the next queued task's countdown kept ticking (and `run-now` even accepted a fire). The first criterion is now "the inbox has a `running` row" (`store.list_by_status("running")` non-empty ⇒ new `busy_reason` code `inbox_running`, reusing the existing `schedule.err_run_busy` message in both locales — zero new i18n keys); the ACTIVE-run check stays as the second criterion. A `running` row that never converges (the run row never appears, e.g. after a process restart) is a registered residual risk: the engine warns once after 2× the stream hard cap and does **not** auto-revert to `pending` — automatic reversion is an open decision (OQ-R1), now registered in `design.md` §4.4. Guards: `tests/test_issue206_inbox_busy_gate.py` (new, 8 cases); the re-test reproduced the original defect on the baseline with a control group (countdown not blocked / resume re-arms immediately / run-now not rejected) and confirmed the fix end-to-end over real HTTP (`countdown: null`, `busy_reason: "inbox_running"`, run-now 409); the mutation control (deleting the first criterion) turns 7 of the 8 guards red.
- **Closing a modal with an `autoFocus` child dropped the focus to `<body>` (#202 fix-up, re-test finding D-1, P2)** — React applies `autoFocus` during the commit phase, before any effect, so the old `useEffect` capture of `document.activeElement` recorded the dialog's own textarea; on close the focus was returned to an unmounted node and fell to `body`. The capture now happens at the render where `open` flips false→true (the dialog DOM is not committed yet, so `activeElement` is still the trigger), guarded by a `wasOpenRef` transition check; the cleanup restore keeps its `isConnected` guard. All 13 `Modal` call sites and their `autoFocus` are untouched. Guards: `ui/tests/test_issue_d1_modal_focus.mjs` (new, 6 cases: source shape ×4, a real jsdom mount asserting the focus returns to the trigger, and a mutation control); the re-test closed AC-R3-4 with real-Chromium CDP runs on four arms, with the baseline reproducing the defect under the same probe.

### Changed

- **The console always opens on the inbox (#202 R1)** — the default view is fixed to the schedule/inbox (no view memory); existing `localStorage` keys (theme, chat tabs) keep working.
- **The add-task dialog is a global overlay (#202 R2)** — the Team Work modal is portaled to `document.body` and no longer switches the tab or jumps to the chat view: it opens in place from any view, the submit keeps its original semantics (`api.scheduleCreate`, same three fields), and the confirmation toast (also portaled) stays visible on the current view.
- **The UX audit's P0 items (all five) and P1 whitelist (ten) landed (#202 R3)** — a global `prefers-reduced-motion` degradation block, `:focus-visible` focus rings, the `text-dim/50|60|70` low-contrast classes removed from the whole source, `role="dialog"` + `aria-modal` + `aria-labelledby` + focus-in/restore on the shared Modal, `role="status"` on toasts, `transition-all` with non-zero durations removed, `:active` scale press feedback, the board pulse collapsed to a 6 px dot, `uppercase` decorations removed, avatar scrim tokenized, `badge-purple` moved to a real violet distinguishable from amber, and width animations replaced with transforms or removed.
- **Text glyphs and emoji icons became one shared SVG set (#202 R4)** — `ui/src/components/icons.jsx` (26 paths, default `aria-hidden`); the eight status glyphs, close/plus buttons and the emoji spots in Workers/Chat/App/FileDrawer/FilePreview/Workflows all use it with a zero-drift semantic mapping.

### Notes

- **D-1 is closed; D-2 is not fixed and is deferred** — the re-test found a second, pre-existing P2 (D-2): `CoreFeaturesBtn` / `WebuiBtn` are defined inside the `App` component body, so every heartbeat-driven re-render (every 5 s) gives them a new function identity, React remounts the subtree, and a focused top-bar button loses its focus a few seconds after a correct restore. It reproduces identically on the `main` baseline (introduced in `4c45aec`, long before this batch) and is unrelated to the D-1 fix; it is tracked as its own issue (fix direction: hoist the components to module level). Do not read this batch as "all focus issues closed" — D-1 yes, D-2 open.
- **Documentation corrections shipped with this entry** — the batch's document audit recorded two important and four suggestion-level findings; the two important ones and the two suggestions in scope landed in this closure commit: `design.md` §11.7's `/api/schedule/tasks` row no longer calls `next_task_id` the countdown holder (it is the head of the pending queue; the holder is only what `/api/schedule/state` exposes — the two diverge after a resume), §4.4 registers the zombie-`running` third state (warn once, no auto-revert, open decision), §8's stale "7 pre-existing pytest failures in `test_repeat_notify_dedup.py`" note was corrected (the file carries no pytest cases), and the `schedule.*` key-chain comment in `ui/tests/test_issue58_tokens.mjs` no longer claims a `46 → 47` migration that never happened (it was `43 → 44`). The review's P2-2 also rode along: the zombie threshold now reads the engine's injected `clock` instead of the wall clock, matching the engine's testability pattern. `inbox_running` was registered in `tools/i18n_allowlist.txt` as a protocol code.
- **Verification** — the re-test report is a pass: the nine issues awaiting re-review all measured green (21 checks), the #206 control group reproduced the original defect on the baseline, 32 of the 33 #202 acceptance criteria passed with the one failure (D-1) subsequently fixed and re-closed, and the full-suite failure-set difference is empty (added 0; the 30 pre-existing failures are a broken `pydantic_core` install in the test container, identical on the baseline). The frontend guard track runs 24 suites, all green, and the dist-sync gate is green (`ui/dist` md5 identical to a clean rebuild).
- **Deployment** — this batch changes the running middleware (`mw/schedule.py`), the console bundle and its styles, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. After deployment, grep-able markers of the new behaviour: `inbox_running` in `mw/schedule.py`, `wasOpenRef` in `ui/src/components/ui.jsx`, and `icons.jsx`-sourced glyphs in the bundle. **None of this batch is live until the user pulls, installs and restarts.**

## Unreleased — Issue batch Q (2026-11-02): the inbox runs oldest-first, a paused task hands the countdown to its successor, and two flaky waits stop racing the event log

Range: six commits `e68b54a` + `bfe2b5c` + `8fbf46e` + `4a61775` + `0dedce7` + `8c3b34f`, i.e. `ebb82a7..8c3b34f` (`git log --oneline ebb82a7..8c3b34f | wc -l` = 6). Four implementation commits (#197, #194+#200, #195, #199) and two fix-up commits closing the review's only P1 (the read-path migration on legacy databases) and its two P2s (a guard that could be decorated away, a self-contradicting key-count comment chain). This entry and the `design.md` corrections listed under "Notes" were added by the delivery-closure commit on top of that range. One further item, #201, lives on the prototype branch `feat/console-heroui-home-20261101` at `00c1d0e` (`prototypes/` is not part of `main`; see the plan of record) and is listed here for traceability only.

Commits, in order, with the files each one touched:

- `e68b54a` — `feat(#197): 收件箱待执行/已完成排序 + 暂停排除与倒计时顺位` — `mw/schedule.py` (+240/−48), `design.md` (+35/−3), `tests/test_q197_inbox_order.py` (new, 247 lines), `tests/test_schedule_engine.py` (+260/−3), `tests/test_schedule_store.py` (+183/−9), `tests/test_schedule_api.py` (+54), `ui/src/views/ScheduleView.jsx` (+26/−10), `ui/src/i18n/locales/en.json` (+1), `ui/src/i18n/locales/zh-cn.json` (+1), `ui/tests/test_issue58_tokens.mjs` (+13/−7), `ui/dist/index.html` (rebuilt).
- `bfe2b5c` — `fix(#194,#200): 两条 flaky 用例固定 sleep 收尾改轮询等待 (状态列 ∧ 事件行, 带超时上限)` — `tests/test_issue_cluster_b_20261031.py` (+220/−10), `tests/test_issue167_delivery_observability.py` (+217/−9).
- `8fbf46e` — `fix(#195): Toast 定时器不再被父组件重渲染重置 —— onDone 收进 useRef, effect 依赖只留 [msg]` — `ui/tests/test_q195_toast_autohide.mjs` (new, 215 lines), `ui/src/components/ui.jsx` (+12/−2), `ui/package.json` (+1/−1), `ui/dist/index.html` (rebuilt).
- `4a61775` — `fix(#199): /webui 代理把 302 Location 里 next=/ 定点改写为 next=/webui/` — `tests/test_issue131_webui_proxy.py` (+66/−3), `mw/webui_proxy.py` (+18).
- `0dedce7` — `fix(#197): 存量 v1 库读路径只读降级 —— 读请求不再触发 schema 迁移 (F-1, P1)` — `tests/test_schedule_store.py` (+236/−1), `mw/schedule.py` (+86/−10), `design.md` (+11).
- `8c3b34f` — `test(#194,#197): 回流修复 F-2+F-3 —— 超时上限静态锚补 While 判据 + i18n 键数注释链去重` — `tests/test_issue167_delivery_observability.py` (+25/−3), `tests/test_issue_cluster_b_20261031.py` (+25/−3), `ui/tests/test_issue58_tokens.mjs` (+2/−4).
- `00c1d0e` (prototype branch, not merged into `main`) — `fix(#201): home-b 死类 .app 删除 + 亮色语言切换器选中态文字对比度达 AA` — `prototypes/home-b/index.html` (+7/−1).

Aggregate over the range: `git diff --shortstat ebb82a7..8c3b34f` reports 18 files changed, 2228 insertions(+), 160 deletions(-) (excluding the rebuilt bundle `ui/dist/index.html`: 17 files, +2180/−112).

### Fixed

- **The inbox executed the newest task first (#197)** — the queue order was `added_at DESC` everywhere (the old "newest on top, newest first" decision), so a task added later jumped ahead of one added earlier, the opposite of the stated intent. Execution order and display order are now both **creation-time ascending** (`added_at ASC` in `list_all` / `list_by_status` / `head_pending` / `take_head_pending`, and the frontend's cron-merge no longer reverses the list), which supersedes the older decision; the completed group sorts by **completion moment** descending, backed by a new `finished_at` column that `mark_done` and `cancel` write (schema version 2; existing databases migrate on the first write connection and backfill terminal rows with `updated_at`, the closest available approximation). Paused tasks left the pending list only visually before; they now form their own group (new i18n key `schedule.group.paused`, both locales) and the engine treats a paused countdown holder as gone: the successor gets a **full new countdown** (not the remaining seconds), a resumed task returns to its place without topping the running countdown, and when a countdown reaches zero it fires **its holder**, not whoever happens to be at the head at that moment. Guards: `tests/test_q197_inbox_order.py` (new, 17 cases) plus 11 engine state-machine cases, 8 store cases and 3 API cases; the real-browser acceptance ran on the test host (four groups rendered, holder handover observed at 1.6 s with a full 300 s).
- **Two test cases failed under parallel load and passed alone (#194, #200)** — both waited for an event with a fixed `time.sleep(0.2)` after their polling loop broke on the status column, but the semantic event is emitted **after** the status column commits, so under load the gap exceeded the window and the assertion read an empty event list. Both helpers now poll for "status column **and** event row" with a 5 s bound (0.05 s step) and per-branch expected events (404 → permanent-failure event, 500 → failed event, 429 → no event, gateway-misroute probe → misrouted event); the fixed sleep is gone and an AST source-shape guard (`test_t6c` / `test_k11c`) fails if a constant sleep returns to a delivery helper. The A/B control under equal CPU load: old code RED 1/12 (exactly the case the issue named), new code GREEN 12/12. Guards: 8 new cases across the two files.
- **A toast could never auto-dismiss while the inbox was polling (#195)** — the `Toast` timer effect depended on `[msg, onDone]`, and all six call sites pass an inline arrow as `onDone`, so every parent re-render (the inbox polls every 2 s, shorter than the 3.2 s timer) tore down and restarted the timer. The callback now lives in a `useRef` synced after each render and the timer effect depends on `[msg]` alone — the same shape the v2 toast fix used; call sites were deliberately left untouched. Guards: `ui/tests/test_q195_toast_autohide.mjs` (new, 6 cases) including a runtime mount under 60 ms re-renders and a built-in mutation control proving the runtime case is not vacuously green.
- **A webui login round-trip landed on the console root (#199)** — the webui's unauthenticated `302` carries `Location: login?next=/`, and after login the browser landed on `/` instead of `/webui/`. The same-origin proxy now rewrites `next=` to `/webui/` when (and only when) its value is exactly the root (`/` or `%2F`, whole-value boundary so `next=/x` and friends pass through untouched), on `3xx` responses only. Guards: W12 group, 6 cases in `tests/test_issue131_webui_proxy.py`.
- **A read request migrated a legacy database (#197 fix-up, review F-1, P1)** — the schema-readiness probe introduced with #197 counts the version row, so an existing v1 database read as "not ready", and the read connection's lazy-create branch called `ensure_schema()` — which migrates. One `GET /api/schedule/tasks` on a v1 database emitted six write statements, and on a read-only file the inbox answered `OperationalError: attempt to write a readonly database`. The read path now creates the schema only when the **core tables are absent** (brand-new or zero-byte database, the AC-183-2 lazy-create semantics preserved, including self-healing when one settings table drifted away); when the tables exist but the version is old it degrades to a read-only view — the terminal-group sort key is chosen from the columns that actually exist — and the migration still runs on the first write connection. Guards: 8 new cases in `tests/test_schedule_store.py` on a hand-built v1 fixture no write connection ever touched (the existing zero-write guards all used `create()`, which builds a v2 database and could never reach this path).
- **The timeout-bound static guard could be decorated away (#194/#200 fix-up, review F-2, P2)** — `_timeout_bound_ok` only required a `deadline = time.time() + timeout` assignment, so keeping that line while looping `while True:` stayed green: exactly the hang shape the guard exists to prevent. The guard now also requires every `while` in the helper to reference a deadline variable in its condition; both copies (the two test files keep verbatim-identical helpers by design) were changed together and the mutation "deadline kept, loop unbounded" turns six cases red with no hang.
- **The prototype home-b had a dead class and a sub-AA selected toggle (#201, prototype branch)** — `prototypes/home-b/index.html` carried `<div className="app">` with no `.app` rule in that file (removed, since adding a flex rule would change the box model the layout currently does not use), and the light-theme language switcher's selected text (`#9A6410` on a composited `rgb(245,239,231)`) measured 4.37:1; the selected text now uses `--accent-hover` (`#7E520C`), 5.93:1, with hover (5.19:1) and the dark theme (6.20:1) re-checked. Not merged into `main` (prototypes live on their own branch).

### Changed

- **`schedule.db` schema version 2** — `schedule_tasks` gains `finished_at REAL`. Fresh databases carry it; existing databases converge on the first **write** after deployment (reads degrade until then). No new environment variable, no new Python package, no new mount.

### Notes

- **What was deliberately not touched** — the harvest / ledger / contract core (`mw/ledger.py`, `mw/reaper.py`, `mw/harvest.py`, `mw/todo.py`, `mw/console.py`, `mw/pipeline.py`) is at zero diff over the whole range; the priority field, its value set and its forms are untouched (the user explicitly ruled priority changes out of scope); the countdown stays in memory (restart re-arms it), as before.
- **The two fix-up commits changed what the batch's own notes claimed** — the #197 fix notes originally reasoned that "the migration only runs on write connections"; the last step of that chain was wrong (the read connection called `ensure_schema()`, which migrates), and the correction is recorded in the notes file and in `design.md` §4.5 rather than silently rewritten.
- **Documentation corrections shipped with this entry** — the batch's document audit walked the tracked documentation surface and recorded five findings, all landed in this closure commit: `design.md` §11.7's `/api/schedule/tasks` row now describes the four-group order and the holder-based `next_task_id`, the `/api/schedule/run-now` row runs the holder instead of "the head of the queue", the `/api/schedule/state` row marks `next_task_id` as the countdown holder, the `/webui` row registers the `next=/` rewrite, and the §4.1 schema block carries the `finished_at` column plus the corrected `schedule_settings` key comment (the review's F-5 folded in). The review's F-4 (`take_head_pending` has no production caller since the holder model landed) is closed by a dead-code annotation on its docstring, following the #185 precedent.
- **Verification** — the re-test report is a pass with no failing case and no P0 or P1: all sixteen #197 acceptance criteria verified on a real browser and API against an isolated console, the full-suite collection difference closes exactly (1194 cases at tip vs 1142 at baseline, added 52 / removed 0, plus 8 from the F-1 fix-up = 1202 at the final tip), the failure-set difference is empty, and the mutation controls M1–M14 all turned red as expected. The frontend guard track runs 22 suites, all green. The fix-up re-test independently reproduced the zero-write probe (write statements: 0 on a v1 fixture), the F-2 mutation (6 red, no hang) and the key-chain cleanup (33 green).
- **Deployment** — this batch changes the running middleware (`mw/schedule.py`, `mw/webui_proxy.py`), the console bundle and the locale files, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container. After deployment, grep-able markers of the new behaviour: `countdown_task_id` and `_tables_ready` in `mw/schedule.py`, `_rewrite_login_next` in `mw/webui_proxy.py`, and `schedule.group.paused` in the bundle. **None of this batch is live until the user pulls, installs and restarts.**

## Unreleased — Issue #196 (2026-11-01): a bare `/webui` stops 404-ing its own assets, and the top-bar entry finds the webui on its own

Range: one implementation commit on top of `3cb4968`. The plan of record is `docs/FIX-PLAN-196.md` in the task workspace (card t_23f1425e); this entry is the release-facing summary.

### Fixed

- **Typing `http://<host>:8700/webui` (no trailing slash) produced a page whose every asset 404-ed (#196)** — the prefix-stripping proxy passed the bare path through to the webui root, and the webui's dynamic `base href` derives from `location.pathname`: a path without a trailing slash computes the base as `/`, so all 23 relative references (`static/boot.js`, `static/style.css`, `manifest.json`, …) resolved to the console's root, where none of them exist. The unauthenticated path died the same way: the webui's relative `302` to `login?next=/` resolved to `/login`, which the console does not route. The proxy now canonicalizes a bare `GET /webui` (and `GET /webui?…`, query preserved) with a `302` to `/webui/` before touching the upstream — one insertion point inside `proxy_http` covers all five `do_*` entries, and only those two request shapes change behaviour. A `POST` to the bare path stays a pass-through (malformed call, no semantic change). Guards: W10 in `tests/test_issue131_webui_proxy.py`.
- **The top-bar entry could never point at the reverse-proxied webui (#196)** — the entry was driven solely by the `hermes_webui_url` setting, which accepts only an absolute URL, defaults to empty, and whose hint text still advertised the `:8787` host port that batch O removed; nothing generated the correct same-origin address. The console gained a read-only `GET /api/webui/status` endpoint (mirroring `/api/pixel/status`; its key is deliberately not in `SETTINGS_DEFAULTS`, same discipline as the proxy switch), and the frontend now falls back to the relative `/webui/` when no external override is configured — a relative URL through `window.open` resolves against the current origin, so it follows any host, port or upstream reverse proxy. `hermes_webui_url` keeps its validation and becomes an explicit external-override channel; the i18n hints (both locales) no longer mention `:8787`. Guards: W11 in the same test file.

### Changed

- **`hermes_webui_url` is now an override, not a requirement** — with the webui deployed, a standard installation shows the entry with zero configuration. `DEPLOY.md`'s migration note records the new semantics and tells users with a stale `:8787` value to clear it.

### Notes

- **Verification** — `tests/test_issue131_webui_proxy.py` stands at 28 passed (23 baseline + 5 new); the full suite, the frontend guard track and `i18n_docs_sync --strict` ran green at commit time. The browser-level acceptance (V1–V6 of the plan, including the pre-fix control group) belongs to the tester card and requires `HERMES_WEBUI_DIR` to be configured on the test host first.
- **Deployment** — this changes `mw/console.py`, `mw/webui_proxy.py`, the console bundle and the locale files, so `git pull` alone is not enough: run `./deploy/install.sh` and restart the container.

## Unreleased — Issue batch O (2026-10-31): the console stops echoing its internals, the notification path stops knocking forever, and the embedded WebUI moves behind the console's single door

Range: nine commits `3aa7c9d` + `4d0092b` + `3fb3f72` + `26e9685` + `9756110` + `1ee4632` + `930acaa` + `1a9e5dd` + `40732c9`, i.e. `a7380ac..40732c9` (`git log --oneline a7380ac..40732c9 | wc -l` = 9). Four implementation commits, one per cluster (the console, the notification path, the frontend, the deployment surface); three orchestration merges that brought those four branches onto the combination branch and changed no content (each merge's diff against its first parent is byte-identical to the branch diff it carried); one fix-up commit that closed the review's only P2 plus one leftover wording; and one documentation commit that closed the five important findings of the batch's document audit. This entry and the two documentation corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `3aa7c9d` — `feat(#190,#166,#176,#141): console.py 收口 — 键集同源纪律 + body 上限闸 + 500 零回显 + run 派生态透传` — `mw/console.py` (+76/−1), `tests/test_issue190_console_hardening.py` (new, 531 lines), `tests/test_issue178_delivery_badge.py` (+34).
- `4d0092b` — `fix(#177,#175,#171,#173,#174,#172): reaper/harvest 通知簇六项修复 + DEPLOY 登记` — `mw/reaper.py` (+195/−34), `mw/harvest.py` (+54/−12), `tests/test_issue_cluster_b_20261031.py` (new, 456 lines), `tests/test_issue167_delivery_observability.py` (+10/−1), `DEPLOY.md` (+3).
- `3fb3f72` — `feat(TAB改名,#141裁②): 任务排期 TAB 更名「收件箱/Inbox」+ run 副徽标 WAITING_SUB 单列一态` — `ui/tests/test_issue141_run_badge_inbox.mjs` (new, 148 lines), `ui/src/i18n/locales/en.json` (+7/−7), `ui/src/i18n/locales/zh-cn.json` (+7/−7), `ui/dist/index.html` (rebuilt, +47/−47), `ui/src/views/TasksBoardView.jsx` (+5/−1), `ui/src/views/ChatView.jsx` (+2/−2), `ui/src/views/ScheduleView.jsx` (+1/−1), `ui/src/App.jsx` (+1/−1), `ui/src/api.js` (+1/−1), `ui/package.json` (+1/−1), `mw/i18n/en.json` (+1/−1), `mw/i18n/zh-cn.json` (+1/−1), `mw/schedule.py` (+1/−1).
- `26e9685` — `feat(#131 方案B): /webui 路径同源反代取代 8787 独立端口 — 攻击面收敛, 浏览器只见 :8700 单入口` — `tests/test_issue131_webui_proxy.py` (new, 432 lines), `mw/webui_proxy.py` (new, 151 lines), `mw/console.py` (+47), `DEPLOY.md` (+26/−5), `deploy/verify.sh` (+10/−3), `deploy/main.compose.yaml` (+4/−2), `deploy/install.sh` (+1/−1).
- `9756110` — `merge o2 (O批组合分支, main 编排合并)` — content-neutral merge of the notification-path branch: `DEPLOY.md` (+3), `mw/harvest.py` (+54/−12), `mw/reaper.py` (+195/−34), `tests/test_issue167_delivery_observability.py` (+10/−1), `tests/test_issue_cluster_b_20261031.py` (+456) — byte-identical to the `a7380ac..4d0092b` diff.
- `1ee4632` — `merge o3 (O批组合分支, main 编排合并)` — content-neutral merge of the frontend branch: the same 13 files as `3fb3f72` — byte-identical to the `a7380ac..3fb3f72` diff.
- `930acaa` — `merge o4 (O批组合分支, main 编排合并)` — content-neutral merge of the deployment branch: the same 7 files as `26e9685` — byte-identical to the `a7380ac..26e9685` diff.
- `1a9e5dd` — `fix(#174口径,F-2文案): todo_path_for 按卡形态分流 + 收件箱文案残留清零` — `tests/test_fixup_o_20261031.py` (new, 214 lines), `mw/harvest.py` (+34/−10), `mw/reaper.py` (+5/−3), `mw/i18n/en.json` (+1/−1).
- `40732c9` — `docs(s6 文档审计): design.md §11.7 登记 #141/#190/#131 + §5 形态D口径 + DEPLOY.md env注入点措辞/runbook 悬空引用自含化 (DOC-AUDIT-O D1-D5)` — `design.md` (+14/−1), `DEPLOY.md` (+3/−3).

Aggregate over the range: `git diff --shortstat a7380ac..40732c9` reports 28 files changed, 2515 insertions(+), 139 deletions(-) (excluding the rebuilt bundle `ui/dist/index.html`: 27 files, +2468/−92).

### Fixed

- **The console's two task endpoints disagreed about which keys exist (#190)** — the lightweight `?fields=active` endpoint assigned `current_card_harvest_status` and `current_card_delivery_failed` only inside the loop that reads the card's harvest contract, so a current card that has no contract row left those keys **absent**, while the full `/api/tasks` endpoint always emitted them (`None` / `False`). The docstring promise that the two endpoints carry a byte-identical key set therefore failed exactly at that boundary, and any consumer reading the key defensively had to treat "missing" and "null" as two different things. The lightweight endpoint now sets all seven `current_card_*` keys unconditionally before the lookup loops and lets the loops overwrite them, so the two endpoints agree on both the presence and the value of every key, with and without a contract row. The key names are unchanged.
- **`do_POST` read an unbounded request body into memory (#166)** — the endpoint pre-read the whole body with no ceiling before parsing it, so a single oversized `Content-Length` made the console allocate that much memory and then parse it. A global pre-read ceiling of 64 MB now rejects such a request with `413 payload_too_large` **before** the body is read. The endpoint-level ceilings are lower (20 MB for uploads, 32 MB for the image endpoint), so ordinary traffic still hits the endpoint-level gate first and no endpoint's semantics changed.
- **The `do_POST` fallback answered the client with the raw exception text (#176)** — the outer handler replied `500` with `str(e)`, which can carry absolute paths, stack detail or internal identifiers. The fallback now answers with the fixed `internal_error` message and logs the full exception (with stack) server-side. The `422` branch is deliberately unchanged: it answers with the endpoint's own readable validation text, which is not an information leak.
- **The console never told the frontend what state the run was in (#141)** — the run summary carried neither the derived run-level `state` nor `holder_state`, so the frontend's run badge could only ever render its fallback. Both keys are now assigned unconditionally on the lightweight and the full endpoint (byte-identical code on both), with `None` when the derivation is unavailable — a fail-open default, so a derivation failure can never break the endpoint. With the keys in place, the frontend's `WAITING_SUB` branch became reachable for the first time, and the "waiting for a subagent" badge renders in addition to the existing status badge.
- **The "harvested but not delivered" fallback knock was unbounded (#177)** — the reaper knocked main again and again for a run whose cards were harvested but never confirmed, which turned one stuck card into an endless notification stream. The knock is now bounded (3 by default, `MW_REAPER_UNDELIVERED_KNOCK_MAX`): the counter is read from the existing event table (no schema change) and counts only the knocks that happened **after the newest worker report**, so a fresh report re-arms the counter naturally. When the bound is reached the reaper stops knocking and emits a `team_work.undelivered_knock_exhausted` event that says how many knocks happened, what the cap was, and what a human should do next.
- **A knock that hit a missing session left no trace at all (#175)** — a knock with no contract (the card-binding knock) that received a 404 returned silently inside the sending thread, so the ledger could not answer "why was main not woken". It now emits a semantic `relay.notify_permanent_failure` event naming the channel, the session and the next action, without writing a harvest contract (a knock has no contract semantics, and the relay's attempt counter stays untouched).
- **A 404 could not tell "the session is gone" from "the gateway is misconfigured" (#171)** — the first 404 dead-lettered the delivery, so a wrong gateway base URL (every path answering 404) was permanently silenced together with a genuinely recycled session. Before dead-lettering, the reaper now probes the gateway's session route once: a non-404 answer means the route is fine and the 404 is session-level (the previous dead-letter behaviour, unchanged); a 404 means the gateway itself is misrouted, which now backs off like a temporary failure (600 s) and emits a `relay.notify_gateway_misrouted` event instead of dead-lettering; an unreachable gateway stays undecided and keeps the old dead-letter behaviour. The probe never follows the response body.
- **The binding-mismatch knock was swallowed during the dead-letter window (#173)** — the knock's suppression test consulted `should_notify`, which is permanently false while a card sits in the dead-letter window, so a card with a genuine binding conflict was never woken up at all. The suppression is now a time window over the existing `harvest.card_binding_mismatch_notified` events (first report is full, later ones are damped), and the dead-letter state no longer silences it. A query failure fails open — an extra knock is cheaper than a lost alarm.
- **The reaper and the harvester resolved the card's TODO.md differently (#174)** — the reaper had three separate path lookups and the harvester a fourth, and with a path mapping in effect they could read two different files for the same card. One implementation (`mw/harvest.py::todo_path_for`) is now the single source for both. Project cards (a workspace path containing a `.tasks` segment) take the product workspace's TODO.md first; non-project cards take the workspace root as the authoritative source with the product workspace only as a fallback, which keeps the pre-#174 status source for those cards unchanged.
- **The freshness tolerance was a hard-coded constant (#172)** — the epsilon used when comparing a harvested file's timestamp against the ledger's clock is now an environment variable (`MW_FRESH_EPSILON_S`, default 2.0 s), so a deployment whose file timestamps and process clock drift (NFS, cross-machine) can raise the tolerance to the measured skew instead of being stuck with the constant. An invalid or negative value falls back to the default.
- **The embedded WebUI published its own host port (#131)** — the webui was reachable on a second host port, which doubled the browser's attack surface and gave the embedded app a different origin from the console. The webui now binds the container's loopback interface only and the console reverse-proxies it under `/webui`, so the browser sees a single entry point on the console's own port with the same origin. The proxy covers every method, strips the prefix, passes a redirect through without following it, streams server-sent events line by line, and answers `404 webui proxy disabled` when the feature is off. It is enabled by a settings key, else an environment variable, else the automatic detection of the webui's own start script — so a standard deployment needs no configuration. The compose file no longer publishes the host port and the deployment script's own probe now runs inside the container.

### Changed

- **The console's task-queue tab is now called "Inbox"** — the tab that used to read "Task schedule" (任务排期) is now "Inbox" (收件箱), together with the page subtitle, the empty state, the edit dialog's title and the toast that confirms an enqueue, in both languages. The i18n **keys** are unchanged (they are the protocol surface, guarded by key-set equality and key-count anchors); only the values changed. The one place that deliberately keeps the old wording is the cron view's empty state, which describes scheduled cron jobs rather than the task queue. The bundle was rebuilt in the same commit as the source change.

### Notes

- **What was deliberately not touched** — the harvest / ledger / contract-parser core (`mw/ledger.py`, `mw/todo.py`, `mw/pipeline.py`, `mw/schemas.py`, `mw/pixel_proxy.py`) is at zero diff over the whole range; the schedule store's schema and state machine are untouched (`mw/schedule.py` changes by one comment line); and the middleware locale files changed by values only, so the key counts (232 / 232) and the UI locale's flattened counts (766 / 766) are identical to the baseline. No new environment variable, no new Python package and no new mount; the two new knobs are optional and fall back to the built-in defaults.
- **The three orchestration merges changed no content** — each merge's diff against its first parent is byte-identical to the diff of the branch it carried (`a7380ac..4d0092b` for the notification path, `a7380ac..3fb3f72` for the frontend, `a7380ac..26e9685` for the deployment surface), so no line was lost or rewritten by the orchestration, and the per-cluster change sets stay disjoint.
- **The webui proxy has no settings-page switch yet** — the manual override is read from the settings file but the key is deliberately not registered in the console's settings defaults, because saving the settings page would then pin the value to "off" and suppress the automatic detection. A guard pins this in both directions until a switch is added deliberately.
- **Documentation corrections shipped with this batch** — the batch's document audit walked the tracked documentation surface and recorded nine findings: five important ones (all landed in `40732c9`), three advisory ones (all shipped with this entry), and one clean pass (no leftover old tab name or old host port anywhere in the tracked surface). The five important ones landed in `40732c9`: the endpoint registry in `design.md` §11.7 now records the derived run-level keys and the always-present `current_card_*` keys, and registers the new `/webui` proxy route; `design.md` §5 now carries the TODO.md path-resolution ruling (which shape of card takes which file) so the next person cannot silently reverse it; and `DEPLOY.md`'s two environment rows now name the injection point that actually exists (the compose file's `environment:` section — the compose file has no `env_file:`, so a bare `.env` entry alone never reaches the container) instead of telling the operator to do something that silently does nothing. The advisory runbook reference, which pointed at a file that is deliberately not tracked in the repository, was made self-contained: the three disposal rules now sit in `DEPLOY.md` itself, with a note that the full runbook lives in the task workspace.
- **Two further documentation corrections shipped with this entry** — the `.env.example` port comment for the embedded webui still claimed the port was the same inside and outside the container; since the host port is no longer published, the comment now says the port is container-internal and that the browser reaches the webui through the console's same-origin proxy. The `design.md` §4.3 heading still read "Task schedule store" and now reads "Inbox task queue store", with a sentence recording that the rename changed the tab's name and left the store itself untouched.
- **Verification** — the acceptance evidence lives in the batch's review and test reports: the review's verdict is a PASS with no P0, no P1 and one P2 (the path-resolution semantics, closed by the fix-up commit in this range), and the test report is a pass with no failing case and no P0 or P1 — including a real-browser check of all six run states in both languages, the rename verified in the browser and over the API with no leftover old wording, a seven-case probe of the path-resolution matrix, and live probes against an isolated console instance. The full suite stands at 1137 passed and 0 failed against a 1073 baseline, and the collection-set difference closes exactly: 13 + 23 + 16 + 11 + 1 = 64 added cases, 0 removed. The frontend guard track runs 21 suites, all green, including the nine new cases for the badge and the rename. Two cases that depend on a fixed sleep were seen to fail only under heavy parallel load and pass on their own — they are test-side waiting discipline, not a product regression, and they are tracked as an external issue.
- **Deployment** — this batch changes the running middleware (`mw/console.py`, `mw/reaper.py`, `mw/harvest.py`, the new `mw/webui_proxy.py`), the middleware locale, the console bundle and the compose file, so `git pull` alone is not enough: the user has to run `./deploy/install.sh` and restart the container. The embedded-webui change also alters the deployment's public surface (the webui's own host port disappears), so an existing deployment that bookmarks that port has to move to the console's `/webui` path. Measured on the deployment host at the time of this entry: the checkout is still at `eb874fd`, the deployed bundle's stamp still names `eb874fd7`, the webui proxy module is absent, the body ceiling, the fixed error message, the run-state keys and both new environment knobs are all absent from the deployed middleware, and the compose file still publishes the webui's host port. **None of this batch is live until the user pulls, installs and restarts.** After deployment, grep-able markers of the new behaviour: `webui_proxy_enabled` and `POST_BODY_MAX_BYTES` in `mw/console.py`, `def todo_path_for` in `mw/harvest.py`, `MW_REAPER_UNDELIVERED_KNOCK_MAX` in `mw/reaper.py`, and `webui_proxy.py` in the middleware directory.

## Unreleased — Issue batch N2 (2026-10-31): the schedule store stops writing on every read, the schedule engine tells you *why* it is busy, and three console guards stop being vacuous

Range: eight commits `ecc2cb1` + `eb874fd` + `fbf6bda` + `b883886` + `b56dcdd` + `4ca7506` + `6306f6f` + `69cdc0c`, i.e. `ef84813..69cdc0c` (`git log --oneline ef84813..69cdc0c | wc -l` = 8). The first two close the previous batch (#164): the delivery-closure commit carrying its CHANGELOG entry and three `design.md` corrections, and the follow-up that turns the schedule page's "new task" entry into a single enqueue path. The remaining six are this batch: one rework commit for the schedule store and engine, one per guard-hardening card, two frontend commits, and one rework commit closing the re-test's only runtime finding. This entry and the `design.md` corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `ecc2cb1` — `docs(#164): s7 收口批 — CHANGELOG 补 #164 条目 + design.md 三处失同步修复 (F-1/F-2/F-3)` — `CHANGELOG.md` (+35), `design.md` (+117).
- `eb874fd` — `feat(#164): 排期唯一入口改造 — 移除排期页新建任务入口, 协作弹窗成为唯一入队路径` — `ui/src/views/ScheduleView.jsx` (+16/−20), `ui/src/views/ChatView.jsx` (+7/−4), `ui/tests/test_issue164b_entry.mjs` (new, 207 lines), `ui/tests/test_issue58_tokens.mjs` (+6/−2), `ui/src/i18n/locales/en.json` (+1/−4), `ui/src/i18n/locales/zh-cn.json` (+1/−4), `ui/package.json` (+1/−1), `ui/dist/index.html` (rebuilt).
- `fbf6bda` — `feat(#183,#179,#180,#181): 排期存储层读写分离 + 拒绝码/探活缓存/忙归因三修` — `mw/schedule.py` (+134/−20), `tests/test_schedule_store.py` (+297/−1), `tests/test_schedule_engine.py` (+264).
- `b883886` — `test(#182): H8 守护断言结构化 — 实参顶层键判定 (AC-7.3 真正有守护)` — `tests/test_fix12_r2r3_session_error_typed_and_chatview_order.py` (+408/−3).
- `b56dcdd` — `test(#184): G5 守护正则修正 — _t( 可被抓 + mw/i18n 键数锚 (守护不再空转)` — `tests/test_i18n_protocol_guard.py` (+75/−5).
- `4ca7506` — `feat(#178,#188): 投递失败徽标上列表常驻轮询面 + schedule 键数注释现值口径` — `tests/test_issue178_delivery_badge.py` (new, 230 lines), `ui/tests/test_issue58_tokens.mjs` (+38/−6), `mw/console.py` (+13/−1), `ui/src/views/TasksBoardView.jsx` (+9), `ui/src/i18n/locales/en.json` (+1), `ui/src/i18n/locales/zh-cn.json` (+1), `ui/dist/index.html` (rebuilt).
- `6306f6f` — `fix(#185,#186,#189): 死代码标注 + 空详情显式文案(防呆保留) + E4a 锚去魔数窗口` — `ui/tests/test_issue164b_entry.mjs` (+81/−2), `ui/src/views/ScheduleView.jsx` (+8/−1), `ui/src/views/ChatView.jsx` (+4/−2), `ui/dist/index.html` (rebuilt).
- `69cdc0c` — `test(#178): 守护断言结构化 — pytest 口径不再空转 (修 s8 复测 P2-1)` — `tests/test_issue178_delivery_badge.py` (+28).

Aggregate over the range: `git diff --shortstat ef84813..69cdc0c` reports 18 files changed, 2057 insertions(+), 151 deletions(-) (excluding the rebuilt bundle `ui/dist/index.html`: 17 files, +1978/−72).

### Fixed

- **Reading the schedule queue wrote to the database on every call (#183)** — `ScheduleStore` opened every connection the same way: `executescript` of the whole schema, the `INSERT OR IGNORE` seed for the auto-execute switch, a commit, and `PRAGMA journal_mode=WAL`. A pure read (`list_all`, `has_pending`, `get_auto_execute`, `head_pending`, `list_by_status`, `get`) therefore issued nine statements including five writes and a write transaction, and the 2 s poll cycle opened three connections, so the queue was constantly taking a write lock for reads. Reads and writes are now separate: a **read connection** issues only `SELECT` plus the read-only busy-timeout pragma — no DDL, no seed insert, no commit, and no WAL pragma (that pragma is itself a write); a **write connection** ensures the schema first and then sets WAL. Schema creation moved into one idempotent `ensure_schema()`, guarded by an in-process lock with a double check, so a concurrent first use (the ticker thread and an API thread in the same process) creates the schema exactly once. "The store appears on first use" is unchanged: a brand-new path still creates the tables and seeds the switch with no explicit initialization call, and a write on a fresh database still succeeds. Measured effect: a warm read went from nine statements with five writes to four statements with zero writes, and one poll cycle from three DDL round-trips to zero writes.
- **The "run now" button blamed the wrong thing when nothing was queued (#179)** — with auto-execute on and no pending task, the trigger check returned "not satisfied" with no reason, so the request fell through to a generic "not_ready" and the console showed the same generic "operation not allowed" message as any other illegal transition. It now returns its own reason and the endpoint answers with the dedicated "no pending task" message; the HTTP status (409) and every other rejection code are unchanged.
- **A slow gateway made the probe cache useless (#180)** — the cache entry was stamped with the time **before** the probe started, so a probe that took longer than the three-second TTL (the gateway being slow or unreachable, with the probe's own five-second timeout) could never be reused: every poll re-probed and every request paid the full timeout, and the console's 2 s polling piled up behind it. The timestamp is now taken **after** the probe returns, on both the success and the failure path, so a slow probe still fills the cache. The TTL now means "at most three seconds since the probe finished" rather than "since it started".
- **A busy gateway was reported as "probe unavailable" (#181)** — the probe's reason was derived as `None` whenever the gateway did not report itself busy, so the legitimate combination "not busy, but active agents are running" produced no reason at all and the caller fell back to "the gateway probe could not be reached" — the console told the operator the wrong thing. The reason is now three-valued: a busy gateway **and** a gateway reporting active agents both report "gateway busy", an idle gateway reports no reason, and a failed probe keeps its own distinct reason; the three never overwrite each other.
- **The delivery-failed badge never reached the console's own polling surface (#178)** — the lightweight `?fields=active` endpoint carried only the current card's harvest status, so the 5 s console poll could not see a failed delivery; the operator had to open the card's detail view. That summary now carries a derived `current_card_delivery_failed` boolean with the same criterion as the detail endpoint's `delivery.delivery_failed` and the full list's `delivery_failed`, and the tasks board renders a "Delivery failed" badge next to the current card. The badge is drawn **in addition to** the existing status badge, not in place of it, so the two are visible together; the empty state stays safe (no active run or no current card means no badge and no error). The endpoint's query count does not change — the existing harvest-contract query was widened by one column rather than replaced by a second query.
- **A comment in the UI key-count test quoted a stale key total (#188)** — the historical comment chain recorded the `schedule.*` subtree at 46 keys (button 8 / form 6 / toast 9) as of the 719→768 step; after three dead keys were removed the live totals are 43 (button 7 / form 5 / toast 8). The comment now carries the current values in brackets while the historical chain is kept.
- **Two console guards were asserting nothing (#182, #184)** — the H8 guard checked that the strings "workflow" and "workspace" appeared *somewhere* in the enqueue function body, so renaming the field while the word survived elsewhere in the same function passed; and the i18n guard's regular expression used a word boundary before `t(`, which cannot match `_t(` — the form every call in `mw/` actually takes, so the guard matched **zero** calls and was completely vacuous. The H8 guard now locates the `api.scheduleCreate(` call by bracket balancing and checks the top-level keys of its argument object, with a self-test that reproduces the old false green; the i18n guard's pattern now captures both forms, matching 67 call sites across four files (26 / 9 / 7 / 25), and a floor assertion on the scanned-call count plus a key-count anchor (the middleware locale must not drop below 232 keys, and the `schedule.*` subtree not below 24) stop the pattern from silently degenerating again.
- **The #178 guard was inert under the test runner (#178, rework)** — its checks accumulated into a pass/fail list that only the script entry point turned into an exit code, so the five cases the test runner collected never failed no matter how the production code broke. The assertions now fail in the test runner as well, while the script entry point keeps its per-check detail output and exit code; the three planned mutations turn red under both entry points.
- **A dead helper and a silent form failure were left unlabelled (#185, #186)** — `migrateDraftWorkspace` in the chat view has no call site and duplicates logic already inlined in `ensureSession`; it is now marked as dead code with a "do not maintain here" note (the function body is unchanged). Clearing the task detail in the schedule edit dialog used to leave only a greyed-out button with no explanation; the field now shows the existing "task detail is required" message as soon as the text is emptied, and the message clears when non-empty text is typed back in. The button stays disabled while the detail is empty — the existing guard against an invalid submission is untouched.

### Notes

- **What was deliberately not touched** — `mw/reaper.py`, `mw/harvest.py`, `mw/ledger.py` and `mw/todo.py` (the harvest / knock / ledger / contract-parser core, zero diff over the whole range), the middleware locale files (the key-count anchor reads them, it does not edit them), the `SCHEMA` constant (the table and index definitions are unchanged — only *who runs them and when* changed), and the `POST /api/schedule/tasks` and `POST /api/schedule/settings` endpoint contracts. No new environment variable, no new Python package, no new mount, and `deploy/install.sh`, `deploy/verify.sh` and `deploy/main.compose.yaml` were not touched.
- **The two frontend commits rebuilt the bundle in sequence, not in parallel** — `ui/dist/index.html` is the single tracked build artifact and both frontend commits change `ui/src/`, so a parallel build would have lost one of them. The history shows two rebuilds (`4ca7506`, then `6306f6f`), and the committed bundle contains both the delivery-failed badge and the required-detail message.
- **The key-count anchors moved with the batch and stay in step** — the UI locale gained one key (`tboard.delivery_failed_badge`) so the flattened anchor moved 765 → 766 and the `tboard` anchor 129 → 130, both languages in the same commit; the middleware locale gained no key (its anchors are 232 and 24). The middleware locale and the UI locale are two separate locales with two separate counting conventions, so each anchors its own totals.
- **Documentation corrections shipped with this batch** — the doc audit found five places where `design.md` lagged behind the code, all closed here: §4.3 no longer says the schema is re-applied on every connection (it now describes the one-time `ensure_schema()` and the read/write split), §4.4 now records the probe cache's TTL and the fact that its timestamp is taken after the probe finishes, and §11.7 now registers the new `current_card_delivery_failed` field on `/api/tasks`, corrects the "the list endpoint never sees per-task delivery fields" sentence that issue #178 falsified, and notes the run-now and busy-reason semantics. The audit's finding that the CHANGELOG had no entry for this batch, and that the previous batch's final commit (`eb874fd`) sat in an undocumented gap, are closed by this entry.
- **Verification** — the acceptance evidence lives in the batch test report and the review report: every P0 and P1 acceptance case passed, including a real-machine run of the console (the badge and the required-detail message were checked in a browser, and the deployed middleware was probed for zero writes on the read path); all 28 planned mutation counter-proofs turn red as designed; the full-suite failure-set difference is empty on both sides (1073 passed against a 1045 baseline, the +28 all attributable to the new cases, and 1045 + 28 = 1073 closes); the review's verdict is a PASS with no P0, no P1 and one P2, which was the #178 guard inertness fixed by the rework commit above. A build-reproducibility check rebuilt the bundle in a scratch directory and confirmed it is byte-identical to the committed artifact.
- **Deployment** — this batch changes the running middleware (`mw/schedule.py`, `mw/console.py`) and the console bundle (`ui/dist/index.html`, rebuilt in the same commit as each frontend change), so `git pull` alone is not enough: the user has to run `./deploy/install.sh` and restart the container. The schedule feature itself was **already deployed** on 2026-10-31, in the commit that this batch builds on (`eb874fd`): the deployment host runs `mw/schedule.py` and serves `/api/schedule/state`, and the schedule database exists. The deployment host's checkout is still at that commit, so the four schedule fixes in this batch are **not live** — the running copy still carries the old read path that writes on every poll, the unreachable `no_pending` refusal reason, the probe timestamp taken before the probe, and the busy reason collapsed to a single value. The user therefore needs **one more deployment** (pull + install + restart) for this batch; the fixes land on top of the already-running schedule feature rather than arriving with its first deployment. After deployment, grep-able markers of the new behaviour: `ensure_schema` and `_read_conn` in `mw/schedule.py` (and the old `def _conn(` must be gone), `current_card_delivery_failed` in `mw/console.py`, and `delivery_failed_badge` in the `ui/dist/index.html` bundle.

## Unreleased — Issue #164: the console gains a task-schedule queue, and the Team Work dialog now enqueues instead of firing immediately (2026-10-30)

Range: four commits `e6ff978` + `34cfb13` + `e9f40e5` + `ef84813`, i.e. `a9c8fa5..ef84813` (`git log --oneline a9c8fa5..ef84813 | wc -l` = 4). One commit for the backend, one for the frontend, one for the tests, and one rework commit closing the review's two P1 findings. This entry and the `design.md` corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `e6ff978` — `feat(#164): 排期后端 — 独立 schedule.db 存储层 + ticker 引擎 + 10 端点 API` — `mw/schedule.py` (new, 771 lines), `mw/console.py` (+38), `mw/i18n/en.json` (+26/−2), `mw/i18n/zh-cn.json` (+26/−2).
- `34cfb13` — `feat(#164): 排期前端 — 任务排期 tab 置顶 + ScheduleView + 弹窗提交改入队` — `ui/src/views/ScheduleView.jsx` (new, 408 lines), `ui/src/App.jsx` (+8), `ui/src/api.js` (+36), `ui/src/i18n/locales/en.json` (+81/−2), `ui/src/i18n/locales/zh-cn.json` (+81/−2), `ui/src/views/ChatView.jsx` (+120/−120), `ui/tests/test_issue58_tokens.mjs` (+9/−2), `ui/dist/index.html` (rebuilt).
- `e9f40e5` — `test(#164): 排期测试 — store 状态机矩阵 + engine 倒计时/触发 + API 端点` — `tests/test_schedule_store.py` (new, 162 lines), `tests/test_schedule_engine.py` (new, 274 lines), `tests/test_schedule_api.py` (new, 183 lines), `tests/test_fix12_r2r3_session_error_typed_and_chatview_order.py` (+50).
- `ef84813` — `fix(#164): s4b P1 修复 — 并发双触发互斥 (F-1) + 开关 OFF→ON 重开完整 5 分钟 (F-2)` — `mw/schedule.py` (+66/−7), `tests/test_schedule_engine.py` (+200), `tests/test_schedule_api.py` (+36).

Aggregate over the range: `git diff --shortstat a9c8fa5..ef84813` reports 16 files changed, 2617 insertions(+), 275 deletions(-).

### Added

- **A task-schedule queue in the console** — a new "Schedule" tab sits first in the navigation and shows three groups: running, not-yet-run (`pending` + `paused`, with the cron preview entries mixed in and visually distinguished because they carry no action buttons), and finished + cancelled (the last 50 rows). The list is pre-ordered server-side, and the view polls the state every 2 s and the task list every 5 s (the cron preview every 15 s), clearing its timers on unmount and refreshing both schedule endpoints immediately after a write.
- **The Team Work dialog no longer starts a run — it enqueues one** — the "Confirm & Enable" button now posts the requirement to `POST /api/schedule/tasks` and shows a five-second "added to the task schedule" toast instead of creating a gateway session and streaming into it. The selected workflow and workspace travel with the queued task. The dialog itself, its validation and its state are unchanged; only the landing point of the submission moved, and the dispatch message the engine later sends is assembled line by line equivalent to the old direct one (same marker, same requirement / workflow / workspace branches, same skill instruction, same session-id binding hint) — so from the gateway's point of view the two paths are indistinguishable.
- **A five-minute countdown with a persistent auto-execute switch** — the switch is stored in the database and defaults to **on**. The countdown starts only while the trigger condition holds (auto-execute on ∧ at least one pending task ∧ no active Team Work run ∧ the gateway reports itself idle); when the condition stops holding the countdown is cancelled rather than paused, and when it holds again a fresh countdown starts. The countdown is deliberately **not** persisted: a process restart restarts it from the beginning, while the queued tasks themselves survive.
- **Ten schedule endpoints** — `GET /api/schedule/tasks` (the list plus the head of the queue), `GET /api/schedule/state` (the switch, the countdown block, the busy reason and the running task), `POST /api/schedule/tasks` (create), `POST /api/schedule/settings` (the switch), `POST /api/schedule/tasks/<id>/update` (edit a paused task), `POST /api/schedule/tasks/<id>/pause|resume|cancel|delete` (four actions) and `POST /api/schedule/run-now`. The error contract is fixed: 404 when the task is gone or the id fails the whitelist, 409 on an illegal transition (editing a task that is not paused, deleting a task that is not cancelled, running now while the switch is off, while a run is active, while the gateway is busy or unreachable, while no countdown is active, or while nothing is pending), and 400 for a blank requirement or an invalid priority. The endpoint registry in `design.md` §11.7 now lists all ten.
- **A second self-built store, `/mw_data/schedule.db`** — created idempotently on first use (no deployment step), with `schedule_tasks` (the five-state queue) and `schedule_settings` (the key/value switch), WAL journaling, a 30 s busy timeout and the same conditional-update discipline as the ledger store. `MW_SCHEDULE_DB` overrides the path, the same optional env style as `MW_LEDGER_DB`.

### Fixed

- **The countdown expiring and the "run now" button could start two different runs at the same moment (review P1-1)** — the gateway probe was outside the fire lock and the countdown was cleared before the lock was taken, so while the ticker was blocked in the probe the countdown still read as expired, the button stayed clickable, run-now took the head of the queue and fired, and the ticker then woke up and took a second head and fired as well (the conditional update only prevented the *same* task from firing twice, not two tasks from firing at once). Both trigger sources now share one fire lock with a fixed lock order, and the expiring countdown is claimed exactly once — so exactly one run starts per countdown.
- **Turning the auto-execute switch off and on again resumed the remaining time instead of restarting (review P1-2)** — the countdown was only cancelled by the ticker observing the switch in the "off" state, so an off→on flip inside a single one-second ticker interval kept the old countdown and ran the remainder of it. The switch endpoint now explicitly zeroes the countdown when it turns the switch back on, so the next tick starts a **full** five minutes. The endpoint contract is unchanged (same status codes, same response shape), and the frontend needed no change.

### Notes

- **The engine never touches main's responsibilities** — it does not import the reaper, the harvester, the pipeline or the TODO parser, does not call `/api/team-work/launch`, and reads the ledger database read-only. It creates the gateway session and streams the dispatch message through the same public gateway endpoints a browser uses. Main still owns the decomposition, the cards and the launch call; only the *timing* of the session creation moved earlier.
- **The trigger condition is fail-closed** — if the gateway probe cannot be reached the engine treats the gateway as busy and waits instead of racing ahead; the probe result is cached for three seconds so a blocked probe cannot stall the ticker.
- **A failed trigger returns the task to the queue** — the task falls back from `running` to `pending` with the error recorded, so the next countdown can try again; the engine then observes the run through the ledger (read-only) and marks the task `done` when the run is no longer active.
- **Documentation corrections shipped with this batch** — the doc audit found three places where `design.md` lagged behind the code, all closed here: §11.7 now registers the whole `/api/schedule/*` family, §4.3 and §4.4 now document the `schedule.db` store and the in-memory countdown, and §11.2 carries a note that the chain entry now has one more hop (queue first, session second). The audit's information-level finding that the README console-menu enumeration is a non-exhaustive example was reviewed and not acted on, and its finding that the CHANGELOG had no #164 entry is closed by this entry.
- **Verification** — the acceptance evidence lives in the batch test report and the two review reports: the review's second pass is a PASS with zero new findings, the real-machine test report is READY with all P0 and P1 cases green and no new defect, the full-suite run is 1045 passed against a 1036 baseline with the failure-set difference empty on both sides, and the P1 rework commit adds nine cases whose mutation counter-proofs turn red on the old implementation and green after the restore.
- **Deployment** — this batch changes the running middleware (`mw/schedule.py`, `mw/console.py`, `mw/i18n`) and the frontend bundle (`ui/dist/index.html`, rebuilt in the same commit as the source change), so `git pull` alone is not enough: the user has to run `./deploy/install.sh` and restart the container for the schedule tab and the endpoints to be live. No new secret, no new Python package, no new mount, and `deploy/install.sh`, `deploy/verify.sh` and `deploy/main.compose.yaml` were not touched — the store is created on first use and `MW_SCHEDULE_DB` is an optional override. Nothing in this batch is live on any deployment until the user performs pull + install + restart. After deployment, grep-able markers of the new behaviour: `api_schedule_tasks` / `api_schedule_run_now` in `mw/schedule.py`, `MW_SCHEDULE_DB` in `mw/schedule.py`, and `schedule` in the `ui/dist/index.html` bundle.

## Unreleased — Issue batch M (2026-10-30): the reaper stops harvesting on stale evidence and on foreign cards, a dead delivery target becomes visible instead of silent, and the batch-L follow-ups are closed

Range: six commits `b538aa1` + `60fb7ae` + `6eb6af6` + `577c09d` + `805591d` + `ca75e14`, i.e. `4deebeb..ca75e14` (`git log --oneline 4deebeb..ca75e14 | wc -l` = 6). One commit per issue (#170 / #167 / #169 / #168), plus one rework commit closing the review's three P2 findings and one document-sync commit closing the doc audit's findings (F-M-1..F-M-7 + F-L-hist-1, including the F-M-4 code side). This entry was added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `b538aa1` — `fix(#170): 修 mw 收割层提前收割三连坑 — 物理检查新鲜度维度 / soul 落盘顺序与卡绑定条款 / 收割前卡绑定校验` — `mw/harvest.py` (+194/−5 cumulative), `mw/ledger.py` (+57), `mw/reaper.py` (+116), `mw/i18n/en.json` (+1), `mw/i18n/zh-cn.json` (+1), `mw/soul_template.en.md` (+10), `mw/soul_template.zh-cn.md` (+6), `mw/worker_contract_prompt.en.md` (+12), `mw/worker_contract_prompt.zh-cn.md` (+8), `tests/fixtures/worker_prompt_baseline_zh.txt` (+8), `tests/test_issue170_early_harvest_guards.py` (new, 333 lines).
- `60fb7ae` — `fix(#167): 修派生 sid 投递 404 静默卡死 — 永久失败首败即死信 + 投递可观测查询面` — `mw/reaper.py` (+70/−4), `mw/console.py` (+33), `tests/test_issue167_delivery_observability.py` (new, 340 lines).
- `6eb6af6` — `fix(#169): L 批 follow-up 合单 — 三码错误文案 / meta.originalFormat 双保险 / L2 抽取多行免疫 / A2B3 运行时用例` — `mw/console.py` (+4), `ui/src/views/ChatView.jsx` (+19/−2), `ui/src/i18n/locales/en.json` (+6/−2), `ui/src/i18n/locales/zh-cn.json` (+6/−2), `tests/test_issue159_attachment_image.py` (+8), `ui/tests/test_issue159_image_meta.mjs` (+38/−4), `ui/tests/test_issue58_tokens.mjs` (+8/−2), `ui/tests/test_issue_l_d1_filedrawer_refresh.mjs` (+66), `ui/tests/test_issue_m169_error_codes.mjs` (new, 144 lines), `ui/tests/test_issue_m169_runtime_fs.mjs` (new, 247 lines), `ui/package.json`, `.gitignore` (+4), `ui/dist/index.html` (rebuilt).
- `577c09d` — `docs(#168): README 增加安全提示 — 中英双语镜像各加一节` — `README.md` (+5), `README.zh-cn.md` (+4).
- `805591d` — `fix(#170): s8 审查 P2×3 回流 — mismatch 事件去重 / 绑定校验覆盖 failed+blocked+clarify / 卡绑定条款矛盾修正` — `mw/harvest.py` (+61/−32), `mw/reaper.py` (+77/−24), four bilingual template files, `tests/fixtures/worker_prompt_baseline_zh.txt`, `tests/test_issue170_early_harvest_guards.py` (+174), `tests/test_prompt_i18n.py` (+48).
- `ca75e14` — `fix(#170,#167): s9b 文档审计失同步修复 F-M-1..F-M-7 + F-L-hist-1 (含 F-M-4 代码侧)` — `design.md` (+70), `DEPLOY.md` (+2), `README.md` (+2/−1), `docs/main-soul.en.md` / `docs/main-soul.zh-cn.md`, `deploy/skills/worker-message-relay/SKILL.{en,zh-cn}.md`, `mw/harvest.py` (+94), `mw/reaper.py` (+28/−4), `mw/i18n/en.json` (+1), `mw/i18n/zh-cn.json` (+1), `mw/worker_contract_prompt.{en,zh-cn}.md`, `tests/fixtures/worker_prompt_baseline_zh.txt` (+8), `tests/test_issue170_fm4_reuse_freshness.py` (new, 378 lines).

Aggregate over the range: `git diff --shortstat 4deebeb..ca75e14` reports 35 files changed, 2629 insertions(+), 92 deletions(-) (excluding the rebuilt bundles `ui/dist/index.html` and `mw/ui_dist/index.html`: 34 files, +2576/−39).

### Fixed

- **The reaper could harvest a card before its work was actually done (#170)** — three separate holes let a false `COMPLETE` through. (1) `verify_physical` only checked that required files *exist*; a leftover file from an earlier round whose mtime predates this card's dispatch baseline passed as fresh evidence. It gained a freshness dimension: baseline = `max(task_sessions.created_at, team_work_runs.created_at)` (contract `created_at` only as fallback, because `put_contract` is `INSERT OR REPLACE` and would reset it), epsilon 2.0 s, and a distinguishable `physical_stale` outcome (`harvest.reason.physical_stale`) strictly separated from `physical_missing`. Per the 2026-10-08 boundary subtraction the check is evidence-only — a stale verdict adds `stale/baseline/baseline_source` fields to `physical_check` but never overrides the worker's verdict. (2) The soul and the worker contract prompt (all four bilingual files, the contract template being the one actually injected into derived workers) now carry two hard clauses: write the artifact, verify it exists and is non-empty, only then write `completed`; and before writing status, verify the block's card id equals your own task id. (3) A late write from a previous card's worker could flip the current block to `completed` and trigger a false harvest; the reaper (and, as second defense, `harvest._harvest_inner`) now verifies the `当前任务` block's card binding before harvesting — a mismatch yields `SKIP_CARD_BINDING_MISMATCH`, no `worker_report`, a `harvest.card_binding_mismatch` ledger event and a knock to main. The check is deliberately narrow and fail-open: only an explicit mismatch rejects; `todo_missing`, `no_binding` and check exceptions pass (no false kills of legacy cards). Verification (test report M, 170 machine, dual-arm): both original defects reproduce on BASE and are eliminated on HEAD; harvest-family regression run 101 passed; the full-suite failure-set difference is empty.
- **A delivery to a dead session id stalled the card silently forever (#167)** — when the reaper knocked on main through a derived session id that does not exist at the gateway, every attempt got HTTP 404, was retried on the ordinary exponential backoff (8 attempts, ~2.7 h of zero signal) and, although `record_notify_failure` had been writing `notify_*` columns all along, no HTTP surface exposed them — the failure was recorded but unreadable. Permanent failures (404, session not found) now dead-letter on first failure (`notify_dead_until` one year out, same magnitude as the 8-strike dead letter) with a semantic `relay.notify_permanent_failure` event carrying `reason` / `http_status` / `session_id` / `attempts` / `next_action`; temporary failures and the 429 backpressure branch are byte-identical to before. The observability surface is new: `GET /api/tasks/<id>` returns a `delivery` dictionary (six `notify_*` columns plus derived `delivery_failed` / `delivery_dead`) and the list endpoint carries the two booleans — the detail endpoint is the primary surface because it does not depend on any delivery succeeding. `task.stuck` events now carry `waiting_criteria` (threshold, idle minutes, basis chain) and the WAITING reason states its own criteria, so "why is this card WAITING" is answerable from the ledger. The batch deliberately does not promise delivery success for dead session ids — it promises the failure fact is always observable. Verification: 7 new cases plus 133 relay/reaper cases green; dual-arm run shows BASE `delivery` absent vs HEAD full dictionary, attempts bounded at 1 across 3+ reap cycles.
- **The batch-L "could be stricter" follow-ups are closed (#169)** — (1) the three image-error codes `missing_data` / `bad_base64` / `payload_too_large` no longer surface as bare English codes in the Chinese UI: four new bilingual locale keys, an explicit three-code mapping in `ChatView.jsx`, and a fallback that no longer echoes `d.error` (future unknown codes cannot leak). (2) `meta` in the compression response gained `originalFormat` (top-level field kept for compatibility) and both frontend consumers read top-level-first with a meta fallback, so the model-visible metadata shows the real format on both the compressed and the pass-through path instead of `unknown`. (3) The L2 extraction guard for the D-1 refresh key became immune to legal multi-line refactors (mutation MV-169-4-A stays green, the original defect shape still turns red). (4) A2/B3 file-browser guards gained real runtime cases (`test_issue_m169_runtime_fs.mjs`, jsdom mount, request-count assertions) in addition to the kept source-pattern assertions, and `.gitignore` gained the `.d1-tmp-*` sweep-up entry. The key-count anchor moved 715 → 719 (measured, both languages). The fifth follow-up (C-L1, `do_POST` echoing `str(e)`) was adjudicated out of this batch and is tracked as #176. Verification: `npm test` chain green (19 entries), backend H3 assertion in place, full-suite set difference empty (+22 collected, all attributable to the new files).
- **The READMEs now carry a security notice (#168)** — `README.md` gained a `## Security Notice` section (between Quick start and Where to read more, CJK=0) and `README.zh-cn.md` the mirrored `## 安全提示` section, stating that the tool ships no access security policy, recommending LAN-only use, and requiring the operator to configure their own policy before exposing it to a wider network. The three points are semantically mirrored 3×2 (a one-off comparison table lives in the fix notes; the repo has no paragraph-count gate, only the F1 CJK gate, which exits 0).

### Notes

- **What was deliberately not touched** — `mw/todo.py`, `mw/ledger.py` beyond the new read-only `get_freshness_baseline`, the gateway, `do_POST`'s outer exception handler (C-L1, tracked as #176), the `mw_events` SSE surface (no frontend consumer registered), and the main-wake event whitelist (`relay.notify_permanent_failure` is deliberately not added to it). All new harvest/reaper checks are pure reads (stat / SELECT / read TODO.md) — no subprocess, no writes outside the ledger (review REQ-170-AC6 pass).
- **Review and audit follow-ups are tracked as issues** — the review's three P2 findings were fixed in `805591d` (mismatch-event dedup now on its own `MW_BINDING_EVENT_DEDUP_MIN` window, binding check extended to failed/blocked/clarify settlements, the card-binding clause contradiction between soul and contract resolved); its five P3 concerns became issues #171–#175 and C-L1 became #176 (all open). The doc audit's findings F-M-1..F-M-7 and the historical F-L-hist-1 were closed in `ca75e14`: design.md §11.7 registers the delivery dictionary, §5.0.1 splits dead-letter semantics into the two classes, the relay SKILL's bilingual dead-letter definition covers both, the F-M-4 reuse-vs-freshness contradiction was fixed on both faces (the contract prompt now offers two lawful routes — touch the file or declare `复用来源: <path>` — and `harvest.py` downgrades a declared reuse to a warning via `extract_reuse_declaration` + `reuse_declared`/`reuse_source` fields, while an undeclared stale artifact still fails), README en/zh tone aligned, and the stuck-threshold wording unified.
- **Verification** — acceptance evidence lives in the batch test report and review report: 23/23 tester-scope ACs pass (the two diff-review ACs, REQ-169-AC7 and REQ-170-AC6, pass on review), all five original defects reproduce on the BASE control arm and are eliminated on HEAD, the full-suite failure-set difference is empty on both sides (972 vs 950 collected, +22 added / 0 removed, all attributable), mutation guards MV-169-4-A/B and MV-169-6-A turn red as designed, and `tools/i18n_docs_sync.py --strict` plus `deploy/check_dist_sync.sh` exit 0 with the dist bundle rebuilt in the same commit as each frontend change.
- **Deployment** — this batch changes running middleware (`mw/harvest.py`, `mw/reaper.py`, `mw/ledger.py`, `mw/console.py`, the bilingual prompt/soul templates and `mw/i18n`), so `git pull` alone is not enough: `./deploy/install.sh` has to run to refresh the staging copies and the container has to be restarted to load the new middleware. Nothing in this batch is live on any deployment until the user performs pull + install + restart; the freshness, card-binding, dead-letter and delivery-observability behaviours are verified in isolated instances only. After deployment, grep-able markers of the new behaviour: `relay.notify_permanent_failure` and `waiting_criteria` in `mw/reaper.py`, `physical_stale` and `verify_card_binding_for_harvest` in `mw/harvest.py`, `MW_BINDING_EVENT_DEDUP_MIN` in `mw/reaper.py`, and `originalFormat` in the `meta` block of `mw/console.py`.

## Unreleased — Issue batch L (2026-10-29): the console compresses image attachments on the server instead of losing them, the file browser learns to upload and delete inside the anchored workspace, and the batch-K parser follow-ups are closed

Range: six commits `542a769` + `953e26f` + `399b2b1` + `b456b75` + `8105d5a` + `7e0dddd`, i.e. `aeea49e..7e0dddd` (`git log --oneline aeea49e..7e0dddd | wc -l` = 6). One commit per issue (#159 / #158 / #163 / #160 / #161), plus one rework commit closing the re-test's only runtime finding (D-1, a pre-existing file-tree refresh defect the #158 acceptance exposed). This entry and the document corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `542a769` — `feat(issue159): 控制台图片附件服务端压缩端点 + 前端改造 + 独立单测 (#159)` — `mw/console.py` (+211), `tests/test_issue159_attachment_image.py` (new, 359 lines), `ui/src/views/ChatView.jsx` (+52/−2), `ui/src/i18n/locales/en.json` (+6), `ui/src/i18n/locales/zh-cn.json` (+6), `ui/tests/test_issue159_image_meta.mjs` (new, 176 lines), `ui/tests/test_issue58_tokens.mjs` (+7/−2), `ui/package.json`, `ui/dist/index.html` (rebuilt).
- `953e26f` — `feat(issue158): 文件浏览器上传/删除 — 复用 _fs_resolve 五层链 + 删除二次确认 (#158)` — `mw/console_files.py` (+179/−1), `mw/console.py` (+7), `tests/test_issue158_fs_write.py` (new, 377 lines), `ui/src/api.js` (+28), `ui/src/components/filebrowser/FileDrawer.jsx` (+158/−12), `ui/src/components/filebrowser/FileTree.jsx` (+5/−2), `ui/src/i18n/locales/en.json` (+16), `ui/src/i18n/locales/zh-cn.json` (+16), `ui/tests/test_issue158_fs_write.mjs` (new, 152 lines), `ui/tests/test_issue58_tokens.mjs` (+8/−2), `ui/package.json`, `ui/dist/index.html` (rebuilt).
- `399b2b1` — `fix(issue163): mw/todo.py 五条 follow-up F-2..F-6 — 协议键白名单 + 段头判定收敛 + 状态行优先级口径 + 脆断言加固 (#163)` — `mw/todo.py` (+116/−30), `tests/test_issue163_todo_f2_f3.py` (new, 469 lines), `tests/test_issue119_relay_confirm.py` (+50/−10).
- `b456b75` — `feat(issue160): README 捐赠段改图片按钮+链接 (中英镜像对齐 + CJK=0 门禁自证) (#160)` — `README.md` (+3/−1), `README.zh-cn.md` (+3/−1).
- `8105d5a` — `docs(issue161): main 取 workers 列表改直读本地 registry — 修正过时 base64 口径 + 显式派生字段例外条款 (#161)` — `docs/main-soul.zh-cn.md` (+8/−4), `docs/main-soul.en.md` (+11/−5), `deploy/skills/team-work-chain-orchestration/SKILL.zh-cn.md` (+4/−4), `deploy/skills/team-work-chain-orchestration/SKILL.en.md` (+14/−10).
- `7e0dddd` — `fix(D-1): FileDrawer 刷新键归一为有限数 — 修上传/删除后文件树不自动刷新 (NaN 依赖恒等)` — `ui/src/components/filebrowser/FileDrawer.jsx` (+13/−1), `ui/tests/test_issue_l_d1_filedrawer_refresh.mjs` (new, 476 lines), `ui/package.json` (jsdom devDependency + test-chain entry), `ui/dist/index.html` (rebuilt).

Aggregate over the range: `git diff --shortstat aeea49e..7e0dddd` reports 25 files changed, 3064 insertions(+), 218 deletions(-) (excluding `ui/dist/index.html`: 24 files, +2929/−86).

### Fixed

- **A large image pasted into the console chat silently disappeared (#159)** — the browser used to inline the raw file as a `data:` URL straight into the multimodal payload, and anything past the gateway's 10 MB request ceiling died without a visible error. The console now exposes `POST /api/attachments/image`: base64 in, compressed data URL out, through Pillow on the server (long edge 2048 px, JPEG quality 82 with a step-down ladder, target ≤2 MB, images already under 1 MB pass through byte-identical with `compressed:false`). EXIF orientation is transposed, alpha composites onto white, animated GIF/TIFF keep their first frame. Every failure mode is a distinguishable error code (`missing_data` / `bad_base64` / `payload_too_large` / `image_too_large` / `pillow_unavailable` / `decode_failed` / `not_an_image` / `still_too_large`) and the endpoint never falls back to inlining the raw image — a missing Pillow is a diagnosable `503`, not invisible data loss. The frontend sends images through the endpoint and appends a metadata text part after each image part, so the model sees original/compressed resolution, byte counts and saved ratio next to the image it can actually decode. Verification (test report L, 170 machine): end-to-end a 10.08 MB 3000×3000 JPEG compressed to 1.50 MB and a real vision model both decoded the compressed image and read back `2048x2048` from the metadata part; 27 backend cases plus 176 lines of frontend guards; the ten mutations MV-159-A..J each turned the expected cases red and green after restore.
- **The file browser was read-only: no upload, no delete (#158)** — `POST /api/fs/upload` and `POST /api/fs/delete` join the read surface, and every write path goes through the same `_fs_resolve` five-layer chain the read side uses (project allowlist, rel-syntax checks, normpath anchor, realpath anchor, symlink final veto) — upload resolves the target directory and the final file path separately, so a sanitized name can never escape the anchored root. Uploads are base64 JSON capped at the same 20 MB as `/api/upload`, a same-name target is a `409` reject (never a silent overwrite, never a silent rename) and the write itself is `O_EXCL`, so even a TOCTOU race cannot clobber an existing file. Delete is a hard delete of files only (directories are refused), gated by a strict `"confirm": true` boolean on the server *and* a frontend dialog that shows the full relative path and size before anything is sent. Verification: 99 backend cases (traversal vectors, symlink veto, confirm gate, conflict content-unchanged, size limits) plus a real-browser run on 170 (upload lands byte-identical, cancel sends zero requests, delete removes the file server-side); the ten mutations MV-158-A..J all turned red as expected. Known boundaries registered: hard delete is not recoverable (no recycle bin — adjudicated out of scope), and the `exists`-then-`O_EXCL` window is closed by `O_EXCL` itself.
- **The five batch-K parser follow-ups F-2..F-6 are closed (#163)** — `parse()` no longer invents a current task from prose lines that happen to contain a colon (`_parse_kv` and `current_binding` now keep only protocol keys, the whitelist derived from `BILINGUAL_FIELD_ALIASES`); the section-header check in `_split_sections` converged onto the single `_is_current_header` (strip, then `## ` prefix, then the shared recogniser — no third inline copy); the status-line read got one priority helper `_find_status_line` wired into all four entry points (`parse` / `parse_status` / `current_binding` / `diagnose`), so a stale no-dash line can no longer win over a canonical `- 状态:` line and the four readers cannot disagree; F-4 (digit+tab content lines get their prefix stripped) was adjudicated as keep-as-is with a pinning case so a future tightening must go through adjudication; the #119 relay test's brittle full-table count became a per-task count and the white-box call-count became `>= 2` plus observable-state assertions. The K-batch regression discipline held: the 10 ms per-line budget was not relaxed, `_FIELD_LINE` and the no-colon short-circuit were not touched, the equivalence harness diffed against `aeea49e:mw/todo.py` with families 2/3 byte-identical, and MV-F1-A/E were re-run green-to-red. Verification: 34 new guard cases plus the re-run trio (T-H/T-I 100 passed, worst measured line cost 1.0074 ms), MV-163-A..J all MATCH.
- **The donation link is now an image button in both READMEs (#160)** — the `Support` / `支持` sections keep their lead-in sentence and add the buymeacoffee button image inside an anchor with `target="_blank" rel="noopener noreferrer"` (the `rel` is a deliberate, registered deviation from the user-supplied snippet), bilingual alt texts, mirrored paragraph structure (2 + 2), and the F1 CJK=0 gate exits 0.
- **main reads the worker registry file instead of paying an HTTP round trip (#161)** — the SOUL and the orchestration SKILL now say: pick profiles by reading `$MW_REGISTRY` directly (top-level keys are the worker names; static fields only), and call `GET /api/workers` only when the derived `online` / `live` / `derived_state` fields are needed — those three live in console process memory and sqlite, not in the registry file. The stale "workers each carry a base64 avatar" claim was corrected (avatars became separate files back at issue #51) while the `strict=False` parsing recipe for `/api/workflows` was kept. Docs-only; `REQUIRED` marker counts stayed at 9 on both language sides.
- **The file tree did not refresh after an upload or a delete (D-1, pre-existing)** — `FileDrawer` computed its refresh key as `refreshKey + refreshTick`, but `ChatView` never passed `refreshKey`, so the key was `undefined + n = NaN` and `Object.is(NaN, NaN)` kept the `FileTree` effect from ever re-running. The defect predates this batch (introduced with issue #46) but the #158 acceptance exposed it, so it was fixed here: the key is normalized with `Number.isFinite(refreshKey) ? refreshKey : 0` inside `FileDrawer` — immune to any caller forgetting the prop. The grep-shaped #158 frontend guards could not see it (the source pattern was present while the behavior was broken), so the fix ships a five-level runtime suite (real jsdom mount without the prop, upload/delete/refresh paths assert the list call count actually increases, plus source-shape, bundle and committed-dist guards).

### Notes

- **What was deliberately not touched** — `mw/ledger.py` and `mw/reaper.py` (byte-identical to the baseline, `git diff` empty), the write side of `mw/todo.py` (`write_status_atomic` and friends, zero diff lines), the `_fs_resolve` five-layer chain body, the read-only fs handlers, `mw/registry.json`, and the gateway's `MAX_REQUEST_BYTES` (cross-repo). No new runtime dependency for the console itself (Pillow is runtime-optional with a 503 degrade), no new env variable, no compose or mount change.
- **Shared-file serialization held** — `mw/console.py` was touched by two commits at physically separated anchors (the fs write branch before `/api/upload`, the attachments branch after it), and the i18n key-count anchor moved `693 → 699 → 715` in the two commits that added keys (6 for #159, 16 for #158), each commit measuring the live value first; the final anchor matches the actual flattened key count on both language sides (715/715).
- **Document corrections ride with this entry** (doc-audit L follow-ups) — `design.md` §11.7 gained the three new endpoint rows (`/api/fs/upload`, `/api/fs/delete`, `/api/attachments/image`); the `mw/console.py` module docstring and the stale "fs read-only route" comment in `do_GET` were corrected to describe the write surface; `DEPLOY.md` now states the Pillow runtime premise for image compression; the orchestration SKILL version was bumped 1.1.0 → 1.2.0 to match the operational-scope change.
- **Verification** — acceptance evidence lives in the batch test report and review reports: full-suite failure-set difference empty on both sides (head 942 passed / 8 skipped, baseline 906 / 8, collected 914 → 950 with the +36 all attributable to new cases), `npm test` green on both sides, all 42 planned mutation counter-proofs plus 2 supplementary ones MATCH with restore-green evidence, the #160 and #161 self-built checks re-executed on HEAD, `tools/i18n_docs_sync.py --strict` and `deploy/check_dist_sync.sh` exit 0, and the dist bundle was rebuilt in the same commit as each frontend change with reproducible-build verification (double vite build byte-identical to the committed file). Review findings: P0=0 / P1=0 / P2=0, three P3 notes and two concerns registered (see the review report), none blocking.
- **Deployment** — this batch changes running middleware (`mw/console.py`, `mw/console_files.py`, `mw/todo.py`) and the console bundle, so `git pull` alone is not enough: `./deploy/install.sh` has to run to refresh the staging copies and the container has to be restarted to load the new middleware. At re-test the deployed copies on the test machine were still at the pre-batch checkout (`93c1dc5d`, md5s recorded in the test report — the deployed copies predate even batches I and K), so until `git pull` + `./deploy/install.sh` + restart, none of the compression endpoint, the fs write surface or the parser follow-ups is live.

## Unreleased — Issue batch K (2026-10-29): the contract parser reads every damaged TODO.md shape through one core, the verify script speaks the operator's language, and the receipt channel gets assertions that can fail

Range: four commits `04e04b9` + `e5eb729` + `7921b77` + `ee390d6`, i.e. `dc71a31..ee390d6` (`git log --oneline dc71a31..ee390d6 | wc -l` = 4). One commit per issue, except that #139 carries a follow-up commit closing the review's only blocking finding (F-1, a parser cost regression introduced by the first #139 commit). This entry and the document correction listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `04e04b9` — `fix(issue139): TODO.md 契约解析层健壮性 — 单一解析核心 + 四形态容错 + diagnose (#139)` — `mw/todo.py` (+132/−43), `tests/test_issue139_todo_contract_robustness.py` (new, 306 lines), `tests/test_issue152_todo_prefix.py` (+11/−8).
- `e5eb729` — `fix(issue156): verify.sh ok()/bad() 双语输出 — 复用 lib/i18n.sh 的 _i18n_pick 按 SAS_LANG 选语言 (#156)` — `deploy/verify.sh` (+5/−2), `tests/test_issue156_verify_bilingual.py` (new, 167 lines).
- `7921b77` — `fix(issue157): #119 回执通道两条 P3 观察测试加固: T4 幂等补 mw_events 行数断言 + 观察 2 竞态登记 (#157)` — `mw/console.py` (+10/−0, comments only), `tests/test_issue119_relay_confirm.py` (+39/−1).
- `ee390d6` — `fix(issue139-F1): _FIELD_LINE 相邻量词致超线性回溯, 无冒号短路 + 键名组改贪婪压平整类成本 (#139)` — `mw/todo.py` (+31/−1), `tests/test_issue139_todo_contract_robustness.py` (+150/−1).

Aggregate over the range: `git diff --shortstat dc71a31..ee390d6` reports 7 files changed, 849 insertions(+), 54 deletions(-). Files touched (7): `mw/todo.py` (+162/−43 cumulative), `tests/test_issue139_todo_contract_robustness.py` (new, +455 cumulative), `tests/test_issue152_todo_prefix.py` (+11/−8), `deploy/verify.sh` (+5/−2), `tests/test_issue156_verify_bilingual.py` (new, 167 lines), `mw/console.py` (+10/−0), `tests/test_issue119_relay_confirm.py` (+39/−1).

### Fixed

- **A damaged TODO.md could still stall the reaper, and the four read entry points could disagree about the same file (#139)** — batch I closed the `N|` line-number shape, but four residual damage shapes stayed unreadable: the `cat -n` shape (`N` + tab), a `*` bullet instead of `- `, a status line missing the `- ` prefix, and an indented status line. The last one was worse than unreadable: `current_binding` accepted leading whitespace while `parse_status` did not, so launch/advance saw a healthy card while the reaper saw an unrecognised status — two subsystems of one parser reading two facts out of one file. The read side now converges on one core: `_match_field_line` is the single field-line recogniser (indent, `*` bullet and missing `- ` all tolerated in one regex), `_is_current_header` collapses the duplicated `## 当前任务` header checks, and `_strip_line_num_prefix` was widened to `^[ \t]*\d+[|\t]` so the tab shape is stripped too. The old fast path (`if "|" not in text: return text`) was removed — it is what made the batch-I boundary assertion blind (#153), and every tolerated shape is pipe-free, so keeping it would have made the tab tolerance silently ineffective. Tolerance is strictly read-side and section-scoped: it only applies inside the `## 当前任务` section (bilingual header aliases included), the key must still match `状态`/`status`, values still pass through `normalize_status` with no new aliases, and the whole-file single-line fallback deleted in the 2026-10-03 subtraction stays deleted (a status line outside the current section still reads `None` — pinned by T-D and by mutation MV-139-C). A new `diagnose(path)` returns why a status cannot be read (`file_missing` / `no_current_section` / `no_status_line` / `unrecognized_value` / `ok`); it is pure-read with zero production callers by design (plan option A: no new runtime noise). The write side (`write_status_atomic`, `write`, `rotate*`, `init_*`, `bind_kanban_tasks`) is AST-equal to the baseline. Verification (test report K, 170 machine): the six-shape probe reads `completed` through all four entry points on all four repaired shapes while the baseline control group reproduces the old blind spots; 28 new cases in `tests/test_issue139_todo_contract_robustness.py`; the five mutations MV-139-A..E each turn the expected cases red and go green after restore; the full-suite failure-set difference against the baseline is empty (head 899 passed / 8 skipped, baseline 864 / 8, the +35 all attributable to new cases).
- **A single malformed line could drag one settlement round out to minutes (#139 follow-up F-1)** — the new `_FIELD_LINE` put three adjacent quantifiers on the same leading-whitespace run, so a long whitespace-only line without a colon forced the engine to backtrack over every split of that run: measured 16.9 s for one 400-space line on the pre-fix head, against 0.0024 ms on the baseline (whose old regex required a literal `-` and failed in constant time). The recogniser is shared by `parse_status` (the reaper's 15 s settlement loop), `current_binding`, `_parse_kv` and `diagnose`, so one damaged line could stall the very silent-stall class #139 exists to eliminate. The fix is two-part and behaviour-identical: `_match_field_line` short-circuits lines containing neither colon form (the pattern cannot match them anyway), and the key group went greedy (`([^:：]+?)` → `([^:：]+)`), which flattens the colon-present whitespace-run family. Equivalence was cross-checked by two independent differential runs (2,568,282 samples, zero differences) and the recognition surface did not narrow (full-width-space and nbsp indents still read). Guards: T-H pins a 10 ms per-line budget (stdlib `perf_counter`, no new dependency) and T-I re-pins the four shapes through all four entry points; mutations MV-F1-A (full revert: 17 344 ms red) and MV-F1-E (greedy reverted only: T-H2 red) show each half of the fix has its own teeth. Post-fix worst case measured 0.0813 ms (margin ×123).
- **`verify.sh` printed English under `LANG=zh-cn` (#156)** — `ok()` and `bad()` printed only their first (English) argument, so every gate line came out English in a Chinese deployment even though 23 of the 24 call sites (23 two-argument + 1 one-argument) already carried Chinese second arguments. The two function definitions now route through `_i18n_pick` from `deploy/lib/i18n.sh` — the same language pick `section_banner` uses — with `"${2:-$1}"` so the single-argument `LANG=` report line falls back to its English text instead of printing an empty line under `set -u`. Only the two definitions changed: call-site wording, verdict logic, exit codes and the PASS/FAIL counters are byte-identical, and `deploy/lib/i18n.sh` itself was not touched. Verification: real-script runs of the archived `deploy/` tree under both languages (zh-cn prints `容器未运行` without the English line, en the reverse, the `LANG=` line non-empty on both sides, identical ✓/✗ line sets and matching summary counts), plus six static/real-script cases in `tests/test_issue156_verify_bilingual.py`; mutations MV-156-A/B/C each turn the expected assertions red.
- **The receipt channel's two batch-J observations now have behavioural assertions (#157)** — T4 idempotence did not pin "no event is emitted": a stray `emit_event` inside `confirm_delivered` would have passed. The test now counts `mw_events` rows before and after the two confirms and asserts the count is unchanged, which sits directly on the single INSERT point (`mw/ledger.py:1395`); MV-157-A (injecting an emit) turns it red (`assert 2 == 0`). The theoretical pre-check/receipt race (card deleted between the existence pre-check and the UPDATE) was registered rather than tightened — no `DELETE FROM harvest_contracts` path exists in production code, and tightening would change the existing `ok:true, confirmed_at:null` contract for zero benefit: a comment block above the pre-check records the window mechanism and the condition that would force a tightening, and a stateful fake `get_contract` pins the current semantics so any future tightening turns that case red (MV-157-B proves it distinguishes the two). `mw/console.py` carries comments only — whole-file AST equality against the baseline holds.

### Notes

- **Two earlier entries are superseded by this one** — the batch-I #152 entry stated "the tolerated shape is exactly one — `^\s*\d+\|`" and registered the `cat -n` shape (digits plus a tab) as a follow-up; that follow-up is now closed and the tolerated set is two shapes (`^[ \t]*\d+[|\t]`), so both sentences describe the pre-batch-K parser. The batch-J #153 entry described the fast path (`if "|" not in text: return text`) as a live mechanism and warned that pattern and fast path must be re-checked together; #139 removed the fast path, so that coupling no longer exists — the case #153 added (`test_widened_pattern_caught_when_pipe_elsewhere`) keeps its teeth without it (verified under mutation on the new head).
- **What was deliberately not touched** — the write side of `mw/todo.py` (all eight write functions AST-equal to the baseline), `mw/reaper.py`, `mw/ledger.py`, `deploy/lib/i18n.sh`, `mw/todo_status_contract.json`, `ui/**` (so no bundle rebuild was needed), `mw/i18n/*` and locale files (the batch adds no locale key), and `mw/ui_dist/**`. No new dependency, secret, mount or compose change.
- **One document correction rides with this entry** — the bilingual section of `DEPLOY.md` says every line is in the chosen language; one call site (the `LANG=` report line) passes only its English text and prints that under `zh-cn` by design (there is no Chinese counterpart to pick). The section now carries an explicit exemption note for that line; no behaviour changed, only prose.
- **Verification** — acceptance evidence lives in the batch test reports (test report K and the F1 re-test): targeted sets green (28 + 129 + 27 + 8 + 33), the twelve distinct mutation counter-proofs (MV-139-A..E, MV-156-A..C, MV-157-A..B, MV-F1-A/E; the five MV-139 ones were re-run a second time after the F-1 fix) all turned red as expected and green after restore, the full-suite failure-set difference is empty on both re-test rounds (final head 906 passed / 8 skipped, collected 914, the +7 all attributable to the F-1 guards), and `npm test`, `tools/i18n_docs_sync.py --strict` and the dist sync gate all exit 0. Five review follow-ups (F-2 `parse()` invents a current task from colon-bearing prose lines, F-3 the section-header check still has a second copy in `_split_sections`, F-4 the widened strip touches `2026<TAB>` content lines, F-5 first-hit semantics can read a stale no-dash line, F-6 two #157 assertions are maintenance-brittle) are registered for the next batch; none is a regression introduced here and none blocks this merge.
- **Deployment** — this batch changes running middleware (`mw/todo.py`, `mw/console.py`) and the verify script, so `git pull` alone is not enough: the installer has to run to refresh the staging copies and the container has to be restarted to load the new middleware. At re-test the deployed copies on the test machine were still at the pre-batch checkout (md5s recorded in the test report — the deployed `todo.py` predates even the batch-I tolerance), so until `git pull` + `./deploy/install.sh` + restart, none of the #139 tolerance, the F-1 fix or the #156 bilingual output is live.

## Unreleased — Issue batch J (2026-10-29): main gets an explicit receipt channel for delivered reports, and three test-and-operations debts from batch I are closed

Range: five commits `2f18649` + `bf35dbc` + `1cc47c2` + `ec0eb7c` + `b78f9cd`, i.e. `5af0429..b78f9cd` (`git log --oneline 5af0429..b78f9cd | wc -l` = 5). One commit per issue, except that #119 is split into a code commit and a consumer-documentation commit. This entry and the document corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `2f18649` — `fix(issue119): main 侧显式回执通道 POST /api/relay/confirm + 死信顺带恢复 (#119)` — `mw/console.py` (+45/−0), `tests/test_issue119_relay_confirm.py` (new, 224 lines).
- `bf35dbc` — `docs(issue119): worker-message-relay skill 新增显式回执调用形态一节, 双语同 commit, 2.0.0→2.1.0 (#119)` — `deploy/skills/worker-message-relay/SKILL.en.md` (+35/−1), `deploy/skills/worker-message-relay/SKILL.zh-cn.md` (+28/−1).
- `1cc47c2` — `fix(issue153): 断言 6b 补快路径掩蔽补牙用例 + _strip_line_num_prefix 注释写明快路径与 pattern 耦合 (#153)` — `mw/todo.py` (+8/−0, docstring only), `tests/test_issue152_todo_prefix.py` (+28/−0).
- `ec0eb7c` — `fix(issue154): test_issue146 后端键集断言去 python3 子进程依赖, 直读契约 JSON + 运行时断言移交 pytest test_issue124 (#154)` — `ui/tests/test_issue146_todo_status_i18n.mjs` (+21/−22).
- `b78f9cd` — `fix(issue155): verify.sh 指纹报红补归因提示(中英双语) (#155)` — `deploy/verify.sh` (+4/−1).

Aggregate over the range: `git diff --shortstat 5af0429..b78f9cd` reports 8 files changed, 393 insertions(+), 25 deletions(-). Files touched (8): `mw/console.py` (+45/−0), `tests/test_issue119_relay_confirm.py` (new, 224 lines), `deploy/skills/worker-message-relay/SKILL.en.md` (+35/−1), `deploy/skills/worker-message-relay/SKILL.zh-cn.md` (+28/−1), `mw/todo.py` (+8/−0), `tests/test_issue152_todo_prefix.py` (+28/−0), `ui/tests/test_issue146_todo_status_i18n.mjs` (+21/−22), `deploy/verify.sh` (+4/−1).

### Fixed

- **A report main had already consumed could keep being re-relayed, and a dead-lettered one had no way back (#119)** — the relay marks a report delivered only on a real HTTP 200 from the main gateway, but the gateway accepts the POST synchronously and does the model turn afterwards: when the send times out (the 600 s window) or the gateway answers non-2xx after main already read the report, `notify_confirmed_at` stays NULL forever, the card is re-relayed on every scan, and after 8 attempts it is dead-lettered for a year with no recovery path. The console now exposes `POST /api/relay/confirm` with body `{"task_id": "<id>"}`: it validates the id (400 when missing), pre-checks the card exists (404, distinguishable from a 500), and calls the existing `Ledger.confirm_delivered` — the same function the relay path uses, so there is no second source of truth. One call sets `notify_confirmed_at` and clears `notify_attempts`, `notify_dead_until`, `notify_last_failed_at` and `notify_last_error` in a single UPDATE, which is what recovers a dead-lettered card; the write is `WHERE task_id=?`, so it only ever touches the explicitly named card, and repeating it is idempotent. The old path is untouched: `mw/ledger.py` and `mw/reaper.py` are byte-identical to the baseline, the relay scan SQL is unchanged, and a card nobody confirms behaves exactly as before. Seven new cases pin the endpoint (200/400/404, confirmation set, dead-letter fields actually `(0, NULL)` in sqlite, idempotence, isolation, and a regression lock that an unconfirmed card is still scanned with its fields intact); the assertions read the ledger fields, not just the HTTP status, so a stub endpoint that always answers 200 turns them red.
- **The batch-I boundary assertion could not see a widened strip pattern (#153)** — assertion 6 of the line-prefix suite only replaces the status line, and its fixture has no pipe anywhere, so the fast path (`if "|" not in text: return text`) short-circuits before the pattern runs: widening `_LINE_NUM_PREFIX` while keeping the fast path left all 22 cases green. The new case 6b injects a pipe into a non-status line so the pattern actually runs, and uses the `12:- 状态:` shape (no space after the colon) so that a widened pattern produces an observable difference — the shape suggested in the plan (`12: - 状态:`) was tried first and stayed green under the mutation, because the leftover leading space keeps the status line unmatched either way. The docstring of `_strip_line_num_prefix` now states the coupling: changing the pattern or the fast path requires re-checking both, and names the case that guards it. The pattern and the function body were not touched (AST-equal after stripping docstrings), and the existing assertion 6 is byte-identical.
- **A frontend test spawned a python3 subprocess to read the backend's key set (#154)** — `test_issue146_todo_status_i18n.mjs` ran `execFileSync('python3', …)` to import `mw.console` and read `_TODO_STATUS_SEM` at runtime, so `npm test` failed with `spawnSync python3 ENOENT` on any machine without python3 on PATH. The backend side now reads the contract JSON directly, which keeps the assertion cross-artifact rather than self-referential: the frontend side is still derived from `TasksBoardView.jsx` source in a vm sandbox and compared against the contract file — two different artifacts. The runtime half of the assertion moved to where a python already lives: `tests/test_issue124_status_alias.py` imports `_TODO_STATUS_SEM` and pins the five keys and the tuple shape, and the mjs T8 source-shape assertions still pin that both sides stay derived. Mutation counter-proofs on both sides (frontend derivation drops a key → three mjs cases red; backend comprehension drops a key → two pytest cases red) show the cross-layer teeth survived the move.
- **The fingerprint gate reported "stale" without saying what to do about it (#155)** — when the SOUL/SKILL fingerprint mismatched, `verify.sh` printed only the two hashes and "re-run install.sh", leaving the operator to guess whether a plain `git pull` was enough. The message now names the mechanism and splits the two causes: the runtime copy is a read-only bind mount generated by `install.sh`, so if only `deploy/skills/**` or the SOUL/SKILL sources changed, re-running `./deploy/install.sh` is enough, while a change under `mw/**` needs `git pull` plus the installer. Both language arguments of the one `bad` call carry the full attribution; the `bad()` definition and the fingerprint comparison were not touched. One honest boundary: `bad()` prints only its first argument, so under `LANG=zh-cn` the output is still English — that pre-existing i18n defect affects all ~18 two-argument call sites, is tracked as its own issue, and was deliberately not folded into this card; the Chinese side is verified at source level.

### Notes

- **What was deliberately not touched** — `mw/ledger.py` and `mw/reaper.py` (both byte-identical to the baseline, `git diff` empty), `mw/todo.py`'s pattern and function body, `mw/todo_status_contract.json`, `ui/src/**` (so no bundle rebuild was needed), `ui/dist/index.html`, `mw/i18n/*` and `ui/src/i18n/locales/*` (the batch adds no locale key, so the bilingual-commit discipline does not trigger), and `mw/ui_dist/**` (the deploy-time copy, not tracked). No new dependency, secret, mount or compose change.
- **Two document corrections ride with this entry** — the three-state model in `design.md` described a real HTTP 200 as the only setter of `notify_confirmed_at`, which #119 superseded: the "Confirmed delivered" line and the fix-history line now say the relay marks on true 200 while the explicit `POST /api/relay/confirm` is the second legal setter, matching the skill's new section verbatim. The §11.7 endpoint table gained the `/api/relay/confirm` row (it is an LLM-facing write endpoint, same class as `/api/resume`). No behaviour changed, only prose.
- **Verification** — re-test on the 170 machine: the four targeted sets are green (7 new #119 cases, 33 existing relay cases with zero regression, 23 for the prefix suite, 2 for the pytest status-contract half, mjs T1..T8 green), all eight mutation counter-proofs turned red as expected and back to green after restore — including the two that prove the #119 tests assert ledger field effects rather than HTTP 200 — and the full-suite failure-set difference between baseline and head is empty (head 864 passed / 8 skipped, baseline 856 / 8, the +8 all attributable to the new cases); `npm test` is green, and with python3 removed from PATH the mjs suite and `npm test` both stay green, which is the #154 acceptance itself. `tools/i18n_docs_sync.py --strict` and the dist sync gate exit 0. The production ledger on the test machine was byte-identical before and after the runs.
- **Deployment** — this batch changes running middleware (`mw/console.py`), the verify script and the skill text, so `git pull` alone is not enough: the installer has to run to refresh the staging copies and the container has to be restarted to load the new middleware. At re-test the deployed copies on the test machine were still at the pre-batch commit (md5s recorded in the test report), so until `git pull` + `./deploy/install.sh` + restart, the receipt endpoint and the new verify wording are not live. The 19 existing dead-lettered cards are cleared by calling the new endpoint per card after a human check, not by a batch tool — that is a coordinator action, not code.

## Unreleased — Issue batch I (2026-10-29): the reaper stops stalling on a line-numbered TODO.md, the settlement surface gets a test that can fail, the status contract has one source, and the orchestration skill stops contradicting the main soul

Range: five commits `01d756d` + `82cc05d` + `f61d38b` + `9354d42` + `939a4a2`, i.e. `3530929..939a4a2` (`git log --oneline 3530929..939a4a2 | wc -l` = 5). One commit per issue, except that #149 and #148 share one commit because they touch the same two assertion surfaces. This entry and the document corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `01d756d` — `fix(issue152): todo.py 解析面行号前缀容错, 四入口同享 + 回归锁测试 (#152)` — `mw/todo.py` (+52/−0), `tests/test_issue152_todo_prefix.py` (new, 270 lines).
- `82cc05d` — `fix(issue140): current_card_contract 结算面红线补测试牙齿, 被测代码零改动 (#140)` — `tests/test_issue140_current_card_contract.py` (new, 181 lines).
- `f61d38b` — `fix(issue147): orchestration skill 冲突条款收紧为建卡前零研判 + 守护测试 (#147)` — `deploy/skills/team-work-chain-orchestration/SKILL.en.md` (+28/−21), `deploy/skills/team-work-chain-orchestration/SKILL.zh-cn.md` (+12/−10), `tests/test_issue147_skill_conflict_guard.py` (new, 200 lines).
- `9354d42` — `fix(issue149/148): 状态契约真相源收敛为派生 + 断言面补强 (#149 #148)` — `mw/console.py` (+13/−6), `mw/todo_status_contract.json` (new, 9 lines), `tests/test_cron_api.py` (+33/−0), `ui/dist/index.html` (+40/−40, rebuilt in the same commit), `ui/src/views/TasksBoardView.jsx` (+9/−9), `ui/tests/test_cron_view.mjs` (+40/−5), `ui/tests/test_issue146_todo_status_i18n.mjs` (+76/−16), `ui/tests/test_issue87_fmtapierror_coverage.mjs` (+7/−0).
- `939a4a2` — `docs(issue150): README 中英两份加入视频教程入口, 链接逐字照抄 issue 原文 (#150)` — `README.md` (+5/−0), `README.zh-cn.md` (+7/−0).

Aggregate over the range: `git diff --shortstat 3530929..939a4a2` reports 16 files changed, 982 insertions(+), 107 deletions(-). Files touched (16): `mw/todo.py` (+52/−0), `tests/test_issue152_todo_prefix.py` (new, 270 lines), `tests/test_issue140_current_card_contract.py` (new, 181 lines), `deploy/skills/team-work-chain-orchestration/SKILL.en.md` (+28/−21), `deploy/skills/team-work-chain-orchestration/SKILL.zh-cn.md` (+12/−10), `tests/test_issue147_skill_conflict_guard.py` (new, 200 lines), `mw/console.py` (+13/−6), `mw/todo_status_contract.json` (new, 9 lines), `tests/test_cron_api.py` (+33/−0), `ui/dist/index.html` (+40/−40, rebuilt), `ui/src/views/TasksBoardView.jsx` (+9/−9), `ui/tests/test_cron_view.mjs` (+40/−5), `ui/tests/test_issue146_todo_status_i18n.mjs` (+76/−16), `ui/tests/test_issue87_fmtapierror_coverage.mjs` (+7/−0), `README.md` (+5/−0), `README.zh-cn.md` (+7/−0).

### Fixed

- **A TODO.md written back with line numbers could never be settled, and the platform had no tolerance for it (#152)** — `mw/todo.py::parse_status` only recognises `- 状态: <value>` inside the `## 当前任务` section, and it matched the line prefix as part of the line: a worker that read the file with a line-numbering view (`read_file`, `nl -ba`) and wrote the whole thing back verbatim turned every line into `12|- 状态: completed`, so `parse_status` returned `None`, the reaper took its "unrecognised status → wait conservatively" branch, and the card was never harvested. The G-batch instance of this stalled for 3h19m, and the mitigations at the time (a driver-side repair function, a card constraint, a skill rule) were all outside the platform, so it came back on every new environment. The parser now strips a leading `N|` from each line before the existing rules run. The strip is **line-level on purpose**: section detection (`## `) and field detection are two independent steps, so removing the prefix only at the field regex would leave the section header `3|## 当前任务` unmatched, the section would never be opened, and the status line would still be unreachable. All four read entry points share it — `parse()`, `parse_status()`, `current_binding()`, and `verify_current_task_binding()` (which inherits it through `current_binding`) — so there is no state where one of them can read a file and another cannot. The tolerance is **read-side only**: `write_status_atomic()` is untouched, so the platform does not rewrite what a worker delivered, and the TODO.md writing surface is unchanged. The tolerated shape is exactly one — `^\s*\d+\|` — and the section split, the bilingual field names, the pending/done counts and the status literals are all left as they were. The `cat -n` shape (digits plus a tab) is not tolerated and is registered as a follow-up.
- **The settlement surface had no test that could fail (#140)** — putting `'WAITING'` back into the `IN` list of `current_card_contract` left the whole related suite green, so the rule "a WAITING card must not be settled" was held only by reviewer discipline. The new test uses a real `Ledger` instance rather than a stub, establishes the positive control first (`PENDING` returns a row) so it cannot pass by finding nothing, pins `WAITING` → `None` as the subject, pins the three settlement states and the five non-settlement states one by one, and asserts the two sets are identical so a drifting set reports an exact difference. It also covers cross-run isolation and the empty-argument guard, and it reaches every status through `update_worker_state` with the actor whitelist, so the states it asserts on are reachable in the real state machine. The code under test was not modified: this issue asks for test teeth, and editing the production query would have hidden the defect instead of closing it.
- **Two of the H-batch follow-ups are now closed by construction (#149 F-2, #149 F-3)** — the backend `_TODO_STATUS_SEM` table and the frontend `TODO_STATUS_TEXT_KEYS` map were two independent literal sets kept in step only by a test, so adding a status to one side and forgetting the other was a single keystroke away. Both are now derived from one machine-readable contract, `mw/todo_status_contract.json`: the backend reads it and builds its table, the frontend imports it and builds its key map, and "change one side only" is no longer expressible. The cross-layer comparison was kept real — the backend side of the key-set assertion runs the backend module and compares the runtime objects, so the test does not grade its own homework against the same JSON it reads. Three source-shape assertions pin the shape: the frontend must stay derived, the backend must stay a comprehension, and the contract file must not carry locale keys. The `#144` content anchor now also states in its comment what it is sensitive to: it locates by content shape, so renaming the identifier it follows leaves it matching, while renaming the locale key it quotes empties the anchor set and makes the set-identity assertion report the difference explicitly.
- **The source-shape scan could be bypassed by writing the same comparison differently (#149 F-7)** — the scan looked for one exact spelling of the accepted-status comparison, so a rewritten form (`==` instead of `===`, a different set of values) slipped past it while the defect it guards against stayed. The scan now covers the whole file, matches a comparison of a status against a string literal in either quote style and either equality operator, and reports when two or more distinct literal comparisons appear, so the alternative spelling is caught. A single literal comparison is still not treated as a whitelist, which is a known boundary and not a claim of full coverage.
- **Two behaviour-equivalent mutations left the guards unable to notice (#148 OBS-1, #148 OBS-2)** — for the cron status badge, swapping the derived set for a plain own-property check while keeping the `typeof` guard changes nothing observable, so the behavioural assertions stayed green; for the cron bridge's stderr tail, replacing the whitespace collapse with a newline replacement also produces a single-line tail and stayed green. Both now have explicit source-shape assertions: one pins the derived-set lookup and the `typeof` guard as two co-existing defences, the other pins the split, join and truncate pipeline. Under the two behaviour-equivalent mutations the behavioural assertions remain green while the new shape assertions report the change, which is the point of adding them.
- **The orchestration skill told main to do what the main soul forbids (#147)** — the deploy soul had already adopted "no research before the card exists", but the skill still granted main a bounded measured baseline, encouraged file and line locating hints, and put a pre-locating step in the dispatch checklist. The skill clauses were more specific and more actionable than the principle, and a run recorded 20.2 minutes and 127 calls for the requirement-to-first-card window against a 10-minute budget. Ten places across the two language versions were rewritten so the responsibility moves: main's pre-card work is a closed set of second-scale intake (the issue text and its comments, attachments, PROJECT-MEMORY), while the measured baselines and the file and line locating hints are produced by the first research or analysis card and relayed with its conclusion. Every original information point was kept — the budget discipline, the motivation for shortening the build round, the boundary between positioning and design — and no clause is left pointing at text that no longer exists. A permanent guard asserts that ten conflicting wordings stay at zero occurrences across the whole skills tree, that the new wording is still present so the clauses cannot be resolved by deletion alone, that each of the five bilingual pairs is present on both sides, that the three anchor lines another guard depends on are untouched, and that mutating an in-memory copy of the file turns the guard red.
- **Both READMEs pointed readers at no tutorial video (#150)** — the English README gained a "Video tutorials" section with two links and the Chinese README gained a "视频教程" section with the same two links plus the channel name to search for. The links are copied verbatim from the issue body, query parameters included.

### Changed

- **The status contract has one machine-readable source of truth (#149 F-2)** — `mw/todo_status_contract.json` holds the five statuses with their family and badge class; the backend table and the frontend key map are both derived from it. The values are byte-identical to the table they replace, so nothing observable changed for any of the five statuses. The contract file travels into the container with the existing `mw/` bind mount, so no compose or install change was needed.
- **The status chip's key map follows the backend automatically (#149 F-2)** — the frontend builds its map from the contract instead of listing the five keys, so the frontend cannot drift from the backend. The lookup function's own defences are unchanged.

### Notes

- **What was deliberately not touched** — `mw/ledger.py` and `mw/reaper.py` (both byte-identical to the baseline), `mw/todo.py`'s writing path and its other parsing rules, `mw/i18n/*`, `ui/src/i18n/locales/*` (the batch adds no locale key, so the bilingual-commit discipline does not trigger), `docs/main-soul.{en,zh-cn}.md`, `deploy/.runtime-skills/**` and `deploy/.runtime-soul/**` (install.sh staging output, gitignored), and `mw/ui_dist/**` (the deploy-time copy, not tracked). No new dependency, secret, mount or compose change. The frontend bundle is tracked in exactly one place (`ui/dist/index.html`) and was rebuilt in the same commit that changed `ui/src`.
- **Two earlier entries are superseded by this one** — the #147 entry above recorded a "known tension, deliberately left in place", stating that the skill text was kept unchanged on purpose and that tightening it was a separate decision. That decision was taken back and this batch is that follow-up card: commit `f61d38b` rewrote the conflicting clauses and added the permanent guard, so the tension is resolved in the text. The H-batch entry above listed as a non-blocking follow-up that the frontend token map and the backend table "are two lists kept in step by a test rather than by construction"; that description is no longer accurate, because both sides now derive from `mw/todo_status_contract.json` as of commit `9354d42`. Both older entries carry a back-reference to this one.
- **Three document corrections ride with this entry** — the upgrade section of `DEPLOY.md` listed only the compose file and the installer's provisioning as reasons to re-run the installer, and did not mention that a pull touching the SOUL or SKILL sources needs the installer too; the runtime copies are staging directories that `deploy/install.sh` regenerates on every run, so a pull and a restart alone leave the old text in place. Two passages described those runtime copies as read-only mounts of the repository source files, which is not what the installer does; they are mounts of the staging copies the installer generates. All three were corrected here; no behaviour changed, only prose.
- **Verification** — the full backend suite is 856 passed with 8 skipped and no failures against a 793-passed baseline, a 63-case increase all attributable to this batch (22 for #152, 14 for #140, 26 for #147, 1 for #148), and the failure-set difference between baseline and head is empty; the frontend suite is green across all 14 entry points; `tools/i18n_docs_sync.py --strict`, the dist sync gate and the i18n protocol guard all exit 0. Fourteen mutation counter-proofs were run at re-test and all turned red as expected; three more are recorded as exceptions and are reported as such rather than as passes — one variant cannot be constructed at all under the derived shape (adding a sixth key to the backend while the frontend misses it), one is a positive proof (the derived key set follows the contract), and one is a known boundary (a single literal comparison is not treated as a whitelist).
- **One test-effectiveness observation, not a product defect** — widening the strip pattern on its own does not turn the boundary cases red, because the fast path that skips files without a pipe hides it; widening the pattern *and* removing the fast path turns them red, so the boundary assertion does have teeth. The wording in the implementation notes that claimed the boundary was already closed was incomplete and was corrected during the document audit that closed this batch.
- **Follow-ups registered, none blocking** — the #152 tolerance covers one prefix shape only; the scan's remaining blind spots (backtick literals, comparison through a variable, `switch` statements) are known boundaries that would need an AST-level assertion to close; the contract file carries the frontend's badge class names alongside the status semantics; and the main soul's time box and the skill's budget rule measure different axes. These are "could be stricter" items, not defects.
- **Deployment** — this batch changes the running middleware (`mw/todo.py`, `mw/console.py`, the new contract file), the frontend bundle and the skill text, so `git pull` alone is not enough: the installer has to run to refresh the staging copies and the runtime bundle, and the container has to be restarted to load the new middleware.

## Unreleased — Issue batch H (2026-10-28): five P3 debts closed — prototype-chain keys in the cron frontend, a log file for the cron bridge, content anchors instead of line numbers, one source of truth for the subagent timeout, and the TODO status chip goes bilingual

Range: six commits `65defff` + `401696d` + `15add84` + `413a833` + `42b8cd6` + `70e11a7`, i.e. `af92695..70e11a7` (`git log --oneline af92695..70e11a7 | wc -l` = 6). One commit per issue, plus one follow-up commit for the review's only blocking finding. This entry and the document corrections listed under "Notes" were added by the delivery-closure commit on top of that range.

Commits, in order, with the files each one touched:

- `65defff` — `fix(issue142): CronView 原型链键防御 + 词条键白名单单一来源 (#142)` — `ui/src/views/CronView.jsx` (+25/−8), `ui/tests/test_cron_view.mjs` (+62/−1).
- `401696d` — `fix(issue144): S2-h 行号锚改内容锚, 锚集合与残留集合恒等 (#144)` — `ui/tests/test_issue87_fmtapierror_coverage.mjs` (+63/−7).
- `15add84` — `fix(issue143): console 接 logging + RotatingFileHandler, cron 桥 stderr 落固定文件 (#143)` — `mw/console.py` (+42/−8), `tests/test_cron_api.py` (+71), `DEPLOY.md` (+1).
- `413a833` — `fix(issue145): MW_REAPER_SUBAGENT_MIN 默认值真相源收敛为引用式 + 新增守护测试 (#145)` — `DEPLOY.md` (+1/−1), `design.md` (+2/−1), `docs/main-soul.en.md` (+2/−1), `docs/main-soul.zh-cn.md` (+2/−1), `tests/test_issue145_subagent_min_doc_sync.py` (new, 92 lines).
- `42b8cd6` — `fix(issue146): TODO 状态 chip 文案 i18n 化 — status_sem 第二位改规范 token, 前端按运行时语言渲染 (#146)` — `mw/console.py` (+15/−7), `ui/src/views/TasksBoardView.jsx` (+19/−1), `ui/src/i18n/locales/{en,zh-cn}.json` (+6/−1 each), `ui/tests/test_issue146_todo_status_i18n.mjs` (new, 158 lines), `ui/tests/test_issue58_tokens.mjs` (+10/−5), `tests/test_issue124_status_alias.py` (+18), `ui/package.json` (the new frontend suite is wired into `npm test`), `ui/dist/index.html` (rebuilt in the same commit).
- `70e11a7` — `fix(issue146): TODO 状态 chip 映射表补原型链键防御 (审查 F-1 回流) (#146)` — `ui/src/views/TasksBoardView.jsx` (+31/−3), `ui/tests/test_issue146_todo_status_i18n.mjs` (+110/−7), `ui/dist/index.html` (rebuilt in the same commit).

Aggregate over the range: `git diff --shortstat af92695..70e11a7` reports 18 files changed, 817 insertions(+), 134 deletions(-). Files touched (18): `mw/console.py` (+57/−15), `ui/src/views/TasksBoardView.jsx` (+47/−1), `ui/src/views/CronView.jsx` (+25/−8), `ui/src/i18n/locales/{en,zh-cn}.json` (+6/−1 each), `ui/dist/index.html` (+90/−90, rebuilt), `ui/package.json` (+1/−1), `tests/test_cron_api.py` (+71), `tests/test_issue124_status_alias.py` (+18), `tests/test_issue145_subagent_min_doc_sync.py` (new, 92 lines), `ui/tests/test_issue146_todo_status_i18n.mjs` (new, 261 lines), `ui/tests/test_cron_view.mjs` (+62/−1), `ui/tests/test_issue87_fmtapierror_coverage.mjs` (+63/−7), `ui/tests/test_issue58_tokens.mjs` (+10/−5), `DEPLOY.md` (+2/−1), `design.md` (+2/−1), `docs/main-soul.{en,zh-cn}.md` (+2/−1 each).

### Fixed

- **A prototype-chain key could reach the cron view's CSS class and its wording (#142)** — `cronRunBadge`, `cronStateBadge` and `cronStateKey` looked their argument up in a plain object literal, so a value like `constructor`, `toString` or `__proto__` resolved to something inherited from `Object.prototype` instead of missing: the badge function returned a function object where a CSS class name belonged, and the state-key function returned the key unchanged, which rendered a bare key in the UI. All three now guard with `typeof x === 'string'` first and then test own-key membership with `Object.prototype.hasOwnProperty.call`, so any non-string shape and any inherited key collapses to `badge-unknown` / `unknown`. The `typeof` guard is not decoration: `hasOwnProperty.call(RUN_BADGE, ['completed'])` is `true`, because an array is coerced to the string `'completed'` and hits a real key — so own-key testing alone would let an array through. Three new cases pin this (eight prototype-chain keys across the three functions, four bad array shapes, and a source scan that fails if a second hand-written whitelist reappears).
- **The cron run-status wording had a second, hand-maintained whitelist (#142)** — `cronRunStatusKey` compared against four hard-coded literals while `RUN_BADGE` was the table that actually decided the badge, so adding a status to one and not the other would silently pin the wording at "unknown" forever. The whitelist is now derived: `const RUN_STATUS_KEYS = new Set(Object.keys(RUN_BADGE))`. A guard case asserts the derived set equals the table's own keys and that the literal form cannot come back.
- **The cron bridge's stderr now has a file an operator can read (#143)** — `mw/console.py` had no logging framework at all, and the console is started by `deploy/main_entry.sh` in a watchdog loop with no stdout/stderr redirection, so the only place a bridge failure was visible was `docker logs`, which does not survive a container recreate. The console now installs a module-level `mw.console` logger with a `RotatingFileHandler` at `${MW_HOME}/logs/console.log` (default `/mw_data/logs/console.log`, which the compose file bind-mounts from the host at `./data/mw_data/logs/console.log`), rotating at 5 MiB with 3 backups — console.log plus three backups is a 20 MiB ceiling. Writing to the log can never become a new way for the console to fail: the handler construction is inside a `try`, and if the target is not writable the logger falls back to stderr. The `[cron-bridge] rc=… stderr_tail: …` line moved from `print(..., file=sys.stderr)` to that logger, and the #135 contract is unchanged — the tail is still collapsed to one line, still truncated to 500 characters, and still never enters the HTTP response body, which carries only the fixed message plus the exit code.
- **A test file could go red because someone added a line above it (#144)** — `test_issue87_fmtapierror_coverage.mjs` S2-h located the two surviving `x.message || x` residuals by line number, and every insertion above them shifted the anchors (the file's own comments record two such corrections already). The line numbers are gone and replaced by a content anchor that matches the residual shape itself — a back-reference capture group expressing "the same identifier", deliberately isomorphic with the residual regex it is checking against, so it is immune to identifier renames. The anchor set must be *identical* to the residual set, not merely non-empty: asserting only "the anchor hits something" would stay green after one of the two residuals was deleted. Inserting 1, 5 or 20 lines above the target now leaves the anchor count unchanged, which is the positive proof of drift immunity.
- **The English console no longer shows Chinese in the TODO status chip (#146)** — see "Changed" below; this also supersedes the note in the #132 entry.
- **The new chip lookup reproduced the very defect this batch fixed elsewhere (#146, review finding F-1)** — the first #146 commit looked `TODO_STATUS_TEXT_KEYS[semToken]` up as a truthy table, which is exactly the prototype-chain bug #142 was raised to remove, in the same frontend, in the same batch; and the tests written alongside it did not cover it. The lookup is now a named pure function `todoStatusTextKey()` with the same two-stage guard as #142 (`typeof` then own-key test), plus `todoStatusText()` for the chip wording itself, so the consumption site cannot quietly re-open a direct table lookup. Three more cases were added: prototype-chain keys, bad shapes, and a source scan that counts subscripts of the mapping table and fails if anything outside the guard function indexes it. Reverting the guard turns all three red; deleting only the `typeof` guard turns two of them red, which is why the guard is not optional.

### Changed

- **The status wording a card chip shows is now rendered by the frontend in the reader's language (#146)** — the backend's `_TODO_STATUS_SEM` table used to carry hard-coded Chinese display text in the position the chip rendered, so an English reader saw 执行中 / 等你回复 / 子任务处理中. The second element of that tuple is now the canonical token (`working` / `blocked` / `completed` / `failed` / `waiting_sub`) and the frontend maps token to a locale key, five new keys added bilingually in the same commit (`tboard.todo_status_*`, en/zh key sets identical, 693 leaves each side). The Chinese values are byte-identical to the pre-change wording, so a zh-cn deployment reads exactly as before. This is a cross-layer contract change: an old frontend against a new backend would display the bare token, and a new frontend against an old backend degrades cleanly by passing the Chinese text through — the batch ships both sides in one commit, so no deployment has that mixed shape.
- **`MW_REAPER_SUBAGENT_MIN`'s default has one home again (#145)** — the number 60 was written down in four places (`mw/reaper.py::_subagent_wait_min`, the DEPLOY.md environment table, and both deploy souls), so changing the default meant remembering to change three documents. The three document sites now say the default is defined by `mw/reaper.py::_subagent_wait_min` and point there, and a new guard test asserts both halves: each document contains that reference verbatim, and no line that mentions a subagent restates the number (patterns `60 min`, `= 60`, `default 60`). The guard reads the code's own fallback literal rather than hard-coding 60, so changing the default in code needs no test edit — a mutation that changes the code default leaves the documents green, while a mutation that writes the number back into a document turns the guard red.

### Notes

- **What was deliberately not touched** — `mw/reaper.py` (the semantic source of truth, its default unchanged), `mw/todo.py` (the settlement path and the TODO.md contract parser are byte-identical to the baseline), `mw/i18n/*`, `mw/console_ui.py`, and everything under `deploy/` and `tools/`. No new dependency, secret, mount or compose change. The frontend bundle is tracked in exactly one place (`ui/dist/index.html`) and was rebuilt in the same commits that changed `ui/src`.
- **Three document corrections ride with this entry** — the troubleshooting row added for #143 said the 503 message was an English string with a Chinese equivalent, but the backend's `error` field is the same fixed Chinese string on every locale; it said `docker logs` still works as a fallback, which is only true when the log file itself is not writable; and it said to look for lines *starting with* `[cron-bridge] rc=`, when the formatter puts a timestamp first so the marker is a substring. The rotation-ceiling comment in `mw/console.py` said 15 MiB where `backupCount=3` means four files and 20 MiB. All four were corrected here; no behaviour changed, only prose and a comment.
- **The #132 note about the Chinese chip is superseded** — that entry recorded "the English deployment still shows the Chinese chip for this status … was not widened here". #146 widened it; see the #132 entry's back-reference.
- **Verification** — the full backend suite is 801 passed with no failures against a 792-passed baseline, a nine-test increase all attributable to this batch, and the failure-set difference between baseline and head is empty; the frontend suite is green across all 14 entry points; `tools/i18n_docs_sync.py --strict`, the dist sync gate and the i18n protocol guard all exit 0. Twenty-one mutation counter-proofs were run at re-test, plus two more with the F-1 follow-up: fifteen turned red as expected, three were positive proofs (line-drift immunity, whitelist auto-follow, code-default change needing no document edit), two were behaviour-equivalent mutations that correctly stayed green — their strengthened forms do turn red, recorded rather than hidden — and one was a contradiction inside the plan document, adjudicated before the review rather than treated as a defect.
- **Follow-ups registered, none blocking** — the frontend token map and the backend `_TODO_STATUS_SEM` table are two lists kept in step by a test rather than by construction (resolved by batch-I commit `9354d42`: both sides now derive from `mw/todo_status_contract.json` — see the batch-I entry); the #144 content anchor is coupled to the locale key it quotes, so renaming that key requires updating the anchor; and the source-shape scan covers one spelling of the derived whitelist. These are "could be stricter" items, not defects, and were logged for the coordinator to decide on.

## Unreleased — Issue #147: the main agent converts a requirement into a card instead of researching it, and every ambiguity leaves with an owner (2026-10-28)

Range: one commit `96e34e6` — `docs(#147): main SOUL 需求转换纪律 — 建卡前零研判/承接卡骨架/三分法/时间盒` (one commit ahead of `b0b4bad`, so the range is `b0b4bad..96e34e6`). Files touched (2): `docs/main-soul.zh-cn.md` (+41/−2), `docs/main-soul.en.md` (+57/−4) — `git diff --shortstat b0b4bad..96e34e6` reports 2 files changed, 98 insertions(+), 6 deletions(-); plus this CHANGELOG entry.

### Changed

- **The main agent's pre-card window is now bounded, and its deliverable is a card** — the deploy souls already said "classify coarsely, create the first card immediately, do not reproduce the problem, do not analyse root causes, do not review code yourself", but they never said what main may still do before that card exists, nor what the card must contain. The new subsection "Requirement-Conversion Discipline: zero pre-card research" (issue #147) states both: the only output is a structured requirement-intake card, and the pre-card window allows only second-level evidence — fetch the issue body and its comments, download attachments, read PROJECT-MEMORY — while grepping the repo, reading git history, running tests and probing remote machines are explicitly the receiving role's deliverable, not main's. A timebox closes the window: at most 10 minutes and 20 tool calls, and blowing it is a process violation rather than a slow start.
- **Ambiguity is split into three kinds, because the three are resolved by different parties** — a fact gap (which version broke it, whether the data source exists) is findable in the repo or on the machine and is pushed down into the first research card's goal; an intent gap (scope boundary, acceptance criteria, priority trade-off) is known only to the user and is pushed down into the card's Open Questions, where the receiving role escalates it through `.clarify.json` one at a time if thorough research still cannot settle it; a shape gap (no deliverable definition, no completion criteria) needs nobody's knowledge at all — it is a format conversion main does itself. The old acceptance wording "no ambiguity" is replaced by "every ambiguity is listed and has an owner": a requirement the next LLM can take is precisely one that knows where it is still fuzzy.
- **The intake card has a fixed skeleton, and the first card is a research card** — the body of a requirement-intake card now has a fixed shape (Goal / Context / Deliverable / Constraints / Open Questions, one ambiguity per line, tagged fact or intent), and the first card defaults to a research/adjudication card whose body states only the research goal plus the open questions — main does not pre-do the receiver's localisation work. The assignee is still chosen the way it always was: the classify endpoint plus `/api/workers` scope.tags semantics.
- **Three existing clauses were widened so the discipline has one home** — the "Things you don't do" entry now lists the four forbidden pre-card evidence-gathering moves alongside the old reproduce / analyse / review trio, with a cross-reference to the new subsection; the workflow's step 2 gains a bullet saying the first card defaults to a research/adjudication card; and the `.clarify.json` section gains the sentence that open questions the receiver still cannot adjudicate escalate one at a time through that channel, and that main must not batch-resolve them before card creation. Both language versions were changed together, section for section.

### Notes

- **No product code moved** — the diff is exactly two files, `docs/main-soul.zh-cn.md` and `docs/main-soul.en.md`; `mw/`, `tests/` and `deploy/skills/` are untouched, so the settlement path, the status machine and the TODO.md contract parser are byte-identical to the previous baseline. The requirement-intake skeleton is indented prose inside the soul, so it never parses as a TODO.md protocol key.
- **The bilingual guards hold** — the `REQUIRED` marker count is still 9 in both souls (the new subsection sits inside an existing REQUIRED block and adds no marker line), the English soul has zero CJK outside code fences, the `/api/decision-paths/classify` pointer is still in both, no hand-computed scoring formula was introduced, and `tools/i18n_docs_sync.py --strict` exits 0.
- **Verified** — the full backend suite is 792 passed with no failures, identical to the baseline count; the SOUL guard cases (bilingual decision-path section, English CJK-outside-code, classify-endpoint pointer) and the bilingual-document gate are green.
- **Known tension, deliberately left in place** — the `team-work-chain-orchestration` skill still says that main may take bounded live measurements and hand the coder card precise file/line anchors, which reads wider than the new zero-pre-card-research rule. The product decision was to keep the skill text unchanged for now, so the tension is registered rather than resolved; a follow-up card to tighten the skill is a separate decision (superseded by batch-I commit `f61d38b`, which rewrote the conflicting clauses — see the batch-I entry).
- **The run-time half of the issue is not a text requirement** — the issue's acceptance numbers (median pre-card window, share of grep-style calls) are run-level measurements with no static source of truth, so they are tracked as an observation item for real runs rather than written into the souls.

## Unreleased — Issue #132: a worker waiting on its own subagent now says "Subagent", not "Waiting for you" (2026-10-28)

Range: seven commits `b14be4c` + `795bd38` + `03cc13f` + `6f8f2ee` + `0a11086` + `6d78eca` + `b292263` — `fix(issue132): worker 等待子任务显示「子任务处理中」不再误显示等介入 (#132)`, `fix(#134/#136): cron runs 徽标 unknown 归一 + 展开连点竞态封死 (#134/#136)`, `fix(issue137): 桥层测试缺 venv 时 pytest.skip (裸 return 改 skip) (#137)`, `fix(issue135): _cron_bridge rc≠0 的 stderr 不再透传进响应 detail (#135)`, `fix(issue130): test_team_work_reaper.py 裸 rmtree 改安全清理 (#130)`, `fix(#129/#128): dist 门禁 C2 三态判定 + share 副本 ignore + 头注释悬空引用 (#129/#128)`, `fix(issue131): DEPLOY.md 环境变量表补 HERMES_WEBUI_PORT 行 (#131)`. Files touched (19): `ui/src/views/TasksBoardView.jsx` (+9), `ui/src/views/WorkersView.jsx` (+6), `ui/src/views/CronView.jsx` (+19/−2), `mw/console.py` (+18/−2), `ui/src/i18n/locales/{en,zh-cn}.json` (+2 each), `ui/tests/test_issue132_waiting_sub.mjs` (new, 153 lines), `ui/tests/test_cron_view.mjs` (+203/−1), `ui/tests/test_issue58_tokens.mjs` (key-count anchor 686 -> 688, tboard 123 -> 124), `ui/tests/test_issue87_fmtapierror_coverage.mjs` (line anchors 1410/1421 -> 1419/1430), `ui/package.json` (the new frontend suite is wired into `npm test`), `tests/test_cron_api.py` (+59/−10), `tests/test_team_work_reaper.py` (+114/−57), `deploy/check_dist_sync.sh` (+27/−9), `.gitignore` (+3), `DEPLOY.md` (+1), `docs/main-soul.{en,zh-cn}.md` (+14 / +11), `ui/dist/index.html` (rebuilt in the same commits), plus this CHANGELOG entry.

### Fixed

- **A worker waiting on its own subagent was displayed as "Waiting for you"** — `waiting_sub` is the status a worker writes while it waits for a background subagent it dispatched itself, so the ball is with the worker, not with the user. The console had no display branch for it: `TasksBoardView`'s `classify()` fell through to the amber `WAITING` badge and `WorkersView`'s `DERIVED_TO_VISUAL` had no entry, so a card could fall all the way through to the idle/offline fold and read as "Waiting for you" (zh) / "Waiting" (en) — telling the user to intervene when nobody had to. The card badge now has its own branch (busy-family blue, the `tboard.state_waiting_sub` wording), the header's current-card chain got a matching branch placed before the `WORKING` fallback, and the worker board maps `WAITING_SUB` to a dedicated `subagent` visual state (blue, reusing the busy glyph). The backend's `_TODO_STATUS_SEM` entry for `waiting_sub` moved from the grey "pending" family to the same running family and wording. The existing "Waiting for you" keys are untouched — `WAITING` still reads as waiting for you.
- **The settlement path was not touched, and that is asserted, not assumed** — the ledger, the reaper and the status module are byte-identical to the previous baseline (`git diff` over `mw/ledger.py`, `mw/reaper.py`, `mw/todo.py` is empty), so the card's settlement query, the timeout-reap path and the status-alias table cannot have been affected by a display-only change.
- **Both deploy souls now state the rule** — `docs/main-soul.{en,zh-cn}.md` gained a short section: while a worker's status is `waiting_sub`, do not intervene, do not resume, do not declare it stuck, do not harvest early; the only moment to intervene is after the reaper's dedicated over-threshold knock (`MW_REAPER_SUBAGENT_MIN`, default 60 min), and "Waiting for you" (`WAITING`) and "Subagent" (`waiting_sub`) are two different states.

### Fixed (continued)

- **A cron run badge could render an untranslated key** — the run-status badge built its locale key by string concatenation (`cron.run_status.` plus the raw status), so a dirty value or a shape the library had not produced yet rendered a bare key to the user. The state side of the same view already had a normalising pure function; the run side did not. The new `cronRunStatusKey()` returns the four known statuses unchanged and normalises everything else to `unknown` — and because it compares literally instead of looking the value up in a table, prototype-chain keys (`constructor`, `toString`, `__proto__`) cannot slip through. Both call sites use it, and the old "fall back only when falsy" form is gone. No locale key was added: `cron.run_status.unknown` already existed on both sides.
- **Rapidly toggling the run list could overwrite the newest result with a stale one** — expanding, collapsing and expanding again fires several requests, and a slow earlier response could land after a faster later one and repaint the panel with the wrong rows. The component now keeps a per-job request generation counter (a ref, so it never enters the render path) that every toggle advances; both the success and the failure path compare the generation before writing back and drop a stale response. Guarding only the success path would still have let a stale failure repaint a successful panel as an error.
- **A failing cron bridge no longer echoes its stderr into the HTTP response** — when the bridge subprocess exits non-zero, the response `detail` carried the tail of the process's stderr. The bridge script already collapses its own business exceptions, so a non-zero exit only ever means an interpreter-level fault (a path, a version) — information that does not belong in a response body. The response now carries a fixed message plus the exit code, and the stderr tail moves to the console's log stream, collapsed to one line (so a multi-line payload cannot forge extra log lines) and truncated to 500 characters. The log write is itself guarded, because a closed stderr pipe must not become a new way for this function to throw.
- **A test file could report coverage it never had** — the cron bridge cases skipped themselves with a bare `return` when no cron virtualenv was present, which pytest records as *passed*. The report therefore showed coverage that did not exist. All eight sites now call `pytest.skip()` with a reason that names the missing interpreter, split into the two real cases (the interpreter is absent vs. the interpreter exists but cannot import the cron package). The product assertions are unchanged.
- **A cleanup race could turn a green suite red** — the reaper test file built its sandbox with `mkdtemp` and deleted it with a bare `rmtree`, while the reporting thread reopens the ledger in the background and recreates its write-ahead-log files; the delete scan and the recreate interleaved, and the final directory removal failed. The directory lifecycle moved to the pytest `tmp_path` fixture, with a matching fallback for the direct-run path. The product assertions are unchanged, and the file's direct-run entry point also stops referring to a test name that no longer exists.

### Changed

- **The dist gate can now tell "deployed but the copy was deleted" from "not deployed yet"** — the copy-consistency check skipped whenever the runtime bundle was absent, which conflated a bare clone with a deployment whose runtime bundle had gone missing. The gate now uses the stamp file that the install script writes at deploy time: stamp present but the bundle gone is a failure (with the fix — re-run the install script — in the message), stamp and bundle both absent is the legitimate skip. The header comment of the gate script now points at the in-repository documentation instead of a process note that does not exist in a clean clone.
- **The second deployment copy of the frontend bundle is now ignored** — the install script copies the bundle to a host-side share directory as well, and that copy could be pulled back into the index by a blanket `git add` in a deployed working tree. The ignore rules now cover it.
- **One more environment variable is registered** — `HERMES_WEBUI_PORT` was missing from the environment-variable table, although the compose file, the install script and the verify script all read it. The table now lists it next to the other Hermes-home entries, with the row label spelling out that it is the optional WebUI embed's port and not this platform's console port (which is `CONSOLE_PORT`).

### Notes

- **No new secret, package, mount or compose change** — this batch touches the console's status display, one error-message path, two test files, one shell gate and three documents. The cron bridge keeps using the existing virtualenv interpreter and the existing Hermes home; the install and verify scripts are unchanged.
- **Deployment impact** — `ui/src` changed, so `ui/dist/index.html` was rebuilt and committed in the same commits as the source changes (the tracked-artifact discipline in DEPLOY.md §5 is unchanged: only `ui/dist` is tracked, and the install script copies it at deploy time). **The runtime effect needs a user-side `git pull` followed by the install script** — a pull alone does not refresh the deployed bundle.
- **The English deployment still shows the Chinese chip for this status** — the backend's status wording table is hard-coded Chinese, so an English reader sees the Chinese wording in the card-status chip. This is the pre-existing shape of the other statuses in the same table and was not widened here. **Superseded by issue #146** (see the batch-H entry above, commits `42b8cd6` + `70e11a7`): the status wording is now a canonical token the frontend renders in the reader's language, so an English deployment no longer shows the Chinese chip.
- **Verification** — the full suite is 792 passed with no failures, the frontend suite is green, the dist gate is green and the bilingual-document gate exits 0. The mutation counter-proofs for each fix turned red when the fix was reverted and green again after it was restored.

## Unreleased — Scheduled tasks: the console gets a "Scheduled" menu entry that lists cron jobs and can pause / resume / queue them (2026-10-27)

Range: five commits `ffca75b` + `0a3c2e9` + `2f48ece` + `391fa7c` + `e66cc99` — `feat(cron): 定时任务端点 + venv 子进程 JSON 桥 (卡 t_da1c3a64 / s4)`, `feat(cron-ui): 定时任务视图 CronView + NAV 入口 + 双语词条 + dist 重建 (卡 t_da1c3a64 / s4)`, `test(cron): 定时任务两层测试 CT1-CT9 + MV1-MV3 (卡 t_da1c3a64 / s4)`, `test(cron): D-1 MV3 变异锚限定 _cron_bridge 作用域 + 补行为断言 (卡 t_59874c29 / s5b)`, `fix(cron-ui): D-2 窄屏操作区独立行 + 按钮 44px 触达规范 (卡 t_59874c29 / s5b)`. Files touched (11): `mw/console.py`, `tests/test_cron_api.py` (new, 540 lines), `ui/src/views/CronView.jsx` (new, 374 lines), `ui/src/App.jsx`, `ui/src/api.js`, `ui/src/i18n/locales/{en,zh-cn}.json` (+50 each), `ui/tests/test_cron_view.mjs` (new, 361 lines), `ui/tests/test_issue58_tokens.mjs` (key-count anchor 652 -> 686), `ui/package.json` (the new frontend suite is wired into `npm test`), `ui/dist/index.html` (rebuilt in the same commits), plus this CHANGELOG entry, plus `design.md` (§11.7 endpoint registry) and `DEPLOY.md` (§3 environment-variable table).

### Added

- **A "Scheduled" entry in the console menu** — `CronView` renders the cron job list with four states (loading skeleton / empty / error with retry / ready), polling every 20 s only while the tab is visible and never while a write operation is in flight. Each card shows name, schedule, last/next run, and a two-line prompt summary. The NAV entry sits between "Workflows" and "Pixel Office" with a clock icon, and the whole view is bilingual (34 new locale keys, both sides in the same commit).
- **Three job operations, each with a frozen visibility matrix** — `scheduled` jobs offer "Run" and "Pause", `paused` jobs offer "Resume", terminal (`completed` / `error`) jobs offer none and point the user at the main agent instead. The matrix is a pure function (`cronActions(state)`), so it is asserted cell by cell in tests. There is no second confirmation dialog (all three operations are reversible) and no optimistic rewriting: the flow is *disable -> request -> toast -> re-fetch -> re-enable*.
- **"Run" means "queue for the next tick", and the toast says so** — the success copy is `已排入下次调度` / `Queued for the next tick`, deliberately not promising that the job has already started. The scheduler-liveness heartbeat is read directly from the ticker files; when the ticker is down a persistent banner says so, and when the heartbeat file is missing no banner is shown at all.
- **Five backend endpoints** — `GET /api/cron/jobs` (list + ticker liveness), `GET /api/cron/jobs/<id>/runs?limit=` (recent executions, clamped to 1..10, default 3), and `POST /api/cron/jobs/<id>/pause|resume|trigger`. The error contract is fixed: 404 when the job is gone, 409 on a state conflict (a terminal job cannot be triggered), 422 for a malformed `job_id` or an unknown action, 503 when the cron data source is unavailable. The endpoint registry in `design.md` §11.7 now lists all five.
- **A JSON bridge to a venv subprocess, because the console's own interpreter cannot import `cron.*`** — the console runs on `/usr/bin/python3.13`, where `import cron` fails (`ModuleNotFoundError`, and `PYTHONPATH=/opt/hermes` still misses `yaml`). So the console starts a short-lived subprocess on the Hermes venv interpreter (`PYTHON_BIN`, default `/opt/hermes/.venv/bin/python3`) and speaks JSON over stdin/stdout. The bridge script is an embedded constant that uses only public `cron` API (`list_jobs` / `get_job` / `pause_job` / `resume_job` / `trigger_job` / `effective_job_state` / `list_executions`); no `shell=True`, no string concatenation into Python source, and the request fields are whitelisted (`action` / `job_id` / `limit`). The `job_id` is validated against `^[A-Za-z0-9_-]{1,64}$` before the subprocess is even started, and the action is checked against a whitelist at both the endpoint and the bridge.
- **Same-source guarantee for the job store** — the subprocess environment explicitly overrides `HERMES_HOME` (never inheriting a possibly-mutated value) with the value of `MW_HERMES_HOME` (default `/opt/data`), and the bridge echoes the home it actually used back in its response; the console asserts the two are equal and answers 500 if they are not. This is the same store the scheduler ticker reads, so the list the user sees is the list the scheduler runs.

### Notes

- **Deliberately not in this batch** — there is no delete and no edit. Removing a job is irreversible and was not on the feature list; changing a schedule or a prompt goes through the main agent's LLM instead. The bridge's action whitelist has exactly five entries (`list` / `runs` / `pause` / `resume` / `trigger`), so there is no code path that could delete a job even by accident.
- **Deployment impact** — this batch changed `ui/src`, so `ui/dist/index.html` was rebuilt and committed in the same commits as the source changes (the tracked-artifact discipline in DEPLOY.md §5 is unchanged: only `ui/dist` is tracked, and `install.sh` copies it at deploy time). No new secret, no new Python package, no new mount and no change to `deploy/install.sh` or `deploy/verify.sh`: the cron bridge reuses the existing venv interpreter and the existing Hermes home. `deploy/main.compose.yaml` was not touched.
- **The console has no independent authentication layer on port 8700** (no Origin/Referer/CSRF check), so the cron write endpoints follow the same convention as the existing write endpoints (`/api/task/cancel` and friends): the port is only exposed on a trusted internal network, and the write path is guarded by the action whitelist, the `job_id` regex, and the bridge's lack of an injection surface. This is a documented pre-existing convention, not a change introduced here.

### Tests

- **Two test layers** — the endpoint layer mocks the bridge boundary and asserts the response shapes, the error-code table and the red lines (no `DELETE` route, whitelisted `job_id`, no private `cron` symbols in the bridge source, `HERMES_HOME` explicitly passed); the bridge layer really runs the subprocess against an isolated `HERMES_HOME` with a fake job store, so pause/resume round-trips and trigger semantics are exercised against the real library.
- **Mutation counter-proofs have teeth** — removing the bridge's timeout branch turns two cases red (the scope anchor no longer finds the branch, and the behavioural assertion sees the generic fallback's `str(e)` instead of the timeout-only `detail`); deleting the "Run" button from a `scheduled` job turns the visibility case red. The timeout anchor is scoped to the bridge function body on purpose: an unscoped anchor used to be satisfied by an unrelated `except TimeoutExpired` elsewhere in the same file.
- **Regression counter-proofs for the two review findings** — the narrow-screen fix (the action row becomes its own column below 768 px and the buttons reach the 44 px touch target, with the desktop layout restored byte-for-byte above the breakpoint) was measured in a real 375 px browser: every button is 44 px tall, nothing overflows horizontally, and the desktop rendering is unchanged.

## Unreleased — Issue #125: the second tracked frontend bundle is gone, so dist drift is physically impossible, and a local gate keeps it that way (2026-10-27)

Range: two commits `ba28911` + `409f6ea` — `fix(#125): dist 双份漂移根治 — 路线A 单一 tracked 产物 + 本地门禁 + 口径同步` and `chore(#125): 门禁脚本补可执行位 (deploy/check_dist_sync.sh), 与 deploy/install.sh / deploy/verify.sh 一致`. Files touched: `.gitignore`, `DEPLOY.md`, `deploy/check_dist_sync.sh` (new, 126 lines, mode 100755), `deploy/install.sh` (comments only), `deploy/verify.sh`, `mw/ui_dist/index.html` (deleted from index, 347 lines), plus this CHANGELOG entry.

### Fixed

- **The dual-bundle drift trap is closed at the source (route A)** — the repo tracked two frontend build outputs (`ui/dist/index.html` and `mw/ui_dist/index.html`) and they had silently drifted (md5 `406cfa2a…` vs `6fd0c573…`); anyone validating the UI against the in-repo `mw/ui_dist` copy tested a stale UI and misread it as "features disappeared". `mw/ui_dist` is now untracked (`.gitignore` covers the whole directory) and is rebuilt by `install.sh` §3 at deploy time from `ui/dist` — the only tracked build output is `ui/dist/index.html`, so the "two copies can disagree" state no longer exists. **Lineage note: this supersedes the old INV-13 dual-copy byte-identical discipline** referenced in earlier entries of this changelog; the current contract is DEPLOY.md §5 ("only ui/dist is tracked; validate the UI via the live endpoint or ui/dist, never the working-tree mw/ui_dist").
- **A local gate keeps it that way** — new `deploy/check_dist_sync.sh` (no CI platform needed): C1 fails if `mw/ui_dist` ever returns to the index, C2 fails on md5 drift between `ui/dist` and the local runtime copy in either direction (skipped, not failed, on a bare clone before deploy), C3 fails if `ui/dist/index.html` is missing. Hashing goes through `deploy/lib/hash.sh::hash_of` (issue #113 discipline: no bare `md5sum`), messages are bilingual via `deploy/lib/i18n.sh`. `verify.sh` runs it report-style (exit code wrapped in `if`, FAIL counted without truncating the remaining sections), taking the verify checklist from 13 to 14 items.
- **Verified** — four-way mutation counter-proofs all red (drift either copy → C2 red; force-add back to index → C1 red; missing `ui/dist` → C3 red), bare clone stays green with C2 correctly SKIPPED; the 170 real-machine end-to-end chain closed for the first time: clean clone → `install.sh` → `curl :console | md5sum` == `ui/dist` md5 (`406cfa2a…`) → `verify.sh` 14/14. Red lines held: zero `ui/src` changes, zero `console.py` dual-channel changes.

## Unreleased — Issue #126: two test cases stop producing false reds under concurrent runs (tmp_path lifecycle + a behavioral short-circuit assertion) (2026-10-27)

Range: one commit `68d5862` — `fix(#126): 两个用例时序/清理竞态 — g9 改 tmp_path + C2 改行为断言`. Files touched: `tests/test_reaper_issue_9_guards.py`, `tests/test_issue58_tokens.py` (tests-only, +52/−7), plus this CHANGELOG entry.

### Fixed

- **g9 cleanup race** — the case built its sandbox with `mkdtemp` + a bare `rmtree` in `finally`, and the reporting-relay thread that `reap_once` spawns reopens the ledger after the test body, recreating WAL files under the directory being deleted (`OSError: [Errno 39]`). The directory lifecycle moved to the pytest `tmp_path` fixture (retrying teardown), with a `TemporaryDirectory(ignore_cleanup_errors=True)` fallback for the `__main__` direct-run path; both product assertions are byte-identical to before.
- **C2 wall-clock proxy** — `assert time.time() - t0 < 2.0` was a proxy for "empty registry → settlement short-circuits without waiting on HTTP", and heavy load broke it at 2.04s. The case now asserts the semantics themselves: monkeypatched `urlopen` probe records zero HTTP calls on the settlement path (`_http_calls == []`), which is strictly stronger than the wall clock. The wall-clock guard is kept (red line: never delete it) with the threshold moved 2.0 → 5.0, the exact single-call HTTP timeout in `harvest.py`, so a real hang still trips it.
- **Verified** — 170 real-machine concurrency hard gate: 3 rounds x dual-process full-suite = 6 full runs, 0 false reds; local targeted 8-process x 2 rounds clean; mutation counter-proof (forcing one HTTP call in the short-circuit) turns the new assertion red; full suite 764 passed unchanged; direct run 17/17.

## Unreleased — Issue #127: five E-batch review carry-over cleanups, with the timeout-settlement trap pinned by regression locks (2026-10-27)

Range: one commit `506a7e0` — `fix(#127): E 批审查建议级五项清理 — timeout 前置短路 + 单趟模板替换`. Files touched: `mw/harvest.py`, `mw/reaper.py`, `mw/console_files.py`, `mw/worker_contract_prompt.en.md`, `tests/test_team_work_reaper.py`, `tests/test_issue122_md_open.py`, `tests/test_i18n_protocol_guard.py`, plus this CHANGELOG entry.

### Fixed

- **S-1 harvest status normalization, without breaking timeout reaping** — the failed/blocked branches now route through `normalize_status` with ASCII-subset alias sets proven equal to the old literal sets (zero behavior change), while `"timeout"` — a platform-internal reaper reap value, not a worker-writable TODO status, and deliberately absent from `STATUS_ALIASES` — is short-circuited before normalization with an explanatory comment. Naively folding it into the normalizer would have dropped timeout reaping into the unknown-status fallback and silently reclassified it COMPLETE; two new regression locks (`test_s1_harvest_timeout_still_FAILED_with_timeout_reason`, `test_s1_timeout_not_in_alias_table`) pin behavior and table against future vocabulary changes.
- **S-4 template substitution is now single-pass** — the chained `replace(__TITLE__).replace(__BODY__)` allowed placeholder re-expansion in both directions (a filename containing the body placeholder injected content into `<title>`; a body containing the title placeholder got the filename injected). One `re.sub` with alternation and a lambda resolves each placeholder exactly once; injection counter-proof tests cover both directions. The issue's suggested "swap the replace order" was measured to only move the defect (4 reds on the other direction) and was rejected.
- **S-2 / S-3 / N-4** — `reaper.py` docstring now names the real constant `IN_PROGRESS_SET`; unused imports removed (`Path` in `console_files.py`, `os` in `test_i18n_protocol_guard.py`, both AST-verified as unused); `worker_contract_prompt.en.md` gained its trailing newline, matching the zh side (zh byte-equal baseline intact).
- **Verified** — four mutation counter-proofs all red then restored green (disable the timeout short-circuit → the P0 silent-reclassify reproduces; inject `timeout` into the alias table → table guard red; restore chained substitution → 3 reds; swapped order → 4 reds); targeted suites 18 passed + 61/61 script-style; full suite 766 passed on both sides (the +2 cases are the two new S-1 locks, set diff closed).

## Unreleased — I-1 follow-up: markdown open-mode rendering no longer 500s on adversarial NUL-placeholder input (2026-10-26)

Range: one commit `0cd3110` — `fix(I-1): md_render NUL 占位符越界致 open 模式 .md 渲染 500, 索引防护+渲染段兜底双保险`. Files touched: `mw/md_render.py`, `mw/console_files.py`, `tests/test_issue122_md_open.py`, plus this CHANGELOG entry. Source: review finding I-1 (`REVIEW-E-20261026` §6) and doc-audit carry C-1, fixed as a follow-up card on `main` after the E-batch merge.

### Fixed

- **A crafted file could turn "open in browser" into a 500** — the placeholder restore regex in `mw/md_render.py` matched literal `\x00<digits>\x00` sequences that survive `html.escape`, and an out-of-range index into the code-snippet list raised `IndexError`, which `handle_fs_get` did not catch. The restore step now bounds-checks the index against `[0, len(codes))`: legitimate placeholders still restore to `<code>`, forged ones stay as escaped text with no tag injection.
- **Any render-time exception now degrades instead of failing the request** — `_render_md_open_page` wraps the render call in `except Exception` and returns `None`, routing the file through the existing `text/plain` fallback path, so the documented degradation contract covers every render failure, not just oversize and read errors.
- **Verified** — 5 new regression cases in `tests/test_issue122_md_open.py` (adversarial input does not raise, legitimate code still restores, no forged `<code>42</code>`, multi-segment restore unaffected, pure-fake generates no tag); independent probe on the merged tree confirms the original crash input returns escaped text and normal code spans still render.

## Unreleased — Issue #124: TODO status values get one bilingual alias table behind a single normalization entry point, ending silent settlement stalls (2026-10-26)

Range: one commit `dc91f69` — `fix(#124): TODO 状态中英别名表 + 单一归一化入口, 结算卡死根治`. Files touched: `mw/todo.py` (+42), `mw/reaper.py`, `mw/console.py`, `mw/worker_contract_prompt.{en,zh-cn}.md`, `tests/fixtures/worker_prompt_baseline_zh.txt`, `tests/test_i18n_r3_todo.py`, `tests/test_issue124_status_alias.py` (new, 275 lines), plus this CHANGELOG entry.

### Fixed

- **Chinese and variant status writings were silently mis-settled** — the terminal-state recognition was six scattered hardcoded sets (reaper completed/failed/blocked gates, the in-progress set, the late-settlement gate, the console reassess gate), none of which knew `已完成` / `已失败` / `已阻塞` / `done`. A worker writing `状态: 已完成` got its card reaped as `timeout` (false failure) and `状态: 已阻塞` never reached NEED_CLARIFICATION (silent chain stall).
- **One entry point, one table** — `mw/todo.py` now owns `normalize_status(raw)` over `STATUS_ALIASES`: five canonical English values (completed / failed / blocked / working / waiting_sub), 21 aliases total, case- and whitespace-insensitive, unknown input returns `None` (no guessing). All six reaper call sites and both console gates (display mapping + reassess) converge on it; the local in-progress set construction and its direct constant references are gone, and a repo-wide scan guard forbids reintroducing bypass literals. `_TODO_STATUS_SEM` is keyed by canonical value, so a Chinese-variant card now shows the correct badge instead of the gray queued one.
- **Worker contract prompts teach the canonical form** — both bilingual templates state that terminal states are written with the English canonical values, with the Chinese writings kept only as compatibility aliases.
- **Verified** — 18 new guard cases (table completeness, three-path settlement parametrized, delete-one-alias mutation counter-proofs for 已完成/已失败/已阻塞, bypass-literal scan with `normalize_status` count >= 6); 170 real-machine `_reap_one_task` maps 已完成→COMPLETE / 已失败→FAILED / 已阻塞→NEED_CLARIFICATION (D-tip same input: SKIP); late settlement COMPLETE/HARVESTED; console badge green in a real browser; full-suite pytest 764 passed on both sides.

## Unreleased — Issue #122: file preview wraps overlong lines in all four shapes, and "open in browser" renders markdown server-side (2026-10-26)

Range: one commit `cb1e10f` — `fix(#122): 文件预览四形态超长行换行 + open 模式 .md 服务端渲染`. Files touched: `mw/console_files.py` (+80), `mw/md_render.py` (new, 197 lines), `tests/test_issue122_md_open.py` (new, 221 lines), `ui/src/index.css`, `ui/src/components/filebrowser/FilePreview.jsx`, `ui/dist/index.html` (rebuilt same commit), plus this CHANGELOG entry.

### Fixed

- **Four overlong-line shapes all wrap, none truncate** — F-a plain-text preview `pre` gets a `.wrap-anywhere` rule (custom because Tailwind 3.4 has no `overflow-wrap: anywhere`; `word-break: normal` explicitly excludes break-all), so space-free 5000-character tokens break at the viewport edge; F-b markdown fenced code blocks switch from horizontal-scroll `overflow-auto` to `pre-wrap` + anywhere; F-c inline `code` and links wrap without bursting the bubble; F-d tables get `table-layout: fixed` with per-cell anywhere wrapping. The red line held: zero `truncate`/ellipsis in the changed CSS — content stays fully visible.
- **"Open in browser" on `.md` now renders** — new stdlib-only `mw/md_render.py` (escape-first invariant: HTML-escape before any markup generation; link whitelist https/mailto/#; images degrade to alt; fence interiors never parsed) serves rendered markdown under `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox` — no script execution, no exfiltration surface. Over-1-MiB or unread files fall back to the plain-text stream; `.txt`/`.log`/`.json` open behavior is unchanged.
- **Verified** — real-browser measurements: 5000-char single-line `.txt` preview `scrollWidth == clientWidth` (0px overflow, 5001 chars intact); counterfactual CSS override overflows 36674px, proving the fix is what holds it; `.md` open returns 200 + sandbox CSP with rendered `<h1>/<table>/<pre>` and zero `<script>`; 45 rendered tags carry zero dangerous attributes. `ui/dist/index.html` rebuilt in the same commit and byte-identical to an independent `vite build`.
- **Known carry-over (registered, not blocking)** — review I-1: a literal NUL-digit-NUL sequence inside a `.md` file can make the code-placeholder restore index past the list and raise `IndexError` (single request 500, process safe, not an XSS). Fix shape options are recorded in REVIEW-E §6; a follow-up card is handed to the coordinator.

## Unreleased — Issues #120 + #121 + #123: the E3 case no longer trusts readdir order, the ph_url dual tables are value-aligned behind a new consistency guard, and `.env.example` finally matches the post-#109 reality (2026-10-26)

Range: one commit `a33c028` — `fix(#120/#121/#123): E3 用例去 readdir 序 + ph_url 双表对齐 + 文档口径同步`. Files touched: `tests/test_issue114_post_terminal_output.py`, `tests/test_i18n_protocol_guard.py`, `mw/i18n/{en,zh-cn}.json`, `mw/reaper.py`, `mw/md_render.py`, `.env.example`, `DEPLOY.md`, `design.md`, `deploy/skills/team-work-chain-advance/SKILL.en.md`, `deploy/skills/worker-message-relay/SKILL.en.md`, plus this CHANGELOG entry.

### Fixed

- **#120 (test hermeticity)** — `test_e3_scan_cap_bounds_work` wrapped `os.walk` in a `_sorted_walk` that sorts deterministically (grabbing the real walk reference to avoid self-recursion), removing the implicit "old files first" assumption that 170's ext4 `dir_index` violated. The cap semantics under test ("bounded stat budget, stop on hit") are unchanged and the product code was not touched — the diff is tests-only. 170 real-machine: the case that was permanently red at D-tip is green, 3 consecutive runs, and the full suite is 764 passed on both sides.
- **#121 F-1 (dual-table drift)** — `console.fallback.ph_url` in `mw/i18n/{en,zh-cn}.json` was still the pre-#109 `http://<host>:8643` while `_LANG_TABLES` had moved to `http://hermes_<name>:8642`; all four tables now carry the same value, and a new guard `test_json_vs_lang_tables_value_consistency` (G1b) closes the old "keys only, values unchecked" gate gap — mutating one side turns it red, and the guard self-checks that a zero-intersection key set would not silently void it.
- **#121 F-3/F-4 (dead code + verdict honesty)** — the unreferenced `active_run`/`base` parameters of `_notify_post_terminal_output` are deleted with their call sites, and the no-initiator path now records `NO_INITIATOR` instead of falsely claiming `NOTIFIED`, with a new assertion that the dedup event still lands.
- **#123 I-1/S-2/S-3 (doc caliber)** — `.env.example` no longer tells operators to register with `http://<host_ip>:GW_PORT` + an `X-API-Key` header (both wrong since #109: registration goes to the container-internal alias `http://hermes_<name>:8642` with a `Bearer` header); the GW_PORT section keeps only a bilingual deprecation note. DEPLOY.md's 8642 symptom line gained a `(pre-#109)` qualifier preserving the historical cause analysis, and design.md's routing example moved to the container-internal address.

## Unreleased — README: a bilingual sponsorship entry (Buy Me a Coffee) (2026-10-26)

Range: one commit `a780678` — `docs(readme): add buymeacoffee sponsorship link (#E-readme-donate)`. Files touched: `README.md` (+4), `README.zh-cn.md` (+4), plus this CHANGELOG entry.

### Added

- **One Support / 支持 section per README, mirrored position** — added right after Acknowledgements / 致谢 on both sides, one line of copy plus `https://buymeacoffee.com/feigbar`, no tracking parameters, no badge images, no third-party JS, zero deletions to existing sections. Coverage note: the three preceding `docs(readme)` commits on the base (`fa1c1bf` / `194dd76` / `02e5222`) are post-D-batch README housekeeping (English-first home, zh filename restore, gufo + halogen-flash-server credits) and are covered by this entry rather than separate ones.

## Unreleased — Issue #117: the #116 answered-badge guards S1b/S1d are upgraded from string-presence checks to render-condition structural assertions with mutation counter-proof (2026-10-26)

Range: one commit `308b6d8` — `test(issue117): 角标守护 S1b/S1d 升级为渲染条件结构断言 + 变异反证`. Files touched: `tests/test_issue116_ui_conflict_consumption.py` (+551/−12), plus this CHANGELOG entry.

### Changed (test quality)

- **Presence assertions could not fail on a broken render condition** — S1b/S1d used to assert only that `"step.answered_by"` / `"t.answered_by"` appear somewhere in the source, so `{step.answered_by && (` rewritten to `{false && (` (badge never renders, string still present) stayed green. The guards now mask comments/strings/template-literals/regex literals with a pure-stdlib JS/JSX masker (1:1 length-preserving, braces kept as structural anchors), locate the badge call-site anchor `t('tboard.answered_badge', …)`, walk brace-pairing outward to the render-guard frame that structurally wraps it, and assert the guard condition actually references `answered_by` — not a comment, not another field. The fallback surface is i18n-sentinel-expanded before analysis (raw template braces are unbalanced until sentinel values close them; 148/148 balanced after expansion).
- **Mutation counter-proof (issue-mandated, new S1m ×2)** — mutating the render condition to a `false` constant, or to read the wrong field, must turn the same judgment red. Mutation points are derived from the structural location (not hardcoded source literals), so they still aim at the real guard after source edits, and are applied only to in-memory copies — product files are never touched.
- **Verified** — targeted 10 passed (was 8); disk-level counter-proof: real edits `{step.answered_by && (` → `{false && (` and `${t.answered_by?` → `${false?` turned S1b/S1d red as required, restore returned 10 green, product md5 unchanged; full-suite pytest 723 passed (baseline 721 + 2 new, zero regression); 170 real-machine re-run 10/10 passed.

## Unreleased — Issue #114: the reaper alerts main when a settled terminal card's workspace shows new output (post-terminal output alert) (2026-10-26)

Range: one commit `8d8f3b9` — `feat(issue114): reaper 终态卡新产出告警 (post-terminal output alert)`. Files touched: `mw/reaper.py` (+163), `tests/test_issue114_post_terminal_output.py` (+320, new), plus this CHANGELOG entry.

### Added

- **Hook 3.7 `_notify_post_terminal_output` closes the second half of #104 expectation 3** — after a card reaches a terminal state (`HARVESTED` / `CANCELLED` / `ARCHIVED`), if its workspace still shows new output (file writes / git commits touching the work tree), the reaper notifies main: a detection layer behind the P1-1 execution-point guard, catching "orphan construction residue".
- **False-positive controls** — detection window `MW_REAPER_POST_TERMINAL_WINDOW_MIN` (default 30 min, only cards settled inside the window; illegal values fall back to default); grace period `MW_REAPER_POST_TERMINAL_GRACE_S` (default 120 s, so settlement's own transcript/report writes are not counted as new output); alert-once per task via an `mw_events` `worker.state` (`reason=post_terminal_output`) dedup stamp — no new column, event written before the knock so a failed delivery cannot spam every 15 s and a missed alert is still traceable.
- **Switch and bounded scan** — `MW_REAPER_POST_TERMINAL_ALERT` default on (explicit `0/false/off/no` off); scan skips `.git` / `node_modules` / `__pycache__` / `.venv` / `venv` and caps at `MW_REAPER_POST_TERMINAL_SCAN_MAX` (default 5000) stopping on hit, so the sweep never walks a large repo unbounded; per-card detection failure degrades to a SKIP result inside a try/except and never blocks the rest of `reap_once`.
- **Verified** — 13 new cases (trigger on all three terminal states, second-round dedup SKIP, no-output/grace/non-terminal/out-of-window/no-workspace false-positive controls, switch + env fallback, missing-directory robustness, `reap_once` integration, cap); 170 real-machine smoke 4/4 (alert fired + event landed + one knock / second round SKIP / switch-off zero alerts / grace no false positive); full-suite pytest 736 passed at `8d8f3b9` (baseline 723 + 13, zero regression).
- **Known carry-over (registered, not blocking)** — `test_e3_scan_cap_bounds_work` is red on 170: the case's "new output beyond cap" premise depends on `readdir` order (170 ext4 dir_index places the new file first; local overlayfs places it eleventh), and the product cap semantics ("stat budget + stop on hit") were proven correct by counterfactual probes (s6 §3.1). A test-only fix-up with dual-side re-run is handed to the coordinator.

## Unreleased — Issue #109: compose templates no longer publish the gateway's 8642 host port, and console worker creation no longer asks for a port (2026-10-26)

Range: two commits — `9d0e4c8` (`fix(issue109): compose 去 8642 宿主端口映射, 控制台创建 Worker 免填端口`) plus the s5 deploy-reflow fix `93c1dc5` (`fix(issue109): verify.sh gateway 探测 Authorization 前缀改回 Bearer (s5 部署回流)`). Files touched: `deploy/main.compose.yaml`, `deploy/worker.compose.yaml`, `mw/console.py`, `mw/console_ui.py`, `mw/i18n/{en,zh-cn}.json`, `ui/src/views/WorkersView.jsx`, `ui/src/i18n/locales/{en,zh-cn}.json`, `ui/dist/index.html`, `ui/tests/test_issue58_tokens.mjs`, `deploy/verify.sh`, `deploy/install.sh`, `DEPLOY.md`, `tests/test_issue109_verify_gateway_auth_header.py` (new), plus this CHANGELOG entry.

### Changed

- **Four layers drop the redundant host mapping in sync** — since #82 all main↔worker traffic goes over the container-internal alias `http://hermes_<name>:8642` on the `simple-dot` network, so the host port mapping was dead weight that was in fact *more* fragile through docker-proxy under memory pressure. `main.compose.yaml` drops `"${GW_PORT:-8642}:8642"` (console `:8700` / webui `:8787` browser entries untouched); `worker.compose.yaml` drops the `WORKER_PORT` mapping and docs, adds the `simple-dot` external network with a unique alias, and renames the service `hermes` → `hermes_${WORKER_NAME}` (joining the shared network auto-registers the service name as an alias — a shared `hermes` alias is exactly the #82 misrouting trap); `mw/console.py` `COMPOSE_TEMPLATE` loses its ports line and `api_compose_generate` relaxes `port` to optional (a passed port is ignored, so old frontends keep working); both UI surfaces drop the port input (React `WorkersView` 3 columns → 2, fallback `cPort` row removed) with placeholders switched to the container-internal form, dead i18n entries `lbl_port`/`ph_port` removed on both sides, and the React top-level key anchor lowered 653→652 per the INV-09 precedent for legitimate deletions.
- **verify.sh gateway check rewritten to the real communication path** — host-side `curl :8642` replaced by `docker exec` in-container `python3 urllib` POST `/api/sessions` (same shape as how workers actually reach the gateway), 5-retry cadence unchanged; `install.sh` wrap-up and `DEPLOY.md` §2/§2.5.3/§3/§4.5 port wording all synced to the container-internal caliber.

### Fixed (s5 deploy reflow)

- **The rewritten probe shipped a placeholder as the auth prefix** — `9d0e4c8` copied the Authorization prefix as a three-asterisk placeholder instead of `Bearer `, so the header went out as literal placeholder-plus-key and the gateway answered 401 `gateway_auth_failed` on every run: the deployment was actually fine but verify.sh's gateway item was permanently red — a false failure. This was the *second* regression of the same trap (`b732423`, 2026-10-03, whose commit message even recorded the lesson "verify.sh self-test must not use placeholders"). Real-machine three-variant comparison pinned the shape: `"Bearer " + key` → 201, raw key → 401, `"bearer "` lowercase → 401 — the prefix must be `Bearer` + one ASCII space, case-sensitive.
- **Seven static guards now pin it** (`tests/test_issue109_verify_gateway_auth_header.py`): G1 byte-exact prefix + sha256 anchor (`35e5a963…cdcf`, 7 bytes); G2 no stray asterisks in the prefix; G3 the key must still come from the container env (no hardcoded key); G4 case sensitivity (`bearer`/`BEARER` judged red); G5 mutation counter-proof (5 variants all red); G6 repo-wide tracked scan for asterisk-placeholder residue with a 4-class whitelist (registry key masking / DEPLOY.md sample password / echo-masking artifact note / test dummy fixtures), the guard file itself excluded precisely (170 → 169 files scanned); G7 no line containing `Authorization` may carry an asterisk placeholder. The s5fix also aligned the orchestration skill's English doc placeholder to `<token>`, matching its Chinese twin.
- **Verified** — 170 real-machine verify.sh **13/13 twice** (`VERIFY_RC=0`, s6b), gateway segment green with the 7-byte `Bearer ` prefix landing byte-identical; host `8642` absent from `docker port`/`ss` (no rollback); new guards 7 passed on the real machine.

## Unreleased — Issue #101: the chain-advance skill's commit/push wording is synced bilingually per the user's ruling (2026-10-26)

Range: one commit `45601d7` — `docs(issue101): advance skill commit/push 措辞按用户裁决双语同步 (#101)`. Files touched: `deploy/skills/team-work-chain-advance/SKILL.en.md`, `deploy/skills/team-work-chain-advance/SKILL.zh-cn.md`, plus this CHANGELOG entry.

### Changed

- **The user's 2026-10-25 ruling, written into the skill** — a local commit is part of the task chain and the backtrace chain, so it is squarely inside the skill's duty and must land; a push is outside the task chain and is the user's own choice (the user may specify it via their own soul/skill/prompt) — the skill does not do it on the user's behalf. The protocol-patch discipline line changed from "并 commit+push" to "commit 落地 (本地 commit 必须落地)" with the push-not-a-duty clause stated explicitly, on both language sides.
- **The push-reconciliation paragraph rewritten in the same direction** — push is not the skill's duty, but if anyone *reports* "pushed", the reconciliation recipe runs exactly as before (recipe and all three false-positive patterns preserved); if nobody reports a push, no reconciliation is needed, and push must never be written into acceptance criteria — a worker that only commits without pushing is behaving correctly, not defecting.
- **Cross-skill contradiction eliminated** — the new wording points the same way as orchestration L4b "push 归协调方" / "push belongs to the coordinator" (zh:319 / en:576). Verified on the real machine word-for-word: advance zh:96 / en:105–108, orchestration zh:319 / en:576 all match, zero residue of the old "并 commit+push" phrasing; `i18n_docs_sync --strict` rc=0; the commit itself practiced the ruling — committed, not pushed.

## Unreleased — Issue #108: README slimmed to intro + quick links, Chinese README added with a top-of-page switch (2026-10-25)

Range: one commit. Files touched: `README.md` (rewritten slim), `README.zh-cn.md` (new), plus this CHANGELOG entry.

### Changed

- **`README.md` slimmed from 313 to 61 lines** — the page now keeps only the one-paragraph project intro and the 1A design-philosophy bullets; the detailed content that used to live inline (architecture diagram, role model, directory-layout table, verified-capabilities list, the full i18n walkthrough, management-boundary rationale) is replaced by a "Where to read more" link table pointing at `DEPLOY.md`, `design.md` (§10 i18n, §11 Team Work), the SOUL pairs and `CHANGELOG.md`. No information was deleted from the repo — every removed section already has an authoritative home in `design.md` / `DEPLOY.md`.
- **`README.zh-cn.md` added** — a Simplified-Chinese counterpart mirroring the slim English README (intro, philosophy, quick start, link table), so Chinese readers get the same overview without wading through English prose.
- **Bidirectional language switch at the top of both pages** — line 3 of each README is a prominent `English | 中文` / `中文 | English` link pair, satisfying the issue's "显眼位置切换入口" requirement; every link in both link tables resolves to a tracked file.
- **i18n gate unchanged and green** — `README.zh-cn.md` sits at the repo root, outside the F1 root-doc set (`README.md` / `DEPLOY.md` / `design.md` must stay CJK=0) and outside `docs/` (F3' still exactly the two soul files), so `tools/i18n_docs_sync.py --strict` passes with no allowlist edits.

## Unreleased — Issue #116: both console UI surfaces now consume `conflict` / `answered_by`, so a late answer is visible to the operator (2026-10-25)

Range: one commit. Files touched: `mw/console.py` (`api_team_work_get` batch injection), `mw/console_ui.py` (fallback surface: `submitAnswer` conflict branch + dialog answered line + two new i18n sentinel keys), `mw/i18n/{en,zh-cn}.json`, `ui/src/views/TasksBoardView.jsx` (React surface: `submitAnswer` return-value consumption + step-row answered badge), `ui/src/i18n/locales/{en,zh-cn}.json`, `ui/tests/test_issue58_tokens.mjs` (key-count anchors 651→653 / 121→123 per the INV-09 precedent), `ui/dist/index.html` (rebuilt same commit), `tests/test_issue116_ui_conflict_consumption.py` (new), plus this CHANGELOG entry.

### Fixed

- **The React surface no longer discards the resume response** — `submitAnswer` used to `await api.resume(...)` and toast success unconditionally, so a late answer looked identical to a blind injection. It now captures the response and, when `conflict` is non-empty, shows the warning toast `tboard.reply_conflict` ("Reply accepted, but ⚠ 已被 X 于 HH:MM 答复 …") instead of the plain success copy.
- **The fallback surface no longer closes the dialog on a conflicting answer** — `submitAnswer` now checks `d.conflict` before `close()`: the notice goes into the existing `dlgErr` slot and the dialog stays open with the submit button restored, so the operator sees the conflict before deciding. The answer itself is still queued (backend semantics unchanged); only the UI silence is fixed.
- **"Answered by X at HH:MM" is now rendered on both surfaces** — the React step-row shows an amber badge (`tboard.answered_badge`) from `answered_by`/`answered_at_hhmm`, and the fallback dialog shows a yellow answered line. Because the run-detail endpoint previously carried no per-card answer facts, `api_team_work_get` now batch-injects `answered_by`/`answered_at`/`answered_at_hhmm` per card from `task_resume_requests` (one `IN` query, latest row per card, fail-open) — the same source `api_task_detail` already used per-card.
- **i18n parity holds** — two new `console.fallback.*` keys (answered line + conflict notice) added to `mw/i18n` en/zh-cn and `_LANG_TABLES` in the same commit (G1 key-set parity, no leftover `⟪⟫` sentinels in either language), and two new `tboard.*` keys added to both React locales.

## Unreleased — Issue #115: `/api/resume` no longer trusts a client-claimed `actor`, so answer attribution cannot be forged (2026-10-25)

Range: one commit. Files touched: `mw/console.py` (route layer + `api_resume`), `mw/ledger.py` (`record_resume_answer`), `tests/test_issue115_actor_hardening.py` (new), plus this CHANGELOG entry.

### Fixed

- **A client could sign an answer as `main`** — the `/api/resume` route passed `actor=payload.get("actor") or "operator"` straight into the ledger, so a body of `{"actor": "main"}` landed verbatim in all three audit surfaces: `task_resume_requests.actor`, the `[resume-answer] actor=…` line in `harvest_log`, and the `resume.answered` event payload. The whole point of the `actor` column (issue #104 expectation 2 — telling a coordinator's answer from an operator's) was defeated by one unvalidated input parameter. The route is the operator channel, so the effective actor is now fixed server-side to `"operator"`; `main` answers through its own CLI entry (`mw/cli.py::cmd_resume` → `actor="main"`) and is unaffected. The claimed value is kept only as an audit trace (`actor_claimed`), never as attribution.
- **A spoofed identity could also silence the conflict hint** — the conflict check is `prior["actor"] != actor`, so two answers that both claim the same actor see no conflict, re-creating the very blindness #104 was filed for. This is why a value-domain whitelist (`actor in ("main", "operator")`) was rejected as the fix: `"main"` is inside such a whitelist, so the bypass survives it. With the effective actor pinned server-side, a self-claimed `main` is always `operator` and therefore always differs from a prior `main` answer, so the conflict still reports. Guarded by case H4.
- **The normalization itself is auditable** — when a claimed value differs from the effective one, the trail reads `[resume-answer] actor=operator at=HH:MM (claimed=main normalized)` and the event carries `actor_claimed`. Without it, "who impersonated whom" would exist only in transient request logs. The claimed string is truncated to 32 chars so a long body cannot flood the 2000-char `harvest_log`. Honest answers (no `actor` field, or a claim equal to the effective value) leave no normalization trace.

## Unreleased — Issue #113: the eight pre-existing pytest failures are attributed and cleared; a missing transcript CLI no longer breaks settlement, and the host-side deploy fingerprint works on macOS (2026-10-25)

Range: one commit on `main`. Files touched: `mw/harvest.py`, `deploy/lib/hash.sh` (new), `deploy/install.sh`, `deploy/verify.sh`, `tests/test_harvest_b_rewrite_guard.py` (untouched — the fix is in the code under test), `tests/test_f8_reaper_harvest_fixes.py`, `tests/test_issue51_avatar_file.py`, `tests/test_issue113_transcript_degrade.py` (new), plus this CHANGELOG entry. Full-suite pytest failure count goes from 8 to 0.

### Fixed

- **A missing `hermes` CLI aborted the whole settlement** — `harvest.export_transcript()` shells out to `hermes sessions export` to collect the worker's transcript. When the binary is not on `PATH`, `subprocess.run` raises `FileNotFoundError` (an `OSError` subclass) and the exception propagated straight out of `harvest()`, so the card could never be settled: the reaper recorded one `verdict=ERROR` and the card stayed unsettled forever. This is production-reachable, not a test-environment artifact — the container installs `hermes` but does not necessarily put it on `PATH` (`main_entry.sh` only exports `PYTHONPATH`), and `MW_EXPORT_PREFIX` pointing at an unloaded image behaves the same way. The existing degradation path already tolerates a missing transcript (`doc=None` ⇒ "export failed/incomplete (degraded to physical verification only)"), so "the command does not exist" now takes that same path instead of exploding. Both the direct and the `docker exec` prefix forms are covered.
- **The host-side deploy fingerprint was broken on macOS** — `deploy/verify.sh` computed the SOUL/SKILL fingerprint with a bare `sha256sum`. macOS/BSD ships `shasum -a 256` and has no `sha256sum`, so on a documented deploy platform the host-side fingerprint silently came out as an *empty string* and verify.sh reported a bogus "SOUL/SKILL content stale" mismatch. The cross-platform `hash_of` helper (md5/sha256, `sha256sum`/`shasum` probing, `-` for stdin) moved to `deploy/lib/hash.sh` and is now sourced by `install.sh` and `verify.sh`; the host side uses it while the container side keeps its native `sha256sum` (the container is Linux). Measured: the host fingerprint is now byte-identical under a Linux `PATH` and under a macOS-shaped `PATH` (only `shasum` present), where the old form produced an empty string.
- **The `hash_of` helper was deleted while two tests still guarded it** — commit `f908906` (issue #53 C) trimmed `deploy/install.sh` and removed the inline `hash_of()` together with the §8.5 code-version check. The two tests that exercised it (`test_r6_hash_of_via_bash`, `test_r6_install_sh_section_85_uses_hash_of`) therefore failed forever, guarding code that no longer existed. They now target the live helper in `deploy/lib/hash.sh` and assert the contract that actually matters today: the helper exists with its `-` stdin branch, both deploy scripts source it, and no host-side bare `sha256sum` remains.

### Fixed (test quality)

- **Two reaper liveness tests were asserting a dead code path** — `test_f8_1_*` read `sse_bridge._worker_live` directly, but SSE-FIX-F3 (`0fa0f40`) replaced that read with the console endpoint `/api/workers/live` (`reaper._query_console_liveness`), because the reaper and the SSE bridge are separate processes and do not share memory. The old test's stub was missing `ledger.path`, so the "suppressed" case always ended in `verdict=ERROR` instead of `SUPPRESSED_ALIVE` (permanently red), while the "not suppressed" cases were vacuously green (the console is unreachable in CI, so `fail-open` never suppressed — the assertion no longer tested anything). The group now mocks the real seam and asserts the real outcome in both directions: suppressed ⇒ `SUPPRESSED_ALIVE` and *no* message sent; not suppressed ⇒ `NOTIFIED` and exactly one message sent. A new case pins `thinking==True` as an independent liveness gate (SSE-FIX-F3 changed the rule from "thinking AND window" to "thinking OR window"; the thinking gate is sticky across a long tool call, so downgrading it to AND would make the reaper mistake a running worker for a hung one).
- **The whole `test_issue51_avatar_file.py` file could never fail under pytest** — its `PASS()` helper only appended to a module-level `FAIL_LIST` and never raised, and nothing checks that list outside the file's `__main__` block. All 23 tests in it were therefore hollow greens: a wrong hash value, a wrong avatar, or a wrong MIME verdict was invisible to pytest. The R-6 pair (the two tests this issue is about) now use real `assert` statements.

### Added

- `tests/test_issue113_transcript_degrade.py` — 5 cases pinning the transcript degradation contract: missing CLI ⇒ `None` (no raise); settlement still completes and the contract row reaches `HARVESTED`; a working CLI is still parsed; a non-zero exit still yields `None`; the `docker` prefix form degrades the same way.

## Unreleased — Relay send-timeout raised above the gateway turn-lease wait (duplicate-report storm root cause) (2026-10-25)

Range: one commit on `main`, `mw/reaper.py` only. Validated end-to-end on the 170 test machine with an A/B harness (long-turn lease holder + injected HARVESTED contract + 20s ledger/transcript sampling); repro recipes and both run logs are archived in the task-workspace docs.

### Fixed

- **The relay POST timed out *before* the gateway had even started the turn** — `POST /api/sessions/{sid}/chat` is fully synchronous (handler waits for the session turn lease, runs the whole turn, only then responds), and the lease wait is hardcoded at 1800s (`agent/turn_facade_lease.py`; production `agent.log` measures these POSTs blocked at p50=1801s / p90=1859s / max=2040s). The relay's 600s send timeout therefore almost always fired first, recording a delivery as *failed* (`notify_attempts` +1, backoff, retry) while the server still held the queued request and delivered it normally once the lease freed — a client-side timeout does not cancel the delivery (170 probe, measured). When the retry landed after the first copy had already been processed, the same report woke `main` a second time: the residual channel behind the #83 forward storm. Default `MW_RELAY_SEND_TIMEOUT_S` 600 → 2400 (1800 lease + 600 turn margin) so the first send waits through the lease and gets a deterministic 200 → `confirm_delivered`; the misjudge→retry path loses its trigger. E2E A/B under an identical 750s lease hold: old code flipped `notify_attempts` 0→1 (`"timed out"`) while the message had in fact been delivered; new code keeps `notify_attempts=0`, confirms delivery, and the report appears exactly once in the transcript.
- **The single-flight inflight window was shorter than the send it was guarding** — `claim_for_relay`'s 660s default is well under the new 2400s send timeout, so a second thread could claim while the first was still blocked in its POST — exactly the concurrent-inflight window #83 item B closed. The call site now derives `inflight_s` from `_relay_send_timeout_s() + 60`, keeping "backoff cap ≥ inflight ≥ send timeout" true under any env override (the backoff cap already derives from the same anchor).

Delivery *latency* itself is gateway lease serialization and cannot be removed from mw; this fix eliminates the misjudged failures and the duplicate processing, not the wait.

## Unreleased — s6fix: terminal-state guards at every resume execution point, plus review follow-ups P2-1/3/4/5/7 (2026-10-25)

Range: one commit on the working branch (`fix(s6fix): resume 执行点终态守卫 + P2 措辞/健壮性收口`, message verbatim in the repo). Files touched: `mw/reaper.py`, `mw/pipeline.py`, `mw/cli.py`, `mw/ledger.py`, `tests/test_issue104_resume_unified.py` (+3 cases), `tests/test_issue105_106.py` (+1 case). Chain: `docs/REVIEW-BATCH-20261025.md` (verdict CHANGES_REQUESTED, P1-1 + P2-1/3/4/5/7) → fix (see `FIX-NOTES-S6FIX.md` in the task workspace). P2-2/P2-6 untouched per coordinator ruling (P2-6 → Gitea #114 as a separate card).

### Fixed

- **#104 P1-1 (the 409 guard only guarded the front door)** — `api_resume` rejected terminal cards, but the three execution points did not: the reaper's resume-consumption loop called `resume_task` on any queued request without re-checking the card, `pipeline.resume_task` itself never consulted `is_terminal` before the injection POST, and `mw resume` (the CLI, main's channel) enqueued without a check either. An answer queued while the card was alive would therefore still wake a worker session after the card was ARCHIVED/CANCELLED/HARVESTED — the exact ownerless-construction injection shape of incident `t_a8052713`, now reachable through both answer channels since the console path became an async queue. All three points now refuse on `Ledger.is_terminal`, and every refusal leaves an auditable trace (harvest_log trail and/or a `worker.state` event carrying `resume_rejected: "terminal"`): the reaper consumer closes the queue row through the regular `finish_resume(ok=False, error="terminal card")` — no orphan PROCESSING row; `resume_task` returns `ok=False, state_reset="refused:terminal"` before any POST; `cmd_resume` exits non-zero without enqueuing. Guarded by cases E1/E2/E3; removing any single guard turns its case red (mutation-verified), restoring it turns green.
- **P2-1 (hardcoded socket timeout silently broke the backoff-cap invariant)** — the relay POST used `urlopen(rq, timeout=600)` while the backoff cap derives from `_relay_send_timeout_s()` (env-overridable). Lowering `MW_RELAY_SEND_TIMEOUT_S` below 600 made the cap smaller than the actual socket timeout, silently re-opening the concurrent-send window that cap ≥ timeout exists to close. The POST now takes its timeout from the same `_relay_send_timeout_s()` call, so env and invariant move together.
- **P2-7 (one bad row aborted the whole archive-sync batch)** — `sync_archived_contract_states` looped without a per-row guard, so when two concurrent list reads raced on the same card, the loser's `update_worker_state` raised `ValueError` (ARCHIVED→ARCHIVED is illegal) and killed the remaining cards in the batch. The loop body is now wrapped in `try/except (ValueError, PermissionError)` with per-row skip (partially-successful semantics, unchanged return shape). Guarded by case B7; mutation-verified.

### Documentation

- **P2-3** — `relay_precheck`'s docstring claimed it also drops HARVESTED cards; the code (correctly) drops only ARCHIVED/CANCELLED, because a harvested-but-undelivered card is precisely what the #103 F4 knock must deliver. Doc corrected to match code.
- **P2-4** — two stale annotations: `_send_to_main`'s backoff note still said "max 300s = 5min" (the cap has been `RELAY_BACKOFF_CAP_S`, default 660s, since #83 item B), and `claim_for_relay`'s docstring still said a failed send immediately clears `last_notified_at=NULL` (#83 item B changed this to keep the flag set). Both corrected.
- **P2-5** — `update_worker_state`'s `event_extra` parameter had zero callers repo-wide (the answered_by trace actually flows through `_log_resume_state_reset`'s own `emit_event`); dead parameter and its fictional-usage docstring removed.

## Unreleased — Fix-up for the #83 / #107 regression gaps the targeted retest handed back (2026-10-25)

Range: one commit on the working branch (`fix(s5fix): A1 真并发窗口守护 + provenance 幂等判定放宽`, message verbatim in the repo). Files touched: `tools/evidence_provenance.py`, `tests/test_issue103_83_relay_dedup.py`, `tests/test_issue107_provenance.py`, plus `CHANGELOG.md`. No runtime middleware code touched (`mw/` untouched). Chain: `docs/TEST-REPORT-BATCH-20261025.md` §8 D-1 / D-2 → fix (see `FIX-NOTES-S5FIX.md` in the task workspace).

### Fixed

- **#83 (D-1, Gitea #111: the concurrency guard had no regression net)** — `test_a1_concurrent_sends_only_one_posts` mocked `urlopen` with an immediate return, so the first sender finished the whole claim → precheck → POST → confirm chain before the second thread even started; the second thread was therefore stopped by the *precheck*, not by the send-layer single-flight claim, and the case stayed green even with the claim removed (retest mutation M13 measured `mut_exit=0`). The case now opens a real race window: a `threading.Barrier` makes both senders enter the delivery window at the same instant, the mocked gateway blocks until the test releases it (so the first sender has not yet received its 200 and `notify_confirmed_at` is still unset), and the assertion is on the number of POSTs *inside the window* — one. Removing the single-flight claim now lets the second sender's precheck pass and the case turns red; restoring it turns green again.
- **#107 (D-2, Gitea #112: a hand-written comment on the first line produced a double header)** — the idempotence check only accepted a first line strictly matching `PROVENANCE_RE`, so a file starting with a hand-written comment (`# already a header`) was judged header-less and got a second provenance line stamped on top, leaving the file with two `#` header lines. The first line is now classified into four kinds: a strict provenance header (skip, idempotent), an approximate header — a `#` line carrying provenance field markers such as `host=`/`head=` (that line is **replaced**, so the stale host/sha/timestamp is refreshed and no double header appears), a hand-written comment (treated as "already has a header" and left byte-for-byte untouched, with a `NOTE` on stderr instead of a silent skip), and a non-comment first line (stamped as before). `--force` explicitly re-enables stamping on top of a hand-written comment.

## Unreleased — Issue #107: evidence files carry an auto-injected provenance header so independent re-verification no longer needs per-file md5 collisions against the source machine (2026-10-25)

Range: one commit on the working branch (`feat(issue107): 证据文件 provenance 头采集脚本 + 单测 + 用法文档`, message verbatim in the repo). Files touched: new `tools/evidence_provenance.py` + `tools/README-evidence-provenance.md` + the regression net `tests/test_issue107_provenance.py` (7 cases). No runtime code touched. Chain: `docs-source/issue-batch-20261025/ISSUE-107.md` → implement → targeted retest (see `FIX-NOTES-107.md` in the task workspace).

### Added

- **#107 (evidence provenance header)** — 25 of 58 acceptance evidence files carried no host/path marker and 42 of 43 no HEAD sha, so downstream re-verification had to md5-collide every file against the source machine to tell real-device output from local forgery. Team convention: every acceptance/test evidence file's first line is now `# host=<hostname> head=<commit sha> cmd=<full command line> ts=<UTC ISO>`, injected by `tools/evidence_provenance.py` rather than by hand. The script collects `socket.gethostname()`, `git rev-parse HEAD` (degrades to `-` outside a git checkout), the command line (`--cmd`, defaulting to `shlex.join(sys.argv)`), and a UTC second-precision timestamp; it stamps a batch of files in place, is idempotent (a first line already matching the header pattern is skipped, never duplicated), and `--print` emits a single header for pipeline composition. The `cmd` field is the greedily-matched middle group anchored on a trailing ` ts=`, so commands containing spaces or `=` survive a round-trip.

## Unreleased — Issues #105 + #106: volume seeding no longer trusts a host-side empty listing, and an archived kanban card no longer leaves its contract row stuck at PENDING (2026-10-25)

Range: one commit on the working branch (`fix(issue105+106): 播种判空走 root helper + archived 卡契约联动推终态`, message verbatim in the repo). Files touched: `deploy/install.sh`, `mw/ledger.py`, `mw/console.py`, plus the new regression net `tests/test_issue105_106.py` (12 cases). Chain: `docs-source/issue-batch-20261025/ISSUE-105.md` + `ISSUE-106.md` → implement → targeted retest (see `FIX-NOTES-105-106.md` in the task workspace).

### Fixed

- **#105 (a 0700 host directory made seeding silently skip, and the board "reset")** — `_seed_main_volume()` judged emptiness with a host-user `ls -A data/main`; when `data/main` is owned by container uid 10000 at mode 0700 (the 170 legacy shape) the listing comes back EACCES-empty, the deploy printed "data/main is empty — nothing to seed", and the recreated container mounted a volume without `kanban.db` (the data was never lost — the authority sat in the host copy the script had just declared empty). Emptiness is now judged inside a root helper container of the deploy image (`_seed_helper` → `docker run --rm --entrypoint sh --user 0:0`, the same pattern §7b already used), a failing listing is a hard error instead of a silent "empty", and both the seed and top-up paths end with `chown -R 10000:10000` plus `chmod -R u+rwX` so the worker uid can actually write what was seeded (the s4e2e side observation).
- **#105 (§7b: a volume with content but no `kanban.db` was kept as-is)** — "non-empty" was treated as "seeded". A volume that has content yet misses a key file (exactly the post-incident volume) is now topped up file-by-file from the source without overwriting anything that already exists, with the same ownership/permissions pass.
- **#106 (option (a): an archived card's contract row stayed PENDING forever)** — a card created outside a Team Work run and archived directly via `hermes kanban archive` never enters the settlement plane (reaper T3 only settles the current card of an ACTIVE run), so its `harvest_contracts` row sat at PENDING, blocked launches with a false `orphan_pending_cards` 409, and polluted the "no PENDING orphans" health probe (170: 2 rows from s4 test cards). At the two moments the orphan face is consumed — the launch guard and the task-list probe read (`api_tasks`) — `_reconcile_archived_orphans()` now intersects orphan contract rows with kanban `status='archived'` and pushes each hit through the state machine (`Ledger.sync_archived_contract_states` → `update_worker_state`, `actor=operator`, with a `worker.state` event and an audit trail — never a bare UPDATE). Every failure mode (unreadable kanban.db, missing row, already terminal, CANCELLED which the state machine forbids as a source) degrades to a no-op, and a real (unarchived) orphan still blocks the launch exactly as before.

## Unreleased — Issue #104: console resume joins the ledger queue with actor attribution, and archiving now actually stops the worker (2026-10-25)

Range: one commit on the working branch — `fix(issue104+103+83): 澄清回路统一 + relay 投递层单飞去重/失败留痕/F4 补档`. Files touched: `mw/console.py`, `mw/pipeline.py`, `mw/ledger.py`, `mw/cli.py`, plus the new regression net `tests/test_issue104_resume_unified.py` (12 cases). Chain: `docs-source/issue-batch-20261025/ISSUE-104.md` → implement → targeted retest (see `FIX-NOTES-104-103-83.md` in the task workspace).

### Fixed

- **Root cause 1 (console resume bypassed the ledger)** — `api_resume()` spawned a background thread straight into `pipeline.resume_task()` without writing `task_resume_requests`, so the reaper never saw an operator's answer. Console resume now enqueues through `Ledger.enqueue_resume()` onto the same queue the CLI uses; `task_resume_requests` gained an `actor` column (`main`/`operator`, added via the established `PRAGMA table_info` + `ALTER TABLE` migration pattern, idempotent on old databases).
- **Root cause 2 (silent state-reset)** — when `resume_task()`'s state rewind was rejected, `state_reset='skipped:…'` only lived in the return dict that the console thread discarded. `_log_resume_state_reset()` now lands a `harvest_log` line and a `worker.state` event (with `state_reset` and `answered_by`) on both success and skip paths, through the unified updater rather than a bare UPDATE.
- **Root cause 3 (the two answer channels were blind to each other)** — every answer now stamps a `resume.answered` event plus a `harvest_log` trail carrying the actor; `GET /api/tasks` detail exposes `answered_by`, and a later answer from the other channel receives an explicit conflict hint instead of a blind injection (HTTP 409 on terminal cards).
- **Root cause 4 (ARCHIVED did not stop the worker)** — `api_task_archive()` now calls `_kill_spawn_bg()` before `set_terminal(…, "ARCHIVED")`, matching the cancel path (field case t_a8052713: the worker kept committing 3+ minutes after archive). `api_resume` additionally gained an `is_terminal()` guard.

## Unreleased — Issues #83 + #103: one in-flight delivery per report, failures leave a trace, and a harvested-but-undelivered card can no longer sit silent (2026-10-25)

Range: same commit as issue #104 above — `fix(issue104+103+83): 澄清回路统一 + relay 投递层单飞去重/失败留痕/F4 补档`. Files touched: `mw/reaper.py`, `mw/ledger.py`, plus the new regression net `tests/test_issue103_83_relay_dedup.py` (16 cases). Chain: `ISSUE-83.md` plan A + `ISSUE-103.md` → implement → targeted retest (see `FIX-NOTES-104-103-83.md`).

### Fixed

- **#83 A (duplicate concurrent POSTs)** — the send-rights claim moved from the scan layer into `_send_to_main` itself: before spawning the sender thread the call atomically `claim_for_relay()`s the card (one UPDATE, `待发送→等待确认`), and the sender re-reads the card (`Ledger.relay_precheck()`) immediately before the real POST — `notify_confirmed_at` already set by a winning thread, terminal card, or a run that is no longer `ACTIVE` ⇒ abandon without POSTing. The scan-layer claim was removed because the double claim made the send-layer claim always lose.
- **#83 B (backoff cap below send timeout)** — the failure backoff cap was raised from 300 s to send-timeout + 60 s (default 660 s, `MW_RELAY_BACKOFF_CAP_S` may only move it more conservative), so a backoff window can never expire while the previous sender still blocks inside its 600 s timeout; and the failure path no longer clears `last_notified_at` — keeping it set pins the in-flight state across the whole window (clearing it was the direct cause of 6 duplicate forwards in 20 minutes).
- **#103 C (failures left no trace)** — `harvest_contracts` gained `notify_last_failed_at` / `notify_last_error` (same migration pattern); every failed delivery records them plus a `relay.notify_failed` event, and `confirm_delivered` clears the trace. The dead-letter message and the new F4 knock text carry the failure count and reason so main can tell "never sent" from "repeatedly failed".
- **#103 D (F4 blank window)** — a run that is `ACTIVE` with a NULL slot whose cards are `HARVESTED` yet `notify_confirmed_at IS NULL` (settled, undelivered) previously got no knock at all (field case: 23+ minutes of silence). `_notify_undelivered_harvest()` now knocks after the stuck window, sharing the `last_null_slot_knock_at` stamp so at most one knock fires per window.

## Unreleased — Issues #90 / #92: the `fmtApiError` residual net no longer misses keyword-adjacent shapes, and both counters share one comment-stripping rule (2026-10-24)

Range: two commits on `main` — `dbaa7fc` (`test(issue90+92): fmtApiError 覆盖网正则边界修复 + 残留/调用点计数对称化`) and `af8bc0d` (`docs(issue90+92): 补 FIX-NOTES 交付说明 — squash 边界保留归一方案取舍/改动面/变异 5/5 证据/遗留风险`; the `docs/FIX-NOTES-90-92.md` it added was later moved out of the git index by `20edc64` per the process-notes policy, so it is listed here for provenance only). Test-net only: the one file touched is `ui/tests/test_issue87_fmtapierror_coverage.mjs` (+80/-13); `ui/src`, `mw/` and `deploy/` are untouched. Chain: `REVIEW-88-89.md` §8 suggestions 2/3 (issues #92 / #90) → fix → targeted retest → review.

### Fixed

- **#90 (residual detection missed keyword-adjacent shapes)** — the residual
  regex requires a non-identifier character in front of the captured
  identifier (`(?:^|[^\w$])`), but the old `squash()` deleted *all*
  whitespace before matching, so a residual written flush against a keyword
  — `return e.message||e`, `await err.message||err`, `typeof ex.message||ex`,
  `new _e.message||_e`, `case e1.message||e1` — welded the keyword's last
  character onto the identifier into one continuous `\w` run, the boundary
  no longer held, and the old and the new regex missed the shape *together*
  (measured 0/5 hits). `squash()` now normalises with boundary preservation:
  only whitespace **between identifier characters** collapses to a `\0`
  sentinel, every other gap is still deleted. Two pre-existing guarantees
  are preserved, each pinned by a new case: the `e . message || e`
  whitespace-obfuscation escape stays blocked (PLAN §3.3 R4), and `a b`
  folds to `a\0b` instead of fusing into a fake word. The rejected
  alternative — normalising reserved keywords to boundary characters —
  would need a maintained keyword list where one missing keyword reopens
  the hole; the sentinel is keyword-agnostic by construction.
- **#92 (the two counters disagreed about comment lines)** — `countCalls`
  excluded whole-line comments but `countResidual` did not, so an example
  comment containing `x.message || x` would have made the residual anchor
  S2-b go falsely red (over-detection, fail-safe direction, but a trap for
  whoever writes docs next). Both counters now share one extracted
  `stripLineComments()` rule (comment lines replaced by empty strings so
  line numbers stay aligned for error messages). The two live residual
  anchors in `TasksBoardView` (`:1402`, `:1413`) were re-checked under the
  new rule — both still hit, i.e. neither is a comment — and a new case
  pins that premise so an anchor silently turning into a comment fails
  loudly instead of drifting.

### Changed

- **Regression coverage (5 → 8 cases)** — a positive matrix asserting all
  seven keyword-adjacent / whitespace-obfuscated / optional-chaining shapes
  are detected (reverting `squash` to delete-all-whitespace turns the whole
  matrix red); a false-positive matrix of eight legitimate shapes with zero
  hits plus the two `squash` semantics anchors; and a symmetry case for the
  shared comment-stripping rule (synthetic source with one real residual,
  one example residual comment, one real call, one example call comment —
  both counters must return 1, where the old residual side returned 2).
  Five deliberate mutations (squash reverted, residual side stops stripping,
  back-reference relaxed, detector hardcoded to 0, leading boundary removed)
  each turn the corresponding case red, so the assertions discriminate.
  Current-source anchors are unchanged: residuals 0 in `WorkersView` / 2 in
  `TasksBoardView`, call sites exactly 16; `npm test` full suite exit 0.

## Unreleased — Issue #91: the four line-number anchors above `splitGoalSegments` become semantic anchors (comment-only, dist byte-identical) (2026-10-24)

Range: one commit on `main` — `7841e53` (`docs(issue91): TasksBoardView 注释行号锚改语义锚 — :191/:241/:244/:893 四锚函数名+语句形态化, 零逻辑变化, dist 重建 md5 逐字节一致 (#91)`). Surface: three comment lines in `ui/src/views/TasksBoardView.jsx` (+3/-3, the file stays at 1707 lines); no behaviour change.

### Changed

- **#91 (line-number anchors rot on any insertion above them)** — the comment
  block above `splitGoalSegments` referenced `:191`, `:241`, `:244` and
  `:893`; inserting a line anywhere earlier would silently invalidate all
  four. Each anchor now identifies its target by function name and statement
  shape: the `usedLines = i + 1` assignment at the loop tail of
  `splitGoalSegments` itself (after `previewLines.push`), the before/after
  relationship between `splitRunTitle`'s truncate-`break` and its
  `usedLines` assignment (reproducing the original `:241` vs `:244`
  contrast with the reachability argument intact), and the collapse-switch
  guard of `GoalCell` (quoted `if (!seg.truncated || seg.hiddenLineCount <=
  0)`). After the change `grep -nE ':(191|241|244|893)\b'` hits nothing in
  the file, so the block is immune to future insertions.

### Notes

- The edit is comment-only with zero logic change, and the vite rebuild is
  byte-identical: `ui/dist/index.html` md5 `6fd0c5735c62c9001e022f39041cdc31`
  before, on a determinism re-run, and after the edit (the same digest the
  #88 / #89 entry records), with a clean `git status` afterwards — expected,
  because esbuild strips comments; the value of the step is that the
  expectation was proven rather than assumed. `npm test` full suite stays
  green.

## Unreleased — Issue #77: remote workers keep their kanban claim, and a TTL reclaim no longer counts as a failure when the worker is provably alive

Range: one commit on `main` following `0953a6c`; no push (push belongs to the
coordinator). Surface: `mw/pipeline.py`, `mw/reaper.py`,
`tests/test_issue77_claim_renewal.py`, `CHANGELOG.md`.

### Fixed

- **A remote worker's kanban card was reclaimed while the worker was still
  running.** The gateway's kanban dispatcher reclaims every `running` card
  whose `claim_expires` has passed (15-minute TTL by default), and its
  liveness escape hatch requires `host_local AND worker_pid` — neither of
  which holds for a remote `api_async` worker (`host_local=False`,
  `worker_pid=NULL`). There was therefore no way out: any card that ran
  past the TTL was flipped back to `ready` while its worker kept working,
  and each reclaim also burned one `consecutive_failures` slot (breaker
  limit 2), so a second reclaim auto-blocked the card and stalled the
  chain. `mw` now renews the claim itself, with a compare-and-set on the
  card's own `claim_lock`:

  ```sql
  UPDATE tasks SET claim_expires=?, last_heartbeat_at=?
   WHERE id=? AND status='running' AND claim_lock=?
  ```

  The renewal mirrors `task_runs.claim_expires` (same shape as the
  gateway's `_extend_run_claim`) and takes its TTL from the same
  `HERMES_KANBAN_CLAIM_TTL_SECONDS` environment variable as the reclaim
  threshold. The `hermes kanban heartbeat` CLI is deliberately **not**
  used: measured on a live card, it updates `last_heartbeat_at` only and
  leaves `claim_expires` untouched, so the reclaim would still happen.
  The renewal runs from the reaper's existing 15-second round — the only
  resident `mw` process that holds both the ledger context and the
  registry — and the whole implementation lives in `mw/pipeline.py`, so
  `mw/reaper.py` gains a single call.

- **A reclaim of a live remote worker no longer counts as a failure.** The
  reclaim event still lands in `task_runs` (`outcome='reclaimed'`) and in
  `task_events`, exactly as before — the audit trail is not hidden. But
  when the remote worker is provably alive (its session's `message_count`
  is still growing inside the 5-minute observation window), that reclaim
  is **not** added to `consecutive_failures`, and `last_failure_error` is
  written as `reclaimed_remote_alive` so it stays distinguishable from a
  real failure. The exemption is applied only when the recorded error is
  the reclaim's own `stale_lock=` marker (which makes the repair
  idempotent), the reclaim event is still inside the repair window, and
  the liveness evidence is present. The card's status is left alone:
  unblocking stays with the coordinator, per the middleware boundary.

### Tests

- Twenty-nine new cases in `tests/test_issue77_claim_renewal.py` cover
  the three acceptance points (liveness evidence, CAS renewal, reclaim
  counting) plus an end-to-end pass over a real SQLite database and a
  guard that the reaper actually calls the renewal (an implementation
  that is never wired up would not fix anything). The liveness judgement
  distinguishes the two signals by purpose: renewal accepts either a
  growing `message_count` or a live SSE entry from the console — a
  worker inside a long tool call has a flat `message_count` and would
  otherwise be mistaken for a dead one — while the reclaim exemption
  accepts only the growing `message_count`, the evidence named in the
  issue ruling.

## Unreleased — Issue #78+#70 P2 item P2-1: the decision-path label is now actually localized (a zh-cn deployment no longer falls back to English)

Range: one commit on `main` following `ddd46ac`; no push (push belongs to the
coordinator). Surface: `mw/decision_paths.py`,
`tests/test_decision_paths.py`, `docs/FIX-NOTES-78-70-P2.md` (count
correction), `CHANGELOG.md`.

### Fixed

- **`classify` label localization (P2-1)** — `_label()` built the
  yaml key as `f"label_{lang}"`, but `resolve_lang()` returns a **locale
  identifier** (`zh-cn`) while the yaml keys use a **language suffix**
  (`label_zh` / `label_en`). The lookup for `label_zh-cn` therefore always
  missed and the `or` chain silently fell back to `label_en`, so a `zh-cn`
  deployment returned the **English** label — both languages yielded the same
  string, with no warning. The label is now resolved through an explicit
  locale ⇒ key-suffix map (`_LANG_TO_LABEL_KEY`), so `zh-cn` yields
  `技术类输入` / `需求类输入` and `en` yields the English labels. The yaml key
  names are **unchanged**: they already follow the file's own `_zh` / `_en`
  suffix convention (`signals_zh` / `signals_en`), and renaming them would
  silently invalidate every route-table entry authored against
  `label_zh` / `label_en`. The fallback order is target language → English →
  Chinese → the path id, so the label is never empty and the function never
  raises. Introduced in `3164bb2` (issue #70) and surfaced by the issue #95
  endpoint, which passes the label straight through to clients.

### Tests

- Seven new cases in `tests/test_decision_paths.py` pin the behaviour in both
  directions: a `zh-cn` deployment returns the Chinese label, an `en`
  deployment returns the English label, the two languages differ (a
  same-value result means a constant assertion), an unsupported locale falls
  back without raising, the labels have exactly one source (the yaml — no
  literals and no locale-derived key concatenation in the module), the
  assertions read the yaml source rather than a self-referential constant, and
  the `GET /api/decision-paths/classify` response label follows the
  deployment language over real HTTP. The four defect-detecting cases turn
  red against the pre-fix implementation (the other three are no-regression
  guard rails, green by design against the buggy code), and all five targeted
  mutations turn the suite red.

### Changed

- **`docs/FIX-NOTES-78-70-P2.md` count correction (P3-2)** — the issue #95
  report claimed `tests/test_decision_paths.py` grew "21→28" and reported
  "28 passed"; the measured figures are **21→25** and **25 passed** (30 for
  the two files together). The "+9 new cases pass" conclusion is unaffected
  (4 + 5 = 9). The report's two count sites were corrected in place and a
  correction section records the measurement.

## Unreleased — Issue #93 + #94 + #96 + #98 (#78+#70 P2 doc items): zh step numbering, one missing EN pitfall, the asymmetric-veto rule, and the references count footnote

Range: one commit on `main` following `ae6f6bb`; no push (push belongs to the
coordinator). Surface:
`deploy/skills/team-work-chain-orchestration/SKILL.{zh-cn,en}.md` (docs only,
zero code change).

### Fixed

- **zh flow step numbering (#93)** — the backfill left the Chinese `## 流程`
  list as `1,2,3,5..11` (a hole at 4 left over from the snapshot's three
  duplicated `4`s; only EN was renumbered). Renumbered to a continuous
  `1..10` mirroring EN, and the two in-text cross-references moved with it
  (`见步骤 9` → `8`, `走步骤 7 结算` → `6`), keeping each reference pointing at
  the same content (spawn / settle).
- **EN missing pitfall (#94)** — the source-snapshot pitfall `skills 目录同名副本`
  (same-name backup dirs make `skill_view` report ambiguous; qualified-path and
  rollback-snapshot consequences) was backfilled into zh but never translated;
  EN `## Pitfalls` 45 → 46, now covering the same matrix as zh.

### Changed

- **Asymmetric-veto rule documented in both skill languages (#96)** — the
  coarse-classification paragraphs now state that requirement-shaped inputs are
  vetoed by technical words while technical-shaped inputs are *not* vetoed by
  requirement words (mixed input ⇒ technical). The rule previously lived only
  in `mw/decision_paths.yaml` comments; an agent re-deriving scores from prose
  would reach the opposite conclusion.
- **references count footnote in `docs/FIX-NOTES-78.md` (#98)** — the note now
  spells out both counters: section-scoped `references/` = 1 per file (the PLAN
  criterion) vs whole-file = 2 in zh / 1 in en, the extra zh hit being an
  existing in-prose recipe reference; both point at files that exist, so
  "no new dead links" stands under either counter.

## Unreleased — Issue #95 + #97 (#78+#70 P2 code items): the classifier gets a production entry point, and pyyaml joins the deploy dependency chain

Range: one commit on `main` following `9d1cbff`; no push (push belongs to the
coordinator). Surface: `mw/console.py`, `mw/decision_paths.py`,
`deploy/main_entry.sh`, `docs/main-soul.{zh-cn,en}.md`,
`deploy/skills/team-work-chain-orchestration/SKILL.{zh-cn,en}.md`,
`tests/test_decision_paths.py`, `tests/test_entry_pyyaml_dep.py` (new),
`CHANGELOG.md`.

### Added

- **`GET /api/decision-paths/classify?text=…` (`mw/console.py`, issue #95)** —
  the s5 review §2.2 finding stood: `classify()` had zero production callers
  while both SOUL and the skill spelled out the scoring formula in prose, so
  the classification contract existed twice (one testable, one free-form). The
  response **is the verdict itself** (`path_id` / `label` / `matched_signals` /
  `vetoed_signals` / `score` / `fallback`); a missing `text` parameter is an
  explicit 400, an empty `text` is a valid undecidable input (200 +
  `fallback: "ask_user"`), and a broken/missing yaml degrades to a null
  verdict, never a 500. SOUL (both languages) and the orchestration skill
  (both languages) now tell main to **call the endpoint** instead of scoring
  the word lists by hand — one contract, implemented once.
- **pyyaml in the deploy dependency chain (`deploy/main_entry.sh`, issue #97)** —
  the dependency block now probes the missing-set (`watchdog`, `pyyaml`),
  installs exactly the missing packages into `${MW_DEPS_DIR}` via the same
  uv → pip → pip-wheel-bootstrap chain, and reports per-dep success/degradation.
  Before this, a fresh deploy without PyYAML made `/api/decision-paths` (and
  `/api/workflows`) silently return empty tables while everything still looked
  healthy. Red lines kept: no image rebuild, `install.sh` untouched, failures
  are warn-and-degrade, container start is never blocked.

### Fixed

- **`classify()` honours "never raises" for non-list `paths` (`mw/decision_paths.py`)** —
  the s8-review S-1 nit: passing e.g. `paths=123` raised `TypeError` before the
  loop guard could run. A non-list `paths` argument is now treated as an empty
  table. The s7 N-2 id-defense also gained its hit-shaped pin (malformed
  `id: 123` entry whose `any_of` actually matches the text must still yield
  `path_id: null`).

### Notes

- `tests/test_entry_pyyaml_dep.py` pins the deploy-side semantics statically
  (probe / install-target / warn line / short-circuit line); container-level
  measurement belongs to the tester card, same discipline as before.
- The s5 §2.6 "image probably ships PyYAML" hedge is falsified by measurement —
  see `docs/FIX-NOTES-78-70-P2.md` §4 for the evidence chain.

## Unreleased — Issue #70 follow-up: the four P1 findings from the #78+#70 code review are fixed (case-insensitive matching, EN push wording, a real assertion, structural validation)

Range: one commit on `main` following `3164bb2`; this entry is the s6 reflow
card's own commit (the #70 and #78 entries below are untouched, no amend).
No push (push belongs to the coordinator). Surface: `mw/decision_paths.py`,
`tests/test_decision_paths.py`,
`deploy/skills/team-work-chain-orchestration/SKILL.en.md`, `CHANGELOG.md`.

The `docs/REVIEW-78-70.md` code review returned **CHANGES_REQUESTED** with
four P1 findings, all of them confined to the #70 commit `3164bb2`. This
entry records the four fixes; the six P2 suggestions were left for a
separate card.

### Fixed

- **Case-insensitive keyword matching (`mw/decision_paths.py`)** — `any_of` /
  `none_of` are lower-case in the yaml but `in` was case-sensitive, so the
  canonical Python traceback header `Traceback (most recent call last):`
  matched nothing: a bare stack trace classified as `path_id: null`
  (⇒ `fallback: "ask_user"`, so main had to ask the user on every real
  technical issue), and an all-English mixed input was mis-routed to
  `requirement`. Both sides are now normalized before comparison;
  `matched_signals` / `vetoed_signals` still report the **word-list
  spelling** so callers can trace a hit back to the table.
- **Structural validation on load (`mw/decision_paths.py`)** — `load_paths()`
  only checked `isinstance(p, dict) and p.get("id")`, so a `match:` written
  as a string or a list reached `classify()` and raised `AttributeError`,
  and the read-only endpoint returned the malformed path verbatim (missing
  `role_tags` / `forbidden_for_main`, so a client parsing the T-70-6
  contract would `KeyError`). Entries are now validated individually:
  `id` must be a non-empty string, `match` must be a dict whose `any_of` /
  `none_of` are lists, and the endpoint-contract fields (`route_to`,
  `role_tags`, `forbidden_for_main`) must be present and non-empty. A
  malformed entry is **dropped on its own** — the rest of the table stays
  usable, because the yaml is a repo asset main may edit by hand — and it
  never leaks to the endpoint. `classify()` keeps a second defensive layer
  so a caller passing a hand-built `paths` list cannot make it raise.
- **EN skill push wording (`deploy/skills/team-work-chain-orchestration/SKILL.en.md`)** —
  the zh mirror of the L4b protocol-patch rule had already been rewritten
  to "commit (push belongs to the coordinator)", but the en side still said
  "committed + pushed"; since `install.sh` ships the en file when
  `SAS_LANG=en`, the deployed en skill taught main to push, contradicting
  this repo's no-push discipline. The en wording now mirrors the zh side.
- **A vacuous assertion (`tests/test_decision_paths.py`)** —
  `test_route_to_semantic_roles_not_profiles` put its assertions inside
  `if p["route_to"] in seed:`; the seed registry holds only `coder` /
  `code-reviewer` while `route_to` holds semantic role names
  (`product-manager` / `system-engineer`), so the branch was never taken
  and the assertion body never executed — the test was green while checking
  nothing. It now asserts the structural contract unconditionally against
  the **raw yaml** (the loader drops malformed entries, so asserting on the
  loader's output would repeat the same mistake): `route_to` is a non-empty
  string that is not a seed profile name, `role_tags` is a non-empty list
  of non-empty strings, and the loader still keeps both default paths.

### Tests

`tests/test_decision_paths.py` grows from 13 to 21 cases: the bare-traceback
and all-English-mixed classification cases (F-1), the zh/en push-wording
mirror check (F-2), twelve malformed-entry shapes plus the endpoint
never-returns-a-malformed-path check and the never-raises check (F-4), and
the rewritten F-3 assertion. Each new case was verified non-vacuous by
mutation: reverting the module to `3164bb2` turns 7 of them red, and
targeted mutations (dropping the lowercase normalization, dropping the
`match` defense, relaxing the loader filter, renaming `route_to` to a seed
profile, emptying `role_tags`) each turn the relevant case red.

## Unreleased — Issue #70: decision-path module lands in the repo (yaml + pure-function classifier + read-only endpoint) with both main souls updated

Range: `2510d8d..HEAD` chain on `main`; this entry is s3's own commit (s2's #78 entries are untouched, no amend). No push (push belongs to the coordinator). Surface: `mw/decision_paths.yaml` (new), `mw/decision_paths.py` (new), `mw/console.py` (new `GET /api/decision-paths` only — zero behavior change to existing routes), `tests/test_decision_paths.py` (new, 13 cases), `docs/main-soul.{zh-cn,en}.md` (bilingual, same commit).

Per the user's ruling (2026-10-23 07:14, F batch): the decision-path module lives **in the repo**, stays **un-abstracted for now** (testable first), and the repo's two main souls must be updated in the same batch. Deliberately minimal (`暂不抽象`, PLAN-78-70 §3.2 candidate (b)): one yaml + one pure-function loader + one read-only endpoint. No framework, no plugin registry, no rules engine, no LLM in classification, no workflow-field reuse, no UI, no registry coupling.

- `mw/decision_paths.yaml` — two paths (`requirement` → product-manager, `technical` → system-engineer) carrying `match.any_of` / `match.none_of`, `route_to` / `role_tags` (semantic role names, not runtime profile names — main re-reads `/api/workers` at dispatch time), `then_cards` and a non-empty `forbidden_for_main` per path. Deviation registered in-file: `technical.none_of` is `[]` instead of the PLAN §3.3 example's requirement words, because under the PLAN's own score rule a mixed input would score ≤ 0 on both paths and could never yield the `technical` verdict PLAN §4.3 T-70-3 demands; technical-priority is implemented as an asymmetric veto (requirement path is vetoed by technical signals) and pinned by a test.
- `mw/decision_paths.py` — `load_paths()` (missing/corrupt yaml ⇒ `[]`, never raises) + `classify()` (score = hits − 2 × vetoes, ties resolved by yaml order, all ≤ 0 ⇒ `path_id=None` + `fallback="ask_user"`). Zero registry/network/LLM imports (static-purity test).
- `GET /api/decision-paths` — returns `{"paths": [...]}`, degrades to `{"paths": []}` on bad yaml (same discipline as `/api/workflows`). Labels are `label_zh`/`label_en` fields shipped with the yaml ⇒ zero new i18n keys (206 = 206 anchor untouched).
- Both main souls gained a `决策路径` / `Decision Paths` section inside the existing REQUIRED block after the core-boundary table, one line in workflow step 2 (read the endpoint before splitting; `path_id=null` ⇒ ask the user, never pick a role), three `do NOT do` items (reproduce / root-cause / code-review during role-finding), and an adjustable-defaults entry. EN CJK-outside-code stays 0 (G13); REQUIRED marker count stays 9 in both files.

## Unreleased — Issue #78: `team-work-chain-orchestration` skill backfilled from the runtime truth source (bilingual, adjudicated section merge)

Range: one commit on `main` — `2510d8d` (`docs(issue78): 编排技能回灌运行时真源 — 段级带裁决合并, 双语同 commit (#78)`); the chain count is updated when #70's card lands. Docs only (`deploy/skills/team-work-chain-orchestration/SKILL.{zh-cn,en}.md`); no code, no deploy-surface, no push (push belongs to the coordinator).

The repo copies of the orchestration skill had silently drifted behind the runtime truth source (19 sections / 48 pitfalls measured on 2026-10-21 vs 8 / 29 in repo). Per the user's ruling (issue #78 comment 2026-10-21 15:54: adopt suggestion 1 — backfill the repo mirror; manual intervention, not automatic sync), this is an **adjudicated section-level merge, not a wholesale overwrite**:

### Added

- Eight truth-source sections merged into both language files (sections 8 → 16): build-the-first-card-on-arrival, contract seeding in TODO.md, role division matrix, upstream-spec fact verification, non-card governance via the worker gateway, reference files, read-back-before-linking, scope and conventions.
- The role matrix gained a `决策路径` / `Decision path` column whose values (`requirement` / `technical`) match the `mw/decision_paths.yaml` path ids of issue #70 by design, plus the coarse-classification rule (classification by input text form only; undecidable ⇒ ask the user) — the user's "refine missing chapters 1 and 3 against #70" requirement.
- EN side: the seven ZH-only pitfalls (mw.cli status keys / ledger table names / duplicate notifications / __spawn-bg locked crash / false stuck knock / tail-card knock / TODO ownership) and the new truth-source lessons were translated in; EN `Pitfalls` coverage now matches the ZH set (the metric is the §2.6 coverage matrix, not raw counts).

### Preserved (repo-only content the truth source lacks — a blind `cp` would have silently dropped it)

- The runtime `SKILL.md` ownership trap (`root:root 755` dirs vs `hermes:hermes 664` files) in the flow section.
- "Protocol patches must also land in the repo's `deploy/skills/`" in the report-before-advance section (its commit+push wording was amended to "commit; push belongs to the coordinator" for this no-push batch).
- "Worker-claimed push success must be main-side measured" as a pitfall entry (zh-cn `## 坑` count 29 → 46 = 29 + 16 backfilled + 1 this entry).

### Removed / fixed

- Five reductions per the user's ruling, verified by grep = 0: codegraph section (dev-machine custom), bilingual-mirror section (dev-env custom), wake-gate section (declares itself non-repo), three dead reference links (`upstream-spec-fact-check` / `requirement-handoff-baseline` / `verify_todo_contract` — none exist anywhere), and the TTL mis-reclaim pitfall (fix lives in third-party image, not this repo).
- Truth-source pitfalls `dead-letter echo` and `current-task-not-bound guard` were folded into the liveness section (they already have synonyms there) instead of being duplicated in the pitfalls list.
- EN file CJK-outside-code 18 → 0 (the dead-letter pitfall line was the polluted one); inherited flow-step numbering corruption (1,2,3,4,4,4,5…) renumbered and cross-references fixed; no new dead links (the only remaining `references/` pointer resolves to a tracked-in-tree file).

## Unreleased — Issues #88 / #89: the goal-cell hidden-line ternary is reachable, not dead; `fmtApiError` residual detection and call-site counting hardened (2026-10-23)

Range: two commits on `main` — `854527f` (`docs(issue88): 标注 splitGoalSegments 三元非死代码, 勿删成 ': 0' (#88)`) and `94b90db` (`test(issue88/89): 补 #88 hiddenLineCount 钉桩 + 放宽 #89 残留正则与计数口径 (#88 #89)`).
UI only. The first commit touches `ui/src` and therefore carries the rebuilt
`ui/dist/index.html` / `mw/ui_dist/index.html` pair per INV-13; `mw/` and
`deploy/` are otherwise untouched. Chain: plan `PLAN-88-89.md` → fix → targeted
retest → review.

### Fixed

- **#88 (`splitGoalSegments` hidden-line ternary is reachable)** — the issue
  text described the ternary
  `moreLines ? allLines.length - usedLines : (anyCharTruncated ? 1 : 0)` as
  "shaped like" the `splitRunTitle` one and therefore dead in both. That is
  wrong for `splitGoalSegments`: the two functions only look alike, their loop
  structures differ. In `splitGoalSegments` the `usedLines = i + 1` assignment
  runs unconditionally after the push (the `break` comes after it), so a
  character-truncated line *is* counted into `usedLines` and
  `allLines.slice(usedLines)` can be empty, which makes the `else` side
  reachable. In `splitRunTitle` the truncation branch `break`s *before* the
  `usedLines` assignment, so its `else` side really is unreachable and the
  earlier batch's ruling there stands. The reachable input is narrow: the
  character-truncated line must be the *last* line of the input and sit at
  index `<= 1`, i.e. the input holds one or two non-blank lines with the
  over-long one last — `'x'.repeat(141)` yields `hiddenLineCount === 1`.
  The `else` side is also the guard for the goal cell's collapse switch: the
  predicate `!seg.truncated || seg.hiddenLineCount <= 0` decides between
  rendering the full text (no drawer) and rendering a `<details>` drawer.
  Rewriting it to `': 0'` would drop `hiddenLineCount` from 1 to 0 and make
  the `<details>` drawer of every over-long single-line goal (141 characters or
  more) disappear outright — not merely shift a badge by one — and would break
  the invariant `truncated === true ⇒ hiddenLineCount >= 1` that holds on
  every baseline input. The commit therefore only adds a comment above the
  ternary; the code is unchanged character for character, and the comment
  records both the reachability argument and the "do not simplify this to
  `': 0'`" warning for whoever revisits the issue next.
- **#88 (regression coverage)** — the existing "single over-long segment"
  case in `ui/tests/test_todo_viewer_chips.mjs` already used a reachable
  input (`'x'.repeat(200)`) but only asserted `preview` and `truncated`, never
  `hiddenLineCount`, which is why deleting the ternary turned no test red.
  Four cases are appended (24 → 28): a behaviour anchor pinning
  `hiddenLineCount === 1` on the reachable inputs, a boundary anchor pinning
  the 140/141 character threshold, a UI-invariant anchor pinning
  `truncated === true ⇒ hiddenLineCount >= 1`, and a structural anchor
  requiring the `anyCharTruncated ? 1 : 0` form to stay in the source.

### Changed

- **#89 suggestion 1 (residual detection could be escaped by renaming)** —
  the residual regex in `ui/tests/test_issue87_fmtapierror_coverage.mjs` was
  anchored to the literal identifier `e` at both ends, so rewriting a
  `catch (e)` site as `catch (err)` with `err.message || err` slipped past it
  undetected. It now uses a capture group with a back-reference, matching
  "the same identifier's `.message || itself`" for any identifier name
  (`e` / `err` / `ex` / `_e` / `e1`), while still covering the optional-chaining
  form and the whitespace-obfuscated form. Measured against the real source
  the hit lines are byte-identical to before — exactly two in
  `TasksBoardView`, none in `WorkersView` — so the existing anchors
  (`RW === 0`, `RB === 2`) are unchanged and no false negative is introduced;
  a newly added `err.message || err` site is now detected (the previous regex
  reported the same count and stayed green).
- **#89 suggestion 2 (call-site counting counted comment lines)** — the
  counting rule for `fmtApiError(` call sites now excludes whole-line
  comments, replacing such lines with empty strings so line numbers stay
  aligned for error messages. Trailing `//` is deliberately *not* stripped:
  this repository contains URL strings such as
  `placeholder="http://<host>:8643"`, and trimming after a quote-parsing
  step could damage them; excluding whole-line comments already closes the
  reported escape ("delete one real call site, add a comment line mentioning
  `fmtApiError(`") with no false-positive risk. Both rules count the same
  16 sites today (7 in `WorkersView`, 9 in `TasksBoardView`) with an empty
  set difference on the matched line numbers, so the exact anchor of 16 and
  the `>= 13` threshold are unchanged — no silent drift.
- **#89 suggestion 3 (empty `cause` property) — not adopted.** The `cause`
  property created when `cause` is `undefined` has no observable effect: it
  is non-enumerable, never reaches `JSON.stringify`, reads back as
  `undefined` either way, and nothing in the repository consumes it.
  Conditional passing would only introduce an observable change
  (`'cause' in err` flips from `true` to `false`) on an unrelated axis, so
  `ui/src/api.js` is unchanged in this batch and the `cause` assertions of
  `ui/tests/test_issue86_net_cause.mjs` are untouched.

### Notes

- The commit that touches `ui/src` rebuilds both dist copies byte-identical
  (INV-13); the md5 `6fd0c5735c62c9001e022f39041cdc31` reproduces on a
  rebuild (vite 5.4.21, node 26.5.1) and is *identical to the baseline*
  `570b712`, because `vite build` strips comments — so git records no dist
  change. A changed md5 would have meant the comment-only edit had touched
  executable code.
- Behaviour equivalence for #88: across 40,070 inputs (including the
  targeted reachable forms, the 140/141 threshold, over-long lines in first /
  middle / last position, trailing whitespace and blank lines, `null` /
  `undefined` / empty / whitespace-only, and random mixes) the four returned
  fields `preview` / `full` / `truncated` / `hiddenLineCount` are value-for-value
  identical before and after the change: **0 differences**. This batch has
  **zero user-visible behaviour change** (the only source edit is a comment).
- Regression: `npm test` stays at 11 suites, all green
  (`test_todo_viewer_chips.mjs` goes 24 → 28); full pytest failure set
  set-diff empty vs the pre-change baseline (8 failed / 569 passed, all
  pre-existing); `tools/i18n_docs_sync.py --strict` exit 0 with the key-count
  anchors untouched (flatten 651=651, `tboard` 121=121 — this batch adds and
  removes no i18n key).
- Each new assertion was checked against a deliberately introduced regression
  in a scratch copy (deleting the ternary, corrupting the count logic,
  rewriting the ternary without the `anyCharTruncated` literal, adding an
  `err.message || err` residual, renaming a residual's variable, deleting a
  call site and padding the count with a comment line): every case turns the
  corresponding assertion red, the control runs with the old implementation
  stay green (proving the old rules really did miss those shapes), and the
  restored tree goes green again.
- Counting-provenance note (carried over from the #87 batch): the #87
  CHANGELOG entry records "exhaustive check over 200,369 inputs" (the
  implementation round's generator) while `docs/PLAN-87-86.md` records
  200,383 (the plan round's generator); the two numbers come from **two
  independent input generators** and are not the same set. The registered
  200,383 also differs by 7 from its own decomposition
  (`341 + 35 + 200000 = 200,376`) — that figure belongs to the plan round and
  is not amended retroactively here.

## Unreleased — Issues #87 / #86: dead branch in the run-title hidden-line count removed; `net()` keeps the original error; three regression suites added (2026-10-22)

Range: one commit on `main` — `38d794e` (`polish: 清理隐藏行数死分支 + net() 保留原始错误, 补三组回归测试 (#87 #86)`).
UI only, with the rebuilt `ui/dist/index.html` / `mw/ui_dist/index.html` pair in
that commit per INV-13; `mw/` and `deploy/` untouched. Chain: plan `PLAN-87-86.md`
→ fix → targeted retest → review.

### Fixed

- **#87 S-1 (dead branch)** — `splitRunTitle` computed the hidden-line count as
  `more ? allLines.length - usedLines : (charTruncated ? 1 : 0)`. The
  character-truncation sub-expression was unreachable: `charTruncated` is only
  set on the branch that immediately `break`s, so `usedLines` never counts the
  truncated line, `allLines.slice(usedLines)` therefore still contains it, and
  `more` is always truthy. The dead sub-expression is dropped; the `else` side
  is a constant `0`, so `hiddenLineCount` is value-for-value unchanged on every
  input (exhaustive check over 200,369 inputs, zero differences). New unit test
  `ui/tests/test_issue87_s1_deadbranch.mjs` pins it: the dead expression must
  not come back, the implementation must agree value-for-value with a reference
  implementation, and the multi-line hidden-count anchor stays.
- **#87 S-2 (static coverage regression)** — new unit test
  `ui/tests/test_issue87_fmtapierror_coverage.mjs` turns the `fmtApiError`
  coverage into a static regression. Counting rule: a call site is a *line*
  containing `fmtApiError(`; import lines are excluded naturally because the
  import is written `fmtApiError }` without a left parenthesis, so the rule is
  literally `grep -c 'fmtApiError('` — 7 in `WorkersView`, 9 in
  `TasksBoardView`, 16 in total. Residual `e.message || e` detection squashes
  whitespace first, so a rewrite such as `e . message || e` cannot slip
  through. Five assertions: no residual in `WorkersView`, exactly two residuals
  in `TasksBoardView` (the two fail-soft sites the earlier batch deliberately
  kept), total call sites `>= 13` (the issue's own threshold), an exact anchor
  of 16, and both files still importing `fmtApiError`.
- **#86 (`net()` keeps the original error)** — a rejected `fetch` used to be
  repackaged into an `ApiError` carrying only a string, discarding the original
  `TypeError` with its stack. The repackaged error now passes the original
  through the standard `Error` `cause` option, so the failure site stays
  reachable for debugging. `kind` remains `network`, the
  `String(e?.message || e)` fallback and the `endpoint` are byte-identical, so
  the three-way attribution and the `err.network` wording are unaffected; `cause`
  is non-enumerable and never reaches `JSON.stringify`. New unit test
  `ui/tests/test_issue86_net_cause.mjs` asserts the original error is reachable
  and that the already-`ApiError` path is still rethrown untouched.

### Notes

- The commit rebuilds both dist copies byte-identical (INV-13); the md5
  `6fd0c5735c62c9001e022f39041cdc31` reproduces on a rebuild (vite 5.4.21,
  node 26.5.1). It supersedes the previous md5
  `aa550db9a2a46d87208711605d3afd07`.
- Regression: `npm test` goes from 8 to 11 suites, all green; full pytest
  failure set set-diff empty vs the pre-fix baseline (8 failed / 569 passed, all
  pre-existing); `tools/i18n_docs_sync.py --strict` exit 0 with the key-count
  anchors untouched (flatten 651=651, `tboard` 121=121 — this batch adds and
  removes no i18n key).
- Each new assertion was checked against a deliberately introduced regression in
  a scratch copy (restoring the dead branch, making the `else` side reachable,
  dropping `cause`, reverting one `fmtApiError(e)` call to `e.message || e`,
  deleting a call site, rewriting a residual to escape the regex, touching a
  reserved fail-soft site): every case turns the corresponding assertion red,
  and the restored tree goes green again.

## Unreleased — Issues #79 / #84: task-plan modal title collapsed behind a preview + drawer; worker/board error paths routed through three-way attribution (2026-10-22)

Range: three commits on `main` — `d8ffe66` (`polish: 弹窗 run 标题走预览+折叠抽屉, 全值可达 (#79)`),
`d695153` (`polish: WorkersView 弹窗与操作错误路径纳入三态归因 (#84)`) and
`c9955b8` (`polish: fmtApiError 覆盖任务看板操作错误路径 (#84)`), plus this
CHANGELOG. UI only, with the rebuilt `ui/dist/index.html` /
`mw/ui_dist/index.html` pair in every commit per INV-13; `mw/` and `deploy/`
untouched. Chain: plan `PLAN-79-84.md` → fix → targeted retest → review.

### Fixed

- **#79 (task-plan modal title)** — the modal header used to dump the whole
  `initial_task` text into the title line. `splitRunTitle` now keeps a
  preview (multi-line: 2 lines; single line: 120 chars) while the full value
  stays reachable through two paths: the `title` attribute and a
  default-collapsed `<details>` drawer (keyboard-operable, a11y name kept).
  Short titles render as before — no preview, no drawer, no regression. New
  bilingual i18n key `tboard.todo_viewer_title_toggle_show` (key-count
  anchors 650→651, `tboard` 120→121). New unit test
  `ui/tests/test_issue79_run_title.mjs` wired into `npm test`.
- **#84 (three-way error attribution, coverage)** — 13 `catch` sites (6 in
  `WorkersView`, 7 in `TasksBoardView`) now route the error through
  `fmtApiError` instead of raw `e.message`, so 4xx / 5xx / network failures
  render with the attribution wording *and endpoint label* introduced in #81.
  The outer `t()` prefixes are preserved verbatim, and the synchronous
  non-`ApiError` fallback stays byte-equivalent to the old text. Two
  remaining `TasksBoardView` sites are fail-soft paths deliberately kept
  as-is (the inner `api.js` call already attributes); the 16 sites in
  ChatView/SettingsView/WorkflowsView are filed-not-fixed per the plan.

### Notes

- Each of the three commits rebuilds both dist copies byte-identical
  (INV-13); the final md5 `aa550db9a2a46d87208711605d3afd07` reproduces on a
  fresh `npm ci && vite build` on the test machine (node 24), no downgrade
  path.
- Regression: full pytest failure set set-diff empty vs the pre-fix baseline
  (8 failed / 569 passed, all pre-existing), on this host and on the
  dedicated 170 test machine; `npm test` 8 suites green;
  `tools/i18n_docs_sync.py --strict` exit 0.
- Review verdict PASS (blocking 0 / important 0 / suggestion 2). The two
  suggestions are tracked as Gitea #87; the `net()` observation (rejects of
  non-`ApiError` repackaged as `network` — pre-existing, not introduced by
  this batch) is tracked as Gitea #86.

## Unreleased — Issue #82: main's control socket moved off the virtiofs bind mount; workers moved onto the shared `simple-dot` network (2026-10-22)

Range: this entry and the follow-up commits touching `deploy/main.compose.yaml`,
`deploy/install.sh`, `mw/console.py`, `DEPLOY.md` and this CHANGELOG. The
earlier docs-only diagnosis (root cause located, "no repo-side fix surface")
is superseded — the fix is now implemented in the deploy path.

### Root cause (issue #82, field forensics on the affected macOS host)

- The `gateway unreachable` symptom is caused by a **socket inode on a
  virtiofs-shared directory** (colima's default `mountType=virtiofs`) that
  the guest can no longer `stat`/`unlink` — both fail with
  `[Errno 95] Operation not supported`, root included — while the host
  still sees a perfectly normal socket. The gateway's startup path is

  ```python
  if bind_path.exists():        # Path.exists() swallows the E95 OSError -> False
      bind_path.unlink()         # never reached, so the poison survives
  start_unix_server(path=...)    # bind on the stale inode -> E95 -> gateway dies
  ```

  and `cleanup_files()` wraps its exit-time unlink in
  `contextlib.suppress(OSError)`, so the poison is silently carried into
  the next start. That is why the outage "only lasts a few minutes": the
  window is a *lifecycle* gap (a healthy gateway exits / is replaced,
  leaves the inode behind, the next instance walks into it) — not a timer.
- The poison is **version-independent**: `v2026.9.21`, `v2026.9.24` and
  `v0.22.4` all fail identically on the same poisoned directory. Only the
  *consequence* differs (`v2026.9.x` degrades, `v0.22.4` crash-loops
  because upstream #92091 made the control listener a startup
  prerequisite).
- The **deciding factor is the storage backend, not the image**: the
  worker/coder containers already kept `/opt/data` on a docker named
  volume (ext4) and never reproduced E95 on any image. `main` was the
  only service still on a virtiofs bind mount.
- A **second, independent** fault made the workers read as *offline*:
  the registered `api_url` pointed at published **host** ports, so every
  call went through `docker-proxy` inside the VM, which drops connections
  under load. On top of that, the colima VM had only 2 GB of RAM for
  ~8 gateway processes at ~220–260 MiB RSS each — the fleet OOM-killed
  (856–870 `Previous gateway life` entries per worker).

### Changes

- `deploy/main.compose.yaml` — `main`'s `/opt/data` moved from the host
  bind mount `./data/main:/opt/data` to the **named volume**
  `main_hermes_main:/opt/data` (ext4 on the VM disk). `main` also joins
  the shared `simple-dot` network. The compose **service name** was
  renamed `hermes` → `hermes_main` to match `container_name`: compose
  registers the service name as a network alias automatically, so a
  service named `hermes` kept answering to the shared alias `hermes`
  even after the `aliases:` block had been made unique. `hostname` is
  now pinned to the same value.
- `deploy/install.sh` — creates the `simple-dot` network (idempotent;
  it is declared `external: true` in the compose files, so compose never
  owns it) and seeds the main named volume from `data/main` on first
  deploy (idempotent: a non-empty volume is never overwritten). The
  volume name is resolved from the compose project name
  (`mw-<container>_main_hermes_main`) so the two can never drift apart.
  Two details are load-bearing and were fixed after the first field run:
  the seeding helper **must** override the image's s6-overlay
  `ENTRYPOINT` (`docker run --entrypoint sh <image> -c ...`), otherwise
  docker starts the whole service stack, never runs the command, and the
  seeding silently does nothing while still exiting 0; and the volume
  needs `chown -R 10000:10000` after seeding, because the gateway runs
  as uid 10000 while the image bootstrap creates
  `pending_messages/` and `runtime/bot_live_delivery/` as root — the
  gateway then logs `Operation not permitted` for them and silently drops
  bot/mailbox deliveries.
- `mw/console.py` — the worker compose template now emits a **named
  volume** for `/opt/data` and joins `simple-dot`, instead of a
  `./hermes` bind mount; the "add worker" hint now tells the operator to
  register `api_url=http://hermes_<name>:8642` (the container-internal
  address) rather than a host port. The template's service name is
  `hermes_{name}` for the same reason as `main`'s — the service name
  doubles as the network alias and must be unique per worker.
- Worker named volumes are mounted at the **service** level
  (`- hermes-<name>:/opt/data`) and the volume key is declared under the
  top-level `volumes:` block. Regression found on a live host: the
  compose carried a top-level `volumes:` block but the service had no
  `/opt/data` mount at all, so Docker auto-created an **anonymous** volume
  (the image declares `VOLUME /opt/data`) and the declared volume sat
  unused — the anonymous-storage topology was still in place. Guarded by
  `tests/test_issue82_deploy_topology.py`.

- `DEPLOY.md` — §4.5 rewritten from "known limitation, operator must
  clear the socket by hand" to "fixed in the deploy path", keeping the
  analysis and the host-side recovery steps for hosts still on the old
  topology; new §4.6 (shared network `simple-dot` + the unique-alias
  rule) and §4.7 (sizing the VM).

### Deployment standard now in force

- **Every** service — `main` and all workers — joins `simple-dot` and
  gets a **unique** alias (its container name). A shared alias is
  forbidden: inside each container's own netns `hermes` resolves to
  *itself*, so a cross-container call to `hermes` silently reaches the
  wrong service.
- Services address each other over **container-internal** URLs
  (`http://hermes_<name>:8642`); no `docker-proxy` hop.
- `main`'s and every worker's `/opt/data` is a **named volume** (ext4),
  never a host bind mount.
- The colima VM needs `--cpu 4 --memory 8 --disk 100` for the full fleet.

### Verification on the affected host (macOS mini, colima, virtiofs)

- 6 × `docker restart hermes_main` → `http=200 e95=0 sock=ok` every round.
- 3 × full rebuild (`stop`+`rm`+`deploy/install.sh`) → `http=200 e95=0`.
- colima VM restart + reinstall → `http=200 e95=0`, `/opt/data` on
  `/dev/vdb1` (ext4).
- Full internal matrix: 7/7 workers answer `200` on
  `http://hermes_<name>:8642/health` from inside `main`.
- Worker `RestartCount` = 0 (was 856–870 `Previous gateway life` cycles
  before the VM was resized).
- `main` control socket: `srw-------` on ext4, E95 count 0 across the
  whole lifecycle log.
- Volume ownership: `pending_messages/` and `runtime/bot_live_delivery/`
  read `10000:10000` and the `Operation not permitted` count in
  `main`'s log is 0 (was 3 before the ownership fix).
- Alias layout: no container resolves the shared name `hermes` any more;
  every container lists only its own name.
- `tests/test_issue82_deploy_topology.py` — new guard file pinning the
  three deployment invariants: `/opt/data` is a named volume, the
  service name equals the container name with a unique alias, and the
  worker template is structurally identical. The two pre-existing
  `install.sh` assertions that pinned the *old* bind topology were
  rewritten to pin the new one (they were failing against the fix).

### Notes

- The "pre-clean the socket before start" idea was **not** adopted: it
  only helps for the current cycle and cannot stop the next
  exit/replace from producing a new poisoned inode. Changing the storage
  backend removes the condition instead of racing it.
- `HERMES_CONTROL_SOCKET_*` / `XDG_RUNTIME_DIR` env vars are still
  deliberately **not** added: the image resolves the socket path
  unconditionally and consults `XDG_RUNTIME_DIR` only in the `sun_path`
  overflow branch (paths > 100 bytes); `/opt/data/gateway.sock` is 24
  bytes and never takes that branch.


## Unreleased — Issue #81/#80: console error attribution + windowed-history edge cases (2026-10-22)

Range: four commits on `main` touching `mw/console.py`,
`tests/test_issue75_messages_window.py`, `tests/test_issue75_heartbeat.py`,
`ui/src/api.js`, `ui/src/i18n/locales/en.json`,
`ui/src/i18n/locales/zh-cn.json`, `ui/tests/test_issue58_tokens.mjs`,
`ui/dist/index.html`, `mw/ui_dist/index.html`, `DEPLOY.md` and this
CHANGELOG. The plan document `docs/PLAN-81-80.md` lives in the task
workspace (`repo/docs/`) and is **not** under version control — the
release-doc final state (F3') requires `docs/` to track exactly the two
deploy souls, so the plan file stays workspace-only.

This batch closes the five code items of the issue #75 review follow-ups
(Gitea #81 items 1–5) plus the deployment-order item of Gitea #80, and
refines the 502 attribution of #80. The #75 entry below listed these as
"remain unimplemented" — that line is superseded by this entry.

### Fixed

- **`/messages` with a non-numeric `want` returned 500 instead of 400**
  (issue #81-3). `int()` ran as an argument of `build_messages_window`,
  so a `ValueError` escaped the route and fell through to the `do_GET`
  catch-all, answering `500` with `{"error": "invalid literal for
  int()..."}`. The parameter is now parsed before the call and a bad
  value is rejected with `400`, using the same wording family as the
  existing invalid-`before` response. `build_messages_window`'s
  signature and its clamp semantics are unchanged.
- **Gateway errors lost both their status code and their message**
  (issue #81-4). The `(code, body)` tuple was flattened into a string
  and re-parsed with `partition` + `json.loads`; a body longer than the
  `[:200]` truncation limit raised `JSONDecodeError`, which escaped to
  the `do_GET` catch-all and turned the whole request into a `500` with
  a `JSONDecodeError` message. A longer upstream diagnostic therefore
  produced a *less* useful attribution. The tuple now travels in a
  dedicated `_GwError` exception and is passed through verbatim; the
  truncation survives only in the log-facing `__str__` summary.
  `_gw_fetch_json`'s return contract is unchanged.
- **The first history batch always blamed a missing `message_count`**
  (issue #80-3). `get_message_count` swallowed gateway transport errors
  (unreachable / auth failure / 5xx) and returned `None`, so the first
  batch (no `before` cursor) always answered `502 {"error": "session
  message_count unavailable"}` and hid the real cause. Transport
  failures now propagate the upstream status code and body as-is; the
  `502` "message_count unavailable" semantics are kept for the case
  where the gateway is reachable but genuinely lacks the field.
- **`fmtApiError` labelled 4xx responses as server errors**
  (issue #81-2). Every kind except `network` rendered `err.server`, so a
  `404`/`400`/`403` was reported as `Server error 404`, pointing
  debugging at the wrong layer. A `client` branch now renders the new
  `err.client` key (bilingual, added in the same commit): `Request
  rejected {code} — {ep}` / `请求被拒绝 {code} — {ep}`. The `5xx`
  wording is unchanged.
- **Dead i18n key `chat.session.no_more_history` removed**
  (issue #81-1). The key had no static reference anywhere in
  `ui/src` — the "load earlier messages" button disappears once the
  history is exhausted, so the wording had no carrier. It is deleted
  from both locales. The leaf-key anchor stays at **650**: one key
  removed, one added (`err.client`), both locales in the same commit.
- **`api_workers` now reuses the `_reaper_hb_age()` helper**
  (issue #81-5). The function still inlined its own read of the reaper
  heartbeat file although the shared helper existed, so the name did
  not match the implementation. The inline read is replaced by the
  helper call; the `hb_age < 90` liveness rule stays byte-identical in
  both `api_heartbeat` and `api_workers`, and the missing-file and
  corrupt-file cases behave the same as before.

### Changed

- **`DEPLOY.md` §5 documents that the console upgrade is atomic**
  (issue #80-2). The suggested "upgrade the backend first" sequencing is
  not applicable here: `mw/` is a single directory bind mount, so
  `git pull` + restart always applies the Python proxy and `ui/dist`
  together and there is no intermediate state to schedule around. The
  only mixed-version combination a user can hit is a **stale browser
  cache** holding an older `ui/dist` bundle, which the section now
  names with the hard-reload remedy.

### Not done (registered, with reasons)

- **#80-1 (first-load failure wording)** — the Retry button and the
  bilingual error copy already exist from the #75 s10 work; the
  remainder is pure phrasing taste, and changing it would cost another
  `dist` rebuild for no defect.
- **#80-4 (4 s poll keeps retrying while the first load failed)** —
  the silent retry *is* the recovery mechanism that #75 s7 measured
  (recovery without user action). Throttling it would turn automatic
  recovery into a manual one, i.e. a behaviour change, not a bug fix.
- **#80-5 (server-side incremental window protocol)** — an `ETag` /
  `after_cursor` protocol changes the window API contract, the
  frontend dedup semantics and the seen-id set lifecycle. It is
  registered as a separate follow-up card, not folded into this
  batch.
- **#81-6 (CHANGELOG entry for the #81 items)** — already closed by
  commit `345d220`.

### Verification

- `pytest tests/test_issue75_messages_window.py
  tests/test_issue75_heartbeat.py` green (22 cases). New cases:
  invalid `want` → 400, oversized gateway error body preserved with
  the upstream dict shape (no double encoding), first-batch
  attribution, and the counter-proof that a genuinely missing
  `message_count` still answers 502. All six new/updated cases turn
  red when the fix is reverted (measured: 6 failed / 16 passed).
- `cd ui && npm test` — 7 suites green. The i18n key-count anchor is
  unchanged at 650 per locale, and the locale key sets stay symmetric.
- `ui/dist/index.html` and `mw/ui_dist/index.html` byte-identical
  (md5 `2fc4f326…`, deterministic double build) and different from the
  previous `4b150a90…`; the bundle no longer contains
  `no_more_history` and does contain the new `err.client` copy in both
  languages.
- `tools/i18n_docs_sync.py --strict` exit 0 (F1 CJK=0 on the root
  three docs, F3' `docs/` tracked == the two deploy souls).

## Unreleased — Issue #76: t10 TMPDIR env-coupling false-red fixed (test-side only, 2026-10-22)

Range: two commits on `main` touching exactly two files —
`tests/test_install_bind_mount_skill_soul.py` and this CHANGELOG (the
commits are this entry's own commits; no `A^..B` span is quoted to avoid
excluding the range's first commit). Zero production code was modified:
`deploy/install.sh` is byte-identical to `510c0e3` (md5
`ea3de274e17ae96b91dfff97146d00f2`), and T6
(`test_t6_bsd_red_lines_zero`) keeps pinning its POSIX mktemp
`TMPDIR`+`XXXXXX` shape as before.

### Fixed (test suite)

- **`test_t10_abs_compose_pipeline_directory_mounts` false-red under an
  unwritable `TMPDIR`** (card s2, task `t_d39f33bd`). The §8 abs-compose
  snippet embedded in the test took the *external* `TMPDIR` verbatim at
  shell runtime, so any runner with a non-writable `TMPDIR` (e.g. worker
  containers where uid≠`TMPDIR` owner) got `mktemp: Permission denied` —
  unrelated to the rewrite logic under test. The snippet now sets
  `TMPDIR='<the test's own tmp dir>'` as its own step inside the snippet; the
  `mktemp` line itself is rendered byte-identical to `deploy/install.sh:274`
  (anti-drift anchor AC-04) and is extracted to
  `_ABS_COMPOSE_MKTEMP_LINE` so the literal is stated exactly once.
- **Counter-proof test added**: `test_t10_unwritable_tmpdir_counter_proof`
  builds a `chmod 555` directory, points `TMPDIR` at it, first asserts the
  *pre-fix* bare idiom really fails there with `Permission denied` (red
  side, anti false-green), then asserts the hermetic snippet succeeds in
  the same environment with correct mount output (green side). The two
  subprocesses pin `LC_ALL=C` so the `Permission denied` stderr text stays
  locale-independent (`strerror()` output follows `LC_MESSAGES`; without
  the pin the fix would itself introduce an environment-coupled false
  red). Skips explicitly under root where `chmod 555` cannot bite.
  Self-cleans on the exception path; added to the `__main__` standalone list.
- Ground truth and acceptance criteria: `docs/REQ-76.md` /
  `docs/ACCEPT-76.md` (card s1); implementation notes `docs/IMPL-NOTES-76.md`
  (card s2), under the task workspace `docs/`.

## Unreleased — Issue #82: gateway-start uniqueness guard test, zero production-code change (2026-10-21)

Range: one commit on `main` touching exactly two files — the new
`tests/test_issue82_gateway_start_uniqueness.py` and this CHANGELOG entry.
No production file was modified: `deploy/main_entry.sh` (md5
`8872561f…`, 221 lines, byte-identical to the `d0a56b3` baseline),
`deploy/main.compose.yaml` (md5 `a9de2511…`) and `deploy/install.sh` are
untouched, as are `mw/`, `ui/` and every pre-existing `tests/` file. The
investigation ground truth is `docs/ANALYSIS-82.md` (card s1, verdict
accepted by main); this entry does not restate its evidence chain.

### Added

- **`tests/test_issue82_gateway_start_uniqueness.py`** (card s2, task
  `t_5f6acc24`). Static guard nailing the invariant "the entry's last line
  can bring the gateway up" — today maintained by luck, previously covered
  by zero tests. It pins G1 the last executable line of
  `deploy/main_entry.sh` is exactly `exec hermes gateway run` (on image
  v2026.9.24 this line is the ONLY bootstrap that starts the s6
  `gateway-default` slot on a fresh deploy), G2 no second gateway-starting
  statement anywhere else in the entry's executable code, G3 the compose
  `command:` still points at `/opt/mwroot/deploy/main_entry.sh`, G4 no
  `HERMES_GATEWAY_NO_SUPERVISE` / `--no-supervise` / `gateway-default` /
  `s6-svc` in the compose (we never took over the image's s6 orchestration),
  G5 no `s6-svc -d` / `s6-svc -t` in the entry. Self-check cases follow the
  `test_install_bind_mount_skill_soul.py` precedent: every mutation happens
  on an in-memory copy only, each first asserts the break-point actually hit
  (anti false-green) before asserting the same assertions turn red —
  covering `exec sleep infinity`, `exec tail -f /dev/null`, deleting the
  last line, commenting it out, inserting a second `hermes gateway run`,
  injecting `s6-svc -d`, rewriting the compose command, and injecting each
  banned s6 keyword.

### Investigation outcome (issue #82 — NOT fixed, recorded as-is)

- On image v2026.9.24 the entry's `exec hermes gateway run` is rewritten by
  the image's own `_maybe_redirect_run_to_s6_supervision`
  (`hermes_cli/gateway.py:4428`) into `s6-svc -u gateway-default` +
  `execvp("sleep","infinity")`: it does **not** spawn a second gateway. The
  `exec sleep infinity` fix proposed in issue #82 is therefore a runtime
  no-op AND removes the only slot bootstrap — on a fresh deploy (no
  `gateway_state.json`) the reconciler registers `gateway-default` with a
  `down` marker (`action='registered'`, not `started`) and s6 never starts
  it. Vetoed; see ANALYSIS-82 §2.
- The reported symptom (console `gateway unreachable`) was **not reproduced
  on 170** at this baseline (single gateway, `127.0.0.1:8642` → HTTP 401,
  `gateway-starts.log` 16 lines over 55 h). The real cause is **not yet
  located** — field forensics on `.190` are **still pending** (not started:
  the tester card did not touch `.190`, see `docs/TEST-REPORT-82.md`) and
  need a **dedicated read-only forensics card**; this entry deliberately
  does not claim a fix.

### Verification

- `bash -n deploy/main_entry.sh` clean; the new suite is 16/16 green
  (`uvx --from pytest pytest tests/test_issue82_gateway_start_uniqueness.py -v`).
- Reverse verification on a scratch copy of `deploy/`: eight deliberate
  break variants (R1–R8) each turned the corresponding guard red — raw
  output in the task workspace `docs/IMPL-NOTES-82.md`.
- Full-suite baseline-vs-after FAILED/ERROR set diff empty (no new reds);
  logs in the task workspace `.scratch/pytest-{baseline,after}-82.log`.
  No UI copy was touched, so the i18n docs gate (`--strict`) does not apply
  to this change (noted in IMPL-NOTES-82).

## Unreleased — Issue #75: web console loading split + windowed history (2026-10-21)

Range: commits `5dda6fd^..4a699d5` on `main` (6 commits — `5dda6fd` B1 backend,
`aaf7eb6` B2 frontend layering, `d888c7e` B3 pagination + dist, then the
in-chain fixes `4d83a43` / `502595c` / `4a699d5`; 20 files, +3056/-428). The
workspace process docs `docs/REQ-75.md`, `docs/ARCH-75.md`,
`docs/IMPL-NOTES-75.md`, `docs/REVIEW-75.md`, `docs/TEST-REPORT-75.md`,
`docs/FIX-NOTES-75.md`, `docs/FIX-NOTES-75B.md`, `docs/FIX-NOTES-75C.md` and
`docs/RETEST-75.md` are the ground truth for this entry; open items are
registered in Verification below, not smoothed over.

### Changed

- **Windowed `/messages` in the console proxy** (`5dda6fd`). `GET /messages`
  with `want`/`before` is now served by the console instead of being passed
  through: the gateway fetch window is `W = clamp(ceil(want / d * safety),
  20, 200)` (tail-anchored `offset = max(0, boundary - W)`, adaptive doubling
  at most 3 times, cursor format `o:<n>`), conversation items group their
  tool calls into a `tool_group` field and `thinking`/`reasoning` never ship.
  Without the parameters the endpoint keeps the exact legacy full passthrough
  (the documented rollback switch). New endpoints: `GET /api/heartbeat`
  (single-source reaper liveness for the 5 s poll; the `reaper_alive` rule
  stays line-for-line identical to `api_workers`) and
  `GET /api/tasks?fields=active` (active-run summary with field semantics
  identical to `team_work_active`).
- **`/api/tasks` list is a whitelist projection** (`5dda6fd`, tightened by
  `4d83a43`): `harvest_log` / `workspace` / `exit_code` / `question` /
  `options` are stripped and `result` is reduced to a `has_result` boolean;
  full records go through the new `GET /api/tasks/<id>` detail endpoint.
  `block_kind` stays whitelisted so the attention count keeps its precise
  `needs_input` semantics.
- **Loading layering on first paint** (`aaf7eb6`, `d888c7e`, `4d83a43`). The
  5 s timer only pulls `/api/heartbeat` (~55 B); tasks counts refresh on
  mount/view change exactly once; the active-board poll uses
  `fields=active`. `/api/workers` no longer carries base64 avatars (the
  732 KB dead weight; bytes are served from `/api/workers/<name>/avatar`,
  plain filenames kept). The reaper top-bar dot is tri-state (`ok` / `bad` /
  `dim` + unknown label). `ChatView` takes an `active` prop gating bootstrap,
  history restore, the 4 s poll and workspace loads. Measured first-screen
  API set: 7 requests, 66.3 KB (acceptance budget 100 KB).
- **ChatView history is windowed instead of full-dump** (`d888c7e`). First
  load is `want=10`; "Load earlier messages" prepends strict
  `before_cursor` batches with scroll anchoring, batches dedupe by an id
  watermark, the button hides when `has_more=false`, and auto-scroll only
  fires within 40 px of the bottom. The 1.27 MB×2 full history fetch on
  session entry is gone.
- **Error attribution + i18n** (`d888c7e`, `502595c`). All HTTP GET endpoints
  route through `net()` into `ApiError{kind,status,endpoint}` with stable
  path templates (`/api/workers/:name`), fail-soft semantics unchanged;
  locale keys 644 → 650 (bilingual, same commits) with the
  `ui/tests/test_issue58_tokens.mjs` anchor raised to match.
- **Test suites gained for the new surfaces**:
  `tests/test_issue75_messages_window.py`, `tests/test_issue75_heartbeat.py`,
  `ui/tests/test_issue75_chat_asi.mjs`.

### Fixed

- **Issue #75 white screen on session pick (P0, `4a699d5`).** An ASI hazard
  introduced by `d888c7e`: `didLoadHistRef.current = true` followed by a line
  starting with `(` parses as `true(async () => …)()` →
  `TypeError: true is not a function` → the whole React tree unmounted. Fixed
  with a `void` prefix (the repo keeps a no-semicolon style, so `void` is the
  ASI-immune form); the shipped bundle now greps `=(!0)(async` = 0 and the
  repo-wide same-pattern scan is 0. Guardrail `ui/tests/test_issue75_chat_asi.mjs`
  (10 cases: render-level, bundle scan, gate semantics, repo-wide scan) turns
  9/10 red if the baseline code is restored.
- **Issue #75 failed first history load never retried (P2, `4a699d5`).** The
  idempotence gate stayed `true` after a failed pull, so switching tabs back
  never re-fetched and the error bar had no way out. Now the gate rolls back
  on failure (switch-away-and-back auto-retries) and the error bar carries a
  Retry button (zero new i18n keys); race discipline via an in-flight ref,
  pending/current sid refs and a retry tick.
- **Windowed `/messages` always 502 (P0, `4d83a43`).** The console read
  `message_count` at the top level while the gateway detail response nests it
  under `session`; nested read first with a top-level fallback, both missing
  still returns an explicit 502 (never a guessed offset).
- **AC-03 first-screen budget overrun (P1, `4d83a43`).** The list projection
  kept a truncated `result` (~240 KB first paint with the 5 s poll re-pulling
  the full list); `result` reduced to `has_result`, the duplicate first-pull
  removed, active polling moved to `fields=active`.
- **Deep pagination duplicated whole batches (P0 blocker B-1, `502595c`).**
  With `boundary < W` a cursor page's fetch `limit` could re-read already
  shown records; the limit is now clamped to the boundary and window doubling
  is disabled for cursor pages, plus a seen-set filter on the frontend
  prepend path (double insurance). Regression cases fail if the pre-fix code
  is restored.
- **GET failure attribution coverage (M-1, `502595c`).** See Changed.
- **Fallback page DIR/exit_code columns were always '-' (M-2, `502595c`).**
  The no-JS fallback page now lazily backfills the two fields per task from
  `GET /api/tasks/<id>` (per-task once, 30 per round, pending guard,
  per-request fail-soft).
- **New pytest suites were vacuously green (M-3, `502595c`).** `check()`
  results never reached an assert; a decorator now converts each case's
  failures into real pytest assertions (direct-run summary semantics kept).
  This surfaced 7 direct-run failures, 6 of which were expectation bugs in
  the tests themselves (fixed with reasoning pinned in comments) and 1 was
  the real B-1 product defect (fixed, expectations untouched).

### Verification

- Browser retest `docs/RETEST-75.md` verdict PASS 7/7 on tip `4a699d5` (D-1
  both paths with the white screen reproduced on the `502595c` control, C-1
  fail-visible → Retry → recovery, AC-10/11/12/13/14 UI); the earlier runtime
  pass `docs/TEST-REPORT-75.md` covers AC-01~09/15, first screen 66.3 KB, and
  HTTP-side pagination 12 batches with 0 overlap 0 gap.
- `cd ui && npm test` 7 suites green (incl. the 10 new ASI guardrail cases
  and the 650-key anchor). `pytest` tip vs `502595c` same-venv: 9 failed /
  534 passed both sides, failure-set diff empty — zero new reds (the 9 are
  pre-existing environment reds, same set as the s5 archive).
- `ui/dist/index.html` and `mw/ui_dist/index.html` byte-identical
  (md5 `4b150a90…`, deterministic double build);
  `tools/i18n_docs_sync.py --strict` exit 0 (F1 CJK=0, F3' docs tracked == 2
  souls).
- Not closed, registered as-is (follow-ups tracked as Gitea #80/#81, split
  owned by the chain coordinator, issue text not readable from this worker
  container): five non-blocking review suggestions from `docs/REVIEW-75.md`
  §3 — items 2–5 in code (client-4xx wording, non-numeric `want` returning
  500 instead of 400, truncated-body error re-parse, `api_workers` not
  reusing `_reaper_hb_age()`) and the dead `chat.session.no_more_history`
  locale key (item 1). **These five were implemented in the later
  "Issue #81/#80" entry above** (this paragraph is the state as of the
  #75 merge; the #81/#80 entry supersedes it). The `WorkersView`
  edit-dialog `avatar:''` write-back is a pre-existing issue #51 surface
  (review accepted it as out of scope). RETEST-75 §5 observations stand as
  optimisation items, not defects: the 4 s poll re-reads the whole window and
  relies on client-side id dedup (a server-side incremental protocol is the
  follow-up), and real machine 170 SSH was unreachable for three consecutive
  sessions, so the browser tests ran on the isolated in-container stack with
  same-git-content code; a 170 re-run plus bilingual smoke is recommended.

## Unreleased — 遗留 issue 清理批 (#74/#73/#72/#68/#59) (2026-10-20)

Range: commits `3e2f11e` (batch A — #72/#74/#68/#73, parent `b2b87b2`) and
`fc52b3e` (batch B — #59 guardrail rework) on `main`. The static review
`docs/REVIEW-CLEANUP.md` and the runtime report
`docs/TEST-REPORT-CLEANUP.md` (workspace) are the ground truth for this
entry; open items are registered in Verification below, not smoothed over.

### Fixed

- **Issue #74 locale duplicate key** (`3e2f11e`). Deleted the top-level
  flat key `chat.errors.file_read_failed` from both
  `ui/src/i18n/locales/en.json` and `zh-cn.json` (-1 line each, at the
  pre-change line 616 of both files), keeping the nested
  `chat` → `errors` → `file_read_failed` form that i18next actually
  resolves. Unique key set stays at 644 (leaf count 645 → 644); the
  `ui/tests/test_issue58_tokens.mjs` 644 anchor was not touched. i18next
  under the app's full config renders byte-identical values before vs
  after the deletion (en `"Read file failed"` / zh-cn `"读取文件失败"`).
- **Issue #68 dirty-float token display** (`3e2f11e`). New `truncTokens()`
  in `ui/src/views/TasksBoardView.jsx` truncates totals toward zero
  (`Math.trunc`; non-numeric / NaN / Infinity → 0, same defence as
  `formatTokens`), applied to the `tokenLabel` and `tokenTitle` totals —
  `150.5` now renders `"150"`. The aggregation side `_aggregate_run_tokens`
  int gate in `mw/console.py` is deliberately unchanged (main ruling:
  display-side only); the `0` / missing / `source=unavailable` branches
  keep their exact prior behaviour. `ui/dist/index.html` and
  `mw/ui_dist/index.html` rebuilt in the same commit, byte-identical
  (md5 `5c1d9f15…`).
- **Issue #72 drain disconnect log typing** (`3e2f11e`). The upstream
  drain loop in `mw/console.py` now catches upstream read failures inside
  the existing `suppress(Exception)` shell and prints a distinct
  fingerprint line `[proxy] upstream gone during drain` (method + console
  path + gateway path + exception class name only — never headers,
  credentials or query strings), so B-type exits (upstream gone mid-drain)
  and A-type exits (read to EOF) are tellable at a glance. A-type
  semantics are untouched: log wording, drain loop, `DRAIN_MAX_S` deadline
  and `close_connection` behaviour are line-for-line unchanged, and the
  swallowed-exception set is identical to before the change. New cases
  D8–D10 in `tests/test_issue63_proxy_drain.py` pin fingerprint presence,
  EOF silence, and no-credential leakage.
- **Issue #73 DEPLOY.md env record** (`3e2f11e`). Exactly one row added to
  the §3 ops table: `MW_PROXY_DRAIN_MAX_S` (default 3600 s, upper bound on
  how long the console keeps draining after the browser drops; `0`
  disables draining altogether — the rollback switch), worded against the
  implementation at `mw/console.py:3128`; the line carries zero CJK.
- **Issue #59 install/entry guardrail rework** (`fc52b3e`, test-side +
  entry-script only — `deploy/install.sh` has a zero-line diff). T8 in
  `tests/test_install_bind_mount_skill_soul.py` no longer hand-copies
  install.sh §6: it slices the live section between the stable markers
  `# ── 6. Skills + SOUL staging` … `# ── 6.5 --preserve-soul` and runs
  it, with a self-proving case (break a §6 copy → the same assertions
  turn red) and a hard `assert` when a marker is missing — no silent
  fallback to a copy. T7's whole-line
  `docker exec "${MAIN_CONTAINER_NAME}"` exemption is removed: the
  allowlist is narrowed to six enumerated read-only subcommands
  (cat/ls/test/stat/sha256sum/md5sum), write-operation detection runs
  before the allowlist, shell control characters are blocked, backslash
  continuations are merged into logical lines before scanning, and 20
  reverse write-fragment cases plus 4 read-only no-false-positive cases
  pin the judgement. `deploy/main_entry.sh`'s SOUL guard now clears a
  pre-existing directory at the canonical path (`[ -e ] && [ ! -L ]` then
  `rm -rf` on the literal path) so `ln -sfn` can no longer land the link
  inside a directory; the pinned `ln -sfn` line itself is byte-unchanged
  and two new T11 cases cover the directory scenario.

### Verification

- Full pytest baseline diff (`docs/TEST-REPORT-CLEANUP.md` §1, same venv,
  pre-change run on a `b2b87b2` worktree): 9 failed / 488 passed before vs
  9 failed / 518 passed after, `FAILED` set name-identical — zero new
  reds. The 9th failure `test_t10_abs_compose_pipeline_directory_mounts`
  is environmental (mktemp Permission denied when TMPDIR is not writable;
  that one case passes on both sides with a writable TMPDIR) and is
  tracked as Gitea #76, not a code regression. Earlier in-chain runs on a
  writable-TMPDIR machine measured 8 failed / 492 (batch A) and 8 failed /
  519 (batch B) with the same empty failure-set diff.
- `cd ui && npm test` exit 0, all suites green, including the six #68
  integerisation cases (150.5 → "150", negative truncation, non-numeric →
  0, three-branch behaviour unchanged) and the #74 locale check
  (top-level flat key deleted, nested form kept) — 29 passed in
  `test_issue58_tokens`.
- `tools/i18n_docs_sync.py --strict` exit 0 (F1 CJK=0 root 3, F3' docs
  tracked == 2 souls); `ui/dist/index.html` and `mw/ui_dist/index.html`
  byte-identical to each other and to their committed blobs
  (`cmp` ×2 empty, md5 `5c1d9f155ad517534404feeb532de63e`).
- Targeted runtime proofs: i18next rendered byte-identical values
  before/after for #74 with the top-level flat key confirmed deleted;
  D1–D10 of `tests/test_issue63_proxy_drain.py` pass, plus an
  out-of-pytest real-stdout probe showing B-type prints the fingerprint
  and A-type does not; #68 verified in a real Chromium against the
  committed dist (step row renders "150"); #59 target file 37 passed
  including the N-a self-proof and the N-b reverse cases, `bash -n` clean
  on both deploy scripts.
- Not closed, registered as-is: the 170 real-machine B-type
  upstream-disconnect reproduction is NOT TESTED — killing the upstream
  gateway mid-drain would interrupt a live production chain and needs a
  user-scheduled window. The browser smoke covers the render layer of the
  committed dist over a mock API; the backend `worker_report.tokens`
  injection chain is issue #58's existing coverage, outside this batch.
  Two non-blocking review suggestions in `docs/REVIEW-CLEANUP.md` were
  not implemented in this batch: pinning an assertion that install.sh
  currently contains no `docker exec` lines behind the T7 allowlist, and
  truncated printing of the exception message in the #72 fingerprint.

## Unreleased — Issue #63: SSE disconnect no longer interrupts the running turn (2026-10-20)

Range: commit `e331eb0` on `main` (parent `9b41214`). This entry supersedes
the "Upstream behavior note (#63)" of the 2026-10-19 batch entry below. The
interrupt trigger itself still lives upstream in the Hermes agent (an SSE
client disconnect interrupts the live turn); what changed is that the repo
now owns a fix surface for the dominant case: in the shipped topology the
disconnect the gateway sees is produced by our own same-origin proxy, whose
forward loop serially couples browser→console→gateway, so a browser-side
break used to propagate upstream and kill the turn.

### Fixed

- **Issue #63 proxy keep-alive via upstream drain** (`e331eb0`,
  `fix(issue63): mw 同源代理 SSE 断连转排空保活 + ChatView 显式停止改原生 run stop`).
  `Handler._proxy_stream` in `mw/console.py` now wraps the line-forwarding
  loop in `try/except (BrokenPipeError, ConnectionResetError, OSError)`:
  when a downstream write fails the exception is swallowed inside the
  function (it no longer escapes to `do_GET`/`do_POST`, which previously
  closed the upstream `with resp:` and made the gateway fire its
  SSE-disconnect interrupt) and the handler switches to drain mode —
  reading the gateway stream to natural EOF so the turn runs to completion
  and is persisted normally. The drain is bounded by the new class constant
  `DRAIN_MAX_S` (`MW_PROXY_DRAIN_MAX_S`, default 3600 s, same env-override
  style as `PACE_*`; `0` = no drain, the rollback switch that restores the
  old behaviour). `close_connection` is set to `True` only on the
  disconnected path (the normal path keeps its keep-alive semantics). Two
  log lines give the console-side fingerprint: `downstream gone; draining
  upstream to completion` on entry, `drain timeout, abandoning` on
  deadline (suspected upstream-side break or gateway anomaly); both print
  method + console path + gateway path only, never headers. Because
  `_proxy_to_gateway` and `_proxy_to_worker` share `_proxy_stream`, the fix
  covers the whole proxied SSE surface in one place.
- **Explicit Stop now uses the native run-stop endpoint** (`e331eb0`).
  With the proxy keep-alive in place, aborting the local fetch is no longer
  the same as stopping a turn, so the UI's explicit Stop button must ask
  the gateway first: `ui/src/gateway.js` gains `stop(runId)` →
  `POST /v1/runs/{run_id}/stop` (runId `encodeURIComponent`-ed, written
  per the `steer` precedent, routed through the existing `/v1/runs` proxy
  whitelist with the server-side injected key), and `ChatView.jsx` Stop now
  awaits `g.stop(runId)` before `abort()`. Session-switch / unmount /
  page-close paths deliberately keep abort-only (no stop) — that is exactly
  the scenario the keep-alive protects. New locale key
  `chat.errors.stop_failed` (en `"Stop failed: {err}"` / zh-cn
  `"停止失败：{err}"`) in both `en.json` / `zh-cn.json` in the same commit
  (unique key set 643 → 644; the `test_issue58_tokens.mjs` key-count anchor
  was raised accordingly, same procedure as its own 639→643 precedent).
- Regression assets: `tests/test_issue63_proxy_drain.py` (8 cases: drain to
  exhaustion, normal-path byte-identical passthrough, deadline timeout
  exit, `DRAIN_MAX_S=0` rollback semantics, `ConnectionResetError` in the
  same catch set, non-streaming HTTPError/502 branches unaffected,
  `close_connection` semantics both ways; local stubs, zero real network)
  and `ui/tests/test_issue63_stop.mjs` (6 cases: stop request shape, worker
  prefix + runId encoding, non-2xx error propagation, stop-before-abort
  order, newChat never calls stop, bilingual key symmetry), wired into
  `npm test` (now 6 suites). `ui/dist/index.html` and
  `mw/ui_dist/index.html` rebuilt in the same commit and byte-identical
  (sha256 `2a12e696…`).

### Known limitations

- Race window: pressing Stop before the `run.started` event arrives leaves
  `runIdRef` null, so the click degrades to abort-only (the keep-alive then
  takes the turn over instead of stopping it); the window is normally
  milliseconds. Registered as review concern C1.
- The catch block wraps the whole forward loop, so an *upstream* read break
  also logs `downstream gone` first — a fingerprint noise source when
  triaging B-type disconnects (concern C2). The drain deadline is checked
  per frame; a long zero-byte stall falls back on the `urlopen` 1800 s
  timeout rather than `DRAIN_MAX_S` (concern C3). All three are non-blocking
  per `docs/REVIEW-63.md` (workspace) and handed to runtime verification.

### Verification

- Static review `docs/REVIEW-63.md` (workspace) verdict PASS: 11/11 files,
  six deviation registrations all accepted, bilingual mirror and dist
  discipline re-measured independently.
- Gates measured at `e331eb0`: `pytest` full run 489 passed / 8 failed —
  baseline 481/8 plus this commit's 8 new cases, FAILED set name-identical
  to baseline (zero new reds); `cd ui && npm test` 6 suites green;
  `tools/i18n_docs_sync.py --strict` exit 0; dist pair sha256-identical.
- Real-machine runtime retest (typed disconnect against the 170 test
  machine, explicit-stop round trip, concerns C1–C3) — executed
  2026-10-20: verdict PASS in `docs/TEST-REPORT-63.md` (workspace), hard
  acceptance 3/3 on the 170 machine with an old-code control group,
  zero new regressions.

## Unreleased — Issue #58: run/task token consumption display (2026-10-19)

Range: commit `775dd3c` on `main` (parent `0f7ecff`). This entry covers the
`feat(tokens)` commit only. The commits between the previous entry's range
tip (`b6c2432`) and `0f7ecff` — the #67 test-harness rework (`a2de5e4`) and
the skill/prompt polish commits (`5a43dae`, `6b14414`, `ea6f76e`,
`0f7ecff`) — are not covered here; they are listed as an open housekeeping
item in `docs/DOC-AUDIT-58.md` (workspace) pending a separate disposition.

### Added

- **Issue #58 run/task total token display** (`775dd3c`,
  `feat(tokens): issue #58 run/task 级 token 消耗量显示`). Settlement-time
  snapshot in `mw/harvest.py`: a new `_capture_tokens()` fetches the worker
  session object once per card (one HTTP request, 5 s timeout,
  `Authorization: Bearer` header, fail-open to an all-zero
  `source="unavailable"` snapshot) and merges a 9-key `tokens` sub-dict into
  every `worker_report` (COMPLETE / FAILED / CLARIFY paths). `total_tokens`
  is the five-bucket sum computed once at write time (single-source
  invariant; the console layer never recomputes it).
- Read-time aggregation in `mw/console.py`: `_aggregate_run_tokens()` feeds
  both `GET /api/team-works` and `GET /api/team-work/<id>` with an injected
  `token_total` (same source, same semantics on both outlets); the run
  detail additionally injects the parsed `worker_report` into `cards[]`
  (main ruling 1, additive only). Orphan-card snapshots count toward the
  run sum.
- Read-only token segments at three board places
  (`ui/src/views/TasksBoardView.jsx`): TaskCard run header, StepTimeline
  step row, and CurrentTaskCard, with a hover `title` carrying the five
  buckets, cost, capture time and source (`formatTokens` renders thousands
  separators and the `1.2M` abbreviation). Zero new interactions: no
  buttons, no dialogs, no new polling timers.
- Four `tboard.*` i18n keys (`token_short_label`, `token_cost_label`,
  `token_missing`, `token_detail_title`) in `en.json` / `zh-cn.json` with
  fully equal key sets (643/643). Note: `token_cost_label` is a
  spec-reserved key with no current consumer in `ui/src` (the run-level
  line renders `/cost` inline); the reservation intent is declared in
  `docs/DOC-AUDIT-58.md` (workspace).
- Regression assets: `tests/test_issue58_tokens.py` (12 cases, local HTTP
  stub, zero real network) and `ui/tests/test_issue58_tokens.mjs` (22
  cases, including the i18n key-set parity machine check per main ruling
  2), wired into `npm test` (now 5 suites). `ui/dist/index.html` and
  `mw/ui_dist/index.html` rebuilt in the same commit and byte-identical
  (md5 `57ecc1dcafa0f8e8db4dc76a7df5fa91`).

### Verification

- Audit-time reruns at `775dd3c` (`docs/DOC-AUDIT-58.md`):
  `pytest tests/test_issue58_tokens.py` 12 passed; `cd ui && npm test`
  5 suites green (last suite 22/22); `tools/i18n_docs_sync.py --strict`
  exit 0; `ui/dist` vs `mw/ui_dist` `cmp` empty.
- Full-chain runtime evidence: `docs/TEST-REPORT-58.md` + `evidence-58/`
  (24/24 AC PASS on the 170 test machine worktree at `775dd3c`, baseline
  key-set diff `added={token_total,worker_report}`, `removed=∅`).

## Unreleased — Batch A/B/C + H-1: paced proxy writes, chatLinks multi-path, file-browser API, docs wording (2026-10-19)

Range: `68910d1..b6c2432` on `main` (lineage `68910d1 → 665c8ea → 463a612 →
4c35b24 → 8c64a33 → 38df212 → e4335e5 → 6bfcb60 → 335fe9a → f64d117 →
b6c2432`; 10 commits, no external commits).

This range carries the three fix batches (A = middleware code, B = UI,
C = docs wording) plus the H-1 rework that batch B's chatLinks fix
triggered. The previous entry's own tail (`665c8ea`) closed the
#62/#63/#64/#65 changelog gap; every commit after it was undocumented
until now.

### Fixed

- **Apple container proxy truncates large responses** (`463a612`). On the
  Apple container port proxy a burst write above ~128 KB was cut short by
  an early FIN (measured on the 190 test machine: 642 KB truncated 92/100,
  176 KB 10/10; responses at or below 90 KB always passed and SSE streaming
  was unaffected). `Handler._write_paced` now splits bodies over 64 KB into
  chunks with a 25 ms pause between them so the proxy userland can drain;
  bodies at or below 64 KB (SSE frames, small JSON) still take the direct
  path, with no latency regression. Chunk size and delay are tunable via
  `MW_PACE_CHUNK` / `MW_PACE_DELAY`, with `MW_PACE_DISABLED` as the kill
  switch. Applied to `GET /` (642 KB), the `_send` helper (team-work
  detail/state), `_proxy_stream` (gateway chunked JSON, single lines up to
  MB size) and `console_files._stream_file` (discipline only, no behaviour
  change). Test anchors SW5~SW8 cover the chunking logic, the sleep count,
  the pass-through branch and disconnect semantics; the SW1~SW4 short-write
  regression anchors still pass. Data basis: `docs/ANALYSIS-PROXY-TRUNC.md`.
  References issue #62 (supplement) and #64.
- **#66 pixel proxy wrote the response in one shot** (`8c64a33`).
  `mw/pixel_proxy.py` called `handler.wfile.write(data)` directly and was
  therefore exposed to the same truncation; it now routes through
  `Handler._write_paced` like the other write paths.
- **#47 file-browser listing sorted case-insensitively** (`38df212`).
  `api_fs_list` sorted by `name.lower()`, which made the order depend on
  the locale's notion of case folding; the sort key is now the plain
  code-point order `(not dir, name)`. #49 in the same commit dropped the
  unused `project` / `rel` parameters from `_stream_file` and folded the
  `Content-Disposition` branch into a single expression.
- **#48 chatLinks matched several project paths in one text node**
  (`e4335e5`, reworked by `b6c2432`). `enhanceFileLinks` now resolves
  multiple paths inside the same text node. The first implementation
  replaced nodes back-to-front, so the first `replaceChild` detached the
  node and the second iteration dereferenced a null `parentNode` — the
  review round (H-1) caught it, and `b6c2432` rebuilt the replacement as a
  single ascending pass that constructs one fragment and swaps it in once;
  the text between two hits (e.g. " and ") is now preserved. Four
  regression cases were added (2 / 3 / 5 paths in one node, first and last
  path); `ui/tests/test_chatlinks.mjs` passes 47/47. The UI bundle was
  rebuilt in the same commit (`ui/dist` + `mw/ui_dist`, md5 `7cc24b3f`).
- **#43 the collapse badge showed "0 lines"** (`6bfcb60`).
  `splitGoalSegments` counted hidden content from the remaining lines only,
  so a goal truncated mid-line (a character-level cut, not a whole hidden
  line) reported zero hidden lines and the badge showed `0`. The function
  now tracks character-level truncation and reports the cut line as hidden
  content; the trailing-whitespace nit (L-1) in `TasksBoardView.jsx` was
  cleaned up in the same commit.
- **#44 stale comment in the prompt-template resolver** (`4c35b24`).
  `mw/pipeline.py` behaved as "parse failure degrades to the en template"
  but the code had degraded to `en` without saying so; the comment now
  states the actual behaviour. Comment-only change.

### Changed

- **#55-D7 dead i18n key removed** (`335fe9a`). The key that described an
  avatar registration flow which no longer exists was deleted from both
  `ui/src/i18n/locales/en.json` and `zh-cn.json`. A repo-wide grep for
  that key name now returns zero hits (code, docs and build artifacts).
- **#55 D-5 / D-6 / D-8 + #57 N-b / N-c docs wording** (`f64d117`).
  `design.md` now describes the template family as bind-mounted rather
  than "laid down" by the installer; `DEPLOY.md` §1 describes the SKILL
  step as a bind-mount setup instead of distributing a SKILL install; the
  `README.md` `docs/` row no longer advertises audit notes that the repo
  does not ship; `deploy/verify.sh` tells the operator to run
  `hermes kanban init` (or recreate the container) when `kanban.db` is
  missing, matching the fact that the installer no longer initialises
  Kanban; and the `DOCKER_CMD=` line was dropped from the T7 whitelist in
  `tests/test_install_bind_mount_skill_soul.py`.

### Changelog housekeeping

- **Previous entry's tail closed its own gap** (`665c8ea`): the #62
  (supplement) / #63 / #64 / #65 entries plus the upstream-behaviour note,
  and two comment corrections (`design.md` points the `harvest_status`
  comment at `mw/ledger.py::_STATE_TRANSITIONS`; `mw/pipeline.py` notes
  that the reaper does not yet book the resume state reset).
- **#55 carry-over line qualified** (this entry): the tail of the previous
  entry still described #55 as "carry-over, audit D-5..D-8"; D-5, D-6, D-7
  and D-8 have since landed in `335fe9a` and `f64d117` (see above), so the
  line now says so instead of implying the whole item is still open.

### Verification

`docs/REVIEW-BATCH-1910.md` (static review of the batch, 7 commits) and
`docs/REVIEW-H1-RECHECK.md` (re-review of the H-1 rework) both PASS.
`docs/TEST-BATCH-1910.md` (runtime retest, 8 commits) PASS with a
conditional acceptance — the failures it lists are pre-existing environment
issues, not introduced by this range. `docs/TEST-INVENTORY-1910.md`
inventories the 54-case test baseline. `ui/tests/test_chatlinks.mjs`
47/47, `node --test ui/tests/*.mjs` 4 suites green, and
`tools/i18n_docs_sync.py --strict` F1/F3' OK.

## Unreleased — Issues #62(supplement) / #63 / #64 / #65 (2026-10-19)

Range: `1dc17fd..68910d1` on `main` (lineage `1dc17fd → e28b032 → 68910d1`).
The `adc4de4` #62 fix in the previous changelog entry covered TOCTOU and
BrokenPipe, but left the macOS-specific short-write vulnerability (no internal
buffer when `wbufsize=0`); #64 is the same root cause hitting the
`_proxy_stream` path. #63 is an upstream Hermes behavior: SSE disconnections
trigger interrupts that halt the agent turn; no repo fix required. #65 was a
full blind-spot for WAITING cards — they never got harvested at all.

### Fixed

- **#62 (supplement) macOS short-write remnant & #64 same root cause in `_proxy_stream`**
  (`e28b032`). The `adc4de4` fix for `ERR_CONTENT_LENGTH_MISMATCH` guarded
  against TOCTOU and BrokenPipe, but on macOS (and any system where the
  underlying `SocketIO` reports `wbufsize=0`) a bare `wfile.write(bytes)` can
  silently drop bytes when the write call returns a count smaller than the
  buffer length. Seven call sites in `console.py` and two in `console_files.py`
  now use `_write_all()` which loops around `wfile.write()` until the whole
  buffer has been accepted (8 replacements in total, four `A-2` sites in
  `_stream_events`, two `A-3` sites in `_proxy_stream`, two `A-4` sites in
  `_pass_through`). The same fix automatically covers the `_proxy_stream` path
  that triggered #64 (`console.py:3100`), so #64 has no independent commit.
- **#65 WAITING cards were never harvested** (`68910d1`). The reaper only
  scanned PENDING/ERROR/BLOCKED, leaving WAITING cards (created by main
  `pause` or handoff) permanently invisible. Three simultaneous fixes:
  1. **C-1 resume actor white‑list** (`actor` in workflow steps can now be
     `resume`; `resume_task` had already been calling `update_worker_state`
     with `actor="resume"` but that actor was missing from the white‑list,
     raising PermissionError in step 1 of the resume flow);
  2. **C-2 resume_task idempotent rollback** + anti‑deadlock: if a card is
     already PENDING it skips the migration (PENDING→PENDING is illegal
     in `_STATE_TRANSITIONS`) and still continues to step 2 (slot re‑claim),
     so that `pause→resume` cannot deadlock on a state ValueError;
  3. **C-3 M3 waiting‑timeout sweep** (`mw/reaper.py:431–441`) queries
     `harvest_status='WAITING'` when `MW_REAPER_LATE_SETTLE` is true (default)
     and the run has no current card; the same `finish_as` logic as PENDING
     applies, delivering a verdict of `late_settled` with outcome based on
     TODO.md state. This closes the full blind‑spot.

### Upstream behavior note (#63)

> Superseded 2026-10-20 — see the Issue #63 entry at the top of this file
> (commit `e331eb0`): the repo now owns a fix surface for the dominant case.
> The text below is kept unmodified as a point-in-time record of what was
> believed when it was written.

- **SSE disconnections cause Hermes agent interrupts** — this is an upstream
  Hermes‑agent‑specific behavior: when the event‑stream transport is broken,
  the agent receives an interrupt signal and stops its turn (the server side
  of the SSE connection can't send more events in that session). The repo
  contains no fix surface; see the analysis at `docs/ANALYSIS-61-65.md` L70/L162.

### Verification

`docs/REVIEW-61-65.md` verdict PASS (0 P0/P1). `docs/TEST-61-65.md` (170 real
machine): 13 new automated checks pass, including the 12 tests introduced by
`e28b032` and `68910d1`; GET / 200×zero‑trunc + 304 20/20 + concurrency 50/50,
sha256 sum‑check passes; proxy‑direct‑write byte equality passes; pytest failure
set identical to the `1dc17fd` baseline (zero new).

---

## Unreleased — Issues #60/#61/#62 + stamp deployment-chain fix (2026-10-18)

Range: `9fc330f..679108f` on `main` (lineage `9fc330f → 9e0e651 → ca9323a →
adc4de4 → 679108f`, no external commits).

### Fixed

- **#60 Settings page validated `hermes_webui_url` as an integer**
  (`9e0e651`). Regression introduced by `ec87b09` (2026-10-14 i18n rework),
  which dropped the `key.endsWith('_seconds')` guard from `validateSeconds`,
  making every non-bool field integer-validated — URLs/paths became `NaN`
  → invalid → save disabled. Restored as `validateField(key, raw)` with
  per-type dispatch: `*_seconds` keeps integer ≥ 1; `hermes_webui_url`
  allows empty (= hides the top-bar entry) and otherwise requires an
  `http(s)://` prefix, matching backend `mw/console.py::_clean_webui_url`;
  other text fields skip numeric validation. New locale key
  `settings.invalid_webui_url` (zh-cn + en); UI bundle rebuilt in the same
  commit per the b9bfb66 convention.
- **#61 reaper sqlite handle leak** (`ca9323a`, plus review sweep in
  `adc4de4`): the `_send_to_main` success path was the only one of seven
  `Ledger(db_path)` sites in `reaper.py` without `try/finally` — an inline
  `Ledger(db_path).confirm_delivered(t)` leaked one sqlite fd per delivery
  until EMFILE killed the long-running reaper. `adc4de4` closes the same
  class of leaks in `console.py` (8 sites incl. the hottest one: the SSE
  `_stream_events` loop opening a fresh Ledger every 2 s, plus
  `api_dispatch`/`api_resume` inline construction).
- **#62 Console occasionally unopenable (`ERR_CONTENT_LENGTH_MISMATCH`)**
  (`adc4de4`): `do_GET \"/\"` read each candidate `index.html` twice — once
  in `_passes` for the md5 check, once again for the body — so a concurrent
  rebuild could swap the file between reads and desynchronise
  `Content-Length` from the bytes on the wire; and a bare `wfile.write`
  bubbling `BrokenPipeError` on early client disconnect stacked a 500 onto
  the half-sent 200 response. `_passes` is now `_read_if_pass`, reading the
  file once and serving the same bytes it hashed, and both write paths
  catch `BrokenPipe`/`ConnectionReset`/`OSError` → `close_connection`.
- **Deployment chain: stale `ui_dist/.stamp.json` silently served the
  fallback page** (`679108f`): `install.sh` §3 copied the new
  `index.html` into `mw/ui_dist` and `data/share_workspace/ui_dist` but
  never rewrote `.stamp.json`; since `_ui_stamp()` prefers the
  share_workspace stamp and `_read_if_pass` validates every candidate
  against it, a stale stamp rejected both fresh bundles and the console
  fell back to the 27 KB inline page while `install.sh` exited 0. §3 now
  calls `_write_ui_stamp()` after each `cp` (both sides, four fields:
  `commit_short`/`build_md5`/`build_size`/`installed_at`), BSD/GNU
  compatible (`md5 -r`/`md5sum`, `stat -f %z`/`stat -c %s`/`wc -c`) and
  non-fatal on failure.

### Verification

`docs/REVIEW60-62.md` verdict PASS (0 P0/P1). `docs/TEST60-62.md` (170
test machine): #60 four browser cases pass; #61 reaper fd-count flat over
5.5 min sampling; #62 220 iterations (110×200 + 110×304) + 80 concurrent —
body always equals Content-Length; pytest failure set identical to the
clean-tree baseline (zero new). `docs/TEST-STAMP.md` PASS: both stamps
byte-identical to `index.html` (`3c7f3e4e`/642441), corrupted-stamp
idempotent repair, ETag/body md5 reconciliation 6/6.

## Unreleased — Issue #53 macOS compatibility: directory-only bind mounts + recreate via stop/rm (2026-10-18)

Range: `9050dda..6f59c63` on `main`. Two root causes made the s4d-fix2
mount set unbootable on macOS:

- Apple `container` requires every bind-mount **source to be a directory**
  (`Sources/Services/ContainerAPIService/Client/Parser.swift`,
  `guard isDirectory` → `path '...' is not a directory`); the
  `docker-for-apple-container` shim passes this through verbatim, so the
  five file-level `:ro` mounts (SKILL×4 + SOUL) all failed there.
- `compose --force-recreate` is not in the shim's supported subcommand set.

### Changed

- **`deploy/main.compose.yaml`** (`6f59c63`): mounts are directory-only
  now — `./deploy` mounts whole at `/opt/mwroot/deploy:ro`; the four SKILL
  files stage into host-generated `deploy/.runtime-skills/<sk>/` (per-skill
  directory `:ro`, container paths unchanged); SOUL stages into
  `deploy/.runtime-soul/` mounted at `/opt/soul-src:ro`.
- **`deploy/install.sh` §6**: full restaging of `.runtime-{skills,soul}` on
  every run (LANG carried by content); the §8 language-sentinel `sed` block
  is removed entirely (skills land under their final names directly);
  recreate is now stop+rm-if-exists before `compose up` (shim-compatible).
- **`deploy/main_entry.sh`**: publishes the SOUL via idempotent
  `ln -sfn /opt/soul-src/SOUL.md /opt/data/SOUL.md` (with a guard that
  unlinks a stale regular file from pre-m1-impl installs).
- **`DEPLOY.md`**: §3 re-deploy blurb now points at `./deploy/install.sh`
  instead of a bare `docker compose up -d` (REVIEWMAC N-d — bare `up`
  neither generates `.runtime-*` staging nor applies the new mount set).

### Verification

`docs/REVIEWMAC.md` verdict PASS; `docs/TESTMAC.md`: Linux 6/6 + macOS
static 4/4, pytest 453 with the failure set identical to the clean-tree
baseline (zero new). Review observations N-a/N-b/N-c tracked as Gitea #59.

## Unreleased — Issue #53 rework: install.sh slimmed + watchdog bootstrap (2026-10-18)

Range: `fff2443..ce34026` on `main` (lineage `fff2443 → f908906 → ba05c21 →
e69d5b4 → ce34026`). This is the user-requested rework of #53 on top of the
batch above.

### Changed

- **#53 rework: `deploy/install.sh` slimmed 532 → 238 lines** (`f908906`).
  Ops-script segments removed with per-segment accounting in the commit
  message: `hash_of` generalisation, the container-CLI three-tier probe,
  daemon-reachability probe, UI md5/size/stamp/provenance comparisons, the
  §8.5 in-container code hash check, the 60s readiness loop, `kanban init`
  exec, the embedded watchdog pip step, and the toolgroup bundle-count
  gate. What remains is the minimal run set: image check/pull, LANG
  sentinel, bind-source pre-staging, `compose up`, and one-line failure
  reporting pointing at DEPLOY.md. The CLI abstraction was retired in
  favour of the docker-for-apple `container` shim providing `docker`
  directly (DEPLOY.md §0 rewritten to match); `grep -c` for the old
  abstraction variable in `install.sh` is 0, comments included.
- **BSD/macOS portability** (`ba05c21`): GNU-only in-place `sed -i` replaced
  by sed-to-temp + `mv`, `mktemp -t` templates replaced by `$TMPDIR`
  forms, cleanup consolidated into a single EXIT trap. Closes the boundary
  carried over as Gitea #56.

### Fixed

- **Watchdog dependency bootstrap moved into `deploy/main_entry.sh`**
  (`e69d5b4`, then `ce34026`): install no longer pip-installs into the
  image at all. At container start the entry probes for `watchdog`; if
  missing it installs with a uv → pip → stdlib-urllib (pip-wheel
  fetch/unpack) three-tier bootstrap into `/opt/data/mw-deps` — a
  bind-mounted, uid-writable, recreate-persistent volume — and prepends it
  to `PYTHONPATH`. This fixes the 170-test P1 where the root-owned venv
  made every fresh deploy fall back permanently. Any install failure
  warns once and the service still starts on the 15s polling fallback.
  Verified 5/5 in-container scenarios including recreate short-circuit
  and offline degradation.

### Deployment note

Unchanged from the batch above: upgrades MUST run `./deploy/install.sh`
(see DEPLOY.md §5).

## Unreleased — Issues #51/#52/#53 batch (2026-10-17)

Range: `31a96bc..HEAD` on `main` (fast-forward from the `s3b-fix` branch;
lineage `31a96bc → b062736 → 4f929ac → 024153f → 3e41ff9 → 43bff42 →
b2c7579 → 46deab9`).

### Added

- **#51 Worker avatars are now files, not base64** (`b062736`,
  `024153f`, `3e41ff9`). Uploaded avatars are decoded server-side and written
  to `mw_data/avatars/` as `<worker>-<8hex>.<ext>`; `registry.json` and every
  JSON API response carry only the bare filename, decoupling `GET
  /api/workers` payload size from avatar count. New endpoint
  `GET /api/workers/<name>/avatar` (routed ahead of the worker-detail
  fallback) serves the image bytes. Writes are guarded twice: a strict
  filename whitelist regex at write time (rejects `../`, absolute paths,
  subpaths) plus `realpath` prefix containment at read time. Magic-number
  sniffing validates image type (WebP requires the `WEBP` tag at offset
  8:12, so polyglot WAV/AVI payloads are rejected). A startup migration
  converts legacy base64 entries idempotently.
- `tests/test_issue51_avatar_file.py` — 14 pytest cases + standalone direct
  run covering AC-51-01..16, including 6 path-escape attack forms with zero
  escapes observed.

### Changed

- **#52 Workflow step `description` limit raised 100 → 500** (`b062736`).
  Backend schema, WorkflowsView.jsx (3 sites), design.md and both locale
  files updated in sync; UI bundle rebuilt in the same commit.
- **#53 `deploy/install.sh` restructured** (`4f929ac`, `43bff42`, `b2c7579`).
  A `DOCKER_CMD` abstraction with three-tier probe (env > docker > container,
  applied at 28 call sites) makes the script portable to macOS `container`.
  SOUL/SKILL/stamp/UI-dist deployment moved from post-start `docker cp` /
  `docker exec chown` to host-side writes into the bind-mount source before
  start; the compose file gained five file-level `:ro` bind mounts so the
  host no longer writes into in-container chowned directories. Failure paths
  compressed to a hash comparison plus a one-line pointer to DEPLOY.md.
  Cross-platform helpers (`hash_of`, `stat -f` fallback, POSIX `sed`) keep
  BSD/macOS compatibility.
- **#53 upgrade-path regression fix (BUG-53-A)** (`43bff42`, then `b2c7579`):
  container chown of bind-mounted parent dirs broke host-side `cp` during
  upgrades. Final fix is the bind-mount design above (root cause removed);
  `cp_into()` (unlink-then-write via parent-directory `w+x`) remains as
  defense. `tests/test_install_bind_mount_skill_soul.py` adds 9 assertions.
- **Docs sync D-1..D-4** (`46deab9`): design.md §11.7/§11.5 now document the
  avatar endpoint and schema semantics; DEPLOY.md corrected on the
  `--preserve-soul` no-op, macOS `container` + `DOCKER_CMD` manual, and a
  single rebuild-based upgrade story in §5.

### Fixed (review/fix rounds folded into this range)

- R-1 (High): avatar filename write-side whitelist + realpath double
  containment (`024153f`), hardened against `.`/`..` (`3e41ff9`).
- R-2/R-3/R-6 (Medium): strict WebP magic, 128-char filename cap enforced,
  `hash_of` generalised with BSD `shasum` fallback (`024153f`).
- N-1 (High): `hash_of` stdin (`-`) branch so the §8.5 hash pipeline tail no
  longer treats a sha256 digest as a filename under `set -e` (`3e41ff9`).

### Deployment note

This batch changes `deploy/main.compose.yaml`. Upgrades MUST run
`./deploy/install.sh` — a container restart alone leaves the old mount set
in place and will fail. See `DEPLOY.md` §5.

Carry-over items tracked as Gitea issues: #55 (docs wording, audit D-5..D-8
— D-5/D-6/D-7/D-8 have since landed; see the batch A/B/C + H-1 entry above)
and #56 (macOS BSD `sed -i` smoke test).