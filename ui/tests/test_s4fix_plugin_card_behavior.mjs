#!/usr/bin/env node
// PLUGIN-ARCH s4fix 行为级守护套件 — F-A / F-B 修复面 (卡 t_0952e507, 2026-12-11)
// 依据: docs/PLUGIN-ARCH.md §4.5.4 控件表 (:558 boolean→checkbox 提交 !!checked;
//       :562 object/array/null→只读 dim 文本不提交) + s4 测试报告 F-A/F-B。
//
// 背景 (为什么升级): s4 已证明源码字符串断言给假安全感 — test_s2b 的 P1-P5
// 全绿的同时 F-A (boolean 键被 savePluginCard continue 静默跳过, 假成功 toast)
// 与 F-B (null 漏出只读分支落入可编辑 input) 双双存活。本套件不复读源码模式,
// 而是 **真实挂载组件 + 记录 fetch**:
//   - esbuild bundle 真源码 SettingsView.jsx (react 真件打包; react-i18next /
//     ../api.js / ../components/ui.jsx / ../i18n 四个依赖走最小桩 — alias);
//   - jsdom + react-dom/client 真实 mount, act() 驱动 load() 拉取 plugins;
//   - savePluginConfig 桩记录每一次 PUT 的 body — 断言提交面真值。
//   基建与 test_issue_m169_runtime_fs.mjs 同源 (jsdom + esbuild), 不引新依赖。
//
// 覆盖:
//   B1  F-A 修复: boolean 键经 checkbox 真实 click 翻转后, 保存 PUT body 必须
//       含 config[k]=!!checked (真值+假值两侧), 且数字/字符串键照常提交。
//   B2  F-B 修复: null 键渲染为只读 dim 文本 (JSON "null", 行内零 input,
//       非 switch-row), object/array 同口径 (§4.5.4 只读行)。
//   B3  回归: int NaN 行内错误阻断提交 (预校验闸不被修复破坏); 空串 string
//       合法提交; 复合键不进 PUT body。
//
// 变异反证锚 (MV, 仓惯例标注):
//   MV-B1-A 删 savePluginCard boolean 分支 (恢复 continue 静默跳过) → B1 红
//            (PUT body 缺 config.flag = F-A 原缺陷形态)。
//   MV-B2-A renderPluginRow 只读分支条件去掉 null 覆盖 → B2 红
//            (null 行出现可编辑 input = F-B 原缺陷形态)。
//   MV-B3-A 数字预校验 Number.isFinite 守卫删除 → B3a 红。
//
// 依赖: jsdom + esbuild (ui devDependency); 缺件时显式报"缺件"而非静默跳过。
// 跑法: node ui/tests/test_s4fix_plugin_card_behavior.mjs (已并入 npm test 链)

import { readFileSync, mkdtempSync, rmSync, writeFileSync } from 'fs'
import { join } from 'path'
import { createRequire } from 'module'

// esbuild/jsdom 是 CJS 包: 动态 import() 的具名导出在部分包装形态下丢失
// (本容器实测 esbuild 命名导出不可达), 一律走 createRequire (仓惯例)。
const require = createRequire(import.meta.url)

const UI_DIR = new URL('../', import.meta.url).pathname

let failed = 0, passed = 0
const testQueue = []
function test(n, f) { testQueue.push({ n, f }) }
function assert(c, m) { if (!c) throw new Error(m) }
function assertEq(a, b, m) {
  const sa = JSON.stringify(a), sb = JSON.stringify(b)
  if (sa !== sb) throw new Error(`${m}\n  actual:   ${sa}\n  expected: ${sb}`)
}

// 夹具插件: 覆盖 §4.5.4 控件表全部值类型 (表行序)
const COMP_CONFIG = {
  flag: true,                    // boolean → checkbox (F-A 修复面)
  ratio: 0.5,                    // float → text input
  n: 3,                          // int → text input
  s: 'txt',                      // string → text input
  legacy: null,                  // null → 只读 dim (F-B 修复面)
  profile: { tier: 'gold' },     // object → 只读 dim
  tags: ['a', 'b'],              // array → 只读 dim
}
const COMP_PL = { name: 'comp', enabled: true, config: COMP_CONFIG }

// ── 挂载 harness: bundle 真源码 SettingsView + jsdom mount + fetch 桩 ──────
async function mountSettings(pluginsResponse) {
  let JSDOM, build
  try {
    JSDOM = require('jsdom').JSDOM
    build = require('esbuild').build
  } catch (e) {
    throw new Error(`缺件: ${e.message} (jsdom/esbuild 应为 ui devDependency)`)
  }

  const dir = mkdtempSync(join(UI_DIR, '.s4fix-tmp-'))
  try {
    // 依赖桩 (alias 目标): 只有 react-i18next / api / ui / i18n 四个模块被桩,
    // react 与 SettingsView.jsx 本体全是真件。
    writeFileSync(join(dir, 'stub-i18n.mjs'),
      'export const useTranslation = () => ({ t: (k) => k, i18n: { language: "en" } })\n' +
      'export const SUPPORTED = ["en", "zh-cn"]\nexport const setLang = () => {}\n')
    writeFileSync(join(dir, 'stub-api.mjs'),
      'export const api = {\n' +
      '  settings: async () => ({ settings: {}, note: "" }),\n' +
      '  plugins: async () => globalThis.__pluginsResp,\n' +
      '  savePluginConfig: async (name, body) => {\n' +
      '    globalThis.__puts.push({ name, body })\n' +
      '    return { ok: true, plugin: name,\n' +
      '             config: { ...(globalThis.__serverConfig || {}), ...body.config } }\n' +
      '  },\n}\n')
    writeFileSync(join(dir, 'stub-ui.mjs'), 'export const Toast = () => null\n')

    const outfile = join(dir, 'bundle.mjs')
    // 依赖桩经 esbuild 插件注入 (alias 只收裸模块名, 相对导入 ../api.js 等
    // 必须走 resolve hook); react 与 SettingsView.jsx 本体全是真件。
    const stubPlugin = {
      name: 's4fix-stubs',
      setup(b) {
        const stubs = {
          '../api.js': join(dir, 'stub-api.mjs'),
          '../components/ui.jsx': join(dir, 'stub-ui.mjs'),
          '../i18n': join(dir, 'stub-i18n.mjs'),
          'react-i18next': join(dir, 'stub-i18n.mjs'),
        }
        b.onResolve({ filter: /.*/ }, (args) => {
          if (stubs[args.path]) return { path: stubs[args.path] }
          return null
        })
      },
    }
    await build({
      stdin: {
        contents: "import SettingsView from './src/views/SettingsView.jsx'\nexport { SettingsView }\n",
        resolveDir: UI_DIR, loader: 'jsx',
      },
      bundle: true, format: 'esm', platform: 'browser', target: 'es2020',
      // react 必须 external: bundle 若自带一份 React, 与 react-dom (node 侧
      // import 'react') 的 hooks dispatcher 不同实例 ⇒ useState 撞 null。
      external: ['react', 'react-dom', 'react-dom/client', 'react/jsx-runtime'],
      plugins: [stubPlugin],
      outfile, logLevel: 'warning',
    })

    const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>', {
      url: 'http://localhost/', pretendToBeVisual: true,
    })
    const { window } = dom
    globalThis.window = window
    globalThis.document = window.document
    Object.defineProperty(globalThis, 'navigator', {
      value: window.navigator, configurable: true, writable: true,
    })
    for (const k of ['HTMLElement', 'Element', 'Node', 'Event', 'MouseEvent',
                     'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame',
                     'localStorage']) {
      globalThis[k] = k === 'getComputedStyle' || k === 'requestAnimationFrame' || k === 'cancelAnimationFrame'
        ? window[k].bind(window) : window[k]
    }
    globalThis.IS_REACT_ACT_ENVIRONMENT = true

    // fetch 桩 + 记录面 (savePluginConfig 桩在 bundle 内, 经 globalThis 接线)
    globalThis.__puts = []
    globalThis.__pluginsResp = pluginsResponse
    globalThis.__serverConfig = {}
    const fetchImpl = async (url) => {
      const u = String(url)
      if (u.includes('/api/settings')) {
        return { ok: true, status: 200, json: async () => ({ settings: {}, note: '' }) }
      }
      return { ok: true, status: 200, json: async () => ({}) }
    }
    window.fetch = fetchImpl
    globalThis.fetch = fetchImpl

    const React = (await import('react')).default
    const { createRoot } = await import('react-dom/client')
    const { act } = React
    const mod = await import('file://' + outfile)
    const { SettingsView } = mod

    const root = createRoot(window.document.getElementById('root'))
    let renderErr = null
    await act(async () => {
      try { root.render(React.createElement(SettingsView, { onSaved: () => {} })) }
      catch (e) { renderErr = e }
    })
    await act(async () => { await new Promise((r) => setTimeout(r, 50)) })

    return {
      renderErr, act, root, window, puts: globalThis.__puts,
      rootEl: window.document.getElementById('root'),
      settle: async (ms = 60) => {
        await act(async () => { await new Promise((r) => setTimeout(r, ms)) })
      },
    }
  } finally {
    try { rmSync(dir, { recursive: true, force: true }) } catch { /* ignore */ }
  }
}

// DOM 工具 ($$ 收 harness 对象, 选择器在 rootEl 上查)
const $$ = (r, sel) => [...r.rootEl.querySelectorAll(sel)]
const textOf = (el) => (el.textContent || '')

// 插件卡片 = 最后一个 section (平台设置区在前, 插件区在 warning banner 之前);
// 不能用文本 'comp' 定位 — 平台行 hint 里也含 comp 子串。
function pluginCard(r) {
  const secs = $$(r, 'section')
  return secs[secs.length - 1] || null
}
// 配置行定位: 限定插件卡片内, 行首列 mono div 的 title=原始键名
// (renderPluginRow :304 title={k}); input 的 id 才是 pcId 格式 (pc_<name>_<key>)。
function pluginRow(r, key) {
  const card = pluginCard(r)
  if (!card) return null
  return $$(r, 'section .grid').find((g) => {
    const first = g.querySelector('div[title]')
    return first && first.getAttribute('title') === key
  }) || null
}
function saveBtn(r) {
  const card = pluginCard(r)
  if (!card) return null
  return $$(r, 'section button').find((b) => /Save|保存|settings\.plugins\.save_btn/.test(textOf(b)))
}
function setInput(r, input, value) {
  // React 受控 value 需要 native setter + input 事件 (jsdom 标准姿势)
  const proto = r.window.HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(proto, 'value').set
  setter.call(input, value)
  input.dispatchEvent(new r.window.Event('input', { bubbles: true }))
}

// ══ B1: F-A 修复 — boolean 翻转必须进 PUT body ═══════════════════════════
test('B1 F-A: boolean checkbox 翻转 + Save ⇒ PUT body.config.flag === !!checked, 其余键照常', async () => {
  const r = await mountSettings({ plugins: [COMP_PL], skipped: [] })
  try {
    assert(r.renderErr === null, `挂载抛错: ${r.renderErr && r.renderErr.message}`)
    const row = pluginRow(r, 'flag')
    assert(row, 'flag 配置行未渲染')
    const box = row.querySelector('input[type=checkbox]')
    assert(box, 'boolean 键应渲染 checkbox (§4.5.4)')
    assertEq(box.defaultChecked, true, 'checkbox defaultChecked 应随现值 true')
    assertEq(saveBtn(r).disabled, true, '未 dirty ⇒ Save disabled')
    // 真实 click 翻转 (React 合成事件经原生 click 触发)
    await r.act(async () => { box.click() })
    await r.settle()
    assertEq(saveBtn(r).disabled, false, '翻转后应 dirty ⇒ Save enabled')
    await r.act(async () => { saveBtn(r).click() })
    await r.settle()
    assertEq(r.puts.length, 1, '应恰好一次 PUT')
    assertEq(r.puts[0].name, 'comp', 'PUT 目标插件名')
    assertEq(r.puts[0].body.config.flag, false,
      'F-A 修复核心: 翻转后的 boolean 必须提交 !!checked (s4 缺陷形态 = PUT 体缺 flag 键)')
    // 数字/字符串键照常提交 (修复不伤既有路径)
    assertEq(r.puts[0].body.config.ratio, 0.5, 'float 键草稿未动 ⇒ 现值提交')
    assertEq(r.puts[0].body.config.n, 3, 'int 键草稿未动 ⇒ 现值提交')
    assertEq(r.puts[0].body.config.s, 'txt', 'string 键草稿未动 ⇒ 现值提交')
    // 复合/null 键不得进 body (§4.5.4 只读不提交 — 与 F-B 同轴)
    assert(!('legacy' in r.puts[0].body.config), 'null 键不得提交 (只读)')
    assert(!('profile' in r.puts[0].body.config), 'object 键不得提交 (只读)')
    assert(!('tags' in r.puts[0].body.config), 'array 键不得提交 (只读)')
  } finally {
    await r.act(async () => { r.root.unmount() })
  }
})

test('B1b F-A: false→true 方向翻转同样提交 (双态)', async () => {
  // PLUGIN-UI A-08 有意适配: 夹具 enabled:false→true — AC-B3 (disabled 卡片零
  // 配置行) 是强制行为变化, 原 false 夹具在新语义下配置行不渲染, 测试意图
  // (config 布尔 false→true 提交语义) 由 enabled:true 夹具保留。
  const pl = { name: 'comp2', enabled: true, config: { flag2: false, keep: 'v' } }
  const r = await mountSettings({ plugins: [pl], skipped: [] })
  try {
    const row = pluginRow(r, 'flag2')
    const box = row.querySelector('input[type=checkbox]')
    assertEq(box.defaultChecked, false, 'false 现值 ⇒ defaultChecked false')
    await r.act(async () => { box.click() })
    await r.settle()
    await r.act(async () => { saveBtn(r).click() })
    await r.settle()
    assertEq(r.puts[0].body.config.flag2, true, 'false→true 翻转必须提交 true')
    assertEq(r.puts[0].body.config.keep, 'v', 'string 键不受累')
  } finally {
    await r.act(async () => { r.root.unmount() })
  }
})

// ══ B2: F-B 修复 — null 归入只读 dim 分支 ═══════════════════════════════
test('B2 F-B: null/object/array 键 ⇒ 只读 dim 文本, 行内零可编辑控件', async () => {
  const r = await mountSettings({ plugins: [COMP_PL], skipped: [] })
  try {
    assert(r.renderErr === null, `挂载抛错: ${r.renderErr && r.renderErr.message}`)
    // null 行: 键名可见, 值呈 JSON "null", 行内零 input/checkbox, 非 switch-row
    const nullRow = pluginRow(r, 'legacy')
    assert(nullRow, 'null 键配置行未渲染')
    assertEq(nullRow.querySelectorAll('input').length, 0,
      'F-B 修复核心: null 行不得有任何可编辑控件 (s4 缺陷形态 = 可编辑 text input)')
    assertEq(nullRow.querySelectorAll('label.switch-row').length, 0, 'null 行不得是开关行')
    assert(textOf(nullRow).includes('null'), 'null 值应以 JSON.stringify 只读文本呈现')
    assert(nullRow.querySelector('.text-dim'), 'null 值应为 dim 只读文本 (§4.5.4)')
    // object/array 同口径
    for (const [key, jsonText] of [['profile', '{"tier":"gold"}'], ['tags', '["a","b"]']]) {
      const row = pluginRow(r, key)
      assert(row, `${key} 配置行未渲染`)
      assertEq(row.querySelectorAll('input').length, 0, `${key} 只读行不得有控件`)
      assert(textOf(row).includes(jsonText), `${key} 只读 JSON 文本在场`)
    }
    // 可编辑面总数 (插件卡片内): flag(checkbox) + ratio/n/s(3×text) = 4,
    // 只读键 (null/object/array) 零贡献。平台设置区的 input 不在本断言范围。
    const card = pluginCard(r)
    assertEq(card.querySelectorAll('input').length, 4,
      '插件卡片可编辑控件总数应为 4 (1 checkbox + 3 text), 只读键 (null/object/array) 零贡献')
  } finally {
    await r.act(async () => { r.root.unmount() })
  }
})

// ══ B3: 回归 — 预校验闸与提交面不被修复破坏 ═════════════════════════════
test('B3a 回归: int 键 NaN ⇒ 行内错误阻断提交 (预校验闸完好)', async () => {
  const r = await mountSettings({ plugins: [COMP_PL], skipped: [] })
  try {
    const row = pluginRow(r, 'n')
    setInput(r, row.querySelector('input[type=text]'), 'abc')
    await r.settle()
    await r.act(async () => { saveBtn(r).click() })
    await r.settle()
    assertEq(r.puts.length, 0, 'NaN 预校验失败 ⇒ 不得发 PUT')
    assert(r.rootEl.textContent.includes('settings.plugins.invalid_int'),
      '应显示 invalid_int 行内错误')
  } finally {
    await r.act(async () => { r.root.unmount() })
  }
})

test('B3b 回归: 空字符串 string 键合法提交 (§4.5.4 无预校验)', async () => {
  const pl = { name: 'comp3', enabled: true, config: { s: 'old', flag3: true } }
  const r = await mountSettings({ plugins: [pl], skipped: [] })
  try {
    const row = pluginRow(r, 's')
    setInput(r, row.querySelector('input[type=text]'), '')
    await r.settle()
    await r.act(async () => { saveBtn(r).click() })
    await r.settle()
    assertEq(r.puts.length, 1, '应发一次 PUT')
    assertEq(r.puts[0].body.config.s, '', '空串是合法 string 值')
    assertEq(r.puts[0].body.config.flag3, true, 'boolean 现值照常提交')
  } finally {
    await r.act(async () => { r.root.unmount() })
  }
})

// ══ B4: PLUGIN-UI AC-B3 — disabled 卡片零配置行 + [启用] 按钮在场 ═══════
test('B4 PLUGIN-UI: disabled 卡片可编辑控件计数=0 + 只读说明 + [启用] 按钮在场', async () => {
  const pl = { name: 'comp4', enabled: false, config: { s: 'txt', n: 3, flag4: true } }
  const r = await mountSettings({ plugins: [pl], skipped: [] })
  try {
    assert(r.renderErr === null, `挂载抛错: ${r.renderErr && r.renderErr.message}`)
    const card = pluginCard(r)
    assert(card, '插件卡片未渲染')
    // AC-B3/P3 核心: disabled 卡片内配置行 0 渲染 ⇒ 可编辑控件计数 = 0
    assertEq(card.querySelectorAll('input').length, 0,
      'disabled 卡片不得有任何可编辑控件 (AC-B3: 配置区仅 enabled 展开)')
    // 只读说明行在场 (disabled_note)
    assert(textOf(card).includes('settings.plugins.disabled_note'),
      'disabled 卡片应有只读说明行 (settings.plugins.disabled_note)')
    // [启用] 按钮在场且可点 (enable_btn)
    const btns = [...card.querySelectorAll('button')]
    const enableBtn = btns.find((b) => /settings\.plugins\.enable_btn|Enable|启用/.test(textOf(b)))
    assert(enableBtn, 'disabled 卡片应有 [启用] 按钮 (enable_btn)')
    assertEq(enableBtn.disabled, false, '[启用] 按钮应可点')
    // 保存按钮不在 disabled 卡片 (配置区已门控, save_btn 仅 enabled 卡片)
    const saveB = btns.find((b) => /settings\.plugins\.save_btn|Save|保存/.test(textOf(b)))
    assert(!saveB, 'disabled 卡片不得有保存按钮 (save_btn 仅 enabled)')
  } finally {
    await r.act(async () => { r.root.unmount() })
  }
})

// ══ 运行 ═════════════════════════════════════════════════════════════════
for (const { n, f } of testQueue) {
  try { await f(); passed++; console.log(`ok - ${n}`) }
  catch (e) { failed++; console.error(`FAIL - ${n}\n  ${e.message}`) }
}
console.log(failed ? `\n${failed}/${passed + failed} FAILED` : `\nALL ${passed} PASSED`)
process.exit(failed ? 1 : 0)