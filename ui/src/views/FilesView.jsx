// FilesView.jsx — 文件浏览器独立 TAB (PLUGIN-UI s4, ARCH-PLUGIN-UI §5.2)
// 设计依据: docs/ARCH-PLUGIN-UI.md §5 + docs/INTERACTION-PLUGIN-UI.md §5.2
// 薄容器组合复用 FileTree/FilePreview/ActionBar/DeleteConfirmDialog —
// 不复制共享组件内部实现 (s2 P4/D-10); 容器级 wiring 镜像 FileDrawer :151-204。
import React, { useState, useEffect, useCallback, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { Icon, ICONS } from '../components/icons.jsx'
import { FileTree } from '../components/filebrowser/FileTree.jsx'
import { FilePreview } from '../components/filebrowser/FilePreview.jsx'
import { ActionBar, DeleteConfirmDialog } from '../components/filebrowser/FileDrawer.jsx'
import { api, FsHttpError } from '../api.js'

const LS_PROJECT = 'filesTab.project'

export default function FilesView() {
  const { t } = useTranslation()
  // 状态表 (ARCH §5.2): phase 四态惯例 (CronView :226-228)
  const [phase, setPhase] = useState('loading')   // 'loading'|'error'|'ready'
  const [wsList, setWsList] = useState([])
  const [wsErr, setWsErr] = useState('')
  const [project, setProject] = useState(null)
  const projectRef = useRef(null)                 // handleTreeError 防 stale closure
  const [selection, setSelection] = useState(null)
  const [cwd, setCwd] = useState('')
  const [refreshTick, setRefreshTick] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [confirmDel, setConfirmDel] = useState(null)
  const [delBusy, setDelBusy] = useState(false)
  const [fbMsg, setFbMsg] = useState(null)        // {kind:'ok'|'err', text}
  const [projMissing, setProjMissing] = useState(false)
  const msgTimer = useRef(null)

  useEffect(() => () => { if (msgTimer.current) clearTimeout(msgTimer.current) }, [])

  const flash = useCallback((kind, text) => {
    setFbMsg({ kind, text })
    if (msgTimer.current) clearTimeout(msgTimer.current)
    msgTimer.current = setTimeout(() => setFbMsg(null), 5000)
  }, [])

  // FsHttpError.status → i18n 文案 (零回显: 不解析服务端 body) — 镜像 FileDrawer :159-169
  const errText = useCallback((status, kind) => {
    if (status === 409) return t('chat.files.upload_conflict')
    if (status === 413) return t('chat.files.upload_too_large')
    if (status === 400) return t('chat.files.err_confirm_required')
    if (status === 403) return t('chat.files.err_forbidden')
    if (status === 404) return t('chat.files.err_not_found')
    return kind === 'upload' ? t('chat.files.upload_failed',
                                  { reason: t('chat.files.err_server') })
                             : t('chat.files.delete_failed',
                                 { reason: t('chat.files.err_server') })
  }, [t])

  // 加载流程 (ARCH §5.2): workspacesStrict fail-faithful — 区分「加载失败」与「真无项目」
  const loadWorkspaces = useCallback(async () => {
    setPhase('loading')
    try {
      const d = await api.workspacesStrict()
      const list = d.workspaces || []
      setWsList(list)
      setWsErr('')
      if (list.length === 0) {
        // 空态 (含根缺失 exists:false): project=null ⇒ files.empty [E7/AC-C5]
        setProject(null)
        projectRef.current = null
        setSelection(null)
        setCwd('')
        setProjMissing(false)
      } else {
        // 默认项目 (D-03/AC-C6): LS 记忆 ∈ 列表 ? 记忆项 : 列表第一项
        let saved = null
        try { saved = localStorage.getItem(LS_PROJECT) } catch { /* ignore */ }
        const pick = (saved && list.some((w) => w.name === saved))
          ? saved : list[0].name
        setProject(pick)
        projectRef.current = pick
        setSelection(null)
        setCwd('')
        setProjMissing(false)
        try { localStorage.setItem(LS_PROJECT, pick) } catch { /* ignore */ }
      }
      setPhase('ready')
    } catch (e) {
      // 失败 (ApiError) ⇒ 区块内错误卡 + [重试] [AC-E3] — 不溢出到其他 TAB
      setWsErr(String(e.message || e))
      setPhase('error')
    }
  }, [])

  useEffect(() => { loadWorkspaces() }, [loadWorkspaces])

  // E8 项目消失自动回退 (ARCH §5.2 handleTreeError):
  // 树 404 ⇒ 重拉项目列表; 当前项不在列表 ⇒ 回退第一项 + 内联提示。
  const handleTreeError = useCallback((kind) => {
    if (kind !== 404) return   // 403/500/network: FileTree 内部错误态已自足
    api.workspacesStrict().then((d) => {
      const list = d.workspaces || []
      const cur = projectRef.current
      if (cur && list.some((w) => w.name === cur)) return  // 瞬态 404: 列表仍有该项
      if (list.length === 0) {
        setProject(null)
        projectRef.current = null
        setSelection(null)
        setCwd('')
        setProjMissing(false)
      } else {
        const pick = list[0].name
        setProject(pick)
        projectRef.current = pick
        setSelection(null)
        setCwd('')
        setProjMissing(true)
        try { localStorage.setItem(LS_PROJECT, pick) } catch { /* ignore */ }
      }
    }).catch(() => { /* 重拉也失败: 保持现状 (树内错误态可见), 不白屏 */ })
  }, [])

  // 项目切换 (select onChange): 立即重载树/预览 + 写 LS (D-03 切换即写)
  const onProjectChange = (name) => {
    setProject(name)
    projectRef.current = name
    setSelection(null)
    setCwd('')
    setProjMissing(false)
    try { localStorage.setItem(LS_PROJECT, name) } catch { /* ignore */ }
  }

  // 刷新按钮: 重跑 workspacesStrict 加载 + refreshTick++ (树根重载; 项目列表同步最新)
  const onRefresh = () => {
    loadWorkspaces()
    setRefreshTick((n) => n + 1)
  }

  // 上传: 逐个 POST, 全部完成后刷新树 (镜像 FileDrawer :172-186)
  const doUpload = useCallback(async (files) => {
    setUploading(true)
    try {
      for (const f of files) {
        const r = await api.fsUpload(project, cwd, f)
        flash('ok', t('chat.files.upload_ok', { name: r.name }))
      }
      setRefreshTick((n) => n + 1)
    } catch (e) {
      flash('err', e instanceof FsHttpError
        ? errText(e.status, 'upload') : t('chat.files.err_network'))
    } finally {
      setUploading(false)
    }
  }, [project, cwd, flash, errText, t])

  // 删除 (确认框点"确认"才走到这里; 取消 = 零请求): POST + 刷新 + 清选择
  const doDelete = useCallback(async () => {
    if (!confirmDel) return
    setDelBusy(true)
    try {
      const r = await api.fsDelete(project, confirmDel.path)
      flash('ok', t('chat.files.delete_ok', { path: r.path }))
      setConfirmDel(null)
      setSelection(null)
      setRefreshTick((n) => n + 1)
    } catch (e) {
      flash('err', e instanceof FsHttpError
        ? errText(e.status, 'delete') : t('chat.files.err_network'))
    } finally {
      setDelBusy(false)
    }
  }, [project, confirmDel, flash, errText, t])

  // ── 渲染 ──────────────────────────────────────────────────────────
  // 工具栏: sticky top-0 z-30, min-h-[44px] (s2 §5.2; z 分层 ≤ z-50 删除确认)
  const toolbar = (
    <div className="shrink-0 sticky top-0 z-30 flex items-center gap-2 px-4 min-h-[44px]
                    border-b border-line bg-panel/60">
      <span className="text-[12px] text-dim shrink-0">{t('files.select_project')}</span>
      <select className="input !w-auto !py-1 text-[12.5px]"
        value={project || ''}
        disabled={phase !== 'ready' || wsList.length === 0}
        onChange={(e) => onProjectChange(e.target.value)}>
        {wsList.map((w) => (
          <option key={w.name} value={w.name}>{w.name}</option>
        ))}
      </select>
      <button className="btn-ghost btn-sm ml-auto" onClick={onRefresh}
        title={t('files.refresh')}>
        <Icon d={ICONS.refresh} className="w-3.5 h-3.5" />
        <span className="ml-1">{t('files.refresh')}</span>
      </button>
    </div>
  )

  // 错误态 (phase='error'): 主体区整替为 files.load_failed + retry (居中卡)
  if (phase === 'error') {
    return (
      <div className="flex flex-col h-full min-h-0">
        {toolbar}
        <div className="flex-1 flex items-center justify-center p-6">
          <div className="rounded-xl border-l-4 border-line bg-panel2/40 px-4 py-3
                          text-[12.5px] text-dim max-w-[420px] text-center">
            <div>{t('files.load_failed', { err: wsErr })}</div>
            <button className="btn-ghost btn-sm mt-2" onClick={loadWorkspaces}>
              {t('files.retry')}
            </button>
          </div>
        </div>
      </div>
    )
  }

  // 空态 (project=null): 主体区整替为 files.empty + files.empty_hint (居中卡)
  if (phase === 'ready' && !project) {
    return (
      <div className="flex flex-col h-full min-h-0">
        {toolbar}
        <div className="flex-1 flex items-center justify-center p-6">
          <div className="rounded-xl border-l-4 border-line bg-panel2/40 px-4 py-3
                          text-[12.5px] text-dim max-w-[420px] text-center">
            <div className="font-medium">{t('files.empty')}</div>
            <div className="mt-1 text-[11.5px]">{t('files.empty_hint')}</div>
          </div>
        </div>
      </div>
    )
  }

  // 加载中: 工具栏 spinner, 主体留白 (s2 §5.2)
  if (phase === 'loading') {
    return (
      <div className="flex flex-col h-full min-h-0">
        {toolbar}
        <div className="flex-1 flex items-center justify-center" aria-busy="true">
          <span className="spin" />
        </div>
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full min-h-0">
      {toolbar}
      {/* projMissing 提示条 (E8): 顶部内联, text-warn; 下次切换/重拉成功即清 */}
      {projMissing && (
        <div className="shrink-0 px-4 py-1.5 text-[11.5px] text-warn border-b border-line">
          {t('files.project_missing')}
        </div>
      )}
      {/* 上传/删除结果轻提示 (5s 自动消失) — 镜像 FileDrawer :268-274 */}
      {fbMsg && (
        <div role="status"
             className={`shrink-0 px-4 py-1.5 text-[11.5px] border-b border-line
                         ${fbMsg.kind === 'ok' ? 'text-ok' : 'text-bad'}`}>
          {fbMsg.text}
        </div>
      )}
      {/* 主体: 桌面 (md:) 双栏 树 240px + 预览 flex-1; 移动 (<md) 互斥单栏 (A-07 纯 CSS) */}
      <div className="flex-1 min-h-0 flex flex-col md:flex-row">
        {/* 树容器: selection 存在时移动隐藏 (hidden md:block) */}
        <div className={`min-h-0 ${selection ? 'hidden md:block' : 'block'}
                         md:flex-none md:w-[240px] md:border-r md:border-line`}>
          <FileTree project={project}
                    revealPath={null}
                    onPick={setSelection}
                    onEnterDir={(p) => setCwd(p)}
                    refreshKey={refreshTick}
                    onError={handleTreeError} />
        </div>
        {/* 预览容器: selection 存在时移动独占 (flex), 否则移动隐藏 (hidden md:flex) */}
        <div data-fb-preview
             className={`flex-1 min-h-0 flex-col bg-canvas/40
                         ${selection ? 'flex' : 'hidden md:flex'}`}>
          {/* 移动端返回按钮 (md:hidden): 复用 chat.files.back 既有键 (孤儿键回收) */}
          {selection && (
            <button className="md:hidden shrink-0 btn-ghost btn-sm m-2 self-start"
              onClick={() => setSelection(null)}>
              ← {t('chat.files.back')}
            </button>
          )}
          <FilePreview project={project} selection={selection} />
        </div>
      </div>
      {/* 底部动作条: ActionBar (shrink-0, 既有 border-t 样式) */}
      <ActionBar project={project} selection={selection} cwd={cwd}
                 uploading={uploading} onPickFiles={doUpload}
                 onRequestDelete={() => selection && setConfirmDel(selection)} />
      {/* 删除二次确认 (取消 = 零请求零副作用; z-50 既有) */}
      {confirmDel && (
        <DeleteConfirmDialog entry={confirmDel} busy={delBusy}
                             onCancel={() => !delBusy && setConfirmDel(null)}
                             onConfirm={doDelete} />
      )}
    </div>
  )
}