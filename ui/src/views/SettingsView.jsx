import React, { useEffect, useState, useCallback } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api.js'
import { Toast } from '../components/ui.jsx'
import { SUPPORTED, setLang } from '../i18n'

// ────────────────────────────────────────────────────────────────────────────
// Settings meta — language-bilingual form
//
// [en] Settings view — six backend knobs (paths/timeout/external) plus the
//      browser-side language switcher (interaction-design §3, see first
//      group "Appearance & Language"). Labels/hints live in i18next so
//      the same row keys render in en or zh-cn; values stayed byte-identical
//      to the pre-i18n copy in zh-cn.json (D3 zero-regression anchor).
// [zh-cn] 设置页:六项后端 knob(路径/超时/外部)+ 浏览器侧语言切换(交互设计 §3,
//        见首个分组「外观与语言」)。label/hint 走 i18next,行键不变;
//        zh-cn.json 里中文值与改造前逐字相同(D3 零回归锚)。
// ────────────────────────────────────────────────────────────────────────────

// Each row's label + hint keyed by i18n locale. The "key" itself stays a
// machine identifier (shared_workspace_host, default_timeout_seconds, ...).
const SETTING_ROWS = [
  'shared_workspace_host',
  'docker_compose_dir',
  'default_timeout_seconds',
  'reaper_interval_seconds',
  'default_image',
  'hermes_webui_url',
  'pixel_office_enabled',
  // ASR-SET: 语音转写上游三键 (留空 = 回退 env MW_ASR_* → 内置默认)
  'asr_base_url',
  'asr_model',
  'asr_key',
  // issue#272-C3: 并行槽位上限
  'max_parallel_runs',
]

// boolean 型设置项: 渲染成开关 checkbox, 保存时转 bool。
const BOOL_KEYS = new Set(['pixel_office_enabled'])

// 密码型设置项: 渲染 password 输入框 (值仍随表单提交, 仅屏幕遮蔽)
const PASSWORD_KEYS = new Set(['asr_key'])

// bugfix-s2 (FIX-1): 整数型设置项 — 保存时转 int, 与后端 console.py int 闸
// (issue#272-C3, "max_parallel_runs 必须是整数") 同口径。回归根因: save()
// 旧版只转 `_seconds` 后缀键, max_parallel_runs 以字符串 "2" 提交撞 422。
const INT_KEYS = new Set(['max_parallel_runs'])

// bugfix-s2 (FIX-1): 浮点型设置项 — 保存时转 number。该键默认值契约是
// float (console.py:130-132 明令不得成 str), 旧版同样以字符串落盘
// (插件侧 _coerce_float 兜住了转换, 但违反类型契约注释)。
// PLUGIN-ARCH s2: notify 配置键已迁出设置页 (plugins/notify/plugin.json),
// 当前集合为空 — 保留机制以承接未来浮点键。
const FLOAT_KEYS = new Set([])

// CONSOLE2 §2.1: 三组卡片的信息架构(键不改, 只改呈现顺序与分组标题)。
// i18n keys under settings.group.* carry the title text.
const GROUP_KEYS = [
  { titleKey: 'settings.group.paths', rowKeys: ['shared_workspace_host', 'docker_compose_dir', 'default_image'] },
  { titleKey: 'settings.group.timeout', rowKeys: ['default_timeout_seconds', 'reaper_interval_seconds'] },
  { titleKey: 'settings.group.external', rowKeys: ['hermes_webui_url', 'pixel_office_enabled'] },
  // ASR-SET: 语音转写分组 (置于 external 组之后)
  { titleKey: 'settings.group.asr', rowKeys: ['asr_base_url', 'asr_model', 'asr_key'] },
  // issue#272-C3: 并行调度分组
  { titleKey: 'settings.group.parallel', rowKeys: ['max_parallel_runs'] },
]

// CONSOLE2 §2.2 + issue #60: 按字段类型分派校验, 不再无差别套整数校验。
// - *_seconds: 整数且 ≥1
// - hermes_webui_url: 只做 http(s) 绝对地址格式校验(允许空 = 关闭入口),
//   与后端 mw/console.py _clean_webui_url 口径一致
// - 其余文本字段(path/image 等): 不做数值校验
function validateField(key, raw) {
  if (key.endsWith('_seconds')) {
    const v = Number(raw)
    return Number.isInteger(v) && v >= 1 ? '' : 'settings.invalid_seconds'
  }
  // issue#272-C3: max_parallel_runs 必须为整数且在 1..8 范围内
  if (key === 'max_parallel_runs') {
    const v = Number(raw)
    return (Number.isInteger(v) && v >= 1 && v <= 8) ? '' : 'settings.invalid_max_parallel'
  }
  if (key === 'hermes_webui_url') {
    if (!raw) return ''  // 留空合法: 隐藏顶栏跳转入口
    const low = raw.toLowerCase()
    return (low.startsWith('http://') || low.startsWith('https://'))
      ? '' : 'settings.invalid_webui_url'
  }
  if (key === 'asr_base_url') {
    if (!raw) return ''  // 留空合法: 回退 env/内置默认
    const low = raw.toLowerCase()
    return (low.startsWith('http://') || low.startsWith('https://'))
      ? '' : 'settings.invalid_asr_url'
  }
  return ''
}

export default function SettingsView({ onSaved }) {
  const { t, i18n } = useTranslation()
  const [settings, setSettings] = useState(null)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const [dirty, setDirty] = useState(false)
  const [toast, setToast] = useState('')
  const [saving, setSaving] = useState(false)          // §2.3 保存中态, 防重复提交
  const [fieldErrs, setFieldErrs] = useState({})      // {key: 错误文案 key} §2.2
  // PLUGIN-ARCH §4.5.4: 动态插件配置区状态。加载失败只 dim 一行, 平台设置区
  // 照常可用 (隔离哲学与 loader 同向: 一个坏面不拖垮整页)。
  const [pluginsState, setPluginsState] = useState(null)   // GET /api/plugins 响应
  const [pluginsErr, setPluginsErr] = useState('')
  const [pcVals, setPcVals] = useState({})             // {`${name}\u0000${key}`: 草稿值}
  const [pcErrs, setPcErrs] = useState({})             // {`${name}\u0000${key}`: 错误文案}
  const [pcDirty, setPcDirty] = useState({})           // {name: bool} 每卡片独立 dirty
  const [pcSaving, setPcSaving] = useState({})         // {name: bool} 每卡片保存中态
  // PLUGIN-UI s3 §4.2: 启用/禁用切换三态 (组件卸载即弃 — s2 §9.3 前端状态纪律)
  const [pcBusy, setPcBusy] = useState({})             // {name: true} 切换请求进行中
  const [pcOpErr, setPcOpErr] = useState({})           // {name: errText} 切换失败 (W4 不假成功)
  const [pcOpOk, setPcOpOk] = useState({})             // {name: 'enabled'|'disabled'} 刚切换成功 (D-05 持续)

  const load = useCallback(async () => {
    try {
      const d = await api.settings()
      setSettings(d.settings)
      setNote(d.note || '')
      setDirty(false)
    } catch (e) { setErr(String(e.message || e)) }
    // §4.5.4: 与既有 api.settings() 同一 load() 内并行取; 失败隔离到插件区。
    try {
      const d = await api.plugins()
      setPluginsState(d)
      setPluginsErr('')
    } catch (e) { setPluginsErr(String(e.message || e)) }
  }, [])

  useEffect(() => { load() }, [load])

  // 失焦即校验单个字段 (§2.2, issue #60: 按字段类型分派)
  const onBlurNum = (k) => {
    const el = document.getElementById('set_' + k)
    if (!el) return
    const msg = validateField(k, el.value.trim())
    setFieldErrs((m) => { const n = { ...m }; if (msg) n[k] = msg; else delete n[k]; return n })
  }

  // 全量校验(保存前跑一遍, §2.2)
  const validateAll = () => {
    const errs = {}
    for (const k of SETTING_ROWS) {
      const el = document.getElementById('set_' + k)
      if (!el || BOOL_KEYS.has(k)) continue
      const msg = validateField(k, el.value.trim())
      if (msg) errs[k] = msg
    }
    setFieldErrs(errs)
    return Object.keys(errs).length === 0
  }

  const hasErr = Object.keys(fieldErrs).length > 0

  const save = async () => {
    if (saving) return                       // §2.3 防重复提交入口守卫
    if (!validateAll()) return             // §2.2 保存前全量校验
    const body = {}
    for (const k of SETTING_ROWS) {
      const el = document.getElementById('set_' + k)
      if (!el) continue
      if (BOOL_KEYS.has(k)) { body[k] = !!el.checked; continue }
      let v = el.value.trim()
      // bugfix-s2 (FIX-1): _seconds 后缀键与 INT_KEYS 同走 parseInt;
      // FLOAT_KEYS 走 Number (空串放行 = 留空回退默认, NaN 守卫防脏输入)。
      if (k.endsWith('_seconds') || INT_KEYS.has(k)) v = parseInt(v, 10)
      else if (FLOAT_KEYS.has(k) && v !== '' && Number.isFinite(Number(v))) v = Number(v)
      body[k] = v
    }
    setSaving(true)
    setErr('')
    try {
      const d = await api.saveSettings(body)
      setSettings(d.settings)
      setDirty(false)
      setToast(t('settings.saved_toast'))
      onSaved && onSaved(d.settings)
    } catch (e) { setErr(String(e.message || e)) }
    finally { setSaving(false) }
  }

  if (err && !settings)
    return <div className="empty"><span className="dot-bad" />{t('settings.backend_unreachable', { err })}</div>
  if (!settings)
    return <div className="space-y-3">{[...Array(5)].map((_, i) => <div key={i} className="skeleton h-16" />)}</div>

  // 单个设置项渲染: label 区(中文 label + 11px key + title 悬浮) + 控件区 (§2.1/§2.5)
  const renderRow = (k) => {
    const fe = fieldErrs[k]
    const label = t(`settings.row.${k}_label`)
    const hint = t(`settings.row.${k}_hint`)
    return (
      <div key={k} className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr] gap-1 sm:gap-6 items-start
                             py-3 border-b border-line/40 last:border-0">
        <div>
          <div className="text-[13px] font-semibold truncate" title={hint}>{label}</div>
          <div className="mono text-[11px] text-dim mt-0.5" title={hint}>{k}</div>
        </div>
        <div>
          {BOOL_KEYS.has(k) ? (
            // §2.5 开关行: 整行可点, 行高 ≥44px
            <label className="switch-row">
              <span className="text-[12.5px] text-ink" title={hint}>{t(`settings.row.${k}_label`)}</span>
              <input id={'set_' + k} type="checkbox"
                defaultChecked={!!settings[k]}
                onChange={() => setDirty(true)} />
            </label>
          ) : (
            <>
              <input id={'set_' + k} className={`input ${fe ? 'input-err' : ''}`}
                type={PASSWORD_KEYS.has(k) ? 'password' : 'text'}
                defaultValue={settings[k] ?? ''}
                onChange={() => setDirty(true)}
                onBlur={() => onBlurNum(k)} />
              {fe
                ? <div className="field-err">{t(fe)}</div>
                : <div className="hint">{hint}</div>}
            </>
          )}
        </div>
      </div>
    )
  }

  const currentLang = (i18n.language || 'en')

  // ── PLUGIN-ARCH §4.5.4: 动态插件配置区 ────────────────────────────────
  // 解耦红线: 平台零插件键识别 — 控件类型完全由 GET config 值的 JS 类型分派
  // (bool→checkbox / 整值→parseInt / 浮点→Number / str→text / 复合→只读 dim)。
  // int/float 之辨按值 (Number.isInteger) 而非键名。
  const pcId = (name, key) => `pc_${name}_${key}`
  const pcKey = (name, key) => `${name}\u0000${key}`
  const pcVal = (name, key, cur) => {
    const v = pcVals[pcKey(name, key)]
    return v === undefined ? cur : v
  }
  const pcSetVal = (name, key, v) =>
    setPcVals((m) => ({ ...m, [pcKey(name, key)]: v }))

  const savePluginCard = async (pl) => {
    const name = pl.name
    if (pcSaving[name]) return                       // 防重复提交 (同 §2.3 纪律)
    // 前端预校验 (§4.5.4 控件表): 整值/浮点行内错误, 复合值不提交。
    const errs = {}
    const body = {}
    for (const [k, cur] of Object.entries(pl.config || {})) {
      if (cur === null
          || (typeof cur === 'object' && cur !== null)) continue
      const v = pcVal(name, k, cur)
      if (typeof cur === 'boolean') {
        body[k] = !!v                                // §4.5.4 :558 boolean→checkbox 提交 !!checked (s4fix F-A)
      } else if (typeof cur === 'number') {
        const n = Number.isInteger(cur) ? parseInt(v, 10) : Number(v)
        if (!Number.isFinite(n)) { errs[k] = Number.isInteger(cur) ? 'settings.plugins.invalid_int' : 'settings.plugins.invalid_number'; continue }
        body[k] = n
      } else {
        body[k] = v                                   // string: 任何字符串合法 (含空串)
      }
    }
    setPcErrs((m) => {
      // 清该卡片旧行内错误 + 旧保存错误, 再写入新预校验错误 (行内就近显示)。
      const n = { ...m }
      const pre = name + '\u0000'
      for (const k of Object.keys(n)) if (k.startsWith(pre)) delete n[k]
      return n
    })
    const keyed = {}
    for (const [k, msg] of Object.entries(errs)) keyed[pcKey(name, k)] = msg
    setPcErrs((m) => ({ ...m, ...keyed }))
    if (Object.keys(errs).length > 0) return
    setPcSaving((m) => ({ ...m, [name]: true }))
    try {
      const d = await api.savePluginConfig(name, { config: body })
      // 保存成功 ⇒ 用响应 config 段原地更新卡片状态并清 dirty (§4.5.4)。
      setPluginsState((s) => s && ({
        ...s,
        plugins: (s.plugins || []).map((p) =>
          p.name === name ? { ...p, config: d.config } : p),
      }))
      setPcVals((m) => {
        const n = { ...m }
        for (const k of Object.keys(n)) if (n[k] !== undefined && k.startsWith(name + '\u0000')) delete n[k]
        return n
      })
      setPcDirty((m) => ({ ...m, [name]: false }))
      setToast(t('settings.plugins.saved_toast'))
    } catch (e) {
      setPcErrs((m) => ({ ...m, [pcKey(name, '__save__')]: String(e.message || e) }))
    } finally {
      setPcSaving((m) => ({ ...m, [name]: false }))
    }
  }

  // PLUGIN-UI s3 §4.2: 启用/禁用切换 (ARCH §3.1 写通道)。
  // 成功 ⇒ 响应全量投影直接校准 pluginsState (D-06 兑现, 零二次 GET);
  // 失败 ⇒ 不触 pluginsState (徽标保持原值, P1 不假成功 AC-B6) + 内联错误行。
  const togglePluginEnabled = async (pl, target) => {
    const name = pl.name
    if (pcBusy[name]) return                         // 防重复提交 (同 :243 纪律)
    setPcBusy((m) => ({ ...m, [name]: true }))
    setPcOpErr((m) => { const n = { ...m }; delete n[name]; return n })
    setPcOpOk((m) => { const n = { ...m }; delete n[name]; return n })
    try {
      const d = await api.setPluginEnabled(name, { enabled: target })
      setPluginsState((s) => s && ({
        ...s, plugins: d.plugins, skipped: d.skipped, note: d.note,
      }))
      // 清该卡片草稿三态 (s2 §4.4: 收起丢弃未保存脏配置; plugin.json 未被写)
      setPcVals((m) => {
        const n = { ...m }
        const pre = name + '\u0000'
        for (const k of Object.keys(n)) if (k.startsWith(pre)) delete n[k]
        return n
      })
      setPcErrs((m) => {
        const n = { ...m }
        const pre = name + '\u0000'
        for (const k of Object.keys(n)) if (k.startsWith(pre)) delete n[k]
        return n
      })
      setPcDirty((m) => ({ ...m, [name]: false }))
      setPcOpOk((m) => ({ ...m, [name]: target ? 'enabled' : 'disabled' }))
    } catch (e) {
      setPcOpErr((m) => ({ ...m, [name]: String(e.message || e) }))
    } finally {
      setPcBusy((m) => ({ ...m, [name]: false }))
    }
  }

  const renderPluginRow = (pl, k, cur) => {
    const id = pcId(pl.name, k)
    const fe = pcErrs[pcKey(pl.name, k)]
    const curV = pcVal(pl.name, k, cur)
    const markDirty = () => setPcDirty((m) => ({ ...m, [pl.name]: true }))
    // 复合值 (object/array/null): 只读 dim 文本, 不提交 (后端闸 6 兜底)。
    // s4fix F-B: null 的 typeof 也是 'object', 原判空守卫漏 null ⇒ null 落入
    // 可编辑 input 分支 (§4.5.4 :562 要求 object/array/null 一律只读)。
    if (cur === null || (typeof cur === 'object' && cur !== null)) {
      return (
        <div key={k} className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr] gap-1 sm:gap-6 items-start
                               py-3 border-b border-line/40 last:border-0">
          <div>
            <div className="mono text-[12px] text-ink truncate" title={k}>{k}</div>
          </div>
          <div className="mono text-[11px] text-dim break-all">{JSON.stringify(cur)}</div>
        </div>
      )
    }
    if (typeof cur === 'boolean') {
      return (
        <div key={k} className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr] gap-1 sm:gap-6 items-start
                               py-3 border-b border-line/40 last:border-0">
          <div>
            <div className="mono text-[12px] text-ink truncate" title={k}>{k}</div>
          </div>
          <label className="switch-row">
            <input id={id} type="checkbox"
              defaultChecked={!!cur}
              onChange={(e) => { pcSetVal(pl.name, k, !!e.target.checked); markDirty() }} />
          </label>
        </div>
      )
    }
    const isNum = typeof cur === 'number'
    const isInt = isNum && Number.isInteger(cur)
    return (
      <div key={k} className="grid grid-cols-1 sm:grid-cols-[1fr_1.4fr] gap-1 sm:gap-6 items-start
                             py-3 border-b border-line/40 last:border-0">
        <div>
          <div className="mono text-[12px] text-ink truncate" title={k}>{k}</div>
        </div>
        <div>
          <input id={id} className={`input ${fe ? 'input-err' : ''}`} type="text"
            defaultValue={String(curV ?? '')}
            onChange={(e) => { pcSetVal(pl.name, k, e.target.value); markDirty() }} />
          {fe
            ? <div className="field-err">{t(fe)}</div>
            : <div className="hint mono text-[11px]">{isInt ? 'int' : isNum ? 'number' : 'string'}</div>}
        </div>
      </div>
    )
  }

  const renderPluginCard = (pl) => {
    const cfgKeys = Object.keys(pl.config || {})
    const cardDirty = !!pcDirty[pl.name]
    // PLUGIN-UI s3 §4.3: pending 全动作区 disabled — cardSaving 局部把切换中态
    // (pcBusy) 并入, 保存按钮守护字面量 disabled={!cardDirty || cardSaving}
    // 在**代码中**原位保留 (§9.2 守护字面量保留清单; test_s2b P2 正则锚)。
    const cardSaving = !!pcSaving[pl.name] || !!pcBusy[pl.name]
    const saveErr = pcErrs[pcKey(pl.name, '__save__')]
    const opErr = pcOpErr[pl.name]
    const opOk = pcOpOk[pl.name]
    return (
      <section key={pl.name} className="card-pad !py-1">
        <div className="flex items-center justify-between gap-2 pt-3">
          <div className="flex items-center gap-2 min-w-0">
            <span className="mono text-[13px] font-bold truncate">{pl.name}</span>
            <span className={`text-[11px] px-1.5 py-0.5 rounded ${pl.enabled ? 'text-accent' : 'text-dim'} ring-1 ring-line`}>
              {pl.enabled ? t('settings.plugins.enabled') : t('settings.plugins.disabled')}
            </span>
          </div>
          {/* PLUGIN-UI s3 §4.3: 动作区 — enabled: [禁用]+[保存]; disabled: [启用];
              pending: 目标按钮 spinner + 全动作区 disabled (s2 状态机 pending 行)。 */}
          <div className="flex items-center gap-1.5 shrink-0">
            {pl.enabled && (
              <button className="btn-ghost btn-sm ring-1 ring-line"
                disabled={cardSaving}
                onClick={() => togglePluginEnabled(pl, false)}>
                {cardSaving
                  ? <span className="inline-flex items-center gap-1.5"><span className="spin" />{t('settings.plugins.disable_btn')}</span>
                  : t('settings.plugins.disable_btn')}
              </button>
            )}
            {pl.enabled ? (
              <button className="btn-primary shrink-0 !py-1 !px-3 text-[12px]"
                disabled={!cardDirty || cardSaving}
                onClick={() => savePluginCard(pl)}>
                {pcSaving[pl.name]
                  ? <span className="inline-flex items-center gap-1.5"><span className="spin" />{t('settings.plugins.save_btn')}</span>
                  : t('settings.plugins.save_btn')}
              </button>
            ) : (
              <button className="btn-primary btn-sm !py-1 !px-3 text-[12px]"
                disabled={cardSaving}
                onClick={() => togglePluginEnabled(pl, true)}>
                {cardSaving
                  ? <span className="inline-flex items-center gap-1.5"><span className="spin" />{t('settings.plugins.enable_btn')}</span>
                  : t('settings.plugins.enable_btn')}
              </button>
            )}
          </div>
        </div>
        {/* PLUGIN-UI s3 §4.3: 附加行 (互斥单行) — 失败错误行 (W4) / 成功确认行
            (D-05 持续至下次操作/刷新; A-01 裁决 ⇒ _a 组词条「重启后生效」)。 */}
        {opErr && (
          <div className="field-err truncate">
            {t('settings.plugins.toggle_err', { err: opErr })}
          </div>
        )}
        {!opErr && opOk && (
          <div className="text-accent text-[12px] py-1">
            {t(opOk === 'enabled'
              ? 'settings.plugins.enabled_ok_a'
              : 'settings.plugins.disabled_ok_a')}
          </div>
        )}
        {saveErr && <div className="field-err truncate">{saveErr}</div>}
        {pl.enabled && (cfgKeys.length === 0
          ? <div className="hint text-[12px] pb-3">{t('settings.plugins.empty_config')}</div>
          : cfgKeys.map((k) => renderPluginRow(pl, k, pl.config[k])))}
        {pl.enabled && cardDirty && <div className="text-warn text-[12px] py-2">{t('settings.dirty_warning')}</div>}
        {/* PLUGIN-UI s3 §4.3: disabled 卡片配置行 0 渲染 (从 DOM 移除, 非
            visibility:hidden — s2 §5.1 可访问性条款/P3) + 只读说明行。 */}
        {!pl.enabled && (
          <div className="hint text-[12px] pb-3">{t('settings.plugins.disabled_note')}</div>
        )}
        <div className="hint text-[11px] pb-3">{t('settings.plugins.hint')}</div>
      </section>
    )
  }

  return (
    <div className="set-touch max-w-3xl space-y-4">
      <div>
        <h2 className="text-[14px] font-bold">{t('settings.view_title')}</h2>
        {note && <p className="hint !mt-1">{note}</p>}
      </div>

      {/* 外观与语言(交互设计 §3.2): 在 GROUPS.map 之前固定渲染,
          双语固定标签 English|中文,D2 即时生效不刷新。 */}
      <section className="card-pad !py-1">
        <div className="flex items-center gap-2 pt-3 min-h-[44px]">
          <div className="flex-1 min-w-0">
            <div className="text-[13px] font-semibold truncate"
                 title={t('settings.language.hint')}>
              {t('settings.language.label')}
            </div>
            <div className="text-[11px] text-dim mt-0.5 leading-snug">
              {t('settings.language.hint')}
            </div>
          </div>
          {/* 分段控件 English|中文(双语固定,任何语言下都显示原文) */}
          <div role="radiogroup"
               aria-label={currentLang === 'zh-cn' ? t('settings.language.aria_label_zh') : t('settings.language.aria_label_en')}
               className="inline-flex shrink-0 rounded-lg bg-panel2 ring-1 ring-line p-0.5">
            {SUPPORTED.map((lng) => (
              <button key={lng}
                role="radio"
                aria-checked={currentLang === lng}
                onClick={() => setLang(lng)}
                className={`min-w-[88px] px-3 py-1.5 text-[12.5px] font-medium rounded-md
                           transition-colors
                           ${currentLang === lng
                             ? 'bg-accent/15 text-accent ring-1 ring-inset ring-accent/30'
                             : 'text-dim hover:text-ink'}`}>
                {lng === 'en'
                  ? t('common.language_label_en')
                  : t('common.language_label_zh')}
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* 三组卡片 (§2.1) — 标题走 t(settings.group.*) */}
      {GROUP_KEYS.map((g) => (
        <section key={g.titleKey} className="card-pad !py-1">
          <div className="text-[13px] font-bold pt-3">{t(g.titleKey)}</div>
          {g.rowKeys.map(renderRow)}
        </section>
      ))}

      {/* PLUGIN-ARCH §4.5.4: 动态插件配置区 — GROUP_KEYS 组之后、warning banner
          之前。不新建视图/路由/导航实体 (D7 修订口径)。加载失败只 dim 一行,
          平台设置区照常可用。 */}
      <section className="space-y-3">
        <div className="flex items-baseline gap-2">
          <h3 className="text-[14px] font-bold">{t('settings.plugins.title')}</h3>
          <span className="hint text-[11px]">{t('settings.plugins.hint')}</span>
        </div>
        {pluginsErr && pluginsState === null && (
          <div className="rounded-xl border-l-4 border-line bg-panel2/40 px-4 py-3 text-[12.5px] text-dim">
            {t('settings.plugins.load_failed', { err: pluginsErr })}
          </div>
        )}
        {pluginsState && (pluginsState.plugins || []).length === 0 && !pluginsErr && (
          <div className="rounded-xl border-l-4 border-line bg-panel2/40 px-4 py-3 text-[12.5px] text-dim">
            {t('settings.plugins.empty')}
          </div>
        )}
        {pluginsState && (pluginsState.plugins || []).map(renderPluginCard)}
        {pluginsState && (pluginsState.skipped || []).length > 0 && (
          <div className="text-[11px] text-dim leading-relaxed">
            {t('settings.plugins.skipped')}: {pluginsState.skipped.map((s) => `${s.name}(${s.reason})`).join(', ')}
          </div>
        )}
      </section>

      <div className="rounded-xl border-l-4 border-warn bg-warn/5 px-4 py-3 text-[12.5px] text-dim leading-relaxed">
        {t('settings.banner_warning')}
      </div>

      {/* 吸底保存条 (§2.4): 状态文案 + 保存按钮, 错误紧邻操作点 (§2.3) */}
      <div className="sticky bottom-0 -mx-1 px-1 py-2.5 bg-panel/90 backdrop-blur border-t border-line
                     flex items-center justify-between gap-3 z-30">
        <div className="min-w-0 text-[12.5px]">
          {saving
            ? <span className="text-dim inline-flex items-center gap-1.5"><span className="spin" />{t('settings.saving')}</span>
            : hasErr
            ? <span className="text-bad" title={t('settings.invalid_input_other', { n: Object.keys(fieldErrs).length })}>
                {t('settings.invalid_input_other', { n: Object.keys(fieldErrs).length })}
              </span>
            : dirty
            ? <span className="text-warn">{t('settings.dirty_warning')}</span>
            : <span className="text-dim">{t('settings.all_saved')}</span>}
          {/* 保存失败就近显示 (§2.3) */}
          {err && dirty && <div className="field-err truncate">{t('settings.save_error_inline', { err })}</div>}
        </div>
        <button className="btn-primary shrink-0"
          disabled={!dirty || saving || hasErr}
          onClick={save}>
          {saving ? (
            <span className="inline-flex items-center gap-1.5"><span className="spin" />{t('settings.saving')}</span>
          ) : t('settings.save_btn')}
        </button>
      </div>

      <Toast msg={toast} onDone={() => setToast('')} />
    </div>
  )
}
