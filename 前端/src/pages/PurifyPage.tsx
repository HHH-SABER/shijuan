import React, { useEffect, useRef, useState } from 'react'
import { Download, Plus, Save, Sparkles, Trash2 } from 'lucide-react'
import { apiFetch, PurifyRule } from '../api'
import { Modal } from '../components/Modal'

interface PurifyPageProps {
  t: any
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

const DEFAULT_SAMPLE = `夜色微凉，他提着风灯走过青石长街。【虚构站标：最新章节请收藏 demo.example】

"Did you hear that bell?" Mara whispered softly. [Promo Watermark 123]`

function newRuleId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `rule_${crypto.randomUUID().slice(0, 8)}`
  }
  return `rule_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`
}

export const PurifyPage: React.FC<PurifyPageProps> = ({ t, notify }) => {
  const [rules, setRules] = useState<PurifyRule[]>([])
  const [loading, setLoading] = useState(true)
  const [dirty, setDirty] = useState(false)
  const [sample, setSample] = useState(DEFAULT_SAMPLE)
  const [scopeDomain, setScopeDomain] = useState('')
  const [scopeTitle, setScopeTitle] = useState('')
  const [preview, setPreview] = useState<any>(null)
  const [saving, setSaving] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [importText, setImportText] = useState('')
  const previewSeqRef = useRef(0)

  async function loadRules() {
    setLoading(true)
    try {
      const res = await apiFetch('/api/v1/admin/rules')
      setRules(res.规则 || [])
      setDirty(false)
    } catch (err: any) {
      notify(err?.message || 'Load failed', 'err')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadRules()
  }, [])

  async function runPreview(curRules = rules, curSample = sample, dom = scopeDomain, bookTitle = scopeTitle) {
    const seq = ++previewSeqRef.current
    try {
      const res = await apiFetch('/api/v1/admin/rules/preview', {
        method: 'POST',
        body: JSON.stringify({
          text: curSample,
          rules: curRules,
          domain: dom.trim(),
          book_title: bookTitle.trim(),
        }),
      })
      if (seq === previewSeqRef.current) {
        setPreview(res)
      }
    } catch {
      // ignore transient preview error
    }
  }

  useEffect(() => {
    const timer = setTimeout(() => {
      runPreview(rules, sample, scopeDomain, scopeTitle)
    }, 220)
    return () => clearTimeout(timer)
  }, [rules, sample, scopeDomain, scopeTitle])

  function addRule() {
    setDirty(true)
    setRules((prev) => [
      ...prev,
      {
        id: newRuleId(),
        名称: `Rule ${prev.length + 1}`,
        分组: '通用',
        模式: '',
        替换: '',
        是正则: true,
        启用: true,
        作用域: '',
        应用到标题: false,
        优先级: (prev.length + 1) * 10,
      },
    ])
  }

  function updateRule(idx: number, patch: Partial<PurifyRule>) {
    setDirty(true)
    setRules((prev) => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)))
  }

  function removeRule(idx: number) {
    setDirty(true)
    setRules((prev) => prev.filter((_, i) => i !== idx))
  }

  async function saveAll() {
    setSaving(true)
    try {
      const res = await apiFetch('/api/v1/admin/rules', {
        method: 'PUT',
        body: JSON.stringify({ 规则: rules }),
      })
      setRules(res.规则 || rules)
      setDirty(false)
      notify(t.common.saved, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Save failed', 'err')
    } finally {
      setSaving(false)
    }
  }

  async function handleImport() {
    try {
      const parsed = JSON.parse(importText)
      // 若有未保存的本地编辑，先自动保存再合并导入，避免丢弃本地改动
      if (dirty) {
        await apiFetch('/api/v1/admin/rules', {
          method: 'PUT',
          body: JSON.stringify({ 规则: rules }),
        })
      }
      const res = await apiFetch('/api/v1/admin/rules/import-legado', {
        method: 'POST',
        body: JSON.stringify({ data: parsed, merge: true }),
      })
      setRules(res.规则 || [])
      setDirty(false)
      setImportOpen(false)
      setImportText('')
      notify(`+${res.导入数 || 0}`, 'ok')
    } catch (err: any) {
      notify(err?.message || 'JSON error', 'err')
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{t.purify.title}</h2>
          <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
            {t.purify.subtitle}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <button
            type="button"
            onClick={addRule}
            className="px-3 py-2 rounded-xl inline-flex items-center gap-1.5 border cursor-pointer"
            style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
          >
            <Plus className="w-3.5 h-3.5" />
            {t.purify.addRule}
          </button>
          <button
            type="button"
            onClick={() => setImportOpen(true)}
            className="px-3 py-2 rounded-xl inline-flex items-center gap-1.5 border cursor-pointer"
            style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
          >
            <Download className="w-3.5 h-3.5" />
            {t.purify.importLegado}
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={saveAll}
            className="px-4 py-2 rounded-xl inline-flex items-center gap-1.5 font-medium cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            <Save className="w-3.5 h-3.5" />
            {t.purify.saveRules}
            {dirty && <span className="w-1.5 h-1.5 rounded-full bg-current" title={t.purify.unsavedWarn} />}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Rule List */}
        <div className="space-y-3">
          {loading ? (
            <div className="card-surface rounded-2xl p-8 text-center text-xs" style={{ color: 'var(--muted)' }}>
              {t.common.loading}
            </div>
          ) : rules.length === 0 ? (
            <div className="card-surface rounded-2xl p-8 text-center text-xs" style={{ color: 'var(--muted)' }}>
              {t.common.empty}
            </div>
          ) : (
            rules.map((r, idx) => (
              <div key={r.id} className="card-surface rounded-2xl p-3.5 space-y-2.5 text-xs">
                <div className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={r.启用}
                    onChange={(e) => updateRule(idx, { 启用: e.target.checked })}
                    className="accent-[var(--accent)]"
                  />
                  <input
                    value={r.名称}
                    onChange={(e) => updateRule(idx, { 名称: e.target.value })}
                    placeholder={t.purify.ruleName}
                    className="flex-1 px-2.5 py-1 rounded-lg border font-medium"
                    style={{ background: 'var(--surface-2)', borderColor: 'var(--border)' }}
                  />
                  <label className="inline-flex items-center gap-1 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={r.是正则}
                      onChange={(e) => updateRule(idx, { 是正则: e.target.checked })}
                      className="accent-[var(--accent)]"
                    />
                    <span>{t.purify.ruleRegex}</span>
                  </label>
                  <label className="inline-flex items-center gap-1 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={r.应用到标题}
                      onChange={(e) => updateRule(idx, { 应用到标题: e.target.checked })}
                      className="accent-[var(--accent)]"
                    />
                    <span>{t.purify.ruleTitle}</span>
                  </label>
                  <button
                    type="button"
                    onClick={() => removeRule(idx)}
                    className="p-1.5 rounded-lg cursor-pointer"
                    style={{ color: 'var(--danger)' }}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  <input
                    value={r.模式}
                    onChange={(e) => updateRule(idx, { 模式: e.target.value })}
                    placeholder={t.purify.rulePattern}
                    className="px-2.5 py-1.5 rounded-lg border font-mono"
                    style={{ background: 'var(--bg)', borderColor: 'var(--border)' }}
                  />
                  <input
                    value={r.替换}
                    onChange={(e) => updateRule(idx, { 替换: e.target.value })}
                    placeholder={t.purify.ruleReplace}
                    className="px-2.5 py-1.5 rounded-lg border font-mono"
                    style={{ background: 'var(--bg)', borderColor: 'var(--border)' }}
                  />
                </div>
                <input
                  value={r.作用域}
                  onChange={(e) => updateRule(idx, { 作用域: e.target.value })}
                  placeholder={t.purify.ruleScope}
                  className="w-full px-2.5 py-1 rounded-lg border"
                  style={{ background: 'var(--bg)', borderColor: 'var(--border)' }}
                />
              </div>
            ))
          )}
        </div>

        {/* Live Diff Studio */}
        <div className="card-surface rounded-2xl p-4 space-y-3 flex flex-col">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold inline-flex items-center gap-1.5">
              <Sparkles className="w-4 h-4" style={{ color: 'var(--accent)' }} />
              {t.purify.previewTitle}
            </h3>
            {preview && (
              <span className="text-xs font-mono" style={{ color: 'var(--muted)' }}>
                {t.purify.changedLines}: {preview.变更行数 || 0}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
            <input
              value={scopeDomain}
              onChange={(e) => setScopeDomain(e.target.value)}
              placeholder={t.purify.scopeTestDomain}
              className="px-2.5 py-1.5 rounded-lg border font-mono"
              style={{ background: 'var(--bg)', borderColor: 'var(--border)' }}
            />
            <input
              value={scopeTitle}
              onChange={(e) => setScopeTitle(e.target.value)}
              placeholder={t.purify.scopeTestTitle}
              className="px-2.5 py-1.5 rounded-lg border"
              style={{ background: 'var(--bg)', borderColor: 'var(--border)' }}
            />
          </div>

          <textarea
            rows={5}
            value={sample}
            onChange={(e) => setSample(e.target.value)}
            placeholder={t.purify.samplePlaceholder}
            className="w-full p-3 rounded-xl border text-xs font-mono leading-relaxed outline-none"
            style={{ background: 'var(--bg)', borderColor: 'var(--border-strong)' }}
          />

          <div
            className="flex-1 rounded-xl p-3 font-mono text-xs leading-relaxed overflow-x-auto min-h-[160px]"
            style={{ background: 'var(--surface-2)', border: '1px solid var(--border)' }}
          >
            {!preview?.有变化 ? (
              <div style={{ color: 'var(--muted)' }}>{t.purify.noChanges}</div>
            ) : (
              (preview.unified_diff || '').split('\n').map((line: string, i: number) => {
                const isAdd = line.startsWith('+') && !line.startsWith('+++')
                const isDel = line.startsWith('-') && !line.startsWith('---')
                return (
                  <div
                    key={i}
                    className="px-1.5 rounded"
                    style={{
                      color: isAdd ? 'var(--success)' : isDel ? 'var(--danger)' : 'var(--muted)',
                      background: isAdd
                        ? 'rgba(21,128,61,0.12)'
                        : isDel
                          ? 'rgba(185,28,28,0.12)'
                          : 'transparent',
                    }}
                  >
                    {line}
                  </div>
                )
              })
            )}
          </div>

          {(preview?.命中规则 || []).length > 0 && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              {preview.命中规则.map((m: any) => (
                <span
                  key={m.id}
                  className="px-2 py-0.5 rounded-full font-mono"
                  style={{ background: 'var(--accent-soft)', color: 'var(--accent)' }}
                >
                  {m.名称} ×{m.次数}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      <Modal open={importOpen} onClose={() => setImportOpen(false)} title={t.purify.importLegado}>
        <textarea
          rows={8}
          value={importText}
          onChange={(e) => setImportText(e.target.value)}
          placeholder={t.purify.importPlaceholder}
          className="w-full p-3 rounded-xl border text-xs font-mono"
          style={{ background: 'var(--bg)', borderColor: 'var(--border-strong)' }}
        />
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => setImportOpen(false)}
            className="px-4 py-2 rounded-xl text-xs cursor-pointer"
            style={{ background: 'var(--surface-2)' }}
          >
            {t.common.cancel}
          </button>
          <button
            type="button"
            onClick={handleImport}
            className="px-4 py-2 rounded-xl text-xs font-medium cursor-pointer"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            {t.purify.importConfirm}
          </button>
        </div>
      </Modal>
    </div>
  )
}
