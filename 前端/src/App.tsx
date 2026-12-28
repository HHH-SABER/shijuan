import React, { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, MotionConfig } from 'framer-motion'
import {
  AlertTriangle,
  BookOpen,
  Clock,
  Globe,
  KeyRound,
  Languages,
  Layers,
  Minimize2,
  Moon,
  Power,
  Puzzle,
  Settings,
  Sparkles,
  Sun,
  Wifi,
} from 'lucide-react'
import { apiFetch, buildAuthedUrl, getStoredToken, resolveWindowClose, setStoredToken, TaskSnapshot } from './api'
import appIconUrl from './assets/app-icon.png'
import { Modal } from './components/Modal'
import { dictionaries, Locale } from './i18n'
import { WorkbenchPage } from './pages/WorkbenchPage'
import { LibraryPage } from './pages/LibraryPage'
import { PurifyPage } from './pages/PurifyPage'
import { SitesPage } from './pages/SitesPage'
import { HistoryPage } from './pages/HistoryPage'
import { ExtensionPage } from './pages/ExtensionPage'
import { CloseBehaviorChoice, SettingsPage, ThemeChoice } from './pages/SettingsPage'

type PageId = 'workbench' | 'library' | 'purify' | 'sites' | 'history' | 'extension' | 'settings'

function applyColorSchemeMeta(choice: ThemeChoice) {
  const meta = document.querySelector('meta[name="color-scheme"]')
  if (!meta) return
  if (choice === 'system') {
    meta.setAttribute('content', 'light dark')
    try {
      localStorage.removeItem('shijuan-color-scheme')
    } catch {
      // ignore
    }
  } else {
    meta.setAttribute('content', choice)
    try {
      localStorage.setItem('shijuan-color-scheme', choice)
    } catch {
      // ignore
    }
  }
}

export const App: React.FC = () => {
  const [token, setToken] = useState<string>(() => getStoredToken())
  const [tokenInput, setTokenInput] = useState('')
  const [authAttempt, setAuthAttempt] = useState(0)
  const [authError, setAuthError] = useState('')
  const [authed, setAuthed] = useState(false)

  const [page, setPage] = useState<PageId>('workbench')
  const [locale, setLocale] = useState<Locale>(() => {
    try {
      const saved = localStorage.getItem('shijuan-locale')
      return saved === 'en-US' ? 'en-US' : 'zh-CN'
    } catch {
      return 'zh-CN'
    }
  })
  const [theme, setTheme] = useState<ThemeChoice>(() => {
    try {
      const saved = localStorage.getItem('shijuan-color-scheme')
      if (saved === 'light' || saved === 'dark') return saved
    } catch {
      // ignore
    }
    return 'system'
  })
  const [osPrefersDark, setOsPrefersDark] = useState<boolean>(() =>
    typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: dark)').matches,
  )
  const [motionEnabled, setMotionEnabled] = useState(true)
  const [closeBehavior, setCloseBehavior] = useState<CloseBehaviorChoice>('ask')
  const [closePromptOpen, setClosePromptOpen] = useState(false)
  const [closeRemember, setCloseRemember] = useState(false)
  const [closeBusy, setCloseBusy] = useState(false)

  const [overview, setOverview] = useState<any>(null)
  const [tasks, setTasks] = useState<TaskSnapshot[]>([])
  const [sseConnected, setSseConnected] = useState(false)
  const [toast, setToast] = useState<{ msg: string; tone: 'ok' | 'err' } | null>(null)
  const prevCompletedRef = useRef<number | null>(null)

  const t = dictionaries[locale]
  const renderedDark = theme === 'dark' || (theme === 'system' && osPrefersDark)

  const notify = useCallback((msg: string, tone: 'ok' | 'err' = 'ok') => {
    setToast({ msg, tone })
  }, [])

  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(null), 2600)
    return () => clearTimeout(timer)
  }, [toast])

  useEffect(() => {
    document.documentElement.lang = locale
    try {
      localStorage.setItem('shijuan-locale', locale)
    } catch {
      // ignore
    }
  }, [locale])

  useEffect(() => {
    applyColorSchemeMeta(theme)
  }, [theme])

  useEffect(() => {
    document.documentElement.dataset.motion = motionEnabled ? 'on' : 'off'
  }, [motionEnabled])

  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onMq = (e: MediaQueryListEvent) => setOsPrefersDark(e.matches)
    mq.addEventListener?.('change', onMq)
    const onStorage = (e: StorageEvent) => {
      if (e.key === 'shijuan-color-scheme') {
        setTheme(e.newValue === 'light' || e.newValue === 'dark' ? e.newValue : 'system')
      }
    }
    window.addEventListener('storage', onStorage)
    return () => {
      mq.removeEventListener?.('change', onMq)
      window.removeEventListener('storage', onStorage)
    }
  }, [])

  const loadInitial = useCallback(async () => {
    if (!token) {
      setAuthed(false)
      return
    }
    try {
      const [ov, tk] = await Promise.all([
        apiFetch('/api/v1/admin/overview'),
        apiFetch('/api/v1/tasks'),
      ])
      setOverview(ov)
      const list = tk.任务 || []
      setTasks(list)
      prevCompletedRef.current = list.filter((x: TaskSnapshot) => x.状态 === 'completed').length
      if (ov?.偏好?.语言 === 'en-US' || ov?.偏好?.语言 === 'zh-CN') {
        setLocale(ov.偏好.语言)
      }
      if (ov?.偏好?.主题 === 'system' || ov?.偏好?.主题 === 'light' || ov?.偏好?.主题 === 'dark') {
        setTheme(ov.偏好.主题)
      }
      if (typeof ov?.偏好?.动效 === 'boolean') {
        setMotionEnabled(ov.偏好.动效)
      }
      if (ov?.偏好?.关闭行为 === 'ask' || ov?.偏好?.关闭行为 === 'tray' || ov?.偏好?.关闭行为 === 'exit') {
        setCloseBehavior(ov.偏好.关闭行为)
      }
      setAuthed(true)
      setAuthError('')
    } catch (err: any) {
      setAuthed(false)
      if (err?.status === 401) {
        setAuthError(dictionaries[locale].common.tokenError)
      } else {
        setAuthError(err?.message || dictionaries[locale].common.connectFailed)
      }
    }
  }, [token, authAttempt, locale])

  useEffect(() => {
    loadInitial()
  }, [loadInitial])

  // Event-driven SSE stream (Phase 3 · T3.2)
  useEffect(() => {
    if (!authed || !token) return
    let closed = false
    const es = new EventSource(buildAuthedUrl('/api/v1/admin/events/stream'))
    es.onopen = () => {
      if (!closed) setSseConnected(true)
    }
    es.onerror = () => {
      if (!closed) setSseConnected(false)
    }
    const handleTasks = (ev: MessageEvent) => {
      try {
        const d = JSON.parse(ev.data)
        if (Array.isArray(d.任务)) setTasks(d.任务)
      } catch {
        // ignore
      }
    }
    es.addEventListener('tasks_snapshot', handleTasks)
    es.addEventListener('tasks_update', handleTasks)
    const handleExtDom = (ev: MessageEvent) => {
      if (closed) return
      try {
        window.dispatchEvent(new CustomEvent('shijuan:ext-dom', { detail: JSON.parse(ev.data) }))
      } catch {
        window.dispatchEvent(new CustomEvent('shijuan:ext-dom'))
      }
    }
    es.addEventListener('ext_dom_received', handleExtDom)
    const handleCloseReq = () => {
      if (closed) return
      setCloseRemember(false)
      setClosePromptOpen(true)
    }
    const handleSettingsUpdated = (ev: MessageEvent) => {
      try {
        const d = JSON.parse(ev.data)
        if (d?.关闭行为 === 'ask' || d?.关闭行为 === 'tray' || d?.关闭行为 === 'exit') {
          setCloseBehavior(d.关闭行为)
        }
      } catch {
        // ignore
      }
    }
    const handleBooksUpdated = () => {
      if (closed) return
      window.dispatchEvent(new CustomEvent('shijuan:books-updated'))
      apiFetch('/api/v1/admin/overview')
        .then((ov) => {
          if (!closed) setOverview(ov)
        })
        .catch(() => {})
    }
    es.addEventListener('window_close_requested', handleCloseReq)
    es.addEventListener('settings_updated', handleSettingsUpdated)
    es.addEventListener('books_updated', handleBooksUpdated)
    window.addEventListener('shijuan:close-requested', handleCloseReq)
    return () => {
      closed = true
      es.close()
      window.removeEventListener('shijuan:close-requested', handleCloseReq)
    }
  }, [authed, token])

  const completedCount = tasks.filter((x) => x.状态 === 'completed').length
  useEffect(() => {
    if (!authed) return
    if (prevCompletedRef.current === null) {
      prevCompletedRef.current = completedCount
      return
    }
    if (completedCount === prevCompletedRef.current) return
    prevCompletedRef.current = completedCount
    apiFetch('/api/v1/admin/overview')
      .then((ov) => setOverview(ov))
      .catch(() => {})
  }, [authed, completedCount])

  async function handleTokenSubmit(e: React.FormEvent) {
    e.preventDefault()
    const next = tokenInput.trim()
    if (!next) return
    setStoredToken(next)
    setToken(next)
    setAuthAttempt((n) => n + 1)
  }

  function handleLocaleChange(loc: Locale) {
    setLocale(loc)
    apiFetch('/api/v1/admin/settings', {
      method: 'PUT',
      body: JSON.stringify({ 偏好: { 语言: loc } }),
    }).catch(() => {})
  }

  function handleThemeChange(th: ThemeChoice) {
    setTheme(th)
    apiFetch('/api/v1/admin/settings', {
      method: 'PUT',
      body: JSON.stringify({ 偏好: { 主题: th } }),
    }).catch(() => {})
  }

  function handleMotionChange(flag: boolean) {
    setMotionEnabled(flag)
    apiFetch('/api/v1/admin/settings', {
      method: 'PUT',
      body: JSON.stringify({ 偏好: { 动效: flag } }),
    }).catch(() => {})
  }

  function handleCloseBehaviorChange(cb: CloseBehaviorChoice) {
    setCloseBehavior(cb)
    apiFetch('/api/v1/admin/settings', {
      method: 'PUT',
      body: JSON.stringify({ 偏好: { 关闭行为: cb } }),
    }).catch(() => {})
  }

  async function handleConfirmClose(action: 'tray' | 'exit') {
    setCloseBusy(true)
    try {
      const res = await resolveWindowClose(action, closeRemember)
      if (res?.ok === false) {
        notify(res.error || 'Operation failed', 'err')
        return
      }
      if (closeRemember) {
        setCloseBehavior(action)
      }
      setClosePromptOpen(false)
    } catch (err: any) {
      notify(err?.message || 'Operation failed', 'err')
    } finally {
      setCloseBusy(false)
    }
  }

  function handleQuickThemeToggle() {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches
    const currentlyDark = theme === 'dark' || (theme === 'system' && prefersDark)
    const target: ThemeChoice = currentlyDark ? 'light' : 'dark'
    const matchesSystem = (target === 'dark') === prefersDark
    handleThemeChange(matchesSystem ? 'system' : target)
  }

  const navItems: { id: PageId; label: string; icon: React.ComponentType<any> }[] = [
    { id: 'workbench', label: t.nav.workbench, icon: Layers },
    { id: 'library', label: t.nav.library, icon: BookOpen },
    { id: 'purify', label: t.nav.purify, icon: Sparkles },
    { id: 'sites', label: t.nav.sites, icon: Globe },
    { id: 'history', label: t.nav.history, icon: Clock },
    { id: 'extension', label: t.nav.extension, icon: Puzzle },
    { id: 'settings', label: t.nav.settings, icon: Settings },
  ]

  if (!authed) {
    return (
      <MotionConfig reducedMotion={motionEnabled ? 'user' : 'always'}>
        <div className="min-h-screen app-shell-bg flex items-center justify-center p-4">
          <motion.form
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            onSubmit={handleTokenSubmit}
            className="glass-panel rounded-3xl p-6 sm:p-8 max-w-md w-full space-y-5"
          >
            <div className="flex items-center gap-3">
              <img
                src={appIconUrl}
                alt={t.brand}
                className="w-11 h-11 rounded-2xl shadow-lg object-cover shrink-0"
              />
              <div>
                <h1 className="text-lg font-bold">{t.common.tokenTitle}</h1>
                <p className="text-xs" style={{ color: 'var(--muted)' }}>
                  {t.brandSub}
                </p>
              </div>
            </div>
            <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
              {t.common.tokenDesc}
            </p>
            <div className="relative">
              <KeyRound className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2" style={{ color: 'var(--muted)' }} />
              <input
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder={t.common.tokenPlaceholder}
                autoFocus
                className="w-full pl-10 pr-4 py-2.5 rounded-xl border text-sm font-mono outline-none"
                style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
              />
            </div>
            {authError && (
              <div className="text-xs" style={{ color: 'var(--danger)' }}>
                {authError}
              </div>
            )}
            <div className="flex items-center justify-between gap-3">
              <button
                type="button"
                onClick={() => setLocale(locale === 'zh-CN' ? 'en-US' : 'zh-CN')}
                className="text-xs inline-flex items-center gap-1 cursor-pointer"
                style={{ color: 'var(--muted)' }}
              >
                <Languages className="w-3.5 h-3.5" />
                {locale === 'zh-CN' ? 'English' : '简体中文'}
              </button>
              <button
                type="submit"
                className="px-5 py-2.5 rounded-xl text-sm font-medium cursor-pointer"
                style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
              >
                {t.common.tokenSubmit}
              </button>
            </div>
          </motion.form>
        </div>
      </MotionConfig>
    )
  }

  const stats = {
    任务总数: tasks.length,
    运行中: tasks.filter((x) => x.状态 === 'running' || x.状态 === 'pending').length,
    已完成: completedCount,
    异常或中断: tasks.filter(
      (x) =>
        x.状态 === 'failed' ||
        x.状态 === 'error' ||
        x.状态 === 'interrupted' ||
        x.状态 === 'stopped' ||
        x.状态 === 'dead_pending',
    ).length,
    书库数量: overview?.统计?.书库数量 ?? 0,
  }

  return (
    <MotionConfig reducedMotion={motionEnabled ? 'user' : 'always'}>
      <div className="min-h-screen app-shell-bg flex flex-col md:flex-row">
        {/* Desktop Sidebar */}
        <aside
          className="hidden md:flex md:flex-col w-60 shrink-0 p-4 border-r glass-panel sticky top-0 h-screen"
          style={{ borderColor: 'var(--border)' }}
        >
          <div className="flex items-center gap-3 px-2 pb-5">
            <img
              src={appIconUrl}
              alt={t.brand}
              className="w-9 h-9 rounded-xl shadow-md object-cover shrink-0"
            />
            <div className="min-w-0">
              <div className="font-bold text-sm tracking-tight">{t.brand}</div>
              <div className="text-[11px] font-mono truncate" style={{ color: 'var(--muted)' }}>
                v{overview?.版本 || '2.8.0'}
              </div>
            </div>
          </div>

          <nav className="flex-1 space-y-1">
            {navItems.map((item) => {
              const Icon = item.icon
              const active = page === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setPage(item.id)}
                  className="relative w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-xs font-medium text-left transition-colors cursor-pointer"
                  style={{ color: active ? 'var(--accent)' : 'var(--muted)' }}
                >
                  {active && (
                    <motion.span
                      layoutId="nav-active-pill"
                      transition={{ type: 'spring', stiffness: 460, damping: 34 }}
                      className="absolute inset-0 rounded-xl"
                      style={{ background: 'var(--accent-soft)' }}
                    />
                  )}
                  <Icon className="w-4 h-4 relative z-10 shrink-0" />
                  <span className="relative z-10">{item.label}</span>
                </button>
              )
            })}
          </nav>

          {/* Footer controls: Live SSE + Quick Lang & Theme */}
          <div className="pt-3 border-t space-y-2.5 text-xs" style={{ borderColor: 'var(--border)' }}>
            <div className="flex items-center gap-2 px-2" style={{ color: sseConnected ? 'var(--success)' : 'var(--warning)' }}>
              <Wifi className="w-3.5 h-3.5" />
              <span className="truncate">{sseConnected ? t.common.connected : t.common.reconnecting}</span>
            </div>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => handleLocaleChange(locale === 'zh-CN' ? 'en-US' : 'zh-CN')}
                className="flex-1 px-2.5 py-1.5 rounded-xl inline-flex items-center justify-center gap-1 cursor-pointer"
                style={{ background: 'var(--surface-2)', color: 'var(--fg)' }}
              >
                <Languages className="w-3.5 h-3.5" />
                {locale === 'zh-CN' ? 'EN' : '中文'}
              </button>
              <button
                type="button"
                onClick={handleQuickThemeToggle}
                className="px-2.5 py-1.5 rounded-xl inline-flex items-center justify-center cursor-pointer"
                style={{ background: 'var(--surface-2)', color: 'var(--fg)' }}
                title={t.settings.theme}
                aria-label={t.settings.theme}
              >
                {renderedDark ? <Sun className="w-3.5 h-3.5" /> : <Moon className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>
        </aside>

        {/* Mobile Top Bar */}
        <header
          className="md:hidden sticky top-0 z-20 glass-panel px-4 py-3 flex items-center justify-between border-b"
          style={{ borderColor: 'var(--border)' }}
        >
          <div className="flex items-center gap-2">
            <img
              src={appIconUrl}
              alt={t.brand}
              className="w-7 h-7 rounded-lg object-cover shrink-0"
            />
            <span className="font-bold text-sm">{t.brand}</span>
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => handleLocaleChange(locale === 'zh-CN' ? 'en-US' : 'zh-CN')}
              className="px-2.5 py-1 rounded-lg text-xs"
              style={{ background: 'var(--surface-2)' }}
            >
              {locale === 'zh-CN' ? 'EN' : '中文'}
            </button>
            <button
              type="button"
              onClick={handleQuickThemeToggle}
              className="p-1.5 rounded-lg"
              style={{ background: 'var(--surface-2)' }}
              aria-label={t.settings.theme}
            >
              {renderedDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
          </div>
        </header>

        {/* Main Content */}
        <main className="flex-1 min-w-0 px-4 sm:px-7 py-6 pb-24 md:pb-8 max-w-6xl w-full mx-auto">
          <AnimatePresence mode="wait">
            <motion.div
              key={page}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.16, ease: 'easeOut' }}
            >
              {page === 'workbench' && (
                <WorkbenchPage
                  t={t}
                  tasks={tasks}
                  stats={stats}
                  overview={overview}
                  motionEnabled={motionEnabled}
                  onRefresh={loadInitial}
                  notify={notify}
                />
              )}
              {page === 'library' && <LibraryPage t={t} overview={overview} notify={notify} />}
              {page === 'purify' && <PurifyPage t={t} notify={notify} />}
              {page === 'sites' && <SitesPage t={t} notify={notify} />}
              {page === 'history' && <HistoryPage t={t} notify={notify} />}
              {page === 'extension' && <ExtensionPage t={t} notify={notify} />}
              {page === 'settings' && (
                <SettingsPage
                  t={t}
                  locale={locale}
                  onLocaleChange={handleLocaleChange}
                  theme={theme}
                  onThemeChange={handleThemeChange}
                  motionEnabled={motionEnabled}
                  onMotionChange={handleMotionChange}
                  closeBehavior={closeBehavior}
                  onCloseBehaviorChange={handleCloseBehaviorChange}
                  overview={overview}
                  onRefresh={loadInitial}
                  notify={notify}
                />
              )}
            </motion.div>
          </AnimatePresence>
        </main>

        {/* Mobile Bottom Nav (includes all 7 pages with horizontal scroll) */}
        <nav
          className="md:hidden fixed bottom-0 inset-x-0 z-20 glass-panel border-t px-1.5 py-1.5 flex items-center justify-between gap-0.5 overflow-x-auto"
          style={{ borderColor: 'var(--border)' }}
        >
          {navItems.map((item) => {
            const Icon = item.icon
            const active = page === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setPage(item.id)}
                className="flex flex-col items-center gap-0.5 px-2 py-1 rounded-lg text-[10px] shrink-0"
                style={{ color: active ? 'var(--accent)' : 'var(--muted)' }}
              >
                <Icon className="w-4 h-4" />
                <span className="truncate max-w-[54px]">{item.label}</span>
              </button>
            )
          })}
        </nav>

        {/* Window Close Confirmation Modal (Hide to Tray vs Exit) */}
        <Modal
          open={closePromptOpen}
          onClose={() => !closeBusy && setClosePromptOpen(false)}
          title={t.closeDialog.title}
          closeLabel={t.common.close}
          preventClose={closeBusy}
        >
          <div className="space-y-4 text-xs">
            <p className="leading-relaxed" style={{ color: 'var(--fg)' }}>
              {t.closeDialog.desc}
            </p>

            {stats.运行中 > 0 && (
              <div
                className="p-3 rounded-xl flex items-start gap-2.5 leading-relaxed"
                style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{t.closeDialog.runningWarn.replace('{n}', String(stats.运行中))}</span>
              </div>
            )}

            <p className="text-[11px]" style={{ color: 'var(--muted)' }}>
              {t.closeDialog.trayHint}
            </p>

            <label className="flex items-center gap-2 cursor-pointer select-none pt-1">
              <input
                type="checkbox"
                checked={closeRemember}
                onChange={(e) => setCloseRemember(e.target.checked)}
                className="w-4 h-4 accent-[var(--accent)] cursor-pointer"
              />
              <span style={{ color: 'var(--muted)' }}>{t.closeDialog.remember}</span>
            </label>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t" style={{ borderColor: 'var(--border)' }}>
              <button
                type="button"
                disabled={closeBusy}
                onClick={() => handleConfirmClose('exit')}
                className="px-3.5 py-2 rounded-xl inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                style={{ background: 'var(--surface-2)', color: 'var(--danger)' }}
              >
                <Power className="w-3.5 h-3.5" />
                {t.closeDialog.exitNow}
              </button>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={closeBusy}
                  onClick={() => setClosePromptOpen(false)}
                  className="px-3.5 py-2 rounded-xl cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
                >
                  {t.common.cancel}
                </button>
                <button
                  type="button"
                  autoFocus
                  disabled={closeBusy}
                  onClick={() => handleConfirmClose('tray')}
                  className="px-4 py-2 rounded-xl font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
                >
                  <Minimize2 className="w-3.5 h-3.5" />
                  {t.closeDialog.hideToTray}
                </button>
              </div>
            </div>
          </div>
        </Modal>

        {/* Floating Toast */}
        <AnimatePresence>
          {toast && (
            <motion.div
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 12, scale: 0.96 }}
              className="fixed bottom-16 md:bottom-6 right-5 z-50 px-4 py-2.5 rounded-xl text-xs font-medium shadow-xl"
              style={{
                background: toast.tone === 'err' ? 'var(--danger)' : 'var(--surface)',
                color: toast.tone === 'err' ? '#ffffff' : 'var(--fg)',
                border: '1px solid var(--border-strong)',
              }}
            >
              {toast.msg}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </MotionConfig>
  )
}
export default App
