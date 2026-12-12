#!/usr/bin/env node
// web控制台多并行回归 3-bug 修复 — Bug#3 守护: 收件箱槽位可见性 (FIX-3 / s2-fix)
//
// 根因 (docs/bugfix/CONSOLE-BUGFIX-PLAN.md §3): 引擎按生效 N=3 判定正确,
// 但用户想设 N=2 因 bug#1 存不进去 + 收件箱全程不显示 N/槽位占用
// (schedule.py:1081-1084 已供 slots_used/slots_max, ui/src/views/*.jsx 零消费),
// 用户无法自解释「为什么第三个任务进了倒计时队列」。
//
// 修复面: 仅前端可见性 — ScheduleView 顶栏常驻槽位 chip + busy_hint_parallel_limit
// 数字化 ({used}/{max} 插值), 引擎/schedule.py 零改动。
//
// 覆盖 (先红后绿, 变异反证锚 MV 标注):
//   R1  ScheduleView 顶栏渲染段含 slots chip (消费 state.slots_used/slots_max)。
//       MV-R1-A: 删 chip → 红。
//   R2  busy_hint_parallel_limit 调用传 {used, max} 插值参数。
//       MV-R2-A: 还原无参调用 → 红。
//   R3  i18n parity: schedule.slots_chip 双语齐备非空; busy_hint_parallel_limit
//       两语均含 {used}/{max} 插值; test_issue58_tokens 键数锚断言形态完好
//       (锚值随链演进, PLUGIN-ARCH s2 起 922 — 本卡只验形态不钉死值)。
//       MV-R3-A: 只改单语 locale → 红。
//   R4  引擎零改动自证: schedule.py slots_used/slots_max 供数字面在位。
//   R5  chip 语义: used≥max 时 warn 色, 否则 dim 色 (满槽警示 vs 正常弱化)。
//
// 风格: 沿用仓库 ui/tests/*.mjs — 源码抽取 + 断言, 不起浏览器。
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const read = (f) => readFileSync(path.join(here, f), 'utf8')
const sv = read('../src/views/ScheduleView.jsx')
const zh = JSON.parse(read('../src/i18n/locales/zh-cn.json'))
const en = JSON.parse(read('../src/i18n/locales/en.json'))
const schedPy = readFileSync(path.join(here, '../../mw/schedule.py'), 'utf8')

const tests = []
const test = (name, fn) => tests.push({ name, fn })
const assert = (cond, msg) => { if (!cond) throw new Error(msg) }

// ── R1: ScheduleView 顶栏 slots chip ────────────────────────────────
test('R1 ScheduleView 顶栏含 slots chip, 消费 state.slots_used/slots_max (MV-R1-A)', () => {
  // chip 必须在顶栏区域 (busy_hint 附近), 消费 scheduleState 的 slots 键
  assert(/slots_used/.test(sv) && /slots_max/.test(sv),
    'ScheduleView 未消费 state.slots_used / state.slots_max — chip 数据源缺失')
  // chip 渲染: 必须有 slots_chip i18n 键消费 + used/max 插值
  assert(/schedule\.slots_chip/.test(sv),
    'ScheduleView 未消费 schedule.slots_chip 词条 — chip 文案缺失')
  // chip 区域必须在顶栏 card 内 (busy_hint 同一 flex 容器)
  const topBarAt = sv.indexOf('auto_execute')
  assert(topBarAt >= 0, '顶栏 auto_execute 开关未找到')
  // 顶栏 card 区段: 从 auto_execute 到 busyReason 渲染结束 (chip 在两者之间)
  const busyAt = sv.indexOf('busyReason &&')
  assert(busyAt > 0, 'busyReason 渲染段未找到')
  const topBarSection = sv.slice(topBarAt, busyAt)
  assert(/slots_chip/.test(topBarSection),
    'slots chip 必须渲染在顶栏区域 (auto_execute 开关与 busyReason 之间), 不是埋在别处')
})

// ── R2: busy_hint_parallel_limit 传插值参数 ─────────────────────────
test('R2 busy_hint_parallel_limit 调用传 {used, max} 插值参数 (MV-R2-A)', () => {
  // 调用形态: t('schedule.busy_hint_parallel_limit', { used: ..., max: ... })
  const m = sv.match(/t\('schedule\.busy_hint_parallel_limit',\s*\{([^}]+)\}\)/)
  assert(m, 'busy_hint_parallel_limit 调用未传插值参数 — 必须传 {used, max}')
  const args = m[1]
  assert(/used/.test(args), '插值参数必须含 used')
  assert(/max/.test(args), '插值参数必须含 max')
  // 参数来源必须是 state?.slots_used / state?.slots_max (同源快照)
  assert(/state\?\.slots_used/.test(args) || /state\.slots_used/.test(args),
    'used 必须取自 state?.slots_used (与 chip 同源)')
  assert(/state\?\.slots_max/.test(args) || /state\.slots_max/.test(args),
    'max 必须取自 state?.slots_max (与 chip 同源)')
})

// ── R3: i18n parity ─────────────────────────────────────────────────
test('R3 i18n: slots_chip 双语齐备非空 + busy_hint_parallel_limit 含 {used}/{max} (MV-R3-A)', () => {
  for (const [tag, loc] of [['zh-cn', zh], ['en', en]]) {
    const chip = loc.schedule?.slots_chip
    assert(typeof chip === 'string' && chip.length > 0,
      `${tag} 缺 schedule.slots_chip 或值为空`)
    // chip 模板必须含 {used} 和 {max} 占位符 (i18next 单花括号约定)
    assert(chip.includes('{used}') && chip.includes('{max}'),
      `${tag} schedule.slots_chip 必须含 {used} 和 {max} 占位符, 实际: ${chip}`)
    const hint = loc.schedule?.busy_hint_parallel_limit
    assert(typeof hint === 'string' && hint.length > 0,
      `${tag} 缺 schedule.busy_hint_parallel_limit`)
    assert(hint.includes('{used}') && hint.includes('{max}'),
      `${tag} busy_hint_parallel_limit 必须含 {used}/{max} 插值, 实际: ${hint}`)
    // 不得用双花括号 (仓约定单花括号, test_issue58 E2 fix)
    assert(!chip.includes('{{') && !hint.includes('{{'),
      `${tag} 词条不得用 {{var}} 双花括号`)
  }
  // test_issue58_tokens 键数锚必须与实交一致 (PLUGIN-ARCH s2: 931 → 922,
  // 删 9 notify 键; 本卡只验 slots_chip 词条在位, 锚值以 tokens 测试自述为准)
  const tokensTest = read('./test_issue58_tokens.mjs')
  assert(/fe\.size === \d+ && fz\.size === \d+/.test(tokensTest),
    'test_issue58_tokens 键数锚断言形态破损')
})

// ── R4: 引擎零改动自证 ──────────────────────────────────────────────
test('R4 引擎零改动: schedule.py slots_used/slots_max 供数字面在位', () => {
  assert(/"slots_used": used/.test(schedPy),
    'schedule.py slots_used 供数缺失 (后端契约被误改?)')
  assert(/"slots_max": n/.test(schedPy),
    'schedule.py slots_max 供数缺失')
  assert(/def slots_used\(self\)/.test(schedPy),
    'schedule.py slots_used() 方法缺失')
})

// ── R5: chip 语义 — used≥max warn, 否则 dim ─────────────────────────
test('R5 chip 语义: used≥max 时 warn 色, 否则 dim 色', () => {
  // chip 渲染区必须有 warn/dim 色分派 (used >= max 条件)
  const chipAt = sv.indexOf('slots_chip')
  assert(chipAt >= 0, 'slots_chip 消费点未找到')
  const chipSection = sv.slice(Math.max(0, chipAt - 300), chipAt + 300)
  // 必须有色类分派: warn (满槽警示) vs dim (正常弱化)
  assert(/text-warn|text-bad/.test(chipSection) && /text-dim/.test(chipSection),
    'chip 必须有 warn/dim 色分派 (满槽警示 vs 正常弱化)')
  // 分派条件必须含 used/max 比较
  assert(/slots_used.*>=.*slots_max|slots_max.*<=.*slots_used/.test(chipSection),
    'chip 色分派条件必须含 used>=max 比较')
})

// ── runner ─────────────────────────────────────────────────────────
let failed = 0
for (const t of tests) {
  try { await t.fn(); console.log(`  PASS ${t.name}`) }
  catch (e) { failed++; console.error(`  FAIL ${t.name}\n    ${e.message}`) }
}
console.log(failed ? `\n${failed}/${tests.length} FAILED` : `\nALL ${tests.length} PASSED`)
process.exit(failed ? 1 : 0)
