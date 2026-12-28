import React, { useEffect, useRef, useState } from 'react'
import { RefreshCw, Search, Skull, Clock } from 'lucide-react'
import { apiFetch } from '../api'
import { DeleteConfirmModal } from '../components/DeleteConfirmModal'

interface HistoryPageProps {
  t: any
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

export const HistoryPage: React.FC<HistoryPageProps> = ({ t, notify }) => {
  const [tab, setTab] = useState<'history' | 'dead'>('history')
  const [q, setQ] = useState('')
  const [history, setHistory] = useState<any[]>([])
  const [deadbooks, setDeadbooks] = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [pendingDelete, setPendingDelete] = useState<any | null>(null)
  const [deleteLocalFile, setDeleteLocalFile] = useState(false)
  const [deletingDead, setDeletingDead] = useState(false)
  const reqSeqRef = useRef(0)

  async function loadAll(search = q) {
    const seq = ++reqSeqRef.current
    setLoading(true)
    try {
      const [hRes, dRes] = await Promise.all([
        apiFetch(`/api/v1/admin/history?q=${encodeURIComponent(search)}`),
        apiFetch('/api/v1/admin/deadbooks'),
      ])
      if (seq !== reqSeqRef.current) return
      setHistory(hRes.站点历史 || [])
      setDeadbooks(dRes.清单 || [])
    } catch (err: any) {
      if (seq === reqSeqRef.current) {
        notify(err?.message || 'Load failed', 'err')
      }
    } finally {
      if (seq === reqSeqRef.current) {
        setLoading(false)
      }
    }
  }

  useEffect(() => {
    const timer = setTimeout(() => {
      loadAll(q)
    }, q ? 240 : 0)
    return () => clearTimeout(timer)
  }, [q])

  function deadStatusLabel(status?: string): string {
    if (status === '已忽略') return t.history.deadStatusIgnored
    if (status === '已删除') return t.history.deadStatusDeleted
    return t.history.deadStatusPending
  }

  async function handleDeadAction(d: any, action: 'ignore' | 'restore' | 'delete', deleteFile = false) {
    if (action === 'delete') setDeletingDead(true)
    try {
      const payload: Record<string, any> = { key: d.键 || '', url: d.网址 || '', action }
      if (action === 'delete') payload.delete_file = Boolean(deleteFile)
      const res = await apiFetch('/api/v1/admin/deadbooks/action', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      if (res && res.ok === false) {
        notify(res.error || 'Operation failed', 'err')
        return
      }
      if (action === 'delete') {
        notify(deleteFile ? t.history.deletedDeadWithFiles : t.history.deletedDeadOnly, 'ok')
      } else {
        notify('OK', 'ok')
      }
      setPendingDelete(null)
      loadAll(q)
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    } finally {
      if (action === 'delete') setDeletingDead(false)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{t.history.title}</h2>
          <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
            {t.history.subtitle}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl p-1 text-xs" style={{ background: 'var(--surface-2)' }}>
            <button
              type="button"
              onClick={() => setTab('history')}
              className="px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
              style={{
                background: tab === 'history' ? 'var(--surface)' : 'transparent',
                color: tab === 'history' ? 'var(--fg)' : 'var(--muted)',
              }}
            >
              <Clock className="w-3.5 h-3.5" />
              {t.history.tabHistory} ({history.length})
            </button>
            <button
              type="button"
              onClick={() => setTab('dead')}
              className="px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 cursor-pointer"
              style={{
                background: tab === 'dead' ? 'var(--surface)' : 'transparent',
                color: tab === 'dead' ? 'var(--fg)' : 'var(--muted)',
              }}
            >
              <Skull className="w-3.5 h-3.5" />
              {t.history.tabDead} ({deadbooks.length})
            </button>
          </div>
          <button
            type="button"
            onClick={() => loadAll(q)}
            aria-label={t.common.refresh}
            title={t.common.refresh}
            className="p-2 rounded-xl border cursor-pointer"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {tab === 'history' ? (
        <div className="space-y-3">
          <div className="relative max-w-xs">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--muted)' }} />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t.common.searchPlaceholder}
              className="w-full pl-8 pr-3 py-1.5 rounded-xl border text-xs"
              style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
            />
          </div>

          <div className="card-surface rounded-2xl overflow-hidden">
            {history.length === 0 ? (
              <div className="p-8 text-center text-xs" style={{ color: 'var(--muted)' }}>
                {t.common.empty}
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
                    <tr>
                      <th className="p-3">{t.history.domain}</th>
                      <th className="p-3">{t.history.tasks}</th>
                      <th className="p-3">{t.history.lastCrawl}</th>
                      <th className="p-3">{t.history.antibot}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((h, idx) => (
                      <tr key={idx} className="border-t" style={{ borderColor: 'var(--border)' }}>
                        <td className="p-3 font-mono font-medium">{h.域名}</td>
                        <td className="p-3 font-mono">{h.任务数 ?? 0}</td>
                        <td className="p-3 font-mono" style={{ color: 'var(--muted)' }}>
                          {h.最近抓取 || '—'}
                        </td>
                        <td className="p-3 font-mono" style={{ color: 'var(--warning)' }}>
                          {h.反爬统计 ? Object.entries(h.反爬统计).map(([k, v]) => `${k}×${v}`).join(', ') || '—' : '—'}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="space-y-2.5">
          {deadbooks.length === 0 ? (
            <div className="card-surface rounded-2xl p-8 text-center text-xs" style={{ color: 'var(--muted)' }}>
              {t.common.empty}
            </div>
          ) : (
            deadbooks.map((d, idx) => {
              const displayUrl = d.网址 || d.键 || ''
              return (
                <div key={d.键 || idx} className="card-surface rounded-2xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-full" style={{ background: 'var(--surface-2)', color: 'var(--warning)' }}>
                        {deadStatusLabel(d.状态)}
                      </span>
                      <span className="font-semibold">{d.书名 || displayUrl}</span>
                    </div>
                    <div className="font-mono truncate" style={{ color: 'var(--muted)' }}>
                      {displayUrl} · {d.原因 || d.类型 || ''}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleDeadAction(d, 'ignore')}
                      className="px-2.5 py-1.5 rounded-lg cursor-pointer"
                      style={{ background: 'var(--surface-2)' }}
                    >
                      {t.history.ignore}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeadAction(d, 'restore')}
                      className="px-2.5 py-1.5 rounded-lg cursor-pointer"
                      style={{ background: 'var(--surface-2)', color: 'var(--success)' }}
                    >
                      {t.history.restore}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setDeleteLocalFile(false)
                        setPendingDelete(d)
                      }}
                      className="px-2.5 py-1.5 rounded-lg cursor-pointer"
                      style={{ background: 'var(--surface-2)', color: 'var(--danger)' }}
                    >
                      {t.history.deleteRecord}
                    </button>
                  </div>
                </div>
              )
            })
          )}
        </div>
      )}

      <DeleteConfirmModal
        open={Boolean(pendingDelete)}
        title={t.history.confirmDeleteTitle}
        subtitle={pendingDelete?.书名 || pendingDelete?.网址 || ''}
        description={t.history.confirmDeleteDesc}
        deleteFileLabel={t.workbench.deleteFileOption}
        deleteFileHint={t.history.deleteFileHint}
        deleteFileChecked={deleteLocalFile}
        onDeleteFileChange={setDeleteLocalFile}
        confirmLabel={t.history.deleteRecord}
        confirmDeleteFileLabel={t.workbench.deleteConfirmWithFile}
        cancelLabel={t.common.cancel}
        closeLabel={t.common.close}
        busy={deletingDead}
        onCancel={() => !deletingDead && setPendingDelete(null)}
        onConfirm={() => pendingDelete && handleDeadAction(pendingDelete, 'delete', deleteLocalFile)}
      />
    </div>
  )
}
