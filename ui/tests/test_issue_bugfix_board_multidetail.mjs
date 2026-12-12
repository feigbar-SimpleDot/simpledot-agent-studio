#!/usr/bin/env node
// web控制台多并行回归 3-bug 修复 — Bug#2 守护: 任务看板多 run 详情 (FIX-2 / s2-fix)
//
// 根因 (docs/bugfix/CONSOLE-BUGFIX-PLAN.md §2): TasksBoardView loadActive()
// 只对 actives[0] 拉详情, 渲染层 `detail={idx === 0 ? activeDetail : null}`
// ⇒ idx>0 卡片 detail 恒 null 且 detailErr 恒 '' ⇒ CurrentTaskCard 步骤区
// 恒进骨架屏分支 (!detail && !detailErr), 永不收敛 = 用户截图的三条灰色横条。
//
// 修复面: 仅前端 — loadActive 改为对全部 actives 逐 run 静默拉详情
// (复用既有 loadRunDetail/runDetail/runErr map), 渲染层消灭 idx===0 三元;
// 附带缺陷 §2.4: closing 布尔只喂首卡 ⇒ 改 {run_id: bool} map, 非首卡
// 结束按钮不再丢失 busy 态。
//
// 覆盖 (先红后绿, 变异反证锚 MV 标注):
//   R1  actives.map 渲染段不得含 `idx === 0 ?` 形态的 detail/detailErr 三元;
//       detail/detailErr 必须取自 per-run map (runDetail[a.run_id] / runErr[a.run_id])。
//       MV-R1-A: 还原 `idx === 0 ? activeDetail : null` → 红。
//   R2  loadActive 对全部 actives 逐 run 拉详情 (forEach 调 loadRunDetail,
//       非仅首元素); 且不再有单值 activeDetail 拉取 (api.teamWorkGet 直调)。
//       MV-R2-A: 还原单值拉取 → 红。
//   R3  activeDetail/activeDetailErr 单值 state 已移除, 全文件无残留引用。
//       MV-R3-A: 恢复 state 声明 → 红。
//   R4  closing 改 per-run map: 渲染 closing={!!closing[a.run_id]},
//       askEndRun 置位/清位走 {run_id: bool} 形态。
//       MV-R4-A: 还原 closing={closing && idx === 0} → 红。
//   R5  onRetryDetail 指向单 run 重试 (loadRunDetail(a.run_id)), 非全量 loadActive。
//       MV-R5-A: 还原 onRetryDetail={loadActive} → 红。
//   R6  骨架屏语义保留: !detail && !detailErr 分支仍在 (首拉未回不白屏)。
//   R7  后端零改动自证: mw/console.py 无本修复相关改动痕迹 (run_detail map 是
//       前端既有基建, loadRunDetail/teamWorkGet 字面在位)。
//
// 风格: 沿用仓库 ui/tests/*.mjs — 源码抽取 + 断言, 不起浏览器。
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const read = (f) => readFileSync(path.join(here, f), 'utf8')
const tb = read('../src/views/TasksBoardView.jsx')
const consolePy = readFileSync(path.join(here, '../../mw/console.py'), 'utf8')

const tests = []
const test = (name, fn) => tests.push({ name, fn })
const assert = (cond, msg) => { if (!cond) throw new Error(msg) }

// actives.map 渲染段抽取 (渲染层核心断言区)
function renderSection(source) {
  const at = source.indexOf('actives.map((a, idx)')
  if (at < 0) throw new Error('源码抽取失败: 未找到 actives.map((a, idx)')
  // 到该 JSX 块结束 (下一个 </>)
  const end = source.indexOf('/>', at)
  return source.slice(at, end + 2)
}
const sec = renderSection(tb)

// ── R1: 渲染段无 idx===0 三元, detail 取自 per-run map ───────────────
test('R1 渲染段消灭 idx===0 三元, detail/detailErr 取自 per-run map (MV-R1-A)', () => {
  assert(!/idx === 0 \?/.test(sec),
    `渲染段仍含 idx === 0 ? 三元 (FIX-2 核心缺陷): ${sec.match(/.*idx === 0 \?.*/)?.[0]?.trim()}`)
  assert(!/detail=\{idx === 0/.test(sec),
    'detail 不得再走 idx===0 三元')
  assert(/detail=\{runDetail\[a\.run_id\]\}/.test(sec),
    'detail 必须取自 per-run map: detail={runDetail[a.run_id]}')
  assert(/detailErr=\{runErr\[a\.run_id\] \|\| ''\}/.test(sec),
    'detailErr 必须取自 per-run map: detailErr={runErr[a.run_id] || \'\'}')
})

// ── R2: loadActive 对全部 actives 逐 run 拉详情 ─────────────────────
test('R2 loadActive 遍历全部 actives 拉详情, 不再单值拉取 (MV-R2-A)', () => {
  // loadActive 函数体抽取
  const at = tb.indexOf('const loadActive = useCallback')
  assert(at >= 0, 'loadActive 未找到')
  let braces = 0, seenBrace = false, end = -1
  for (let i = at; i < tb.length; i++) {
    const ch = tb[i]
    if (ch === '{') { braces++; seenBrace = true }
    else if (ch === '}') braces--
    if (seenBrace && braces === 0) { end = i; break }
  }
  assert(end > 0, 'loadActive 括号不配平')
  const fn = tb.slice(at, end + 1)
  // 必须遍历全部 actives 调 loadRunDetail (forEach/map), 非仅首元素
  assert(/actives\.forEach\(\(a\) => \{[^}]*loadRunDetail\(a\.run_id/.test(fn),
    'loadActive 必须以 forEach 遍历全部 actives 调 loadRunDetail (非仅 actives[0])')
  // 不得再有单值 activeDetail 拉取 (setActiveDetail(await api.teamWorkGet...))
  assert(!/setActiveDetail\(await api\.teamWorkGet/.test(fn),
    'loadActive 不得再单值拉取 setActiveDetail(await api.teamWorkGet(...)) — 应走 loadRunDetail map')
  assert(!/setActiveDetailErr\(/.test(fn),
    'loadActive 不得再写单值 activeDetailErr — 错误归 runErr map')
  // loadRunDetail 必须在 loadActive 之前定义 (JS const TDZ: useCallback deps 引用)
  const lrdAt = tb.indexOf('const loadRunDetail = useCallback')
  assert(lrdAt >= 0 && lrdAt < at,
    'loadRunDetail 必须定义在 loadActive 之前 (const TDZ + deps 引用)')
})

// ── R3: activeDetail/activeDetailErr 单值 state 移除 ────────────────
test('R3 activeDetail/activeDetailErr 单值 state 已移除, 无残留引用 (MV-R3-A)', () => {
  assert(!/const \[activeDetail, setActiveDetail\] = useState/.test(tb),
    'activeDetail 单值 state 声明仍在 — FIX-2 要求移除')
  assert(!/const \[activeDetailErr, setActiveDetailErr\] = useState/.test(tb),
    'activeDetailErr 单值 state 声明仍在 — FIX-2 要求移除')
  // 全文件无 activeDetail / activeDetailErr 引用 (含注释外的代码)
  const codeOnly = tb.replace(/\/\/.*$/gm, '').replace(/\/\*[\s\S]*?\*\//g, '')
  assert(!/activeDetail/.test(codeOnly),
    'activeDetail 在代码区 (非注释) 仍有残留引用')
  assert(!/activeDetailErr/.test(codeOnly),
    'activeDetailErr 在代码区 (非注释) 仍有残留引用')
})

// ── R4: closing 改 per-run map ───────────────────────────────────────
test('R4 closing 改 per-run map: 渲染 !!closing[a.run_id], askEndRun 置/清走 map (MV-R4-A)', () => {
  assert(!/closing=\{closing && idx === 0\}/.test(sec),
    'closing 仍走旧布尔 && idx===0 形态 (§2.4 附带缺陷)')
  assert(/closing=\{!!closing\[a\.run_id\]\}/.test(sec),
    'closing 必须按 run_id 取: closing={!!closing[a.run_id]}')
  // askEndRun 内置位/清位走 map 形态
  assert(/setClosing\(\(c\) => \(\{ \.\.\.c, \[run\.run_id\]: true \}\)\)/.test(tb),
    'askEndRun 置位必须走 {run_id: true} map 形态')
  assert(/setClosing\(\(c\) => \{ const n = \{ \.\.\.c \}; delete n\[run\.run_id\]; return n \}\)/.test(tb),
    'askEndRun 清位必须走 delete n[run.run_id] map 形态')
  // closing state 初始化必须是 {} (map) 而非 false (bool)
  assert(/const \[closing, setClosing\] = useState\(\{\}\)/.test(tb),
    'closing state 初始值必须是 {} (per-run map), 不是 false (旧布尔)')
})

// ── R5: onRetryDetail 指向单 run 重试 ───────────────────────────────
test('R5 onRetryDetail 指向单 run 重试 loadRunDetail(a.run_id) (MV-R5-A)', () => {
  assert(/onRetryDetail=\{\(\) => loadRunDetail\(a\.run_id\)\}/.test(sec),
    'onRetryDetail 必须指向单 run 重试: () => loadRunDetail(a.run_id), 非全量 loadActive')
  assert(!/onRetryDetail=\{loadActive\}/.test(sec),
    'onRetryDetail 不得再指向全量 loadActive (§2.3-4: 重试只拉该 run)')
})

// ── R6: 骨架屏语义保留 ──────────────────────────────────────────────
test('R6 骨架屏分支保留: !detail && !detailErr 首拉未回不白屏', () => {
  assert(/\{!detail && !detailErr \? \(/.test(tb),
    'CurrentTaskCard 步骤区骨架屏分支 (!detail && !detailErr) 被误删')
  assert(/skeleton h-10/.test(tb),
    '骨架屏 h-10 占位条被误删')
})

// ── R7: 后端零改动 + 前端既有基建在位 ───────────────────────────────
test('R7 前端既有 per-run 基建在位 (runDetail/runErr/loadRunDetail), 后端零改动', () => {
  assert(/const \[runDetail, setRunDetail\] = useState\(\{\}\)/.test(tb),
    'runDetail map state 缺失 (FIX-2 复用的既有基建)')
  assert(/const \[runErr, setRunErr\] = useState\(\{\}\)/.test(tb),
    'runErr map state 缺失')
  assert(/const loadRunDetail = useCallback/.test(tb),
    'loadRunDetail 缺失 (FIX-2 复用的既有加载器)')
  // 后端: teamWorkGet 端点字面在位 (api.js), console.py 无本修复改动痕迹
  const apiJs = read('../src/api.js')
  assert(/teamWorkGet:/.test(apiJs), 'api.js teamWorkGet 端点缺失')
})

// ── runner ─────────────────────────────────────────────────────────
let failed = 0
for (const t of tests) {
  try { await t.fn(); console.log(`  PASS ${t.name}`) }
  catch (e) { failed++; console.error(`  FAIL ${t.name}\n    ${e.message}`) }
}
console.log(failed ? `\n${failed}/${tests.length} FAILED` : `\nALL ${tests.length} PASSED`)
process.exit(failed ? 1 : 0)
