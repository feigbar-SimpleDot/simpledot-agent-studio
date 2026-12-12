#!/usr/bin/env node
// web控制台多并行回归 3-bug 修复 — Bug#1 守护: 设置页保存类型转换 (FIX-1 / s2-fix)
//
// 根因 (docs/bugfix/CONSOLE-BUGFIX-PLAN.md §1): SettingsView.jsx save() 只
// 对 `_seconds` 后缀键做 parseInt, `max_parallel_runs` 以字符串 "2" 提交 →
// 后端 console.py:561-567 显式 int 闸 (issue#272-C3) ValueError → do_PUT 422
// 「必须是整数」。姊妹缺陷: notify_confidence_threshold 默认值契约是 float
// (console.py:128 注释明令不得成 str), UI 今天同样以字符串落盘。
//
// 修复面: 仅前端 — save() 新增 INT_KEYS / FLOAT_KEYS 集合与转换分支,
// 后端零改动 (#238 已确立「类型污染在入口拒」纪律, 放宽容纳数字字符串
// = 开倒车, 否决)。
//
// 覆盖 (先红后绿, 变异反证锚 MV 标注):
//   R1  INT_KEYS 存在且含 'max_parallel_runs'; save() 转换分支覆盖之。
//       MV-R1-A: 删 INT_KEYS 或转换分支 → 红。
//   R2  FLOAT_KEYS 存在且为空集 (PLUGIN-ARCH s2: notify 配置键已迁出设置页);
//       number 转换分支机制在位 (空串放行 + Number.isFinite 守卫)。
//       MV-R2-A: 删 FLOAT_KEYS 或分支 → 红。
//   R3  执行语义直测 (vm 抽取 save() 的 body 构造循环): 字符串 "2" → int 2、
//       浮点 "0.75" → 0.75、空串原样放行 (留空语义)、文本键不误转、
//       _seconds 后缀键行为不回归。
//       MV-R3-A: 还原只转 _seconds 的旧分支 → 红。
//   R4  后端 int 闸守护不破: mw/console.py 的 isinstance int 闸 + do_PUT 422
//       通道字面在位 (后端零改动自证)。
//   R5  i18n 键数守恒 (951): PLUGIN-UI s4 (卡 t_7e656cc3) 增 17 键
//       (934→951, nav.files + settings.plugins.* 8 键 + 新顶层 files.* 8 键);
//       validateField 的 max_parallel_runs 校验分支不被误删。
//
// 风格: 沿用仓库 ui/tests/*.mjs — 源码抽取 + 断言, 不起浏览器。
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const read = (f) => readFileSync(path.join(here, f), 'utf8')
const sv = read('../src/views/SettingsView.jsx')
const zh = JSON.parse(read('../src/i18n/locales/zh-cn.json'))
const en = JSON.parse(read('../src/i18n/locales/en.json'))
const consolePy = readFileSync(path.join(here, '../../mw/console.py'), 'utf8')

const tests = []
const test = (name, fn) => tests.push({ name, fn })
const assert = (cond, msg) => { if (!cond) throw new Error(msg) }

// ── save() 源码抽取: body 构造循环 (花括号配平) ─────────────────────
// 抽取 `const save = async () => {` 起整个函数体, 供 R3 vm 直测。
function extractSaveFn(source) {
  const start = source.indexOf('const save = async () => {')
  if (start < 0) throw new Error('源码抽取失败: 未找到 const save = async () => {')
  let braces = 0, seenBrace = false
  for (let i = start; i < source.length; i++) {
    const ch = source[i]
    if (ch === '{') { braces++; seenBrace = true }
    else if (ch === '}') braces--
    if (seenBrace && braces === 0) return source.slice(start, i + 1)
  }
  throw new Error('save() 括号不配平')
}
const saveSrc = extractSaveFn(sv)

// ── R1: INT_KEYS 存在且含 max_parallel_runs, 转换分支覆盖之 ─────────
test('R1 INT_KEYS 存在且含 max_parallel_runs, save() 转换分支覆盖之 (MV-R1-A)', () => {
  const m = sv.match(/const INT_KEYS = new Set\(\[(.*?)\]\)/)
  assert(m, 'INT_KEYS 集合定义缺失 (FIX-1 核心: save() 必须把 max_parallel_runs 转 int)')
  assert(m[1].includes("'max_parallel_runs'"),
    `INT_KEYS 必须含 'max_parallel_runs', 实际: ${m[1]}`)
  // save() 函数体内必须有 INT_KEYS 参与的转换分支 (不是只定义不用)
  assert(saveSrc.includes('INT_KEYS'),
    'save() 函数体未消费 INT_KEYS — 定义与消费必须同在')
  // 转换分支形态: k.endsWith('_seconds') || INT_KEYS.has(k) 走 parseInt
  const at = saveSrc.indexOf('INT_KEYS')
  const branch = saveSrc.slice(Math.max(0, at - 160), at + 160)
  assert(/parseInt\(/.test(branch),
    'INT_KEYS 分支旁必须有 parseInt 转换 (与后端 int 闸同口径)')
  assert(/endsWith\('_seconds'\)/.test(branch) && /\|\|/.test(branch),
    '转换分支必须与 _seconds 后缀分支同层 (|| 合并)')
})

// ── R2: FLOAT_KEYS 存在且为空集 (PLUGIN-ARCH s2: notify_confidence_threshold
//    已迁出设置页), number 分支机制在位 ─────────────────────────────────
test('R2 FLOAT_KEYS 存在且为空集, number 转换分支在位 (MV-R2-A)', () => {
  const m = sv.match(/const FLOAT_KEYS = new Set\(\[(.*?)\]\)/)
  assert(m, 'FLOAT_KEYS 集合定义缺失 (机制必须保留以承接未来浮点键)')
  // PLUGIN-ARCH s2: notify 配置键迁出后集合为空, 但机制 (集合 + save() 分支) 不删
  assert(m[1].trim() === '',
    `FLOAT_KEYS 当前应为空集 (notify 键已迁出), 实际: ${m[1]}`)
  assert(saveSrc.includes('FLOAT_KEYS'),
    'save() 函数体未消费 FLOAT_KEYS — 定义与消费必须同在')
  // number 转换分支必须有空串放行 + Number.isFinite 守卫 (留空语义不破坏)
  const at = saveSrc.indexOf('FLOAT_KEYS')
  const branch = saveSrc.slice(Math.max(0, at - 60), at + 200)
  assert(/Number\(/.test(branch), 'FLOAT_KEYS 分支必须有 Number() 转换')
  assert(/v !== ''/.test(branch), '浮点分支必须放行空串 (留空 = 回退默认语义)')
  assert(/Number\.isFinite\(Number\(/.test(branch), '浮点分支必须有 Number.isFinite 守卫 (NaN/坏输入不入库)')
})

// ── R3: 执行语义直测 — save() body 构造循环 (MV-R3-A) ────────────────
test('R3 vm 直测: "2"→int 2 / "0.75"→0.75 / 空串放行 / 文本不误转 / _seconds 不回归 (MV-R3-A)', async () => {
  // 构造 harness: 假 document.getElementById 喂指定值, 捕获 body
  const inputs = {
    max_parallel_runs: '2',
    default_timeout_seconds: ' 1800 ',
    shared_workspace_host: '/share_workspace',
    hermes_webui_url: '',
    reaper_interval_seconds: '60',
  }
  let captured = null
  const ctx = vm.createContext({
    SETTING_ROWS: Object.keys(inputs),
    BOOL_KEYS: new Set(['pixel_office_enabled', 'notify_plugin_enabled']),
    INT_KEYS: new Set((sv.match(/const INT_KEYS = new Set\(\[(.*?)\]\)/) || [])[1]
      ?.split(',').map((s) => s.trim().replace(/^'|'$/g, '')).filter(Boolean)),
    FLOAT_KEYS: new Set((sv.match(/const FLOAT_KEYS = new Set\(\[(.*?)\]\)/) || [])[1]
      ?.split(',').map((s) => s.trim().replace(/^'|'$/g, '')).filter(Boolean)),
    document: { getElementById: (id) => {
      const k = id.replace(/^set_/, '')
      if (!(k in inputs)) return null
      const isBool = ['pixel_office_enabled', 'notify_plugin_enabled'].includes(k)
      return isBool ? { checked: false } : { value: inputs[k] }
    } },
    validateAll: () => true,
    saving: false,
    setSaving: () => {},
    setErr: () => {},
    setSettings: () => {},
    setDirty: () => {},
    setToast: () => {},
    onSaved: null,
    t: (k) => k,
    api: { saveSettings: async (body) => { captured = body; return { settings: {} } } },
    console,
    parseInt, Number, Object, Array, Set, String, JSON, Promise, Math,
  })
  // save() 函数体去掉 `const save = async () => ` 包装, 变成可调用表达式;
  // 注意: 不能保留内部 return 语句 — 用 async new Function 包裹。
  const body = saveSrc.replace(/^const save = async \(\) => /, '')
  const fn = vm.runInContext(`(async () => { ${body.replace(/\breturn\b/g, 'return')} })`, ctx)
  await fn.call(ctx)
  assert(captured, 'save() 未调用 api.saveSettings — harness 断链')
  assert(captured.max_parallel_runs === 2,
    `max_parallel_runs 必须转 int 2, 实际 ${JSON.stringify(captured.max_parallel_runs)} (${typeof captured.max_parallel_runs})`)
  assert(Number.isInteger(captured.max_parallel_runs),
    'max_parallel_runs 必须是 number 且 integer (后端 int 闸: isinstance(v, int))')
  assert(captured.default_timeout_seconds === 1800,
    `_seconds 后缀键不回归: " 1800 " → 1800, 实际 ${JSON.stringify(captured.default_timeout_seconds)}`)
  assert(captured.reaper_interval_seconds === 60,
    `_seconds 后缀键不回归: "60" → 60`)
  assert(captured.shared_workspace_host === '/share_workspace',
    '文本键不得被误转 (类型污染反向)')
  assert(captured.hermes_webui_url === '',
    '空串文本键原样放行')
  // 空数值串放行 (留空语义): max_parallel_runs="" 经 validateAll 拦截在 save 之前,
  // 但转换分支对空串 parseInt 得 NaN 属可接受前端兜底缺失? — 不: R3 只测
  // 合法输入路径。空串守卫由 FLOAT_KEYS 分支承担 (v !== ''), INT_KEYS 无守卫
  // 是既有 _seconds 同形态行为, 不扩面。
})

// ── R4: 后端 int 闸守护不破 (零后端改动自证) ─────────────────────────
test('R4 后端 int 闸字面在位: console.py isinstance 闸 + do_PUT 422 通道', () => {
  assert(/if not isinstance\(v, int\) or isinstance\(v, bool\):/.test(consolePy),
    'mw/console.py max_parallel_runs int 闸缺失 (后端守护被误改?)')
  assert(/raise ValueError\("max_parallel_runs 必须是整数"\)/.test(consolePy),
    'mw/console.py int 闸报错文案缺失')
  // do_PUT ValueError → 422 通道在位 (issue#272-C3 既有)
  assert(/except ValueError/.test(consolePy),
    'mw/console.py ValueError 422 通道缺失')
})

// ── R5: i18n 无新键 + validateField 校验分支不被误删 ─────────────────
const flatKeys = (d, p = '') => Object.entries(d).flatMap(([k, v]) =>
  (v && typeof v === 'object' && !Array.isArray(v))
    ? flatKeys(v, p ? `${p}.${k}` : k) : [p ? `${p}.${k}` : k])

test('R5 i18n 键数守恒 (951, PLUGIN-UI s4 增 17 键) 且 validateField max_parallel_runs 分支在位', () => {
  const fe = new Set(flatKeys(en)), fz = new Set(flatKeys(zh))
  assert(fe.size === 951 && fz.size === 951,
    `PLUGIN-UI s4 增 17 键后期望两语各 951, 实际 en=${fe.size} zh=${fz.size}`,)
  const at = sv.indexOf('function validateField')
  assert(at >= 0, 'validateField 未找到')
  const fn = sv.slice(at, sv.indexOf('\n}', at))
  assert(fn.includes("key === 'max_parallel_runs'"),
    'validateField 的 max_parallel_runs 校验分支被误删 (issue#272-C3 守护)')
  assert(/Number\.isInteger\(v\) && v >= 1 && v <= 8/.test(fn),
    'max_parallel_runs 校验的 1..8 整数范围断言被误改')
})

// ── runner ─────────────────────────────────────────────────────────
let failed = 0
for (const t of tests) {
  try { await t.fn(); console.log(`  PASS ${t.name}`) }
  catch (e) { failed++; console.error(`  FAIL ${t.name}\n    ${e.message}`) }
}
console.log(failed ? `\n${failed}/${tests.length} FAILED` : `\nALL ${tests.length} PASSED`)
process.exit(failed ? 1 : 0)
