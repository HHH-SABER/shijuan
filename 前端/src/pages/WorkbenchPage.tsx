import React, { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Folder,
  FolderOpen,
  Image as ImageIcon,
  Layers,
  MoreVertical,
  Play,
  RotateCcw,
  SlidersHorizontal,
  Square,
  Star,
  Terminal,
  Trash2,
} from 'lucide-react'
import { apiFetch, buildAuthedUrl, openLocalFolder, pickLocalFolder, TaskSnapshot } from '../api'
import { ActionMenuItem, FloatingContextMenu } from '../components/ActionMenu'
import { DeleteConfirmModal } from '../components/DeleteConfirmModal'
import { Modal } from '../components/Modal'

interface WorkbenchPageProps {
  t: any
  tasks: TaskSnapshot[]
  stats: {
    任务总数: number
    运行中: number
    已完成: number
    异常或中断: number
    书库数量: number
  }
  overview: any
  motionEnabled?: boolean
  onRefresh: () => void
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

function normalizeLogEntry(item: any): string {
  if (typeof item === 'string') return item
  if (item && typeof item === 'object') {
    const timePart = item.time ? `[${String(item.time)}]` : ''
    const msgPart = item.msg != null ? String(item.msg) : ''
    return [timePart, msgPart].filter(Boolean).join(' ')
  }
  return item != null ? String(item) : ''
}

export const WorkbenchPage: React.FC<WorkbenchPageProps> = ({
  t,
  tasks,
  stats,
  overview,
  motionEnabled = true,
  onRefresh,
  notify,
}) => {
  const isLocal = overview?.本机 !== false
  const defaultSavedDir = String(overview?.偏好?.默认输出目录 || overview?.路径?.输出目录 || '')

  const [url, setUrl] = useState('')
  const [kind, setKind] = useState<'小说' | '漫画'>('小说')
  const [mode, setMode] = useState<'full' | 'segmented' | 'range' | 'test'>('full')
  const [exportEpub, setExportEpub] = useState<boolean>(() => Boolean(overview?.偏好?.默认导出EPUB))
  const [incremental, setIncremental] = useState(false)
  const [showAdv, setShowAdv] = useState(false)
  const [threads, setThreads] = useState<number>(() => Number(overview?.偏好?.默认线程) || 4)
  const [delay, setDelay] = useState<number>(() =>
    overview?.偏好?.默认延迟 != null ? Number(overview.偏好.默认延迟) : 0.5,
  )
  const [prefsTouched, setPrefsTouched] = useState(false)
  const [rangeStart, setRangeStart] = useState(1)
  const [rangeEnd, setRangeEnd] = useState(50)
  const [outputDir, setOutputDir] = useState(defaultSavedDir)
  const [dirDirty, setDirDirty] = useState(false)
  const [pickingDir, setPickingDir] = useState(false)
  const [savingDefaultDir, setSavingDefaultDir] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  // Sync default output directory & default crawl prefs from overview before user modifies them
  useEffect(() => {
    if (!dirDirty && defaultSavedDir) {
      setOutputDir(defaultSavedDir)
    }
  }, [defaultSavedDir, dirDirty])

  useEffect(() => {
    if (prefsTouched || !overview?.偏好) return
    const p = overview.偏好
    if (typeof p.默认线程 === 'number' && p.默认线程 >= 1) setThreads(p.默认线程)
    if (typeof p.默认延迟 === 'number' && p.默认延迟 >= 0) setDelay(p.默认延迟)
    if (typeof p.默认导出EPUB === 'boolean') setExportEpub(p.默认导出EPUB)
  }, [overview, prefsTouched])

  // Task card right-click / action context menu state
  const [ctxMenu, setCtxMenu] = useState<{ task: TaskSnapshot; x: number; y: number } | null>(null)
  const [pendingDeleteTask, setPendingDeleteTask] = useState<TaskSnapshot | null>(null)
  const [deleteLocalFile, setDeleteLocalFile] = useState(false)
  const [deletingTask, setDeletingTask] = useState(false)

  // Live logs drawer state
  const [logTask, setLogTask] = useState<TaskSnapshot | null>(null)
  const [logLines, setLogLines] = useState<string[]>([])
  const [logLoaded, setLogLoaded] = useState(false)
  const [logError, setLogError] = useState(false)
  const logBoxRef = useRef<HTMLDivElement | null>(null)
  const logEndRef = useRef<HTMLDivElement | null>(null)
  const nearBottomRef = useRef(true)

  useEffect(() => {
    if (!logTask) {
      setLogLines([])
      setLogLoaded(false)
      setLogError(false)
      return
    }
    let closed = false
    let lastEpoch: string | null = null
    let lastTotal = 0
    setLogLines([])
    setLogLoaded(false)
    setLogError(false)
    nearBottomRef.current = true

    const taskId = logTask.id
    // 先拉一次当前日志快照，保证即使 0 条日志也能立即离开"加载中…"状态
    apiFetch(`/api/v1/tasks/${encodeURIComponent(taskId)}/logs?after=0`)
      .then((snap) => {
        if (closed) return
        const entries = Array.isArray(snap?.entries) ? snap.entries.map(normalizeLogEntry) : []
        lastEpoch = typeof snap?.epoch === 'string' ? snap.epoch : null
        lastTotal = Number(snap?.total || entries.length)
        setLogLines(entries.slice(-600))
        setLogLoaded(true)
      })
      .catch(() => {
        if (!closed) setLogLoaded(true)
      })

    const es = new EventSource(buildAuthedUrl(`/api/v1/tasks/${encodeURIComponent(taskId)}/logs/stream`))
    es.onopen = () => {
      if (!closed) setLogError(false)
    }
    es.onerror = () => {
      if (!closed) setLogError(true)
    }
    es.onmessage = (ev) => {
      if (closed) return
      setLogError(false)
      setLogLoaded(true)
      try {
        const snap = JSON.parse(ev.data)
        const incoming = Array.isArray(snap.entries) ? snap.entries.map(normalizeLogEntry) : []
        const snapTotal = Number(snap.total || 0)
        const snapEpoch = typeof snap.epoch === 'string' ? snap.epoch : null
        const epochChanged = lastEpoch !== null && snapEpoch !== null && snapEpoch !== lastEpoch
        if (snap.截断 || epochChanged || (snapTotal > 0 && snapTotal <= lastTotal && incoming.length > 0)) {
          // 重连或截断时整批替换，避免重复叠加日志行
          setLogLines(incoming.slice(-600))
        } else if (incoming.length > 0) {
          const dupOverlap = snapTotal > 0 && snapTotal === lastTotal
          if (!dupOverlap) {
            setLogLines((prev) => [...prev, ...incoming].slice(-600))
          }
        }
        if (snapEpoch !== null) lastEpoch = snapEpoch
        if (snapTotal > 0) lastTotal = snapTotal
      } catch {
        // ignore parse error
      }
    }
    return () => {
      closed = true
      es.close()
    }
  }, [logTask])

  useEffect(() => {
    if (!nearBottomRef.current) return
    logEndRef.current?.scrollIntoView({ behavior: motionEnabled ? 'smooth' : 'auto' })
  }, [logLines, motionEnabled])

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!url.trim()) return
    setSubmitting(true)
    try {
      const safeStart = Math.max(1, Math.floor(Number.isFinite(rangeStart) ? rangeStart : 1))
      const safeEnd = Math.max(safeStart, Math.floor(Number.isFinite(rangeEnd) ? rangeEnd : safeStart))
      const safeThreads = Math.min(32, Math.max(1, Math.floor(Number.isFinite(threads) ? threads : 4)))
      const safeDelay = Math.min(60, Math.max(0, Number.isFinite(delay) ? delay : 0))
      const payload: Record<string, any> = {
        url: url.trim(),
        kind,
        mode: kind === '漫画' ? 'full' : mode,
        export_epub: kind === '漫画' ? false : exportEpub,
        incremental,
        source: isLocal ? '桌面' : '手机',
      }
      if (kind === '小说' && mode === 'range') {
        payload.chapter_range = [safeStart, safeEnd]
      }
      if (showAdv) {
        payload.threads = safeThreads
        payload.delay = safeDelay
      }
      if (isLocal && outputDir.trim()) {
        payload.output_dir = outputDir.trim()
      }
      await apiFetch('/api/v1/tasks', { method: 'POST', body: JSON.stringify(payload) })
      setUrl('')
      notify(`${t.workbench.startBtn} OK`, 'ok')
      onRefresh()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    } finally {
      setSubmitting(false)
    }
  }

  async function handlePickOutputDir() {
    if (pickingDir) return
    setPickingDir(true)
    try {
      const chosen = await pickLocalFolder(outputDir || defaultSavedDir)
      if (chosen) {
        setOutputDir(chosen)
        setDirDirty(true)
      }
    } catch (err: any) {
      notify(err?.message || 'Pick folder failed', 'err')
    } finally {
      setPickingDir(false)
    }
  }

  async function handleSaveDefaultDir() {
    const val = outputDir.trim()
    if (!val) return
    setSavingDefaultDir(true)
    try {
      await apiFetch('/api/v1/admin/settings', {
        method: 'PUT',
        body: JSON.stringify({ 偏好: { 默认输出目录: val } }),
      })
      setDirDirty(false)
      notify(t.workbench.defaultDirSaved, 'ok')
      onRefresh()
    } catch (err: any) {
      notify(err?.message || 'Save failed', 'err')
    } finally {
      setSavingDefaultDir(false)
    }
  }

  async function handleOpenFolder(opts: { taskId?: string; path?: string }) {
    try {
      await openLocalFolder(opts)
      notify(t.workbench.folderOpened, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Open folder failed', 'err')
    }
  }

  async function handleCopyUrl(targetUrl: string) {
    try {
      await navigator.clipboard.writeText(targetUrl)
      notify(t.common.copied, 'ok')
    } catch {
      notify(targetUrl, 'ok')
    }
  }

  function buildTaskMenuItems(task: TaskSnapshot): ActionMenuItem[] {
    const running = task.状态 === 'running' || task.状态 === 'pending'
    const items: ActionMenuItem[] = []
    if (isLocal) {
      items.push({
        id: 'open-folder',
        label: t.workbench.openTargetFolder,
        icon: <FolderOpen className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />,
        onSelect: () => handleOpenFolder({ taskId: task.id, path: task.输出文件 || task.输出目录 || defaultSavedDir }),
      })
    }
    items.push(
      {
        id: 'logs',
        label: t.workbench.viewLogs,
        icon: <Terminal className="w-3.5 h-3.5" />,
        onSelect: () => setLogTask(task),
      },
      {
        id: 'copy-url',
        label: t.workbench.copyUrl,
        icon: <Copy className="w-3.5 h-3.5" />,
        onSelect: () => handleCopyUrl(task.url),
      },
    )
    if (running) {
      items.push({
        id: 'stop',
        label: t.common.stop,
        icon: <Square className="w-3.5 h-3.5 fill-current" />,
        danger: true,
        dividerBefore: true,
        onSelect: () => handleStop(task.id),
      })
    } else {
      items.push(
        {
          id: 'retry',
          label: t.common.retry,
          icon: <RotateCcw className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />,
          dividerBefore: true,
          onSelect: () => handleRetry(task.id),
        },
        {
          id: 'delete',
          label: t.common.delete,
          icon: <Trash2 className="w-3.5 h-3.5" />,
          danger: true,
          onSelect: () => openDeleteDialog(task),
        },
      )
    }
    return items
  }

  async function handleStop(id: string) {
    try {
      await apiFetch(`/api/v1/tasks/${encodeURIComponent(id)}/stop`, { method: 'POST' })
      onRefresh()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    }
  }

  async function handleRetry(id: string) {
    try {
      await apiFetch(`/api/v1/tasks/${encodeURIComponent(id)}/retry`, { method: 'POST', body: JSON.stringify({}) })
      notify(t.common.retry, 'ok')
      onRefresh()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    }
  }

  function openDeleteDialog(task: TaskSnapshot) {
    setDeleteLocalFile(false)
    setPendingDeleteTask(task)
  }

  async function confirmDeleteTask() {
    if (!pendingDeleteTask || deletingTask) return
    setDeletingTask(true)
    try {
      const res = await apiFetch(
        `/api/v1/tasks/${encodeURIComponent(pendingDeleteTask.id)}?delete_file=${deleteLocalFile ? 'true' : 'false'}`,
        { method: 'DELETE' },
      )
      setPendingDeleteTask(null)
      if (deleteLocalFile) {
        const n = Number(res?.已删文件数 ?? 0)
        if (n > 0) {
          notify(String(t.workbench.deletedTaskWithFiles || '').replace('{n}', String(n)), 'ok')
        } else {
          notify(t.workbench.deletedTaskNoFile, 'ok')
        }
      } else {
        notify(t.workbench.deletedTaskOnly, 'ok')
      }
      onRefresh()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    } finally {
      setDeletingTask(false)
    }
  }

  const statCards = [
    { label: t.workbench.statRunning, value: stats.运行中, color: 'var(--accent)', icon: Play },
    { label: t.workbench.statCompleted, value: stats.已完成, color: 'var(--success)', icon: CheckCircle2 },
    { label: t.workbench.statBooks, value: stats.书库数量, color: 'var(--info)', icon: BookOpen },
    { label: t.workbench.statIssues, value: stats.异常或中断, color: 'var(--warning)', icon: AlertTriangle },
  ]

  function statusColor(status: string): string {
    if (status === 'running' || status === 'pending') return 'var(--accent)'
    if (status === 'completed') return 'var(--success)'
    if (status === 'failed' || status === 'error') return 'var(--danger)'
    return 'var(--warning)'
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold tracking-tight">{t.workbench.title}</h2>
        <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
          {t.workbench.subtitle}
        </p>
      </div>

      {/* Stat Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {statCards.map((s) => {
          const Icon = s.icon
          return (
            <motion.div
              key={s.label}
              whileHover={{ y: -2 }}
              transition={{ type: 'spring', stiffness: 420, damping: 28 }}
              className="card-surface rounded-2xl p-4 flex items-center justify-between"
            >
              <div>
                <div className="text-xs" style={{ color: 'var(--muted)' }}>
                  {s.label}
                </div>
                <div className="text-2xl font-bold font-mono tabular-nums mt-1">{s.value}</div>
              </div>
              <div
                className="w-10 h-10 rounded-xl flex items-center justify-center"
                style={{ background: 'var(--surface-2)', color: s.color }}
              >
                <Icon className="w-5 h-5" />
              </div>
            </motion.div>
          )
        })}
      </div>

      {/* Modern Input Composer */}
      <form onSubmit={handleSubmit} className="glass-panel rounded-2xl p-4 sm:p-5 space-y-4">
        <div className="flex flex-col sm:flex-row gap-2.5">
          <div
            className="inline-flex rounded-xl p-1 shrink-0 self-start"
            style={{ background: 'var(--surface-2)' }}
          >
            {(['小说', '漫画'] as const).map((k) => {
              const active = kind === k
              return (
                <button
                  key={k}
                  type="button"
                  onClick={() => setKind(k)}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium inline-flex items-center gap-1.5 transition-all cursor-pointer"
                  style={{
                    background: active ? 'var(--surface)' : 'transparent',
                    color: active ? 'var(--fg)' : 'var(--muted)',
                    boxShadow: active ? '0 1px 4px rgba(0,0,0,0.12)' : 'none',
                  }}
                >
                  {k === '小说' ? <BookOpen className="w-3.5 h-3.5" /> : <ImageIcon className="w-3.5 h-3.5" />}
                  {k === '小说' ? t.workbench.kindNovel : t.workbench.kindManga}
                </button>
              )
            })}
          </div>

          <input
            type="url"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder={t.workbench.urlPlaceholder}
            required
            className="flex-1 min-w-0 px-3.5 py-2.5 rounded-xl text-sm outline-none border transition-colors"
            style={{
              background: 'var(--surface)',
              borderColor: 'var(--border-strong)',
              color: 'var(--fg)',
            }}
          />

          <motion.button
            whileTap={{ scale: 0.97 }}
            disabled={submitting || !url.trim()}
            type="submit"
            className="px-5 py-2.5 rounded-xl text-sm font-medium inline-flex items-center justify-center gap-2 shrink-0 cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            <Play className="w-4 h-4 fill-current" />
            {submitting ? t.workbench.submitting : t.workbench.startBtn}
          </motion.button>
        </div>

        {/* Mode & Flags */}
        <div className="flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            {kind === '小说' &&
              ([
                ['full', t.workbench.modeFull],
                ['segmented', t.workbench.modeSegmented],
                ['range', t.workbench.modeRange],
                ['test', t.workbench.modeTest],
              ] as const).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setMode(val)}
                  className="px-2.5 py-1 rounded-lg border transition-colors cursor-pointer"
                  style={{
                    background: mode === val ? 'var(--accent-soft)' : 'var(--surface)',
                    borderColor: mode === val ? 'var(--accent)' : 'var(--border)',
                    color: mode === val ? 'var(--accent)' : 'var(--muted)',
                  }}
                >
                  {label}
                </button>
              ))}

            {kind === '小说' && (
              <label className="inline-flex items-center gap-1.5 ml-2 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={exportEpub}
                  onChange={(e) => {
                    setExportEpub(e.target.checked)
                    setPrefsTouched(true)
                  }}
                  className="accent-[var(--accent)]"
                />
                <span>{t.workbench.exportEpub}</span>
              </label>
            )}
            <label className="inline-flex items-center gap-1.5 ml-2 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={incremental}
                onChange={(e) => setIncremental(e.target.checked)}
                className="accent-[var(--accent)]"
              />
              <span>{t.workbench.incremental}</span>
            </label>
          </div>

          <button
            type="button"
            onClick={() => setShowAdv((v) => !v)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg cursor-pointer"
            style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            {t.workbench.advanced}
            {showAdv ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>
        </div>

        {/* Output Directory Bar (Local Desktop) */}
        {isLocal && (
          <div
            className="pt-3 border-t flex flex-col sm:flex-row sm:items-center gap-2 text-xs"
            style={{ borderColor: 'var(--border)' }}
          >
            <div className="inline-flex items-center gap-1.5 shrink-0 font-medium" style={{ color: 'var(--muted)' }}>
              <Folder className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
              <span>{t.workbench.outputDir}</span>
            </div>
            <input
              type="text"
              value={outputDir}
              onChange={(e) => {
                setOutputDir(e.target.value)
                setDirDirty(true)
              }}
              placeholder={t.workbench.outputDirPlaceholder}
              className="flex-1 min-w-0 px-3 py-1.5 rounded-lg border font-mono text-xs outline-none"
              style={{
                background: 'var(--surface)',
                borderColor: 'var(--border-strong)',
                color: 'var(--fg)',
              }}
            />
            <div className="flex items-center gap-1.5 shrink-0">
              <button
                type="button"
                disabled={pickingDir}
                onClick={handlePickOutputDir}
                className="px-2.5 py-1.5 rounded-lg border inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                style={{
                  background: 'var(--surface)',
                  borderColor: 'var(--border-strong)',
                  color: 'var(--fg)',
                }}
              >
                <FolderOpen className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
                {t.workbench.chooseDir}
              </button>
              <button
                type="button"
                onClick={() => handleOpenFolder({ path: outputDir || defaultSavedDir })}
                className="px-2.5 py-1.5 rounded-lg inline-flex items-center gap-1 cursor-pointer"
                style={{ background: 'var(--surface-2)', color: 'var(--fg)' }}
                title={t.workbench.openFolder}
              >
                {t.workbench.openFolder}
              </button>
              {outputDir.trim() && outputDir.trim() !== defaultSavedDir && (
                <button
                  type="button"
                  disabled={savingDefaultDir}
                  onClick={handleSaveDefaultDir}
                  className="px-2.5 py-1.5 rounded-lg inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                >
                  <Star className="w-3.5 h-3.5" />
                  {t.workbench.setDefaultDir}
                </button>
              )}
            </div>
          </div>
        )}

        <AnimatePresence initial={false}>
          {(showAdv || (kind === '小说' && mode === 'range')) && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="overflow-hidden"
            >
              <div
                className="pt-3 border-t grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs"
                style={{ borderColor: 'var(--border)' }}
              >
                {kind === '小说' && mode === 'range' && (
                  <>
                    <label className="space-y-1">
                      <span style={{ color: 'var(--muted)' }}>{t.workbench.rangeStart}</span>
                      <input
                        type="number"
                        min={1}
                        value={rangeStart}
                        onChange={(e) => setRangeStart(Number(e.target.value))}
                        className="w-full px-2.5 py-1.5 rounded-lg border"
                        style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
                      />
                    </label>
                    <label className="space-y-1">
                      <span style={{ color: 'var(--muted)' }}>{t.workbench.rangeEnd}</span>
                      <input
                        type="number"
                        min={1}
                        value={rangeEnd}
                        onChange={(e) => setRangeEnd(Number(e.target.value))}
                        className="w-full px-2.5 py-1.5 rounded-lg border"
                        style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
                      />
                    </label>
                  </>
                )}
                {showAdv && (
                  <>
                    <label className="space-y-1">
                      <span style={{ color: 'var(--muted)' }}>{t.workbench.threads}</span>
                      <input
                        type="number"
                        min={1}
                        max={32}
                        value={threads}
                        onChange={(e) => {
                          setThreads(Number(e.target.value))
                          setPrefsTouched(true)
                        }}
                        className="w-full px-2.5 py-1.5 rounded-lg border"
                        style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
                      />
                    </label>
                    <label className="space-y-1">
                      <span style={{ color: 'var(--muted)' }}>{t.workbench.delay}</span>
                      <input
                        type="number"
                        min={0}
                        max={60}
                        step={0.1}
                        value={delay}
                        onChange={(e) => {
                          setDelay(Number(e.target.value))
                          setPrefsTouched(true)
                        }}
                        className="w-full px-2.5 py-1.5 rounded-lg border"
                        style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
                      />
                    </label>
                  </>
                )}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </form>

      {/* Task Queue */}
      <div className="space-y-3">
        {isLocal && tasks.length > 0 && (
          <div className="text-[11px] px-1" style={{ color: 'var(--muted)' }}>
            {t.workbench.contextHint}
          </div>
        )}
        {tasks.length === 0 ? (
          <div className="card-surface rounded-2xl p-10 text-center space-y-2">
            <Layers className="w-8 h-8 mx-auto opacity-40" />
            <p className="text-sm" style={{ color: 'var(--muted)' }}>
              {t.workbench.noTasks}
            </p>
          </div>
        ) : (
          <AnimatePresence initial={false}>
            {tasks.map((task) => {
              const [cur, tot] = task.进度 || [0, 0]
              const pct = tot > 0 ? Math.min(100, Math.round((cur / tot) * 100)) : task.状态 === 'completed' ? 100 : 0
              const running = task.状态 === 'running' || task.状态 === 'pending'
              const col = statusColor(task.状态)
              const folderHint = task.输出文件 || task.输出目录 || ''
              return (
                <motion.div
                  key={task.id}
                  layout
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, scale: 0.98 }}
                  transition={{ duration: 0.2 }}
                  onContextMenu={(e) => {
                    e.preventDefault()
                    setCtxMenu({ task, x: e.clientX, y: e.clientY })
                  }}
                  className="card-surface rounded-2xl p-4 space-y-3 transition-colors"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-0.5 flex-1">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span
                          className="text-xs px-2 py-0.5 rounded-full font-medium"
                          style={{ background: 'var(--surface-2)', color: col }}
                        >
                          {t.status[task.状态] || task.状态}
                        </span>
                        <span className="text-xs px-2 py-0.5 rounded-md" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
                          {task.品类 === '漫画' ? t.workbench.kindManga : t.workbench.kindNovel}
                        </span>
                        <h3 className="text-sm font-semibold truncate">{task.标题 || task.url}</h3>
                      </div>
                      <div className="text-xs font-mono truncate" style={{ color: 'var(--muted)' }}>
                        {task.url}
                      </div>
                      {isLocal && folderHint && (
                        <div
                          className="text-[11px] font-mono truncate inline-flex items-center gap-1 max-w-full"
                          style={{ color: 'var(--muted)' }}
                          title={folderHint}
                        >
                          <Folder className="w-3 h-3 shrink-0 opacity-75" />
                          <span className="truncate">{folderHint}</span>
                        </div>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {isLocal && (
                        <button
                          type="button"
                          onClick={() =>
                            handleOpenFolder({ taskId: task.id, path: task.输出文件 || task.输出目录 || defaultSavedDir })
                          }
                          className="px-2.5 py-1.5 rounded-lg text-xs inline-flex items-center gap-1 cursor-pointer"
                          style={{ background: 'var(--surface-2)', color: 'var(--fg)' }}
                          title={t.workbench.openTargetFolder}
                        >
                          <FolderOpen className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
                          <span className="hidden sm:inline">{t.workbench.openFolder}</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => setLogTask(task)}
                        className="px-2.5 py-1.5 rounded-lg text-xs inline-flex items-center gap-1 cursor-pointer"
                        style={{ background: 'var(--surface-2)', color: 'var(--fg)' }}
                      >
                        <Terminal className="w-3.5 h-3.5" />
                        {t.workbench.viewLogs}
                      </button>
                      {running ? (
                        <button
                          type="button"
                          onClick={() => handleStop(task.id)}
                          className="px-2.5 py-1.5 rounded-lg text-xs inline-flex items-center gap-1 cursor-pointer"
                          style={{ background: 'var(--surface-2)', color: 'var(--danger)' }}
                        >
                          <Square className="w-3.5 h-3.5 fill-current" />
                          {t.common.stop}
                        </button>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => handleRetry(task.id)}
                            className="px-2.5 py-1.5 rounded-lg text-xs inline-flex items-center gap-1 cursor-pointer"
                            style={{ background: 'var(--surface-2)', color: 'var(--accent)' }}
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                            {t.common.retry}
                          </button>
                          <button
                            type="button"
                            onClick={() => openDeleteDialog(task)}
                            className="p-1.5 rounded-lg text-xs cursor-pointer"
                            style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
                            title={t.common.delete}
                            aria-label={`${t.common.delete}: ${task.标题 || task.url}`}
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        aria-haspopup="menu"
                        aria-expanded={ctxMenu?.task.id === task.id}
                        aria-label={`${t.workbench.moreActions}: ${task.标题 || task.url}`}
                        onClick={(e) => {
                          const rect = e.currentTarget.getBoundingClientRect()
                          setCtxMenu({ task, x: rect.right - 180, y: rect.bottom + 6 })
                        }}
                        className="w-7 h-7 rounded-lg inline-flex items-center justify-center cursor-pointer"
                        style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
                        title={t.workbench.moreActions}
                      >
                        <MoreVertical className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Animated progress bar */}
                  <div className="space-y-1">
                    <div className="w-full h-2 rounded-full overflow-hidden relative" style={{ background: 'var(--surface-2)' }}>
                      <motion.div
                        className={`h-full rounded-full relative overflow-hidden ${running ? 'progress-shimmer' : ''}`}
                        style={{ background: col }}
                        initial={false}
                        animate={{ width: `${pct}%` }}
                        transition={{ duration: 0.35, ease: 'easeOut' }}
                      />
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono" style={{ color: 'var(--muted)' }}>
                      <span>
                        {cur}/{tot || '?'} {t.workbench.chapters} ({pct}%)
                        {task.增量跳过 > 0 ? ` · ${t.workbench.skipped} ${task.增量跳过}` : ''}
                      </span>
                      <span>
                        {t.workbench.elapsed} {task.耗时秒}s
                      </span>
                    </div>
                  </div>

                  {task.错误 && (
                    <div className="text-xs px-3 py-2 rounded-lg" style={{ background: 'var(--surface-2)', color: 'var(--danger)' }}>
                      {task.错误}
                    </div>
                  )}
                </motion.div>
              )
            })}
          </AnimatePresence>
        )}
      </div>

      {/* Task Right-Click / Action Popover Menu */}
      <FloatingContextMenu
        open={Boolean(ctxMenu)}
        x={ctxMenu?.x ?? 0}
        y={ctxMenu?.y ?? 0}
        ariaLabel={ctxMenu ? `${t.workbench.moreActions}: ${ctxMenu.task.标题 || ctxMenu.task.url}` : t.workbench.moreActions}
        items={ctxMenu ? buildTaskMenuItems(ctxMenu.task) : []}
        onClose={() => setCtxMenu(null)}
      />

      {/* Live SSE Log Modal */}
      <Modal
        open={Boolean(logTask)}
        onClose={() => setLogTask(null)}
        title={t.workbench.logsTitle}
        subtitle={logTask ? `${logTask.标题 || logTask.url} (${logTask.id})` : ''}
        closeLabel={t.common.close}
        wide
      >
        {logError && (
          <div className="text-xs px-3 py-1.5 rounded-lg" style={{ background: 'var(--surface-2)', color: 'var(--warning)' }}>
            {t.workbench.logStreamError}
          </div>
        )}
        <div
          ref={logBoxRef}
          onScroll={(e) => {
            const el = e.currentTarget
            nearBottomRef.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48
          }}
          className="rounded-xl p-3 font-mono text-xs leading-relaxed h-[54vh] overflow-y-auto whitespace-pre-wrap"
          style={{ background: 'var(--bg)', border: '1px solid var(--border)' }}
        >
          {logLines.length === 0 ? (
            <span style={{ color: 'var(--muted)' }}>{logLoaded ? t.workbench.emptyLogs : t.common.loading}</span>
          ) : (
            logLines.map((ln, idx) => (
              <div
                key={idx}
                style={{
                  color:
                    ln.includes('❌') || ln.includes('失败') || ln.includes('ERROR')
                      ? 'var(--danger)'
                      : ln.includes('⚠️') || ln.includes('警告')
                        ? 'var(--warning)'
                        : ln.includes('✅')
                          ? 'var(--success)'
                          : 'var(--fg)',
                }}
              >
                {ln}
              </div>
            ))
          )}
          <div ref={logEndRef} />
        </div>
      </Modal>

      <DeleteConfirmModal
        open={Boolean(pendingDeleteTask)}
        title={t.workbench.deleteTaskTitle}
        subtitle={pendingDeleteTask?.标题 || pendingDeleteTask?.url || ''}
        description={t.workbench.deleteTaskDesc}
        deleteFileLabel={t.workbench.deleteFileOption}
        deleteFileHint={t.workbench.deleteFileHint}
        deleteFileChecked={deleteLocalFile}
        onDeleteFileChange={setDeleteLocalFile}
        filePreview={pendingDeleteTask?.输出文件 || pendingDeleteTask?.输出目录 || ''}
        confirmLabel={t.common.delete}
        confirmDeleteFileLabel={t.workbench.deleteConfirmWithFile}
        cancelLabel={t.common.cancel}
        closeLabel={t.common.close}
        busy={deletingTask}
        onCancel={() => !deletingTask && setPendingDeleteTask(null)}
        onConfirm={confirmDeleteTask}
      />
    </div>
  )
}
