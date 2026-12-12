// PLUGIN-ARCH s2c 守护套件 — 插件动态配置面 (R1, 2026-12-11 用户裁决)
// (依据 docs/PLUGIN-ARCH.md §4.5 / §10 E17)
//
// 覆盖:
//   P1  api.js 两方法在位: plugins() 走 /api/plugins; savePluginConfig(name,
//       body) PUT /api/plugins/:name/config, name 过 encodeURIComponent,
//       端点标签用路径模板 (issue #75 纪律)。
//   P2  SettingsView 插件区在位: api.plugins() 调用 / 按值类型控件分派
//       (boolean→checkbox / Number.isInteger→parseInt / number→Number /
//       string→text / object|null→只读 dim JSON 文本) / 每卡片独立保存接线
//       (savePluginCard + api.savePluginConfig) / settings.plugins.* 词条引用。
//   P3  i18n 12 键双语在场非空 (settings.plugins.* 子树) + settings 子树
//       两语 key 集合 parity (沿 test_issue228 T4 断言法)。
//   P4  后端字面在位: mw/console.py 含 "/api/plugins" 路由与 _PLUGIN_CFG_LOCK
//       (六闸写回临界区)。
//   P5  解耦红线源码面: SettingsView.jsx / api.js 新增面零具体插件名/配置键
//       字面量 (notify / scan_interval / confidence_threshold / llm_model /
//       batch_limit 不得出现在插件区代码中 — §4.5 解耦红线)。
//
// 变异反证锚 (MV, 仓惯例标注):
//   MV-P1-A 删 api.js plugins/savePluginConfig 封装 → P1 红。
//   MV-P2-A 删 SettingsView 插件区 section → P2 红。
//   MV-P2-B 控件分派改回按键名 (若实现引入键名分支) → P2 类型分派断言红。
//   MV-P3-A 任一语种删 settings.plugins.* 任一键 → P3 红。
//   MV-P4-A 删 console.py /api/plugins 路由或 _PLUGIN_CFG_LOCK → P4 红。
//   MV-P5-A 插件区代码引入具体插件名字面量 → P5 红。
//
// 风格: 沿用仓库既有 ui/tests/*.mjs — 源码抽取 + JSON 断言, 不起浏览器。
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const read = (f) => readFileSync(path.join(here, f), 'utf8')
const apiJs = read('../src/api.js')
const sv = read('../src/views/SettingsView.jsx')
const zh = JSON.parse(read('../src/i18n/locales/zh-cn.json'))
const en = JSON.parse(read('../src/i18n/locales/en.json'))
const consolePy = readFileSync(path.join(here, '../../mw/console.py'), 'utf8')

let failed = 0, passed = 0
function test(n, f) { try { f(); passed++; console.log(`ok - ${n}`) } catch (e) { failed++; console.error(`FAIL - ${n}\n  ${e.message}`) } }
function assert(c, m) { if (!c) throw new Error(m) }

const PLUGIN_I18N_KEYS = [
  'title', 'enabled', 'disabled', 'empty', 'empty_config', 'save_btn',
  'saved_toast', 'invalid_int', 'invalid_number', 'skipped', 'load_failed', 'hint',
]

// ── P1: api.js 两方法在位 ───────────────────────────────────────────
test('P1 api.js 含 plugins()/savePluginConfig() 且端点标签用路径模板', () => {
  assert(/plugins: \(\) => net\(/.test(apiJs), 'api.js 缺 plugins() 封装')
  assert(/fetch\('\/api\/plugins'\)/.test(apiJs), 'plugins() 必须走 /api/plugins')
  assert(/savePluginConfig: \(name, body\) =>/.test(apiJs),
    'api.js 缺 savePluginConfig(name, body) 封装')
  assert(/fetch\(`\/api\/plugins\/\$\{encodeURIComponent\(name\)\}\/config`/.test(apiJs),
    'savePluginConfig URL 必须 /api/plugins/${encodeURIComponent(name)}/config (name 过 encodeURIComponent)')
  assert(/method: 'PUT'/.test(apiJs.slice(apiJs.indexOf('savePluginConfig'))),
    'savePluginConfig 必须 PUT')
  // 端点标签用路径模板 (issue #75 纪律: 用户可控字符串不进错误文案)
  const seg = apiJs.slice(apiJs.indexOf('savePluginConfig'))
  assert(/'\/api\/plugins\/:name\/config'/.test(seg),
    'savePluginConfig 端点标签必须用路径模板 /api/plugins/:name/config')
})

// ── P2: SettingsView 插件区在位 ─────────────────────────────────────
test('P2 SettingsView 插件区: api.plugins 调用 + 值类型控件分派 + 每卡片保存接线', () => {
  // 加载接线: load() 内取 api.plugins()
  assert(/api\.plugins\(\)/.test(sv), 'SettingsView 缺 api.plugins() 调用')
  // 控件按 GET config 值的 JS 类型分派 (§4.5.4 控件表)
  assert(/typeof cur === 'boolean'/.test(sv), '缺 boolean→checkbox 分派')
  assert(/Number\.isInteger\(cur\)/.test(sv), '缺整值→parseInt 分派 (按值不按键名)')
  assert(/typeof cur === 'number'/.test(sv), '缺 number→Number 分派')
  // s4fix F-B: 只读分支必须覆盖 null (typeof null === 'object', 原判空守卫漏
  // null ⇒ null 落入可编辑 input, 违反 §4.5.4 :562)。修复后形态:
  //   cur === null || (typeof cur === 'object' && cur !== null)
  assert(/cur === null \|\| \(typeof cur === 'object' && cur !== null\)/.test(sv),
    '缺复合值→只读 dim JSON 文本分派 (s4fix F-B: null 必须归入只读分支)')
  assert(/JSON\.stringify\(cur\)/.test(sv), '缺复合值→只读 dim JSON 文本分派')
  // s4fix F-A: boolean 键必须经 !!checked 提交 (§4.5.4 :558), 不得被静默跳过
  assert(/body\[k\] = !!v/.test(sv),
    '缺 boolean→!!checked 提交 (s4fix F-A: boolean 键不得被 continue 静默跳过)')
  // 前端预校验错误键
  assert(sv.includes('settings.plugins.invalid_int') && sv.includes('settings.plugins.invalid_number'),
    '缺 invalid_int/invalid_number 预校验词条引用')
  // 每卡片独立保存接线
  assert(/const savePluginCard = async \(pl\)/.test(sv), '缺 savePluginCard 每卡片保存函数')
  assert(/api\.savePluginConfig\(name, \{ config: body \}\)/.test(sv),
    'savePluginCard 必须调 api.savePluginConfig(name, {config})')
  assert(/disabled=\{!cardDirty \|\| cardSaving\}/.test(sv),
    '每卡片保存按钮必须独立 dirty/saving 门控')
  // 插件区词条引用 (title/enabled/disabled/empty/empty_config/skipped/load_failed/hint/saved_toast)
  for (const k of ['title', 'enabled', 'disabled', 'empty', 'empty_config',
                   'save_btn', 'saved_toast', 'skipped', 'load_failed', 'hint']) {
    assert(sv.includes(`settings.plugins.${k}`), `SettingsView 缺 settings.plugins.${k} 引用`)
  }
  // 插件区落点: GROUP_KEYS 组之后、warning banner 之前 (§4.5.4)
  const gi = sv.indexOf('GROUP_KEYS.map')
  const bi = sv.indexOf('settings.banner_warning')
  const pi = sv.indexOf("settings.plugins.title")
  assert(gi >= 0 && bi > 0 && pi > gi && pi < bi,
    '插件区必须置于 GROUP_KEYS 组之后、warning banner 之前')
})

// ── P3: i18n 12 键双语在场非空 + settings 子树 parity ───────────────
test('P3 i18n: settings.plugins.* 12 键双语在场非空 + settings 子树两语 parity', () => {
  for (const [tag, loc] of [['zh-cn', zh], ['en', en]]) {
    const sub = loc?.settings?.plugins
    assert(sub && typeof sub === 'object', `${tag} 缺 settings.plugins 子树`)
    for (const k of PLUGIN_I18N_KEYS) {
      assert(typeof sub[k] === 'string' && sub[k].length > 0,
        `${tag} settings.plugins.${k} 缺失或为空`)
    }
    // 单花括号插值仓约定 (load_failed 用 {err})
    assert(!sub.load_failed.includes('{{'), `${tag} load_failed 不得用 {{var}} 双花括号`)
  }
  const keys = (o) => JSON.stringify(Object.keys(o).sort())
  assert(keys(zh.settings) === keys(en.settings),
    'settings 子树两语 key 集合不一致 (parity 守护)')
  assert(keys(zh.settings.plugins) === keys(en.settings.plugins),
    'settings.plugins 子树两语 key 集合不一致 (parity 守护)')
  assert(PLUGIN_I18N_KEYS.length === 12, '清单本身应为 12 键 (§4.5.4)')
})

// ── P4: 后端字面在位 ────────────────────────────────────────────────
test('P4 console.py 含 /api/plugins 路由与 _PLUGIN_CFG_LOCK', () => {
  assert(consolePy.includes('"/api/plugins"'), 'console.py 缺 /api/plugins GET 路由')
  assert(/p\.startswith\("\/api\/plugins\/"\) and p\.endswith\("\/config"\)/.test(consolePy),
    'console.py 缺 /api/plugins/<name>/config PUT 前缀路由')
  assert(/_PLUGIN_CFG_LOCK = threading\.Lock\(\)/.test(consolePy),
    'console.py 缺 _PLUGIN_CFG_LOCK (写回临界区锁)')
  assert(/def api_plugins_get\(/.test(consolePy) && /def api_plugins_save\(/.test(consolePy),
    'console.py 缺 api_plugins_get/api_plugins_save')
})

// ── P5: 解耦红线源码面 — 插件区代码零具体插件名/配置键字面量 ────────
test('P5 解耦红线: SettingsView/api.js 插件区零具体插件名/配置键字面量', () => {
  // 抽取插件区代码段 (§4.5.4 区块注释起 → return ( 前)
  const start = sv.indexOf('PLUGIN-ARCH §4.5.4')
  assert(start >= 0, 'SettingsView 插件区区块注释未找到')
  const region = sv.slice(start)
  for (const bad of ['notify', 'scan_interval', 'confidence_threshold',
                     'llm_model', 'batch_limit']) {
    assert(!region.includes(bad),
      `解耦红线: SettingsView 插件区代码不得出现具体插件名/配置键字面量 ${bad}`)
  }
  // api.js 新增面同样零点名 (§10 A10 范围)
  const apiSeg = apiJs.slice(apiJs.indexOf('PLUGIN-ARCH §4.5'))
  for (const bad of ['notify', 'scan_interval', 'confidence_threshold',
                     'llm_model', 'batch_limit']) {
    assert(!apiSeg.includes(bad),
      `解耦红线: api.js 插件面代码不得出现具体插件名/配置键字面量 ${bad}`)
  }
})

console.log(failed ? `\n${failed}/${passed + failed} FAILED` : `\nALL ${passed} PASSED`)
process.exit(failed ? 1 : 0)
