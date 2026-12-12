import React, { useEffect, useState, useCallback, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { api, fmtApiError } from '../api.js'
import { Toast, Modal, Confirm } from '../components/ui.jsx'

// ════════════════════════════════════════════════════════════════════
// ScheduleView — 收件箱 TAB (原任务排期) 视图 (issue #164, ARCH-164 §3.2)
//
// 结构: 顶栏自动执行开关 + busy 提示 / 倒计时条(进度条 + 立即执行) /
//       修改弹窗(仅 paused) / 五分组列表 (执行中 / 已挂起 / 未执行+定时
//       预览 / 已暂停 / 已完成取消)。
//
// issue #164 追加 (ENTRY-164B): 排期页不再有「新建任务」入口 —— 排期是任务
// 唯一入口, 新建统一走「发起多智能体协作」弹窗入队 (ChatView.submitTeamWork);
// 本页只保留 paused 任务的修改能力。
//
// 设计约束 (ARCH-164 §3.2):
//   1. 轮询: state 每 2s (进度条平滑) + tasks 每 5s (TasksBoardView 同档);
//      组件卸载清 timer; 任何本地写操作后立即手动刷新两接口 (AC-2.4)。
//   2. 立即执行二次确认 (AC-6.2/6.3/6.4): 复用 ui.jsx Modal, 文案含队首
//      任务标题; 按钮仅在 countdown.active 时渲染 (A11)。
//   3. 定时任务只读插入 (F9/A13): 并行调既有 api.cron.jobs(), 取启用态
//      (state==='scheduled') 且 next_run_at 非空的条目按 next_run_at 混入
//      未执行组排序; 背景色区分、无操作按钮、不写排期库。
//   4. 已完成/取消组前端仅渲染最近 50 条 (R-5 缓解, 服务端全量返回)。
//   5. 操作可见性纯函数 schedActions(status) → 按钮集 (CT7 同族纪律)。
// ════════════════════════════════════════════════════════════════════

// 操作可见性纯函数: pending→[暂停,取消]; paused→[恢复,取消,修改];
// running→[取消]; done→[]; cancelled→[删除]。
//
// issue #234: running 放开取消 —— main 中断于建 run 前时任务永久卡 running
// 且 run_id=NULL, 无任何回收路径, 占住 inbox_running 门禁阻塞下一个任务。
// running→cancelled = 操作者显式放弃; 关联 ACTIVE run 的取消由后端 409
// 拦截 (run 出口仍是看板 close/hold, 联动 hold_running_for_run 处理任务)。
//
// #244 (用户改判, 撤销 #214 旧红线): 旧口径「hold 行无操作按钮 —— 恢复走
// run 级 resume, 收件箱不提供任务级解冻入口」作废。恢复入口移入收件箱
// hold 分组行: 按钮调 run 级 resume (api.teamWorkResume, 不发明新端点);
// 遇占用 run 后端不再 409 拒绝而是登记排队 (当前 run 结束后自动恢复置队顶),
// 前端按响应 queued/was_already 如实申报。schedActions 状态机不动
// (hold 仍返回 [], resume_run 按钮在 renderTaskRow 按 status==='hold' 特判
// 渲染 —— 它是 run 级操作而非排期任务动作, 不进 schedActions 矩阵)。
export function schedActions(status) {
  if (status === 'pending') return ['pause', 'cancel']
  if (status === 'paused') return ['resume', 'cancel', 'edit']
  if (status === 'running') return ['cancel']
  if (status === 'cancelled') return ['delete']
  return []
}

// 状态徽标 (机器值 → 颜色类; 未知值降级 slate, #142 原型链防御同法)
// #214: hold 用 badge-yellow (warn) —— paused 已占 slate (灰=用户主动暂停),
// hold 是 run 冻结联动、需要「被冻住待处理」的警示感 (UX-V §2.4 / main 裁决 R-5)。
const STATE_BADGE = {
  pending: 'badge-blue',
  paused: 'badge-slate',
  hold: 'badge-yellow',
  running: 'badge-green',
  done: 'badge-purple',
  cancelled: 'badge-red',
}
export function schedStateBadge(status) {
  if (typeof status !== 'string') return 'badge-unknown'
  return Object.prototype.hasOwnProperty.call(STATE_BADGE, status)
    ? STATE_BADGE[status] : 'badge-slate'
}
export function schedStateKey(status) {
  if (typeof status !== 'string') return 'unknown'
  return Object.prototype.hasOwnProperty.call(STATE_BADGE, status) ? status : 'unknown'
}

// 优先级 tag 四色 (紧急红/高黄/普通蓝/低灰)
const PRIO_BADGE = { urgent: 'badge-red', high: 'badge-yellow', normal: 'badge-blue', low: 'badge-slate' }
export function schedPrioBadge(prio) {
  if (typeof prio !== 'string') return 'badge-slate'
  return Object.prototype.hasOwnProperty.call(PRIO_BADGE, prio) ? PRIO_BADGE[prio] : 'badge-slate'
}

// 时间格式化 MM-DD HH:mm (本地化函数, 不建词条 — cron 同纪律)
export function formatSchedTime(epoch) {
  if (!epoch) return ''
  const d = new Date(epoch * 1000)
  if (Number.isNaN(d.getTime())) return String(epoch)
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

// 剩余秒 → mm:ss
export function fmtCountdown(sec) {
  const s = Math.max(0, Math.floor(sec))
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(Math.floor(s / 60))}:${pad(s % 60)}`
}

// 五分组切分 (纯函数, 供单测): 组0 running / 组1 hold / 组2 pending /
// 组3 paused / 组4 done+cancelled。服务端已按 (组序, 组内序) 预排, 这里只切不重排。
//
// issue #197: paused 从「未执行」组独立出来 (OQ-1 裁决) —— 暂停任务必须
// 排除出待执行列表 (AC-Q197-6), 但要保留可见入口以便恢复。
// issue #214 (UX-V §2.2 / OQ-V-2 定稿): hold 独立分组 —— hold 任务不进
// 处理队列, 不能落 done, 也不能并入 pending (pending 组 = 执行队列可视化,
// 并入即视觉宣称它是下一个执行的); 显式分支置于 running 之后, 渲染时
// 置顶于「未执行」组正上方 (物理「落在待处理任务的顶部」, 语义不入队)。
export function schedGroups(tasks) {
  const g = { running: [], hold: [], pending: [], paused: [], done: [] }
  for (const t of (Array.isArray(tasks) ? tasks : [])) {
    if (t.status === 'running') g.running.push(t)
    else if (t.status === 'hold') g.hold.push(t)
    else if (t.status === 'pending') g.pending.push(t)
    else if (t.status === 'paused') g.paused.push(t)
    else g.done.push(t)
  }
  g.done = g.done.slice(0, 50)   // R-5: 底部仅渲染最近 50 条
  return g
}

// cron 预览条目混入未执行组 (A13): 按 next_run_at 与任务 added_at 同轴排序。
// cron.next_run_at 是 RFC3339 字符串, added_at 是 epoch 秒 → 统一成 ms 比较。
//
// issue #197: 排序方向改为**升序** (时间早的在上) —— 取代 A8 裁决的
// 「倒序 = 新在前」, 与「显示序 = 执行序 = 创建时间升序」同向。
export function mergePendingWithCron(pendingTasks, cronJobs) {
  const items = pendingTasks.map((t) => ({ kind: 'task', at: t.added_at * 1000, task: t }))
  for (const job of (Array.isArray(cronJobs) ? cronJobs : [])) {
    if (!job || job.state !== 'scheduled' || !job.next_run_at) continue
    const at = Date.parse(job.next_run_at)
    if (Number.isNaN(at)) continue
    items.push({ kind: 'cron', at, job })
  }
  items.sort((a, b) => a.at - b.at)   // 升序 = 时间早的在上 (#197 取代 A8)
  return items
}

const COUNTDOWN_TOTAL = 300   // 5 分钟 (与后端 COUNTDOWN_S 同值)

// 折叠箭头 (#213: 照 TasksBoardView 行 462-470 同款 16px SVG; 该组件未
// 导出, 此处复制简化版, 不新引依赖)。展开态旋转 90°, 纯装饰 aria-hidden。
function Chevron({ open }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
         className={`w-4 h-4 text-dim transition-transform shrink-0 ${open ? 'rotate-90' : ''}`}>
      <path d="M9 6l6 6-6 6" />
    </svg>
  )
}

export default function ScheduleView({ onNavigate }) {
  const { t } = useTranslation()
  const [tasks, setTasks] = useState([])
  const [state, setState] = useState(null)          // /api/schedule/state
  const [cronJobs, setCronJobs] = useState([])
  const [err, setErr] = useState('')
  const [toast, setToast] = useState(null)         // { msg, type }
  const [busy, setBusy] = useState('')             // 进行中的操作 id
  // 修改弹窗 (issue #164 追加: 仅 paused 修改; 新建入口已移除, 排期唯一入口
  // 是「发起多智能体协作」弹窗入队)
  const [formOpen, setFormOpen] = useState(false)
  const [formTask, setFormTask] = useState(null)   // 被修改的任务 (仅 paused)
  const [formDetail, setFormDetail] = useState('')
  const [formPrio, setFormPrio] = useState('normal')
  const [formErr, setFormErr] = useState('')
  const [formSaving, setFormSaving] = useState(false)
  // 立即执行二次确认
  const [confirmRun, setConfirmRun] = useState(false)
  // #213: 展开详情的任务 id 集合 (Set<task.id> 跨 5s 轮询稳定, id 不变;
  // 多行可同时展开, 不做手风琴互斥; 任务消失后残留 id 无害, 不清理)
  const [openDetail, setOpenDetail] = useState(() => new Set())
  const toggleDetail = useCallback((id) => {
    setOpenDetail((s) => {
      const next = new Set(s)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }, [])
  const tickRef = useRef(null)

  const refreshState = useCallback(() => {
    api.scheduleState().then(setState).catch(() => {})
  }, [])
  const refreshTasks = useCallback(() => {
    api.scheduleList()
      .then((d) => { setTasks(Array.isArray(d.tasks) ? d.tasks : []); setErr('') })
      .catch((e) => setErr(fmtApiError(e, t)))
  }, [t])

  // 轮询: state 2s + tasks 5s + cron 15s (cron 仅展示用, 低频); 卸载清 timer
  useEffect(() => {
    refreshState(); refreshTasks()
    api.cron.jobs().then((d) => setCronJobs(Array.isArray(d.jobs) ? d.jobs : [])).catch(() => {})
    const tState = setInterval(refreshState, 2000)
    const tTasks = setInterval(refreshTasks, 5000)
    const tCron = setInterval(() => {
      api.cron.jobs().then((d) => setCronJobs(Array.isArray(d.jobs) ? d.jobs : [])).catch(() => {})
    }, 15000)
    return () => { clearInterval(tState); clearInterval(tTasks); clearInterval(tCron) }
  }, [refreshState, refreshTasks])

  // 本地写操作后: toast → 立即手动刷新两接口 (AC-2.4 无需手动刷新)
  const afterWrite = useCallback((msgKey, type = 'ok') => {
    if (msgKey) setToast({ msg: t(msgKey), type })
    refreshState(); refreshTasks()
  }, [t, refreshState, refreshTasks])

  const act = async (id, action, okKey) => {
    if (busy) return
    setBusy(`${id}:${action}`)
    try {
      await api.scheduleAction(id, action)
      afterWrite(okKey)
    } catch (e) {
      // #234: 取消 running 任务被 409 拒 ⇒ 大概率关联 ACTIVE run (后端
      // 拦截口径), 专用文案指路「先关 run」; 其余错误仍走三态归因。
      // 竞态 409 (任务恰已完成) 同文案可接受 —— 下方 refreshTasks 立即
      // 以服务端为准重拉, 行会消失/换态。
      const msg = (action === 'cancel' && e?.status === 409)
        ? t('schedule.toast.cancel_blocked_run')
        : fmtApiError(e, t)
      setToast({ msg, type: 'bad' })
      refreshTasks()   // 409 等: 服务端为准重拉
    } finally { setBusy('') }
  }

  // #244: hold 行恢复入口 (run 级 resume, 复用既有 /hold/resume 端点)。
  // 后端语义: 无占用 ⇒ 立即恢复 (resumed_tasks 回队顶); 有占用 ⇒ 受理排队
  // (queued=true, 当前 run 结束后自动恢复)。两种成功都如实申报, 不伪装。
  const resumeRun = async (task) => {
    if (busy || !task.run_id) return
    setBusy(`${task.id}:resume_run`)
    try {
      const r = await api.teamWorkResume(task.run_id)
      afterWrite(r?.queued ? 'schedule.toast.resume_queued'
                           : 'schedule.toast.resume_run_ok')
    } catch (e) {
      setToast({ msg: fmtApiError(e, t), type: 'bad' })
      refreshTasks()
    } finally { setBusy('') }
  }

  const toggleAuto = async (v) => {
    if (busy) return
    setBusy('auto')
    try {
      await api.scheduleSettings(v)
      afterWrite(v ? 'schedule.toast.auto_on' : 'schedule.toast.auto_off')
    } catch (e) {
      setToast({ msg: fmtApiError(e, t), type: 'bad' })
      refreshState()
    } finally { setBusy('') }
  }

  const submitForm = async () => {
    const detail = formDetail.trim()
    if (!detail) { setFormErr(t('schedule.form.detail_required')); return }
    if (!formTask) return   // 防御: 弹窗只服务于 paused 修改
    setFormSaving(true); setFormErr('')
    try {
      await api.scheduleAction(formTask.id, 'update', { detail, priority: formPrio })
      setFormOpen(false)
      afterWrite('schedule.toast.saved_paused')   // AC-3.7 保持暂停提示
    } catch (e) {
      setFormErr(fmtApiError(e, t))
    } finally { setFormSaving(false) }
  }

  const doRunNow = async () => {
    setConfirmRun(false)
    try {
      await api.scheduleRunNow()
      afterWrite('schedule.toast.run_started')
    } catch (e) {
      setToast({ msg: fmtApiError(e, t), type: 'bad' })
      refreshState()
    }
  }

  const openEdit = (task) => {
    setFormTask(task); setFormDetail(task.detail || ''); setFormPrio(task.priority || 'normal')
    setFormErr(''); setFormOpen(true)
  }

  const groups = schedGroups(tasks)
  const merged = mergePendingWithCron(groups.pending, cronJobs)
  const cd = state?.countdown
  const autoOn = !!state?.auto_execute
  const busyReason = state?.busy_reason

  // 行渲染 (task 与 cron 预览共用行壳, cron 背景色区分 + 无操作按钮)
  // #213: 内容区点击折叠展开任务详情 (UX-V §1 定稿); 操作按钮容器
  // stopPropagation 防误触 —— 点按钮只触发各自动作, 点行只 toggle。
  const renderTaskRow = (task) => {
    const acts = schedActions(task.status)
    const open = openDetail.has(task.id)
    return (
      <div key={task.id} className="card px-4 py-3 flex flex-col sm:flex-row sm:items-center gap-2">
        <div className="flex-1 min-w-0 cursor-pointer select-none"
             role="button" tabIndex={0} aria-expanded={open}
             onClick={() => toggleDetail(task.id)}
             onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleDetail(task.id) } }}>
          <div className="flex items-center gap-2 flex-wrap">
            <Chevron open={open} />
            <span className="text-sm text-ink truncate max-w-[360px]" title={task.title}>{task.title}</span>
            <span className={schedPrioBadge(task.priority)}>{t(`schedule.prio.${task.priority}`, { defaultValue: task.priority })}</span>
            <span className={schedStateBadge(task.status)}>{t(`schedule.state.${schedStateKey(task.status)}`)}</span>
          </div>
          <div className="mt-1 text-[11.5px] text-dim">
            {t('schedule.col_added')}: {formatSchedTime(task.added_at) || '—'}
            {' · '}{t('schedule.col_executed')}: {task.executed_at ? formatSchedTime(task.executed_at) : '—'}
            {/* issue #208: workspace/workflow 轻量标识 —— 与时间同 11.5px text-dim
                同级小字, 不与 prio/state badge 抢视觉层级; workspace 空显示
                「默认」占位, workflow=auto 弱化(opacity)显示。 */}
            {' · '}{t('schedule.meta_workspace')}: {task.workspace || t('schedule.meta_workspace_default')}
            {' · '}<span className={task.workflow && task.workflow !== 'auto' ? undefined : 'opacity-60'}>{t('schedule.meta_workflow')}: {task.workflow || 'auto'}</span>
            {task.last_error ? <span className="text-bad"> · {task.last_error}</span> : null}
          </div>
          {/* #213 展开区 (UX-V §1.2 逐字): detail 全文 whitespace-pre-wrap 保留
              换行不截断; max-h-[240px] 内部滚动兜超长 detail; 空 detail 显式空态 */}
          {openDetail.has(task.id) && (
            <div className="mt-2 rounded-lg bg-panel2/60 border border-line px-3.5 py-3 max-h-[240px] overflow-y-auto">
              <div className="text-[11px] font-semibold text-dim mb-1">{t('schedule.detail.label')}</div>
              {task.detail
                ? <div className="text-[13px] text-ink whitespace-pre-wrap break-words">{task.detail}</div>
                : <div className="text-[13px] text-dim italic">{t('schedule.detail.empty')}</div>}
            </div>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0" onClick={(e) => e.stopPropagation()}>
          {task.status === 'running' && onNavigate && (
            <button className="btn-ghost btn-sm" onClick={() => onNavigate('tasks-board')}>
              {t('schedule.btn.view_board')}
            </button>
          )}
          {/* #244: hold 行恢复入口 (run 级 resume)。run_id 缺失 (联动未回填)
              时不渲染 —— 无 run 可恢复, 与旧「无按钮」态一致。 */}
          {task.status === 'hold' && task.run_id && (
            <button className="btn-accent btn-sm" disabled={busy !== ''}
                    onClick={() => resumeRun(task)}>
              {t('schedule.btn.resume_run')}
            </button>)}
          {acts.includes('pause') && (
            <button className="btn-ghost btn-sm" disabled={busy !== ''} onClick={() => act(task.id, 'pause', 'schedule.toast.paused')}>
              {t('schedule.btn.pause')}
            </button>)}
          {acts.includes('resume') && (
            <button className="btn-ghost btn-sm" disabled={busy !== ''} onClick={() => act(task.id, 'resume', 'schedule.toast.resumed')}>
              {t('schedule.btn.resume')}
            </button>)}
          {acts.includes('edit') && (
            <button className="btn-ghost btn-sm" disabled={busy !== ''} onClick={() => openEdit(task)}>
              {t('schedule.btn.edit')}
            </button>)}
          {acts.includes('cancel') && (
            <button className="btn-ghost btn-sm !text-bad" disabled={busy !== ''} onClick={() => act(task.id, 'cancel', 'schedule.toast.cancelled')}>
              {t('schedule.btn.cancel')}
            </button>)}
          {acts.includes('delete') && (
            <button className="btn-ghost btn-sm !text-bad" disabled={busy !== ''} onClick={() => act(task.id, 'delete', 'schedule.toast.deleted')}>
              {t('schedule.btn.delete')}
            </button>)}
        </div>
      </div>
    )
  }

  const renderCronRow = (job, at) => (
    <div key={`cron:${job.id}`} className="card px-4 py-3 flex items-center gap-2 bg-panel2/60 border-dashed">
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-sm text-ink truncate max-w-[360px]" title={job.name}>{job.name}</span>
          <span className="badge-slate">{t('schedule.cron_badge')}</span>
        </div>
        <div className="mt-1 text-[11.5px] text-dim">
          {t('schedule.col_added')}: {formatSchedTime(at / 1000)}
        </div>
      </div>
      {/* F9: 仅显示, 无操作按钮 */}
    </div>
  )

  const sectionTitle = (key, n) => (
    <div className="text-xs font-semibold text-dim mt-4 mb-2">
      {t(key)}{n > 0 ? ` (${n})` : ''}
    </div>
  )

  const empty = groups.running.length === 0 && groups.hold.length === 0 &&
    merged.length === 0 && groups.paused.length === 0 && groups.done.length === 0

  return (
    <div className="max-w-4xl mx-auto space-y-3">
      {/* 顶栏: 自动执行开关 + busy 提示 (AC-1.5/A15) */}
      <div className="card px-4 py-3 flex items-center gap-3 flex-wrap">
        <label className="flex items-center gap-2 cursor-pointer select-none">
          <input type="checkbox" checked={autoOn} disabled={busy === 'auto'}
                 onChange={(e) => toggleAuto(e.target.checked)} />
          <span className="text-sm text-ink">{t('schedule.auto_execute')}</span>
        </label>
        {/* bugfix-s2 (FIX-3): 槽位常驻 chip — slots_used/slots_max 有值即渲染,
            used≥max 时 warn 色 (满槽警示), 否则 dim 色 (正常弱化)。数据源 =
            既有 state (schedule.py:1081-1084 C4 供数), 零新请求。用户可自解释
            「为什么第 N+1 个任务进倒计时队列」。 */}
        {typeof state?.slots_used === 'number' && typeof state?.slots_max === 'number' && (
          <span className={`text-[11.5px] tabular-nums px-1.5 py-0.5 rounded
                           ${state.slots_used >= state.slots_max ? 'text-warn bg-warn/10' : 'text-dim'}`}
                title={t('schedule.slots_chip', { used: state.slots_used, max: state.slots_max })}>
            {t('schedule.slots_chip', { used: state.slots_used, max: state.slots_max })}
          </span>
        )}
        {busyReason && (
          <span className="text-[11.5px] text-warn ml-auto">
            {/* issue#272-C7r Q6: parallel_limit / workspace_busy 显式区分,
                不用笼统「排队中」; gateway_busy 无本地 running 行 → 泄漏提示。
                bugfix-s2 (FIX-3): parallel_limit 文案数字化 — 传 {used, max}
                插值, 用户看到「并行槽位已满 (2/2)」而非笼统「已满」。 */}
            {busyReason === 'parallel_limit'
              ? t('schedule.busy_hint_parallel_limit', { used: state?.slots_used, max: state?.slots_max })
              : busyReason === 'workspace_busy'
                ? t('schedule.busy_hint_workspace_busy')
                : busyReason === 'gateway_busy' && !state?.running_task_id
                  ? t('schedule.busy_hint_gateway')
                  : t('schedule.busy_hint')}
          </span>
        )}
        {/* issue #164 追加: 「新建任务」入口移除 —— 排期是任务唯一入口,
            新建统一走「发起多智能体协作」弹窗 (submitTeamWork 入队本排期) */}
      </div>

      {/* 倒计时条: 仅 countdown.active 时渲染 (AC-5.1/A11) */}
      {cd && cd.active && (
        <div className="card px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex-1">
              <div className="text-[11.5px] text-dim mb-1">
                {t('schedule.countdown.next')}
                {cd.next_task_title ? `: ${cd.next_task_title}` : ''}
              </div>
              <div className="h-2 rounded bg-panel2 overflow-hidden">
                <div className="h-full bg-accent transition-[width] duration-1000 ease-linear"
                     style={{ width: `${Math.max(0, Math.min(100, (cd.remaining_s / COUNTDOWN_TOTAL) * 100))}%` }} />
              </div>
            </div>
            <span className="text-sm tabular-nums text-ink w-14 text-right">{fmtCountdown(cd.remaining_s ?? 0)}</span>
            <button className="btn-primary btn-sm shrink-0" disabled={busy !== ''}
                    onClick={() => setConfirmRun(true)}>
              {t('schedule.btn.run_now')}
            </button>
          </div>
        </div>
      )}

      {err && <div className="card px-4 py-3 text-sm text-bad">{err}</div>}

      {empty && (
        <div className="card px-6 py-10 text-center text-sm text-dim">
          <div className="text-base mb-1">{t('schedule.empty.title')}</div>
          <div>{t('schedule.empty.hint')}</div>
        </div>
      )}

      {/* 分组1 执行中 */}
      {groups.running.length > 0 && <>
        {sectionTitle('schedule.group.running', groups.running.length)}
        <div className="space-y-2">{groups.running.map(renderTaskRow)}</div>
      </>}

      {/* 分组2 已挂起 (#214 / UX-V §2.3: 独立 hold 组, 渲染在「未执行」组
          正上方 —— 物理「落在待处理任务的顶部」, 语义不进执行队列;
          opacity-90 与 paused 组同级弱化) */}
      {groups.hold.length > 0 && <>
        {sectionTitle('schedule.group.hold', groups.hold.length)}
        <div className="space-y-2 opacity-90">{groups.hold.map(renderTaskRow)}</div>
      </>}

      {/* 分组3 未执行 (pending + cron 预览按时间同轴混排, 升序 = 早的在上) */}
      {merged.length > 0 && <>
        {sectionTitle('schedule.group.pending', groups.pending.length)}
        <div className="space-y-2">
          {merged.map((it) => it.kind === 'task'
            ? renderTaskRow(it.task)
            : renderCronRow(it.job, it.at))}
        </div>
      </>}

      {/* 分组4 已暂停 (issue #197 / OQ-1: 暂停任务排除出待执行列表, 但保留
          可见入口以便恢复; 操作集复用 schedActions('paused')) */}
      {groups.paused.length > 0 && <>
        {sectionTitle('schedule.group.paused', groups.paused.length)}
        <div className="space-y-2 opacity-90">{groups.paused.map(renderTaskRow)}</div>
      </>}

      {/* 分组5 已完成/取消 (底部, 前端截 50) */}
      {groups.done.length > 0 && <>
        {sectionTitle('schedule.group.done', groups.done.length)}
        <div className="space-y-2 opacity-80">{groups.done.map(renderTaskRow)}</div>
      </>}

      {/* 修改弹窗 (仅 paused): 详情 textarea(必填) + 优先级 select */}
      <Modal open={formOpen} onClose={() => !formSaving && setFormOpen(false)}
        title={t('schedule.form.edit_title')}
        width="max-w-[560px]"
        footer={
          <>
            <button className="btn-ghost btn-sm" disabled={formSaving} onClick={() => setFormOpen(false)}>
              {t('common.cancel')}
            </button>
            <button className="btn-primary btn-sm" disabled={formSaving || !formDetail.trim()} onClick={submitForm}>
              {formSaving ? (<><span className="spin" />{t('common.saving')}</>) : t('common.save')}
            </button>
          </>
        }>
        <div className="px-5 py-4 space-y-4">
          <div>
            <label className="label">{t('schedule.form.detail')} <span className="text-bad">*</span></label>
            <textarea value={formDetail} rows={6} disabled={formSaving}
              onChange={(e) => {
                const v = e.target.value
                setFormDetail(v)
                // issue #186: 详情变空 ⇒ 立即显式错误文案 (按钮仍置灰, #164 防呆不动);
                // 重新输入非空 ⇒ 清除错误。openEdit 已 setFormErr('') ⇒ 不会一进弹窗就红。
                if (!v.trim()) setFormErr(t('schedule.form.detail_required'))
                else setFormErr('')
              }}
              placeholder={t('schedule.form.detail_placeholder')}
              className="w-full resize-none rounded-xl bg-panel2 border border-line px-3.5 py-2.5 text-[13.5px] text-ink placeholder:text-dim outline-none focus:ring-1 focus:ring-accent/50" />
          </div>
          <div>
            <label className="label">{t('schedule.form.priority')}</label>
            <select value={formPrio} disabled={formSaving}
              onChange={(e) => setFormPrio(e.target.value)}
              className="rounded-xl bg-panel2 border border-line px-3 py-2 text-[13.5px] text-ink outline-none focus:ring-1 focus:ring-accent/50">
              <option value="urgent">{t('schedule.prio.urgent')}</option>
              <option value="high">{t('schedule.prio.high')}</option>
              <option value="normal">{t('schedule.prio.normal')}</option>
              <option value="low">{t('schedule.prio.low')}</option>
            </select>
          </div>
          {formErr && <div className="text-[12.5px] text-bad">{formErr}</div>}
        </div>
      </Modal>

      {/* 立即执行二次确认 (AC-6.2: 文案含队首任务标题) */}
      <Confirm open={confirmRun}
        title={t('schedule.confirm.title')}
        okText={t('schedule.btn.run_now')}
        danger={false}
        text={t('schedule.confirm.body', { title: cd?.next_task_title || '—' })}
        onOk={doRunNow}
        onCancel={() => setConfirmRun(false)} />

      <Toast msg={toast?.msg} type={toast?.type || 'ok'} onDone={() => setToast(null)} />
    </div>
  )
}
