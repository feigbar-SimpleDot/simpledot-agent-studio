import React, { useEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { api } from '../api.js'
import { Icon } from '../components/icons.jsx'
import { Toast, Confirm } from '../components/ui.jsx'

// ════════════════════════════════════════════════════════════════════
// DashboardView — 运维监控屏 (dashboard-redesign, UX-DESIGN.md 唯一依据)
//
// 屏幕第一问题 (§0): 「系统现在健康吗? 有什么需要我处理? 下一个动作什么
// 时候发生?」—— 3 秒可答。信息架构 A-G (§2.1):
//   A 头部行: 标题 + Live·updated pill (主题/语言切换在 App 全局 header, 不重复)
//   B 注意力条: ≤3 问题 chip (Hold n / Reaper 离线 / Auto 关闭), 无问题整行不渲染
//   C KPI 条: 一张卡 5 tile 发丝线分隔 (进行中链/工作中 worker/待处理/Hold/完成·24h)
//   D 发射控制: LCD 倒计时 + 下一任务 + 进度条 + 立即开始 + reaper 灯 + auto 徽章
//     D' 工作中 worker 紧凑行 (24px 头像 + 名字 + 当前卡标题 + 时长 + 对话)
//   E 进行中的链: 链卡列表 (todoSteps/stepWindow 口径原样保留; blocked/failed
//     点条 warm/bad 色 + 卡头徽章同步)
//   F breakdown: 收件箱分段 share bar + 图例 | Run token Top10 ranked list |
//     Worker token 24h ranked list (环图/竖向柱图删除 → H1/H2/H6 修复)
//   G 明细行: 空闲 worker chip 流 | 最近收口表式行 (含 token 列)
//   stale 态 (§4.2): 轮询失败但旧数据在屏 → 数据区 opacity-40 + 页级一条
//     stale_note 提示 (只出现一次, 不逐卡重复); 重试成功即恢复
//
// 数据源 (§1.2, 全部现存端点, 零后端改动):
//   A/B/C/D  api.heartbeat()     → /api/heartbeat
//            api.scheduleState() → /api/schedule/state
//   B/C/F1   api.scheduleList()  → /api/schedule/tasks (aggregateInbox 前端聚合)
//   C/D'/G1  fetch('/api/workers/live') 组件内直连 (api.js 无封装)
//            fetch('/api/tasks?fields=active') 活跃口径 team_work_active 段
//            fetch /api/workers 全量仅首屏一次 (含 api_key 明文回显,
//            禁入 5s 轮询 — 载荷红线)
//   C/E/F2/G2 api.teamWorks()    → /api/team-works (ACTIVE/HOLD)
//            api.teamWorkTodo()  → /api/team-work/:runId/todo (fail-soft)
//   F2/G2    api.teamWorks(true) → /api/team-works?include_closed=1 (同源复用)
//   F3       fetch('/api/workers/token-usage')
//
// 轮询纪律 (§4.1, 原样保留): 全组件单一定时器; 请求节奏恒 5s 一轮
// (POLL_MS = 5000), document.hidden 跳过, visibilitychange 恢复立即刷新,
// 卸载 clearInterval + removeEventListener; 定时器本体 1s 心跳驱动倒计时
// 本地每秒递减与 updated pill。每路独立 {data,error,loading}, 某路失败只塌
// 该模块, 禁止整页白屏; 失败路同时点亮页级 stale 提示。
// ════════════════════════════════════════════════════════════════════

// 口径源 TasksBoardView.jsx:49-58 formatTokens — 勿改语义。
// [en] Local copy by explicit adjudication (PLAN-X §2.5): extracting a shared
//      module would violate the §3.2 whitelist and break the test_issue58_tokens
//      source anchor — do NOT "deduplicate" this.
function fmtTokens(n) {
  if (typeof n !== 'number' || !Number.isFinite(n) || n <= 0) return '0'
  if (n < 1000) return String(n)
  if (n < 1e6) return n.toLocaleString('en-US')
  if (n < 1e9) return (n / 1e6).toFixed(1) + 'M'
  return (n / 1e9).toFixed(1) + 'B'
}

// 口径源 TasksBoardView.jsx:58-62 formatCost — 勿改语义 (PLAN-X §2.5 同款局部实现裁决)。
function fmtCost(usd) {
  const v = (typeof usd === 'number' && Number.isFinite(usd)) ? usd : 0
  if (v > 0 && v < 0.01) return '<$0.01'
  return '$' + v.toFixed(2)
}

// 口径源 TasksBoardView.jsx:355-363 runStatus 类名口径 — 勿改语义 (同上裁决)。
// 只取 dashboard 用到的四态 + 兜底; 文案走 dashboard.* 词条。
function runBadge(s) {
  if (s === 'ACTIVE') return { cls: 'badge-blue', pulse: true }
  if (s === 'HOLD') return { cls: 'badge-yellow' }
  if (s === 'CLOSED') return { cls: 'badge-green' }
  if (s === 'ABORTED') return { cls: 'badge-red' }
  return { cls: 'badge-slate' }
}

// epoch 秒 → MM-DD HH:mm (同 ScheduleView formatSchedTime 口径, 本地化不建词条)
function fmtTime(epoch) {
  if (!epoch) return '—'
  const d = new Date(epoch * 1000)
  if (Number.isNaN(d.getTime())) return String(epoch)
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// MM:SS 液晶格式 (恒 5 字符)
function fmtMMSS(s) {
  const v = Math.max(0, Math.round(s))
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(Math.floor(v / 60))}:${pad(v % 60)}`
}

// ── 链步骤序列 (四段语义, 口径原样保留) ──
// 顺序 = 当前→待执行→已完成→已放弃 (TODO.md 原序即链真实推进序)。
// sem = 后端 status_sem [family, token|自由文本, badgeCls] (issue #146 契约)。
export function todoSteps(todo) {
  const steps = []
  if (!todo) return steps
  if (todo.current) {
    steps.push({ kind: 'current', title: todo.current.title || '', sem: todo.current.status_sem || null })
  }
  for (const p of (Array.isArray(todo.pending) ? todo.pending : [])) {
    steps.push({ kind: 'pending', title: p.title || '', sem: p.status_sem || null })
  }
  for (const d of (Array.isArray(todo.done_lines) ? todo.done_lines : [])) {
    steps.push({ kind: 'done', title: d.title || d.raw || '' })
  }
  for (const d of (Array.isArray(todo.dropped_lines) ? todo.dropped_lines : [])) {
    steps.push({ kind: 'dropped', title: d.title || d.raw || '' })
  }
  return steps
}

// >12 步窗口折叠: 当前点必在窗内 = 前3+当前+后4 (≤8 点);
// 头部已完成段折左 +N, 尾部待执行段折右 +N; 无当前 → 前 8 + 右 +N。
export function stepWindow(steps) {
  const n = steps.length
  if (n <= 12) return { left: 0, items: steps.map((s, i) => ({ s, i })), right: 0 }
  const ci = steps.findIndex((s) => s.kind === 'current')
  if (ci < 0) {
    return { left: 0, items: steps.slice(0, 8).map((s, i) => ({ s, i })), right: n - 8 }
  }
  const start = Math.max(0, ci - 3)
  const end = Math.min(n, ci + 5)
  return {
    left: start,
    items: steps.slice(start, end).map((s, i) => ({ s, i: i + start })),
    right: n - end,
  }
}

// 点样式四段语义; 状态色只走 accent/ok/warn/bad token。
function stepDotCls(s) {
  if (s.kind === 'current') {
    const tok = s.sem && s.sem[1]
    if (tok === 'blocked') return 'bg-warn'
    if (tok === 'failed') return 'bg-bad'
    if (tok === 'completed') return 'bg-ok/70'
    return 'bg-accent ring-2 ring-accent/30 animate-pulse' // working/waiting_sub/未知
  }
  if (s.kind === 'pending') return 'bg-transparent border border-line'
  if (s.kind === 'done') return 'bg-ok/70'
  return 'bg-transparent border border-dashed border-dim/60' // dropped
}

// 口径源 WorkersView.jsx:124-128 avatarSrc — 勿 import 跨视图, 同款局部实现
// (复用已有头像: 裸文件名 → /api/workers/<n>/avatar; 无/坏值 → null 走
// initials 占位)。
function avatarSrc(name, avatar) {
  if (!name || typeof avatar !== 'string') return null
  if (!avatar) return null
  if (avatar.startsWith('data:')) return null
  return `/api/workers/${encodeURIComponent(name)}/avatar`
}

// 占位符首字符 (口径源 WorkersView.jsx avatarInitial, 同款局部实现)
function avatarInitial(name) {
  const c = (name || '').trim()[0]
  return c && /[A-Za-z0-9]/.test(c) ? c.toUpperCase() : '?'
}

// 收件箱聚合 (纯函数, 供守护测试): pending/running/paused/hold 全量计数;
// done 仅计 COALESCE(finished_at, updated_at) >= now-24h 的行
// (字段实证 mw/schedule.py:89 finished_at 列, mark_done 写 finished_at)。
export function aggregateInbox(tasks, nowSec) {
  const c = { pending: 0, running: 0, paused: 0, hold: 0, done24h: 0 }
  const cutoff = nowSec - 24 * 3600
  for (const t of (Array.isArray(tasks) ? tasks : [])) {
    if (t.status === 'pending') c.pending++
    else if (t.status === 'running') c.running++
    else if (t.status === 'paused') c.paused++
    else if (t.status === 'hold') c.hold++
    else if (t.status === 'done') {
      const ts = (t.finished_at != null ? t.finished_at : t.updated_at) || 0
      if (ts >= cutoff) c.done24h++
    }
  }
  return c
}

// 最近收口 (纯函数): **先过滤** CLOSED/ABORTED (include_closed 响应含
// ACTIVE/HOLD 行, 其 closed_at 为 NULL — PLAN-X §2.8 AC-D7 修正), 再按
// closed_at 降序取 top5 (不足按实际)。
export function recentClosed(runs, top = 5) {
  return (Array.isArray(runs) ? runs : [])
    .filter((r) => r && (r.status === 'CLOSED' || r.status === 'ABORTED') && r.closed_at != null)
    .sort((a, b) => b.closed_at - a.closed_at)
    .slice(0, top)
}

// 活体去重 (纯函数): live[] 按 profile 去重 ⇒ 名单。
// CC轮 §4.1 (worker 永不回空闲修复): 仅计入 thinking===true 的条目 ——
// sse_bridge 终态事件把 thinking 置 False (sse_bridge.py:291), 完成即自动
// 回空闲区; 长工具调用空窗 thinking 保持 True ⇒ 不误伤。thinking!==true
// 一律不入活跃集 (验收口径: 终态后 ≤5s 回空闲, 故不加 ts 宽限窗 ——
// 终态事件同样刷新 last_event_ts, OR 窗会把回空闲推迟 120s)。
export function liveProfiles(live) {
  const seen = new Set()
  const out = []
  for (const w of (Array.isArray(live) ? live : [])) {
    const p = w && w.profile
    if (!p || seen.has(p)) continue
    if (w.thinking !== true) continue
    seen.add(p)
    out.push(p)
  }
  return out
}

// Run token ranked list 数据 (纯函数): 过滤 CLOSED/ABORTED →
// created_at DESC 前 10 (≥10 恰好 10 项, <10 按实际)。
// source==='unavailable' ⇒ missing 语义 (不进数值, 渲染 '—' 无 bar)。
export function recentTokenRuns(runs, top = 10) {
  return (Array.isArray(runs) ? runs : [])
    .filter((r) => r && (r.status === 'CLOSED' || r.status === 'ABORTED'))
    .sort((a, b) => (b.created_at || 0) - (a.created_at || 0))
    .slice(0, top)
    .map((r) => {
      const tt = r.token_total || {}
      const missing = tt.source === 'unavailable' || (!r.token_total && tt.source !== 'api' && tt.source !== 'partial')
      return {
        run_id: r.run_id,
        // display_title 口径 (main 裁决: 各展示位换 display_title 兜底 initial_task)
        name: r.display_title || r.initial_task || '—',
        missing,
        partial: tt.source === 'partial',
        tokens: missing ? null : (tt.total_tokens || 0),
        cost: missing ? null : (tt.estimated_cost_usd || 0),
        captured: tt.captured || 0,
        missingCards: tt.missing || 0,
      }
    })
}

// worker 24h token ranked list 数据 (纯函数)。
// 输入 = /api/workers/token-usage 的 profile→usage map; source==='none' 或
// total_tokens 非数值 ⇒ missing 语义 ('—', 绝不画 0)。排序 = profile 字典序。
export function workerTokenItems(usageMap) {
  if (!usageMap) return []
  return Object.values(usageMap)
    .filter((w) => w && w.profile)
    .sort((a, b) => a.profile.localeCompare(b.profile))
    .map((w) => {
      const missing = w.source === 'none' || typeof w.total_tokens !== 'number'
      return {
        name: w.profile,
        missing,
        partial: false,
        tokens: missing ? null : w.total_tokens,
        cost: null, // worker 口径无成本换算 (REQ R-C Out: 不做金额), tooltip 只显 tokens
      }
    })
}

// 活跃口径 (纯函数, OQ-5 落地): 活跃 = team_work_active
// 段当前卡承接 worker ∪ /api/workers/live live[] profile。返回 [{name, viaRun}]
// (viaRun=true 表示有进行中 run 的卡 ⇒ 状态文案「执行中」+ 卡数; 否则 SSE 活体)。
export function activeWorkers(twa, live) {
  const out = []
  const seen = new Set()
  const assignee = twa && twa.current_card_assignee
  if (assignee && !seen.has(assignee)) {
    seen.add(assignee)
    out.push({ name: assignee, viaRun: true, cardCount: twa.card_count || 0 })
  }
  for (const p of liveProfiles(live)) {
    if (seen.has(p)) continue
    seen.add(p)
    out.push({ name: p, viaRun: false, cardCount: 0 })
  }
  return out
}

// ── issue #235: 持续时间 / 最近一次输出 两纯函数 (vm 直测口径) ──
// 持续时间: 当前卡 started_at (epoch 秒) → "42s" / "23m" / "1h 23m"。
// started_at 缺失/非法 (None/0/非数) ⇒ null ⇒ 前端不渲染该行; 时钟回拨
// 负值钳 0。单位用 s/m/h 通用记法, 零 i18n 新键。
export function formatCardDuration(startedAt, nowSec) {
  if (typeof startedAt !== 'number' || !isFinite(startedAt) || startedAt <= 0) return null
  const sec = Math.max(0, Math.floor(nowSec - startedAt))
  if (sec < 60) return `${sec}s`
  const m = Math.floor(sec / 60)
  if (m < 60) return `${m}m`
  return `${Math.floor(m / 60)}h ${m % 60}m`
}

// 最近一次输出截断 (裁定 §2.2 默认口径: 当前卡 result 字段, 空则不渲染
// 该行): 折叠连续空白为单空格后截断 n 字符加省略号; 空/全空白 ⇒ null。
export function truncateOutput(s, n = 160) {
  const v = String(s == null ? '' : s).replace(/\s+/g, ' ').trim()
  if (!v) return null
  return v.length > n ? v.slice(0, n) + '…' : v
}

// ── 卡壳: 标题 + 点击跳转 + 每模块独立 loading/error 占位 ──
function CardFrame({ title, right, onOpen, loading, error, onRetry, children }) {
  const { t } = useTranslation()
  return (
    <section className="bg-panel border border-line rounded-2xl p-4 flex flex-col min-h-[180px] min-w-0">
      <div className="flex items-center justify-between gap-2 mb-3">
        <h2 className="text-[15px] font-semibold text-ink border-l-[3px] border-accent pl-2">{title}</h2>
        <div className="flex items-center gap-2 min-w-0">
          {right && <span className="text-xs text-dim font-mono tabular-nums truncate">{right}</span>}
          {onOpen && (
            <button onClick={onOpen} className="btn-ghost btn-sm shrink-0" title={title}>→</button>
          )}
        </div>
      </div>
      {loading && !error ? (
        <div className="flex-1 space-y-2" aria-busy="true">
          <div className="h-4 rounded bg-line animate-pulse" />
          <div className="h-4 rounded bg-line animate-pulse w-3/4" />
          <div className="h-4 rounded bg-line animate-pulse w-1/2" />
          <p className="text-[11px] text-dim">{t('dashboard.loading')}</p>
        </div>
      ) : error ? (
        <div className="flex-1 flex flex-col items-start justify-center gap-2">
          <p className="text-xs text-dim">{t('dashboard.error')}</p>
          <button onClick={onRetry} className="btn-ghost btn-sm">{t('dashboard.retry')}</button>
        </div>
      ) : children}
    </section>
  )
}

// worker 头像: 复用 .wcard-avatar-ph 占位样式 (WorkersView 同款口径的局部
// 实现), 404/无 avatar → initials 占位, 无破图无 console error。
// live 变体 = .wcard-avatar-live 呼吸边框 (prefers-reduced-motion 降级静态环)。
function WorkerAvatar({ name, avatar, size = 24, live = false }) {
  const [broken, setBroken] = useState(false)
  useEffect(() => { setBroken(false) }, [avatar])
  const src = avatarSrc(name, avatar)
  return (
    <span
      className={`inline-block rounded-full overflow-hidden shrink-0 ${live ? 'wcard-avatar-live' : ''}`}
      style={{ width: size, height: size }}
    >
      {src && !broken ? (
        <img src={src} alt="" onError={() => setBroken(true)}
          className="w-full h-full object-cover block" />
      ) : (
        <span className="wcard-avatar-ph" style={{ fontSize: Math.round(size * 0.42) }}>
          {avatarInitial(name)}
        </span>
      )}
    </span>
  )
}

// ── C KPI tile (UX-DESIGN §2.1/§4.3): 可点击跳转, focus-visible 环由 btn 基类 ──
function KpiTile({ label, value, base, warn, onClick }) {
  return (
    <button onClick={onClick}
      className="text-left p-4 border-r border-b border-line/60 last:border-r-0
                 hover:bg-panel2/60 transition-colors min-w-0">
      <div className="text-[12.5px] text-dim truncate">{label}</div>
      <div className={`font-mono tabular-nums text-[30px] font-semibold tracking-[-.03em] leading-tight mt-0.5
                       ${warn ? 'text-warn' : 'text-ink'}`}>
        {value}
      </div>
      {base && <div className="text-[12px] text-dim truncate mt-0.5">{base}</div>}
    </button>
  )
}

// ── F1 收件箱分段 share bar + 图例 (UX-DESIGN §2.3 F1, 替代环图 H1/H6) ──
// 编码阶梯: 人眼比较角度最差 → 分段条 + 图例行; 中心不再有混合总数 (H1)。
// hold 段 warn 色 (§3.1: warn 只给需要处理的事)。
function InboxShareBar({ inbox }) {
  const { t } = useTranslation()
  const segs = [
    { k: 'pending', v: inbox.pending, sw: 'bg-accent', label: t('dashboard.c3_pending') },
    { k: 'running', v: inbox.running, sw: 'bg-ok', label: t('dashboard.c3_running') },
    { k: 'paused', v: inbox.paused, sw: 'bg-dim/60', label: t('dashboard.c3_paused') },
    { k: 'hold', v: inbox.hold, sw: 'bg-warn', label: t('dashboard.c3_hold') },
    { k: 'done24h', v: inbox.done24h, sw: 'bg-violet', label: t('dashboard.c3_done_24h') },
  ]
  const total = segs.reduce((a, s) => a + s.v, 0)
  return (
    <div className="flex flex-col flex-1 min-h-0">
      <div className="flex gap-[3px] h-2.5 my-2.5" aria-hidden="true">
        {total === 0
          ? <span className="flex-1 rounded-full bg-line/70" />
          : segs.filter((s) => s.v > 0).map((s) => (
              <span key={s.k} className={`rounded-full ${s.sw}`} style={{ flexGrow: s.v }} />
            ))}
      </div>
      <div className="flex flex-col">
        {segs.map((s) => (
          <div key={s.k} className="flex items-center gap-2 h-8 text-[13px]">
            <span className={`w-2.5 h-2.5 rounded-[3px] shrink-0 ${s.sw}`} aria-hidden="true" />
            <span className="text-ink truncate">{s.label}</span>
            <b className="ml-auto font-medium font-mono tabular-nums">{s.v}</b>
          </div>
        ))}
      </div>
    </div>
  )
}

// ── F2/F3 ranked list (UX-DESIGN §2.3, 替代竖向柱图 H2/H6) ──
// 行 = 名字(truncate+title 全文) + 底部 3px share bar + token 数右对齐;
// missing ⇒ '—' 无 bar (禁假 0); tooltip: 精确 token · 成本 · partial 注记。
function RankedList({ items, emptyText, onRow, showCost }) {
  const { t } = useTranslation()
  if (!items.length) {
    return (
      <div className="flex-1 flex items-center justify-center min-h-[120px] text-xs text-dim">
        {emptyText}
      </div>
    )
  }
  const vals = items.filter((it) => !it.missing).map((it) => it.tokens || 0)
  const max = vals.length ? Math.max(...vals) : 0
  return (
    <div className="flex flex-col flex-1 min-h-0 max-h-[300px] overflow-auto pr-1">
      {items.map((it) => {
        const tip = it.missing
          ? `${it.name} · ${t('dashboard.chart_no_data')}`
          : `${it.name} · ${it.tokens.toLocaleString('en-US')} tokens`
            + (it.cost != null ? ` · ${fmtCost(it.cost)}` : '')
            + (it.partial ? ` (${it.captured}/${it.captured + it.missingCards})` : '')
        const pct = (it.missing || !max) ? 0 : Math.max(2, (it.tokens / max) * 100)
        return (
          <button key={it.run_id || it.name} onClick={onRow} title={tip}
            className="relative grid grid-cols-[1fr_auto] items-center gap-2 px-2 pt-1.5 pb-2.5
                       rounded-[10px] text-left hover:bg-panel2/60 transition-colors">
            <span className="text-[13px] text-ink truncate min-w-0" title={it.name}>{it.name}</span>
            <span className="text-[13px] text-right font-mono tabular-nums text-ink">
              {it.missing ? '—' : fmtTokens(it.tokens)}
              {showCost && !it.missing && it.cost != null && (
                <small className="block text-[11px] text-dim">{fmtCost(it.cost)}</small>
              )}
            </span>
            <span className="absolute left-2 right-2 bottom-[3px] h-[3px] rounded-full bg-line/70" aria-hidden="true">
              <span className="absolute inset-y-0 left-0 rounded-full bg-accent/75" style={{ width: `${pct}%` }} />
            </span>
          </button>
        )
      })}
    </div>
  )
}

// ── D' 工作中 worker 紧凑行 (UX-DESIGN §2.3 D', 替代 64px 大卡 H5) ──
// 24px live 头像 + 名字 + 当前卡标题 + 时长 + [对话]; 数据缺失行内项不渲染。
function WorkerRow({ name, avatar, taskTitle, startedAt, onChat, t }) {
  const duration = formatCardDuration(startedAt, Date.now() / 1000)
  return (
    <div className="flex items-center gap-2.5 h-11 rounded-xl border border-line bg-canvas px-2.5 min-w-0">
      <WorkerAvatar name={name} avatar={avatar} size={24} live />
      <span className="text-[13px] font-semibold text-ink shrink-0 max-w-[40%] truncate" title={name}>{name}</span>
      {taskTitle && (
        <span className="text-xs text-dim truncate flex-1 min-w-0" title={taskTitle}>{taskTitle}</span>
      )}
      {!taskTitle && <span className="flex-1" />}
      {duration && <span className="text-[11px] text-dim font-mono tabular-nums shrink-0">{duration}</span>}
      <button onClick={() => onChat && onChat(name)} className="btn-ghost btn-sm shrink-0">
        {t('dashboard.enter_chat')}
      </button>
    </div>
  )
}

// ── G1 空闲 worker chip (UX-DESIGN §2.3 G1) ──
function IdleChip({ name, avatar, onChat, t }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel px-2.5 py-1 text-[13px] min-w-0">
      <WorkerAvatar name={name} avatar={avatar} size={20} />
      <span className="text-ink truncate max-w-[140px]" title={name}>{name}</span>
      <button onClick={() => onChat && onChat(name)} className="text-accent text-xs font-semibold shrink-0">
        {t('dashboard.enter_chat')}
      </button>
    </span>
  )
}

export default function DashboardView({ onNavigate, onWorkerChat }) {
  const { t, i18n } = useTranslation()
  const [c1, setC1] = useState({ hb: null, st: null, loading: true, error: false })
  const [c2, setC2] = useState({ data: null, loading: true, error: false })
  const [c3, setC3] = useState({ data: null, loading: true, error: false })
  const [c4, setC4] = useState({ data: null, loading: true, error: false })
  const [c5, setC5] = useState({ data: null, loading: true, error: false })
  // 活跃口径第二路: /api/tasks?fields=active 的 team_work_active 段 (轻量 ~1KB)
  const [c6, setC6] = useState({ data: null, loading: true, error: false })
  // 各链 TODO 步骤数据 run_id → { todo, stale }
  // (GET /api/team-work/<run>/todo, 与任务计划弹窗同源, fail-soft: 单链失败
  // 只降级该卡, 有旧数据打 stale 标记继续展示, 无缓存走占位)。
  const [c2todos, setC2todos] = useState({})
  // worker 近 24h token (GET /api/workers/token-usage): data = profile →
  // {total_tokens, source} map; error 态供 ranked list 卡错误占位 + 重试,
  // 失败只塌该模块不阻塞其他区块 (每卡独立口径)。
  const [tokenUsage, setTokenUsage] = useState({ data: null, loading: true, error: false })
  // 立即开始二次确认 + 请求态 + Toast; 归零 2s 本地表现 (前端本地驱动不等轮询)。
  const [confirmRun, setConfirmRun] = useState(false)
  const [runNowPending, setRunNowPending] = useState(false)
  const [toast, setToast] = useState(null)
  const [zeroFired, setZeroFired] = useState(false)
  // worker 名单 + 头像 + 在线计数: /api/workers 全量**仅首屏一次** (载荷红线:
  // 含 api_key 明文回显, 禁入 5s 轮询); null = 未回, 静默降级
  // (头像走 initials 占位, 计数 '—'), 失败不塌 worker 区。
  const [registry, setRegistry] = useState(null)
  // 倒计时本地每秒递减的心跳: 显示值 = ends_at - nowMs, 每轮 5s 轮询
  // 用服务端 snapshot 的 ends_at 校准。
  const [nowMs, setNowMs] = useState(() => Date.now())
  // stale 态 (UX-DESIGN §4.2 新增): 每路成功/失败标记; 任一路失败 ⇒ 页级
  // stale_note 一条 + 数据区 opacity-40 (旧数据继续显示); 重试成功即恢复。
  const [staleFlags, setStaleFlags] = useState({})
  const markStale = (k, bad) => setStaleFlags((s) => (s[k] === bad ? s : { ...s, [k]: bad }))
  // Live pill「updated Xs ago」: 任一路成功回包即刷新时间戳 (§4.1)
  const [lastUpdated, setLastUpdated] = useState(null)
  const markFresh = () => setLastUpdated(Date.now())

  // ── 每路独立 catch, 互不阻塞 ──
  const refreshC1 = () => {
    api.heartbeat()
      .then((d) => { setC1((s) => ({ ...s, hb: d, loading: false, error: false })); markStale('c1', false); markFresh() })
      .catch(() => setC1((s) => ({ ...s, hb: null }))) // 灯降级 unknown 灰, 不算模块级错
    api.scheduleState()
      .then((d) => { setC1((s) => ({ ...s, st: d, loading: false, error: false })); markStale('c1', false); markFresh() })
      .catch(() => setC1((s) => ({ ...s, st: null })))
  }
  const refreshC2 = () => {
    api.teamWorks()
      .then((d) => {
        const runs = d?.team_works || []
        setC2({ data: runs, loading: false, error: false })
        markStale('c2', false); markFresh()
        // 每 ACTIVE 链追加拉 todo 步骤 (与弹窗同源端点, 搭 refreshAll
        // 单定时器节奏, 不另起定时器)。teamWorkTodo 自身 fail-soft 不抛;
        // 单链失败只降级该卡 (保留旧数据打 stale)。
        for (const r of runs) {
          api.teamWorkTodo(r.run_id).then((td) => {
            setC2todos((prev) => {
              if (td && td.ok && td.exists && td.todo) {
                return { ...prev, [r.run_id]: { todo: td.todo, stale: false } }
              }
              const old = prev[r.run_id]
              return old ? { ...prev, [r.run_id]: { ...old, stale: true } } : prev
            })
          })
        }
      })
      .catch(() => { setC2((s) => ({ ...s, loading: false, error: true })); markStale('c2', true) })
  }
  const refreshC3 = () => {
    api.scheduleList()
      .then((d) => { setC3({ data: d?.tasks || [], loading: false, error: false }); markStale('c3', false); markFresh() })
      .catch(() => { setC3((s) => ({ ...s, loading: false, error: true })); markStale('c3', true) })
  }
  const refreshC4 = () => {
    fetch('/api/workers/live')
      // REVIEW-X M-2: 同款 j(r) 错误处理 (api.js:25-37) — 非 2xx 必须 throw 落
      // catch 进错误态, 否则 4xx/5xx+合法 JSON 会静默降级为空态
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then((d) => { setC4({ data: d || { live: [] }, loading: false, error: false }); markStale('c4', false); markFresh() })
      .catch(() => { setC4((s) => ({ ...s, loading: false, error: true })); markStale('c4', true) })
  }
  const refreshC5 = () => {
    // 存原始 runs 数组: 同一响应喂 G2 (recentClosed) 与 F2 ranked list
    // (recentTokenRuns), 不重复请求。
    api.teamWorks(true)
      .then((d) => { setC5({ data: d?.team_works || [], loading: false, error: false }); markStale('c5', false); markFresh() })
      .catch(() => { setC5((s) => ({ ...s, loading: false, error: true })); markStale('c5', true) })
  }
  const refreshC6 = () => {
    // 活跃口径 run 侧 (OQ-5): team_work_active 段; 失败静默降级
    // (worker 区仍以 live[] 判活跃), 不塌 worker 模块。
    fetch('/api/tasks?fields=active')
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then((d) => { setC6({ data: d || null, loading: false, error: false }); markStale('c6', false); markFresh() })
      .catch(() => { setC6((s) => ({ ...s, loading: false, error: true })); markStale('c6', true) })
  }
  const refreshC7 = () => {
    // 24h worker token ranked list 源; 端点失败 → error 态, 模块显示错误
    // 占位 + 重试, 不阻塞其他区块。
    fetch('/api/workers/token-usage')
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then((d) => {
        const m = {}
        for (const w of (d && Array.isArray(d.workers) ? d.workers : [])) {
          if (w && w.profile) m[w.profile] = w
        }
        setTokenUsage({ data: m, loading: false, error: false }); markStale('c7', false); markFresh()
      })
      .catch(() => { setTokenUsage((s) => ({ ...s, loading: false, error: true })); markStale('c7', true) })
  }
  const refreshAll = () => {
    refreshC1(); refreshC2(); refreshC3(); refreshC4(); refreshC5(); refreshC6(); refreshC7()
  }

  useEffect(() => {
    const POLL_MS = 5000
    let lastPoll = Date.now()
    const tick = () => {
      setNowMs(Date.now())
      if (document.hidden) return // 隐藏即跳过
      if (Date.now() - lastPoll >= POLL_MS) {
        lastPoll = Date.now()
        refreshAll()
      }
    }
    refreshAll() // 挂载立即一次
    // 名单/头像首屏一次 (非定时器, 不进 refreshAll — 载荷红线)
    fetch('/api/workers')
      .then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json() })
      .then((d) => setRegistry(d?.workers || {}))
      .catch(() => setRegistry({}))
    const timer = setInterval(tick, 1000)
    // REVIEW-X P-2: 恢复刷新同步 lastPoll, 防恢复后 ≤1s 内 tick 双发一轮
    const onVis = () => { if (!document.hidden) { lastPoll = Date.now(); refreshAll() } }
    document.addEventListener('visibilitychange', onVis)
    return () => {
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVis)
    }
  }, [])

  // ── A/B/C/D 派生 ──
  const reaper = c1.hb == null ? 'unknown' : (c1.hb.reaper_alive === true ? 'alive' : 'dead')
  // REVIEW-X M-1: 与顶栏 App.jsx:245 完全同款 dot-ok/dot-bad/dot-dim
  // (bg-green/bg-red/bg-slate 系不存在的类, dist 无规则 ⇒ 透明点)
  const reaperDot = reaper === 'alive' ? 'dot-ok' : reaper === 'dead' ? 'dot-bad' : 'dot-dim'
  const reaperText = reaper === 'alive' ? t('dashboard.c1_reaper_alive')
    : reaper === 'dead' ? t('dashboard.c1_reaper_dead') : t('dashboard.c1_reaper_unknown')
  const cd = c1.st?.countdown || null
  const cdRemaining = cd && cd.active && cd.ends_at != null
    ? Math.max(0, Math.round(cd.ends_at - nowMs / 1000))
    : null
  const cdActive = cdRemaining != null
  // 进度条分母: snapshot total_s (impl-be 625df18 只增键), 常量 300 兜底
  const cdTotalS = (cd && typeof cd.total_s === 'number' && cd.total_s > 0) ? cd.total_s : 300
  // 归零瞬间 2s 本地表现: 前端本地状态驱动不等轮询, 2s 后以服务端 snapshot 为准。
  // zeroFired 复位独立于 cdActive —— 2s 窗口内若轮询先回 idle (cdActive 转
  // false), 定时器不清除不复位, 00:00 pulse 恒满 2s 后才复位。
  // zeroTimerRef 兼作去重闩: 窗口内 effect 重跑 (deps 变化) 不重复起定时器。
  const zeroTimerRef = useRef(null)
  useEffect(() => {
    if (cdActive && cdRemaining === 0 && zeroTimerRef.current == null) {
      setZeroFired(true)
      zeroTimerRef.current = setTimeout(() => {
        zeroTimerRef.current = null
        setZeroFired(false)
      }, 2000)
    }
    return undefined
  }, [cdActive, cdRemaining])
  // 卸载兜底: 清掉仍在跑的 2s 定时器 (防 unmount 后 setState)
  useEffect(() => () => {
    if (zeroTimerRef.current) clearTimeout(zeroTimerRef.current)
  }, [])
  const cdDisplay = cdActive ? fmtMMSS(cdRemaining) : (zeroFired ? '00:00' : '--:--')
  // 递减语义 (剩余占比); 归零跳满 100% bg-ok (「任务已发射」反差语义)
  const cdBarPct = zeroFired ? 100
    : cdActive ? Math.min(100, Math.max(0, (cdRemaining / cdTotalS) * 100))
    : 0
  // 立即开始可点条件 = 后端 _condition_ok 同源口径:
  // countdown.active && busy_reason==null && auto_execute
  const runNowEnabled = !!(cdActive && c1.st && c1.st.busy_reason == null && c1.st.auto_execute)
  // issue#272-C7r Q6: parallel_limit / workspace_busy 显式区分 (与 ScheduleView 同口径)
  const runNowHint = !cdActive ? t('dashboard.r5_run_now_off_idle')
    : (c1.st && c1.st.busy_reason === 'parallel_limit')
      ? t('schedule.busy_hint_parallel_limit')
    : (c1.st && c1.st.busy_reason === 'workspace_busy')
      ? t('schedule.busy_hint_workspace_busy')
    : (c1.st && c1.st.busy_reason === 'gateway_busy' && !c1.st.running_task_id)
      ? t('schedule.busy_hint_gateway')
    : (c1.st && c1.st.busy_reason != null) ? t('schedule.busy_hint')
    : !(c1.st && c1.st.auto_execute) ? t('dashboard.r5_run_now_off_auto')
    : t('dashboard.r5_run_now')
  const doRunNow = async () => {
    setConfirmRun(false)
    setRunNowPending(true)
    try {
      await api.scheduleRunNow()
      setToast({ msg: t('dashboard.r5_run_now_ok'), type: 'ok' })
    } catch (e) {
      // 409: 后端 error 字段文案直接透出 (api.js j() 已提取 body.error, 已按
      // _RUN_NOW_ERRORS 本地化), 无假成功
      setToast({ msg: String(e?.message || e), type: 'bad' })
    } finally {
      setRunNowPending(false)
      refreshC1() // 成功/失败都回拉 snapshot, ≤5s 内以服务端态渲染
    }
  }

  // 状态词 (AC-R2-3 硬约束): 只复用 tboard.todo_status_* 词表; status_sem[1]
  // 未命中词表 (fallback 自由文本, issue #146) 原样透传, 不新造同义词。
  const statusWord = (sem) => {
    const tok = sem && sem[1]
    if (typeof tok !== 'string' || !tok) return '—'
    const key = `tboard.todo_status_${tok}`
    return i18n.exists(key) ? t(key) : tok
  }
  const statusBadge = (sem) => (sem && typeof sem[2] === 'string' && sem[2]) || 'badge-slate'

  // ── 收件箱 / token / 收口派生 ──
  const inbox = c3.data ? aggregateInbox(c3.data, Date.now() / 1000) : null

  const tokenItems = useMemo(() => recentTokenRuns(c5.data), [c5.data])
  const closedList = useMemo(() => recentClosed(c5.data), [c5.data])

  // ── worker 派生 (OQ-5: team_work_active ∪ live[]) ──
  // issue#272-C7r: 消费 team_work_actives 列表 (多 run 并行)。回落: 列表缺失/空时
  // 回落旧单键 team_work_active (旧后端配新 dist 不崩)。
  const twaList = (c6.data && Array.isArray(c6.data.team_work_actives) && c6.data.team_work_actives.length > 0)
    ? c6.data.team_work_actives
    : (c6.data && c6.data.team_work_active ? [c6.data.team_work_active] : [])
  const twa = twaList[0] || null  // 首元素 (向后兼容: activeWorkers/runTitleOf 等旧消费方)
  const actives = useMemo(() => activeWorkers(twa, c4.data && c4.data.live), [twa, c4.data])
  const activeNames = new Set(actives.map((w) => w.name))
  const registryList = registry
    ? Object.entries(registry).map(([name, e]) => ({
        name, avatar: (e && e.avatar) || '', online: !!(e && e.online),
      }))
    : []
  // 两态映射 (main 裁决 4, 硬口径): live[]/team_work_active 命中 = 工作中;
  // registry online 且不在上集合 = 空闲; offline/缺席 = 不渲染。
  // 排序 = 工作中在前、空闲在后, 各自 name 字典序 (稳定)。
  const workingWorkers = [...actives].sort((a, b) => a.name.localeCompare(b.name))
  const idleWorkers = registryList
    .filter((w) => w.online && !activeNames.has(w.name))
    .sort((a, b) => a.name.localeCompare(b.name))
  // 当前 run 标签 = team_work_active 命中 run 的 display_title (兜底
  // initial_task); 仅 SSE 活体无 run 的 worker (viaRun=false) 不显示。
  const runTitleOf = twa ? (twa.display_title || twa.initial_task || null) : null
  const workerTokenRankItems = useMemo(() => workerTokenItems(tokenUsage.data), [tokenUsage.data])
  const onlineCount = registry ? registryList.filter((w) => w.online).length : null
  const avatarOf = (name) => (registry && registry[name] && registry[name].avatar) || ''

  // ── C KPI 条派生 ──
  const activeChains = c2.data ? c2.data.length : null
  const totalCards = c2.data ? c2.data.reduce((a, r) => a + (r.card_count || 0), 0) : 0
  const updatedSecs = lastUpdated ? Math.max(0, Math.round((nowMs - lastUpdated) / 1000)) : null
  const stale = Object.values(staleFlags).some(Boolean)

  // ── B 注意力条派生 (§0 问题规则; ≤3 chip, 无问题整行不渲染) ──
  const attentionChips = []
  if (inbox && inbox.hold > 0) {
    attentionChips.push({
      key: 'hold',
      label: t('dashboard.attention_hold', { n: inbox.hold }),
      act: t('dashboard.attention_view'),
      onAct: () => onNavigate && onNavigate('schedule'),
    })
  }
  if (reaper === 'dead') {
    attentionChips.push({
      key: 'reaper', bad: true,
      label: t('dashboard.attention_reaper'),
      act: t('dashboard.retry'),
      onAct: refreshC1,
    })
  }
  if (c1.st && c1.st.auto_execute === false) {
    attentionChips.push({
      key: 'auto',
      label: t('dashboard.attention_auto_off'),
      act: t('dashboard.attention_view'),
      onAct: () => onNavigate && onNavigate('schedule'),
    })
  }

  return (
    <div className="flex flex-col gap-4 max-w-[1600px] mx-auto">
      {/* ══ A 头部行: 标题 + Live pill (主题/语言切换在 App 全局 header) ══ */}
      <header className="flex items-center gap-3 min-h-[44px]">
        <h1 className="text-[17px] font-semibold tracking-[-.01em] text-ink">{t('nav.dashboard')}</h1>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel px-2.5 py-[3px] text-xs text-dim">
          <span className={`dot ${stale ? 'dot-dim' : 'dot-ok'} ${stale ? '' : 'animate-pulse'}`} aria-hidden="true" />
          <span>{t('dashboard.live')}</span>
          <span className="font-mono tabular-nums">
            · {updatedSecs == null ? '—' : t('dashboard.updated_ago', { n: updatedSecs })}
          </span>
        </span>
      </header>

      {/* stale 页级提示 (§4.2): 只出现一次, 不逐卡重复 */}
      {stale && (
        <div className="flex items-center gap-2 rounded-xl bg-warn/10 ring-1 ring-inset ring-warn/30 px-3 py-2 text-[12.5px] text-ink">
          <span aria-hidden="true">⚠</span>
          <span>{t('dashboard.stale_note')}</span>
        </div>
      )}

      {/* 数据区: stale 时整体变暗 (旧数据继续显示) */}
      <div className={`flex flex-col gap-4 ${stale ? 'opacity-40 transition-opacity' : ''}`}>
        {/* ══ B 注意力条 (仅有问题时出现, ≤3 chip) ══ */}
        {attentionChips.length > 0 && (
          <section aria-label={t('dashboard.attention_title')}
            className="flex flex-wrap gap-2">
            {attentionChips.map((c) => (
              <span key={c.key}
                className={`inline-flex items-center gap-2.5 rounded-xl px-3 py-1.5 text-[13px] ${
                  c.bad ? 'bg-bad/10 ring-1 ring-inset ring-bad/35' : 'bg-warn/10 ring-1 ring-inset ring-warn/35'}`}>
                <span aria-hidden="true">{c.bad ? '⛔' : '⚠'}</span>
                <span>{c.label}</span>
                <button onClick={c.onAct}
                  className="rounded-lg border border-line bg-panel px-2.5 py-0.5 text-xs font-semibold hover:border-accent/60 shrink-0">
                  {c.act}
                </button>
              </span>
            ))}
          </section>
        )}

        {/* ══ C KPI 条: 一张卡 5 tile, 发丝线分隔 (§2.2) ══ */}
        <section className="bg-panel border border-line rounded-2xl grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 overflow-hidden">
          <KpiTile label={t('dashboard.kpi_active_chains')}
            value={activeChains == null ? '—' : activeChains}
            base={activeChains > 0
              ? (twaList.length > 1
                ? t('dashboard.multi_run_active', { n: twaList.length })
                : t('dashboard.c2_cards', { n: totalCards }))
              : null}
            onClick={() => onNavigate && onNavigate('tasks-board')} />
          <KpiTile label={t('dashboard.kpi_working_workers')}
            value={c4.loading && !c4.data ? '—' : workingWorkers.length}
            base={onlineCount == null ? null : t('dashboard.c4_count', { n: onlineCount })}
            onClick={() => onNavigate && onNavigate('workers')} />
          <KpiTile label={t('dashboard.kpi_pending')}
            value={inbox ? inbox.pending : '—'}
            onClick={() => onNavigate && onNavigate('schedule')} />
          <KpiTile label={t('dashboard.kpi_hold')}
            value={inbox ? inbox.hold : '—'}
            warn={!!(inbox && inbox.hold > 0)}
            onClick={() => onNavigate && onNavigate('schedule')} />
          <KpiTile label={t('dashboard.kpi_done_24h')}
            value={inbox ? inbox.done24h : '—'}
            onClick={() => onNavigate && onNavigate('tasks-board')} />
        </section>

        {/* ══ D 发射控制 + D' 工作中 worker / E 进行中的链 (§2.2: xl 双栏 [420px,1fr]) ══ */}
        <div className="grid grid-cols-1 xl:grid-cols-[420px_1fr] gap-4 items-stretch">
          <section className="bg-panel border border-line rounded-2xl p-4 flex flex-col gap-3.5 min-w-0">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-[15px] font-semibold text-ink border-l-[3px] border-accent pl-2">
                {t('dashboard.r5_launch')}
              </h2>
              {cdActive && (
                <span className="text-xs text-dim truncate max-w-[180px]" title={cd.next_task_title || ''}>
                  {cd.next_task_title || '—'}
                </span>
              )}
            </div>
            <div className="flex items-center gap-3.5 flex-wrap">
              {/* LCD 倒计时: 375px 缩 28px (§5) */}
              <div className="inline-flex items-center justify-center rounded-[10px] border border-line
                              bg-canvas px-3 py-1.5 min-w-[7.5ch] shrink-0"
                   style={{ boxShadow: 'inset 0 1px 4px rgb(var(--c-scrim) / 0.25)' }}>
                <span className={`font-mono tabular-nums font-bold tracking-[0.08em] leading-none
                                  text-[28px] sm:text-[34px]
                                  ${cdActive || zeroFired ? 'text-accent' : 'text-dim'}
                                  ${zeroFired ? 'animate-pulse' : ''}`}
                      style={cdActive || zeroFired
                        ? { textShadow: '0 0 10px rgb(var(--c-accent) / 0.45)' } : undefined}>
                  {cdDisplay}
                </span>
              </div>
              <div className="flex flex-col gap-2 min-w-0 flex-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="inline-flex items-center gap-1.5">
                    <span className={reaperDot} aria-hidden="true" />
                    <span className="text-xs text-ink whitespace-nowrap">{reaperText}</span>
                  </span>
                  {c1.st != null && (
                    <span className={c1.st.auto_execute ? 'badge-green' : 'badge-slate'}>
                      {c1.st.auto_execute ? t('dashboard.c1_auto_on') : t('dashboard.c1_auto_off')}
                    </span>
                  )}
                </div>
                <div className="h-1.5 w-full rounded-full bg-panel2 overflow-hidden">
                  <div className={`h-full rounded-full transition-[width] duration-1000 ease-linear ${zeroFired ? 'bg-ok' : 'bg-accent'}`}
                       style={{ width: `${cdBarPct}%` }} />
                </div>
              </div>
              {/* 立即开始: 二次确认 → pending spinner → toast → 回拉 snapshot 全链路保留 */}
              <button onClick={() => setConfirmRun(true)}
                disabled={!runNowEnabled || runNowPending}
                title={runNowEnabled && !runNowPending ? t('dashboard.r5_run_now') : runNowHint}
                className={`btn btn-primary btn-sm shrink-0 ${(!runNowEnabled || runNowPending) ? 'opacity-50 cursor-not-allowed' : ''}`}>
                {runNowPending && (
                  <Icon d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
                        className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                )}
                {t('dashboard.r5_run_now')}
              </button>
            </div>
            {!cdActive && (
              <span className="text-xs text-dim truncate">{t('dashboard.c1_countdown_idle')}</span>
            )}
            {/* D' 工作中 worker 紧凑行 */}
            <div>
              <div className="flex items-center justify-between gap-2 mb-2 mt-1">
                <h3 className="text-[13.5px] font-semibold text-ink">{t('dashboard.z1_working_title')}</h3>
                <span className="text-[11px] text-dim font-mono tabular-nums">{workingWorkers.length}</span>
              </div>
              {c4.loading && !c4.error ? (
                <div className="space-y-2" aria-busy="true">
                  <div className="h-9 rounded-xl bg-line animate-pulse" />
                  <div className="h-9 rounded-xl bg-line animate-pulse w-3/4" />
                </div>
              ) : c4.error ? (
                <div className="flex flex-col items-start gap-2 py-2">
                  <p className="text-xs text-dim">{t('dashboard.error')}</p>
                  <button onClick={refreshC4} className="btn-ghost btn-sm">{t('dashboard.retry')}</button>
                </div>
              ) : workingWorkers.length === 0 ? (
                <p className="text-xs text-dim py-2">{t('dashboard.z1_empty')}</p>
              ) : (
                <div className="flex flex-col gap-2 max-h-[240px] overflow-auto pr-1">
                  {workingWorkers.map((w) => (
                    <WorkerRow key={w.name} t={t}
                      name={w.name} avatar={avatarOf(w.name)}
                      taskTitle={w.viaRun && twa ? (twa.current_card_title || runTitleOf) : null}
                      startedAt={w.viaRun && twa ? (twa.current_card_started_at ?? null) : null}
                      onChat={onWorkerChat} />
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* ══ E 进行中的链 (问题主视图, 链卡列表可滚动) ══ */}
          <CardFrame title={t('dashboard.c2_title')} loading={c2.loading} error={c2.error}
            onRetry={refreshC2} onOpen={() => onNavigate && onNavigate('tasks-board')}>
            <div className="flex flex-col gap-2 text-xs overflow-auto max-h-[320px] pr-1">
              {c2.data && c2.data.length === 0 && <p className="text-dim">{t('dashboard.c2_empty')}</p>}
              {(c2.data || []).map((r) => {
                const b = runBadge(r.status)
                // display_title 口径 (impl-be 625df18 只增键)
                const runTitle = r.display_title || r.initial_task || '—'
                const entry = c2todos[r.run_id]
                const todo = entry && entry.todo
                const steps = todo ? todoSteps(todo) : null
                const win = steps ? stepWindow(steps) : null
                const doneN = steps ? steps.filter((s) => s.kind === 'done').length : 0
                const stepWord = (s) => s.kind === 'current' ? statusWord(s.sem)
                  : s.kind === 'pending' ? t('dashboard.c2_section_pending')
                  : s.kind === 'done' ? t('dashboard.c2_section_done')
                  : t('dashboard.c2_section_dropped')
                // §4.6: blocked/failed 当前卡 ⇒ 卡头徽章同步 (不再只有点条变色)
                const curTok = todo && todo.current && todo.current.status_sem && todo.current.status_sem[1]
                return (
                  <button key={r.run_id} onClick={() => onNavigate && onNavigate('tasks-board')}
                    className="text-left border border-line rounded-xl p-3 flex flex-col gap-2 w-full
                               hover:bg-panel2/50 hover:border-accent/45 transition-[border-color] duration-150">
                    {/* 卡头: 状态徽章 + 标题 (单行截断, 全文在 title) + 卡数 */}
                    <div className="flex items-center gap-2 min-w-0">
                      <span className={`${b.cls} shrink-0`}>{r.status}</span>
                      {(curTok === 'blocked' || curTok === 'failed') && (
                        <span className={`${statusBadge(todo.current.status_sem)} shrink-0`}>
                          {statusWord(todo.current.status_sem)}
                        </span>
                      )}
                      <span className="truncate text-ink" title={r.initial_task || ''}>{runTitle}</span>
                      <span className="ml-auto shrink-0 text-[11px] text-dim font-mono tabular-nums">
                        {t('dashboard.c2_cards', { n: r.card_count ?? 0 })}
                      </span>
                    </div>
                    {steps && win ? (
                      /* 步骤点条: 每步一点, >12 步窗口折叠 +N chip */
                      <div className="flex items-center gap-1.5 flex-nowrap overflow-hidden">
                        {win.left > 0 && (
                          <span className="text-[10px] text-dim font-mono px-1 border border-line rounded shrink-0">+{win.left}</span>
                        )}
                        {win.items.map(({ s, i }) => (
                          <span key={i} title={`${i + 1}. ${s.title} · ${stepWord(s)}`}
                            className={`w-2 h-2 rounded-full shrink-0 ${stepDotCls(s)}`} />
                        ))}
                        {win.right > 0 && (
                          <span className="text-[10px] text-dim font-mono px-1 border border-line rounded shrink-0">+{win.right}</span>
                        )}
                        <span className="ml-auto shrink-0 text-[11px] text-dim font-mono tabular-nums">
                          {doneN}/{steps.length}
                        </span>
                      </div>
                    ) : (
                      /* 降级卡: todo 失败/exists=false 只降级该卡, 无错误图标不阻塞他卡 */
                      <div className="text-[11px] text-dim">{t('dashboard.c2_todo_unavailable')}</div>
                    )}
                    {todo ? (
                      /* 当前任务行: 「当前:」+ 标题 + 状态徽章 (词表 tboard.todo_status_*) */
                      <div className="flex items-center gap-2 text-xs min-w-0">
                        <span className="text-dim shrink-0">{t('dashboard.c2_current_prefix')}</span>
                        {todo.current ? (
                          <>
                            <span className="text-ink truncate" title={todo.current.title || ''}>
                              {todo.current.title || '—'}
                            </span>
                            <span className={`${statusBadge(todo.current.status_sem)} shrink-0`}>
                              {statusWord(todo.current.status_sem)}
                            </span>
                          </>
                        ) : (
                          <>
                            <span className="text-ink">—</span>
                            <span className="badge-slate shrink-0">—</span>
                          </>
                        )}
                      </div>
                    ) : (
                      /* 降级卡保留原行级信息 (current_card 摘要) */
                      <div className="text-dim">
                        {r.current_card
                          ? t('dashboard.c2_current_card', {
                              assignee: r.current_card.assignee || '—',
                              status: r.current_card.harvest_status || '—',
                            })
                          : '—'}
                      </div>
                    )}
                  </button>
                )
              })}
            </div>
          </CardFrame>
        </div>

        {/* ══ F breakdown 行 (§2.2: md 2 列 / 2xl 3 列) ══ */}
        <div className="grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-3 gap-4 items-stretch">
          <CardFrame title={t('dashboard.z2_inbox_title')} loading={c3.loading} error={c3.error}
            onRetry={refreshC3} onOpen={() => onNavigate && onNavigate('schedule')}
            right={inbox ? t('dashboard.share_bar_total', { n: inbox.pending + inbox.running + inbox.paused + inbox.hold + inbox.done24h }) : null}>
            {inbox && <InboxShareBar inbox={inbox} />}
          </CardFrame>
          <CardFrame title={t('dashboard.z2_token_title')} loading={c5.loading} error={c5.error} onRetry={refreshC5}>
            <RankedList items={tokenItems} emptyText={t('dashboard.c5_empty')}
              onRow={() => onNavigate && onNavigate('tasks-board')} showCost />
          </CardFrame>
          <CardFrame title={t('dashboard.z2_worker_token_title')}
            loading={tokenUsage.loading} error={tokenUsage.error} onRetry={refreshC7}>
            <RankedList items={workerTokenRankItems} emptyText={t('dashboard.chart_no_data')}
              onRow={() => onNavigate && onNavigate('workers')} showCost={false} />
          </CardFrame>
        </div>

        {/* ══ G 明细行 (§2.2: lg 2 列) ══ */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
          <CardFrame title={t('dashboard.r4_idle')}
            right={registry ? String(idleWorkers.length) : null}>
            {idleWorkers.length === 0 ? (
              <p className="text-[12.5px] text-dim py-2">{t('dashboard.idle_empty')}</p>
            ) : (
              <div className="flex flex-wrap gap-2">
                {idleWorkers.map((w) => (
                  <IdleChip key={w.name} t={t}
                    name={w.name} avatar={w.avatar} onChat={onWorkerChat} />
                ))}
              </div>
            )}
          </CardFrame>
          <CardFrame title={t('dashboard.c5_title')} loading={c5.loading} error={c5.error}
            onRetry={refreshC5} onOpen={() => onNavigate && onNavigate('tasks-board')}>
            <div className="flex flex-col text-xs overflow-auto max-h-64">
              {closedList && closedList.length === 0 && <p className="text-dim py-2">{t('dashboard.c5_empty')}</p>}
              {(closedList || []).map((r) => {
                const b = runBadge(r.status)
                const tt = r.token_total || {}
                const missing = tt.source === 'unavailable' || (!r.token_total && tt.source !== 'api' && tt.source !== 'partial')
                return (
                  <button key={r.run_id} onClick={() => onNavigate && onNavigate('tasks-board')}
                    className="flex items-center gap-2.5 h-10 border-b border-line/50 last:border-b-0
                               hover:bg-panel2/60 text-left">
                    <span className={`${b.cls} shrink-0`}>
                      {r.status === 'ABORTED' ? t('dashboard.c5_aborted') : t('dashboard.c5_closed')}
                    </span>
                    <span className="truncate flex-1 text-ink" title={r.initial_task || ''}>
                      {r.display_title || r.initial_task || '—'}
                    </span>
                    <span className="text-dim shrink-0 font-mono tabular-nums"
                          title={t('dashboard.closed_col_tokens')}>
                      {missing ? '—' : fmtTokens(tt.total_tokens || 0)}
                    </span>
                    <span className="text-dim shrink-0 font-mono tabular-nums">{fmtTime(r.closed_at)}</span>
                  </button>
                )
              })}
            </div>
          </CardFrame>
        </div>
      </div>

      {/* 立即开始二次确认 (与 ScheduleView 收件箱 TAB 同款组件与词条) */}
      <Confirm open={confirmRun}
        title={t('schedule.confirm.title')}
        okText={t('schedule.btn.run_now')}
        danger={false}
        text={t('schedule.confirm.body', { title: (cd && cd.next_task_title) || '—' })}
        onOk={doRunNow}
        onCancel={() => setConfirmRun(false)} />
      <Toast msg={toast?.msg} type={toast?.type || 'ok'} onDone={() => setToast(null)} />
    </div>
  )
}
