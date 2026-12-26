import React, { useEffect, useRef, useState } from 'react'
import { AlertTriangle, Check, Copy, FolderOpen, Languages, Monitor, Moon, Save, Sparkles, Sun } from 'lucide-react'
import { apiFetch, openLocalFolder, pickLocalFolder } from '../api'
import { Locale } from '../i18n'

export type ThemeChoice = 'system' | 'light' | 'dark'
export type CloseBehaviorChoice = 'ask' | 'tray' | 'exit'

interface SettingsPageProps {
  t: any
  locale: Locale
  onLocaleChange: (loc: Locale) => void
  theme: ThemeChoice
  onThemeChange: (th: ThemeChoice) => void
  motionEnabled: boolean
  onMotionChange: (flag: boolean) => void
  closeBehavior: CloseBehaviorChoice
  onCloseBehaviorChange: (cb: CloseBehaviorChoice) => void
  overview: any
  onRefresh?: () => void
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

export const SettingsPage: React.FC<SettingsPageProps> = ({
  t,
  locale,
  onLocaleChange,
  theme,
  onThemeChange,
  motionEnabled,
  onMotionChange,
  closeBehavior,
  onCloseBehaviorChange,
  overview,
  onRefresh,
  notify,
}) => {
  const pref = overview?.偏好 || {}
  const isLocal = overview?.本机 !== false
  const [threads, setThreads] = useState<number>(pref.默认线程 || 4)
  const [delay, setDelay] = useState<number>(pref.默认延迟 ?? 0.5)
  const [defaultEpub, setDefaultEpub] = useState<boolean>(Boolean(pref.默认导出EPUB))
  const [outputDir, setOutputDir] = useState<string>(String(pref.默认输出目录 || overview?.路径?.输出目录 || ''))
  const [formDirty, setFormDirty] = useState(false)
  const [copied, setCopied] = useState(false)
  const [saving, setSaving] = useState(false)
  const copyTimerRef = useRef<number | null>(null)

  useEffect(() => {
    if (formDirty || !overview) return
    const p = overview.偏好 || {}
    if (typeof p.默认线程 === 'number') setThreads(p.默认线程)
    if (typeof p.默认延迟 === 'number') setDelay(p.默认延迟)
    if (typeof p.默认导出EPUB === 'boolean') setDefaultEpub(p.默认导出EPUB)
    const dir = String(p.默认输出目录 || overview?.路径?.输出目录 || '')
    if (dir) setOutputDir(dir)
  }, [overview, formDirty])

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current)
    }
  }, [])

  async function savePrefs() {
    setSaving(true)
    try {
      const safeThreads = Math.min(32, Math.max(1, Math.floor(Number.isFinite(threads) ? threads : 4)))
      const safeDelay = Math.min(60, Math.max(0, Number.isFinite(delay) ? delay : 0))
      const prefPayload: Record<string, any> = {
        语言: locale,
        主题: theme,
        动效: motionEnabled,
        关闭行为: closeBehavior,
        默认线程: safeThreads,
        默认延迟: safeDelay,
        默认导出EPUB: defaultEpub,
      }
      if (isLocal && outputDir.trim()) {
        prefPayload.默认输出目录 = outputDir.trim()
      }
      await apiFetch('/api/v1/admin/settings', {
        method: 'PUT',
        body: JSON.stringify({ 偏好: prefPayload }),
      })
      setFormDirty(false)
      notify(t.common.saved, 'ok')
      onRefresh?.()
    } catch (err: any) {
      notify(err?.message || 'Save failed', 'err')
    } finally {
      setSaving(false)
    }
  }

  async function handlePickDefaultDir() {
    try {
      const chosen = await pickLocalFolder(outputDir)
      if (chosen) {
        setOutputDir(chosen)
        setFormDirty(true)
      }
    } catch (err: any) {
      notify(err?.message || 'Pick failed', 'err')
    }
  }

  async function copyUrl() {
    const addr = overview?.远控?.展示地址 || ''
    if (!addr) return
    try {
      await navigator.clipboard.writeText(addr)
      setCopied(true)
      if (copyTimerRef.current !== null) window.clearTimeout(copyTimerRef.current)
      copyTimerRef.current = window.setTimeout(() => setCopied(false), 1600)
    } catch {
      notify(addr, 'ok')
    }
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h2 className="text-xl font-semibold tracking-tight">{t.settings.title}</h2>
        <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
          {t.settings.subtitle}
        </p>
      </div>

      {/* Appearance & Language */}
      <div className="card-surface rounded-2xl p-5 space-y-5 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex items-center gap-2 font-semibold text-sm">
            <Languages className="w-4 h-4" style={{ color: 'var(--accent)' }} />
            {t.settings.language}
          </div>
          <div className="inline-flex rounded-xl p-1" style={{ background: 'var(--surface-2)' }}>
            {(
              [
                ['zh-CN', '简体中文'],
                ['en-US', 'English'],
              ] as const
            ).map(([loc, label]) => (
              <button
                key={loc}
                type="button"
                onClick={() => onLocaleChange(loc)}
                className="px-3 py-1.5 rounded-lg font-medium cursor-pointer"
                style={{
                  background: locale === loc ? 'var(--surface)' : 'transparent',
                  color: locale === loc ? 'var(--fg)' : 'var(--muted)',
                }}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t" style={{ borderColor: 'var(--border)' }}>
          <div className="font-semibold text-sm">{t.settings.theme}</div>
          <div className="inline-flex rounded-xl p-1" style={{ background: 'var(--surface-2)' }}>
            {(
              [
                ['system', t.settings.themeSystem, Monitor],
                ['light', t.settings.themeLight, Sun],
                ['dark', t.settings.themeDark, Moon],
              ] as const
            ).map(([val, label, Icon]) => (
              <button
                key={val}
                type="button"
                onClick={() => onThemeChange(val)}
                className="px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
                style={{
                  background: theme === val ? 'var(--surface)' : 'transparent',
                  color: theme === val ? 'var(--fg)' : 'var(--muted)',
                }}
              >
                <Icon className="w-3.5 h-3.5" />
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t" style={{ borderColor: 'var(--border)' }}>
          <div>
            <div className="font-semibold text-sm inline-flex items-center gap-1.5">
              <Sparkles className="w-4 h-4" style={{ color: 'var(--accent)' }} />
              {t.settings.motion}
            </div>
            <p className="mt-0.5" style={{ color: 'var(--muted)' }}>
              {t.settings.motionDesc}
            </p>
          </div>
          <input
            type="checkbox"
            checked={motionEnabled}
            onChange={(e) => onMotionChange(e.target.checked)}
            className="w-4 h-4 accent-[var(--accent)] cursor-pointer"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-4 border-t" style={{ borderColor: 'var(--border)' }}>
          <div className="font-semibold text-sm">{t.settings.closeBehavior}</div>
          <div className="inline-flex rounded-xl p-1" style={{ background: 'var(--surface-2)' }}>
            {(
              [
                ['ask', t.settings.closeAsk],
                ['tray', t.settings.closeTray],
                ['exit', t.settings.closeExit],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => onCloseBehaviorChange(val)}
                className="px-3 py-1.5 rounded-lg font-medium cursor-pointer"
                style={{
                  background: closeBehavior === val ? 'var(--surface)' : 'transparent',
                  color: closeBehavior === val ? 'var(--fg)' : 'var(--muted)',
                }}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-4 border-t" style={{ borderColor: 'var(--border)' }}>
          <label className="space-y-1">
            <span style={{ color: 'var(--muted)' }}>{t.settings.defaultThreads}</span>
            <input
              type="number"
              min={1}
              max={32}
              value={threads}
              onChange={(e) => {
                setThreads(Number(e.target.value))
                setFormDirty(true)
              }}
              className="w-full px-3 py-2 rounded-xl border font-mono"
              style={{ background: 'var(--bg)', borderColor: 'var(--border-strong)' }}
            />
          </label>
          <label className="space-y-1">
            <span style={{ color: 'var(--muted)' }}>{t.settings.defaultDelay}</span>
            <input
              type="number"
              min={0}
              max={60}
              step={0.1}
              value={delay}
              onChange={(e) => {
                setDelay(Number(e.target.value))
                setFormDirty(true)
              }}
              className="w-full px-3 py-2 rounded-xl border font-mono"
              style={{ background: 'var(--bg)', borderColor: 'var(--border-strong)' }}
            />
          </label>
        </div>

        {isLocal && (
          <div className="space-y-1.5 pt-3 border-t" style={{ borderColor: 'var(--border)' }}>
            <span style={{ color: 'var(--muted)' }}>{t.settings.outputDir}</span>
            <div className="flex flex-col sm:flex-row gap-2">
              <input
                type="text"
                value={outputDir}
                onChange={(e) => {
                  setOutputDir(e.target.value)
                  setFormDirty(true)
                }}
                className="flex-1 min-w-0 px-3 py-2 rounded-xl border font-mono"
                style={{ background: 'var(--bg)', borderColor: 'var(--border-strong)' }}
              />
              <button
                type="button"
                onClick={handlePickDefaultDir}
                className="px-3 py-2 rounded-xl border inline-flex items-center gap-1.5 shrink-0 cursor-pointer"
                style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
              >
                <FolderOpen className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
                {t.workbench.chooseDir}
              </button>
              <button
                type="button"
                onClick={() =>
                  openLocalFolder({ path: outputDir }).catch((err: any) => notify(err?.message || 'Error', 'err'))
                }
                className="px-3 py-2 rounded-xl shrink-0 cursor-pointer"
                style={{ background: 'var(--surface-2)' }}
              >
                {t.workbench.openFolder}
              </button>
            </div>
          </div>
        )}

        <label className="flex items-center gap-2 cursor-pointer">
          <input
            type="checkbox"
            checked={defaultEpub}
            onChange={(e) => {
              setDefaultEpub(e.target.checked)
              setFormDirty(true)
            }}
            className="accent-[var(--accent)]"
          />
          <span>{t.settings.defaultEpub}</span>
        </label>

        <div className="flex justify-end">
          <button
            type="button"
            disabled={saving}
            onClick={savePrefs}
            className="px-5 py-2 rounded-xl font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            <Save className="w-4 h-4" />
            {t.common.save}
          </button>
        </div>
      </div>

      {/* System & Remote Info */}
      <div className="card-surface rounded-2xl p-5 space-y-3 text-xs">
        <h3 className="text-sm font-semibold">{t.settings.remoteInfo}</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 font-mono">
          <div className="p-3 rounded-xl" style={{ background: 'var(--surface-2)' }}>
            <div style={{ color: 'var(--muted)' }}>{t.settings.version}</div>
            <div className="font-semibold mt-0.5">v{overview?.版本 || '2.8.0'}</div>
          </div>
          <div className="p-3 rounded-xl" style={{ background: 'var(--surface-2)' }}>
            <div style={{ color: 'var(--muted)' }}>{t.settings.mode}</div>
            <div className="font-semibold mt-0.5">{overview?.形态 || 'source'}</div>
          </div>
          <div className="p-3 rounded-xl sm:col-span-2 flex items-center justify-between gap-2" style={{ background: 'var(--surface-2)' }}>
            <div className="min-w-0">
              <div style={{ color: 'var(--muted)' }}>{t.settings.remoteAddr}</div>
              <div className="font-semibold truncate mt-0.5">{overview?.远控?.展示地址 || '—'}</div>
            </div>
            <button
              type="button"
              onClick={copyUrl}
              className="px-2.5 py-1.5 rounded-lg inline-flex items-center gap-1 shrink-0 cursor-pointer"
              style={{ background: 'var(--surface)' }}
            >
              {copied ? <Check className="w-3.5 h-3.5" style={{ color: 'var(--success)' }} /> : <Copy className="w-3.5 h-3.5" />}
              {copied ? t.common.copied : t.common.copy}
            </button>
          </div>
          {overview?.远控?.地址提示 && (
            <div
              className="p-3 rounded-xl sm:col-span-2 flex items-start gap-2 font-sans"
              style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{overview.远控.地址提示}</span>
            </div>
          )}
          {overview?.路径 && (
            <div className="p-3 rounded-xl sm:col-span-2" style={{ background: 'var(--surface-2)' }}>
              <div style={{ color: 'var(--muted)' }}>{t.settings.stateRoot}</div>
              <div className="truncate mt-0.5">{overview.路径.状态根}</div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
