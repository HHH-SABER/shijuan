import React, { useEffect, useState } from 'react'
import { Check, Globe, Plus, RefreshCw, ShieldCheck, Trash2, X } from 'lucide-react'
import { apiFetch } from '../api'

interface SitesPageProps {
  t: any
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

export const SitesPage: React.FC<SitesPageProps> = ({ t, notify }) => {
  const [sites, setSites] = useState<any[]>([])
  const [adapterCount, setAdapterCount] = useState(0)
  const [selectors, setSelectors] = useState<any[]>([])
  const [adwords, setAdwords] = useState<any[]>([])
  const [domain, setDomain] = useState('')
  const [selector, setSelector] = useState('')
  const [loading, setLoading] = useState(true)

  async function loadAll() {
    setLoading(true)
    try {
      const [sRes, hRes] = await Promise.all([
        apiFetch('/api/v1/admin/sites'),
        apiFetch('/api/v1/admin/heal/suggestions'),
      ])
      setSites(sRes.站点 || [])
      setAdapterCount(sRes.已加载适配器数 || 0)
      setSelectors(hRes.选择器建议 || [])
      setAdwords(hRes.广告词候选 || [])
    } catch (err: any) {
      notify(err?.message || 'Load failed', 'err')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
  }, [])

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault()
    if (!domain.trim()) return
    try {
      const sel = selector.trim()
      await apiFetch('/api/v1/admin/sites', {
        method: 'POST',
        body: JSON.stringify({
          domain: domain.trim().toLowerCase(),
          content_selector: sel || undefined,
          content_selectors: sel ? [sel] : [],
        }),
      })
      setDomain('')
      setSelector('')
      notify(t.common.saved, 'ok')
      loadAll()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    }
  }

  async function handleDelete(dom: string) {
    try {
      await apiFetch(`/api/v1/admin/sites/${encodeURIComponent(dom)}`, { method: 'DELETE' })
      loadAll()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    }
  }

  async function handleHeal(kind: 'selector' | 'adword', dom: string, action: 'accept' | 'ignore', text?: string) {
    try {
      await apiFetch('/api/v1/admin/heal/action', {
        method: 'POST',
        body: JSON.stringify({ kind, domain: dom, action, text }),
      })
      notify(action === 'accept' ? t.sites.accept : t.sites.ignore, 'ok')
      loadAll()
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{t.sites.title}</h2>
          <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
            {t.sites.subtitle}
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className="px-3 py-1.5 rounded-xl font-mono" style={{ background: 'var(--surface-2)' }}>
            {t.sites.loadedAdapters}: <strong>{adapterCount}</strong>
          </span>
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
      </div>

      {/* Add Site Rule */}
      <form onSubmit={handleAdd} className="glass-panel rounded-2xl p-4 flex flex-col sm:flex-row gap-2.5 text-xs">
        <input
          value={domain}
          onChange={(e) => setDomain(e.target.value)}
          placeholder={t.sites.domainPlaceholder}
          required
          className="flex-1 px-3 py-2 rounded-xl border font-mono"
          style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
        />
        <input
          value={selector}
          onChange={(e) => setSelector(e.target.value)}
          placeholder={t.sites.selectorPlaceholder}
          className="flex-1 px-3 py-2 rounded-xl border font-mono"
          style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
        />
        <button
          type="submit"
          className="px-4 py-2 rounded-xl font-medium inline-flex items-center justify-center gap-1.5 shrink-0 cursor-pointer"
          style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
        >
          <Plus className="w-4 h-4" />
          {t.sites.addSite}
        </button>
      </form>

      {/* Configured Sites */}
      <div className="card-surface rounded-2xl p-4 space-y-3">
        <h3 className="text-sm font-semibold inline-flex items-center gap-1.5">
          <Globe className="w-4 h-4" style={{ color: 'var(--info)' }} />
          {t.sites.configuredSites} ({sites.length})
        </h3>
        {sites.length === 0 ? (
          <div className="text-xs py-4 text-center" style={{ color: 'var(--muted)' }}>
            {t.common.empty}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {sites.map((s) => (
              <div
                key={s.domain}
                className="p-3 rounded-xl flex items-center justify-between gap-2 text-xs"
                style={{ background: 'var(--surface-2)' }}
              >
                <div className="min-w-0">
                  <div className="font-mono font-semibold truncate">{s.domain}</div>
                  <div className="font-mono truncate mt-0.5" style={{ color: 'var(--muted)' }}>
                    {(Array.isArray(s.content_selectors) && s.content_selectors.length > 0
                      ? s.content_selectors.join(', ')
                      : s.content_selector) || JSON.stringify(s).slice(0, 60)}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleDelete(s.domain)}
                  aria-label={`${t.common.delete}: ${s.domain}`}
                  title={t.common.delete}
                  className="p-1.5 rounded-lg cursor-pointer shrink-0"
                  style={{ color: 'var(--danger)' }}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Auto-Heal & Adword Review */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="card-surface rounded-2xl p-4 space-y-3">
          <h3 className="text-sm font-semibold inline-flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4" style={{ color: 'var(--success)' }} />
            {t.sites.healSelectors} ({selectors.length})
          </h3>
          {selectors.length === 0 ? (
            <div className="text-xs py-4 text-center" style={{ color: 'var(--muted)' }}>
              {t.sites.noSuggestions}
            </div>
          ) : (
            selectors.map((item, idx) => (
              <div key={idx} className="p-3 rounded-xl space-y-2 text-xs" style={{ background: 'var(--surface-2)' }}>
                <div className="font-mono font-semibold">{item.domain || item.域名}</div>
                <div className="font-mono break-all" style={{ color: 'var(--muted)' }}>
                  {item.selector || item.建议选择器 || JSON.stringify(item)}
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    onClick={() => handleHeal('selector', item.domain || item.域名, 'accept')}
                    className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer"
                    style={{ background: 'var(--surface)', color: 'var(--success)' }}
                  >
                    <Check className="w-3.5 h-3.5" />
                    {t.sites.accept}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleHeal('selector', item.domain || item.域名, 'ignore')}
                    className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer"
                    style={{ background: 'var(--surface)', color: 'var(--muted)' }}
                  >
                    <X className="w-3.5 h-3.5" />
                    {t.sites.ignore}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="card-surface rounded-2xl p-4 space-y-3">
          <h3 className="text-sm font-semibold inline-flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4" style={{ color: 'var(--warning)' }} />
            {t.sites.healAdwords} ({adwords.length})
          </h3>
          {adwords.length === 0 ? (
            <div className="text-xs py-4 text-center" style={{ color: 'var(--muted)' }}>
              {t.sites.noSuggestions}
            </div>
          ) : (
            adwords.slice(0, 30).map((item, idx) => {
              const dom = item.domain || item.域名 || ''
              const word = item.词 || item.文本 || item.text || ''
              return (
                <div key={idx} className="p-3 rounded-xl flex items-center justify-between gap-2 text-xs" style={{ background: 'var(--surface-2)' }}>
                  <div className="min-w-0">
                    <div className="font-mono text-[11px]" style={{ color: 'var(--muted)' }}>
                      {dom} · ×{item.次数 || 1}
                    </div>
                    <div className="truncate font-medium mt-0.5">{word}</div>
                  </div>
                  <div className="flex gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleHeal('adword', dom, 'accept', word)}
                      className="p-1.5 rounded-lg cursor-pointer"
                      style={{ background: 'var(--surface)', color: 'var(--success)' }}
                      title={t.sites.accept}
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleHeal('adword', dom, 'ignore', word)}
                      className="p-1.5 rounded-lg cursor-pointer"
                      style={{ background: 'var(--surface)', color: 'var(--muted)' }}
                      title={t.sites.ignore}
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}
