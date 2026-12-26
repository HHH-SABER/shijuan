import React, { useEffect, useState } from 'react'
import { Puzzle, RefreshCw, Save } from 'lucide-react'
import { apiFetch } from '../api'

interface ExtensionPageProps {
  t: any
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

export const ExtensionPage: React.FC<ExtensionPageProps> = ({ t, notify }) => {
  const [whitelistText, setWhitelistText] = useState('')
  const [items, setItems] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)

  async function loadAll() {
    setLoading(true)
    try {
      const [wRes, dRes] = await Promise.all([
        apiFetch('/api/v1/ext/whitelist'),
        apiFetch('/api/v1/ext/dom/recent'),
      ])
      setWhitelistText((wRes.domains || []).join('\n'))
      setItems(dRes.条目 || [])
    } catch (err: any) {
      notify(err?.message || 'Only localhost can access extension relay', 'err')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
    const onDomPushed = () => {
      apiFetch('/api/v1/ext/dom/recent')
        .then((dRes) => setItems(dRes.条目 || []))
        .catch(() => {})
    }
    window.addEventListener('shijuan:ext-dom', onDomPushed)
    return () => window.removeEventListener('shijuan:ext-dom', onDomPushed)
  }, [])

  async function saveWhitelist() {
    if (saving) return
    setSaving(true)
    const domains = whitelistText
      .split(/[\n,，;；]+/)
      .map((x) => x.trim())
      .filter(Boolean)
    try {
      await apiFetch('/api/v1/ext/whitelist', {
        method: 'POST',
        body: JSON.stringify({ domains }),
      })
      notify(t.common.saved, 'ok')
      loadAll()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{t.extension.title}</h2>
          <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
            {t.extension.subtitle}
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          aria-label={t.common.refresh}
          title={t.common.refresh}
          className="p-2 rounded-xl border cursor-pointer"
          style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      <div className="card-surface rounded-2xl p-4 space-y-3 text-xs">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold inline-flex items-center gap-1.5">
            <Puzzle className="w-4 h-4" style={{ color: 'var(--accent)' }} />
            {t.extension.whitelistTitle}
          </h3>
          <button
            type="button"
            disabled={saving}
            onClick={saveWhitelist}
            className="px-3.5 py-1.5 rounded-xl font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            <Save className="w-3.5 h-3.5" />
            {t.extension.saveWhitelist}
          </button>
        </div>
        <textarea
          rows={3}
          value={whitelistText}
          onChange={(e) => setWhitelistText(e.target.value)}
          placeholder={t.extension.whitelistPlaceholder}
          className="w-full p-3 rounded-xl border font-mono"
          style={{ background: 'var(--bg)', borderColor: 'var(--border-strong)' }}
        />
      </div>

      <div className="space-y-3">
        <h3 className="text-sm font-semibold">
          {t.extension.recentDom} ({items.length})
        </h3>
        {items.length === 0 ? (
          <div className="card-surface rounded-2xl p-8 text-center text-xs" style={{ color: 'var(--muted)' }}>
            {t.extension.noDom}
          </div>
        ) : (
          items.map((it, idx) => (
            <div key={idx} className="card-surface rounded-2xl p-4 space-y-2 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">{it.title || it.url}</span>
                <span className="font-mono px-2 py-0.5 rounded-md" style={{ background: 'var(--surface-2)', color: 'var(--info)' }}>
                  {it.domain} · {it.kind}
                </span>
              </div>
              {it.extract_meta && Object.keys(it.extract_meta).length > 0 && (
                <div className="flex flex-wrap gap-3 font-mono" style={{ color: 'var(--muted)' }}>
                  <span>
                    {t.extension.lang}: {it.extract_meta.语种 || '—'}
                  </span>
                  <span>
                    {t.extension.paras}: {it.extract_meta.段落数 ?? 0}
                  </span>
                  <span>
                    {t.extension.hiddenRemoved}: {it.extract_meta.已删隐藏节点数 ?? 0}
                  </span>
                </div>
              )}
              {it.preview && (
                <p className="p-2.5 rounded-xl leading-relaxed" style={{ background: 'var(--surface-2)' }}>
                  {it.preview}
                </p>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  )
}
