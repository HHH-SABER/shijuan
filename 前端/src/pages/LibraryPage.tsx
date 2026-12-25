import React, { useEffect, useMemo, useState } from 'react'
import { motion } from 'framer-motion'
import {
  BookOpen,
  Download,
  ExternalLink,
  FileCheck2,
  RefreshCw,
  Search,
  Sparkles,
  ChevronLeft,
  ChevronRight,
} from 'lucide-react'
import { apiFetch, BookItem, buildAuthedUrl } from '../api'
import { Modal } from '../components/Modal'

interface LibraryPageProps {
  t: any
  notify: (msg: string, tone?: 'ok' | 'err') => void
}

const COVER_GRADIENTS = [
  'linear-gradient(135deg, #c25e28 0%, #7c2d12 100%)',
  'linear-gradient(135deg, #2563eb 0%, #1e3a8a 100%)',
  'linear-gradient(135deg, #0d9488 0%, #134e4a 100%)',
  'linear-gradient(135deg, #7c3aed 0%, #3b0764 100%)',
  'linear-gradient(135deg, #b45309 0%, #451a03 100%)',
  'linear-gradient(135deg, #334155 0%, #0f172a 100%)',
]

function coverStyle(title: string) {
  let h = 0
  for (let i = 0; i < title.length; i++) h = (h * 31 + title.charCodeAt(i)) >>> 0
  return COVER_GRADIENTS[h % COVER_GRADIENTS.length]
}

export const LibraryPage: React.FC<LibraryPageProps> = ({ t, notify }) => {
  const [books, setBooks] = useState<BookItem[]>([])
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')

  // QC Report modal
  const [qcBook, setQcBook] = useState<BookItem | null>(null)
  const [qcData, setQcData] = useState<any>(null)
  const [qcLoading, setQcLoading] = useState(false)

  // Rewash modal
  const [rewashBook, setRewashBook] = useState<BookItem | null>(null)
  const [useCross, setUseCross] = useState(true)
  const [rewashEpub, setRewashEpub] = useState(false)
  const [rewashLang, setRewashLang] = useState('auto')
  const [rewashing, setRewashing] = useState(false)

  // Built-in Reader modal
  const [readBook, setReadBook] = useState<BookItem | null>(null)
  const [chapters, setChapters] = useState<{ 序号: number; 标题: string }[]>([])
  const [chapIdx, setChapIdx] = useState(0)
  const [chapText, setChapText] = useState('')
  const [fontSize, setFontSize] = useState(16)

  async function loadBooks() {
    setLoading(true)
    try {
      const res = await apiFetch('/api/v1/books')
      setBooks(res.书籍 || res.books || [])
    } catch (err: any) {
      notify(err?.message || 'Load failed', 'err')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadBooks()
  }, [])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return books
    return books.filter((b) => (b.标题 || '').toLowerCase().includes(q))
  }, [books, query])

  async function openQc(book: BookItem) {
    setQcBook(book)
    setQcData(null)
    setQcLoading(true)
    try {
      const res = await apiFetch(`/api/v1/admin/books/${encodeURIComponent(book.id)}/qc`)
      setQcData(res)
    } catch (err: any) {
      notify(err?.message || 'Error', 'err')
    } finally {
      setQcLoading(false)
    }
  }

  async function runRewash() {
    if (!rewashBook) return
    setRewashing(true)
    try {
      const res = await apiFetch(`/api/v1/admin/books/${encodeURIComponent(rewashBook.id)}/rewash`, {
        method: 'POST',
        body: JSON.stringify({
          use_cross_denoise: useCross,
          export_epub: rewashEpub,
          language: rewashLang,
        }),
      })
      const r = res.结果 || {}
      notify(`${t.library.rewashDone}: ${r.章节数 || 0} ch.`, 'ok')
      setRewashBook(null)
      loadBooks()
    } catch (err: any) {
      notify(err?.message || 'Rewash failed', 'err')
    } finally {
      setRewashing(false)
    }
  }

  async function openReader(book: BookItem) {
    setReadBook(book)
    setChapters([])
    setChapText('')
    try {
      const res = await apiFetch(`/api/v1/books/${encodeURIComponent(book.id)}/chapters`)
      const list = (res.章节 || []).map((c: any, idx: number) => ({
        序号: typeof c === 'object' ? c.序号 ?? idx : idx,
        标题: typeof c === 'object' ? c.标题 : String(c),
      }))
      setChapters(list)
      if (list.length > 0) {
        await loadChapter(book.id, 0)
      }
    } catch (err: any) {
      notify(err?.message || 'Reader error', 'err')
    }
  }

  async function loadChapter(bookId: string, idx: number) {
    setChapIdx(idx)
    setChapText(t.common.loading)
    try {
      const res = await apiFetch(`/api/v1/books/${encodeURIComponent(bookId)}/content/${idx}`)
      setChapText(res.内容 || res.content || '')
    } catch (err: any) {
      setChapText(err?.message || 'Load failed')
    }
  }

  function gradeColor(g: string) {
    if (g === 'A') return 'var(--success)'
    if (g === 'B') return 'var(--info)'
    if (g === 'C') return 'var(--warning)'
    return 'var(--danger)'
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{t.library.title}</h2>
          <p className="text-xs mt-1" style={{ color: 'var(--muted)' }}>
            {t.library.subtitle}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2" style={{ color: 'var(--muted)' }} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t.common.searchPlaceholder}
              className="pl-8 pr-3 py-1.5 rounded-xl text-xs border outline-none w-48 sm:w-60"
              style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
            />
          </div>
          <button
            type="button"
            onClick={loadBooks}
            className="p-2 rounded-xl border cursor-pointer"
            style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
            title={t.common.refresh}
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="card-surface rounded-2xl h-40 animate-pulse opacity-60" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="card-surface rounded-2xl p-10 text-center text-sm" style={{ color: 'var(--muted)' }}>
          {t.common.empty}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {filtered.map((book) => {
            const isManga = book.品类 === '漫画'
            const kb = book.大小 ? `${(book.大小 / 1024).toFixed(1)} KB` : ''
            return (
              <motion.div
                key={book.id}
                whileHover={{ y: -3 }}
                transition={{ type: 'spring', stiffness: 380, damping: 26 }}
                className="card-surface rounded-2xl overflow-hidden flex flex-col"
              >
                <div className="p-4 flex gap-3.5 items-start flex-1">
                  <div
                    className="w-14 h-20 rounded-xl shrink-0 p-2 flex flex-col justify-between text-white shadow-md"
                    style={{ background: coverStyle(book.标题 || book.id) }}
                  >
                    <span className="text-[10px] opacity-80 font-mono">
                      {isManga ? t.library.typeManga : t.library.typeNovel}
                    </span>
                    <span className="text-xs font-bold line-clamp-2 leading-tight">{book.标题}</span>
                  </div>
                  <div className="min-w-0 flex-1 space-y-1">
                    <h3 className="text-sm font-semibold line-clamp-2">{book.标题}</h3>
                    <div className="text-xs font-mono" style={{ color: 'var(--muted)' }}>
                      {kb || `${book.章节数 || 0} ch.`}
                    </div>
                  </div>
                </div>

                {!isManga && (
                  <div
                    className="px-3 py-2.5 border-t flex flex-wrap items-center gap-1.5 text-xs"
                    style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}
                  >
                    <button
                      type="button"
                      onClick={() => openReader(book)}
                      className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer font-medium"
                      style={{ background: 'var(--surface)', color: 'var(--fg)' }}
                    >
                      <BookOpen className="w-3.5 h-3.5" />
                      {t.library.read}
                    </button>
                    <button
                      type="button"
                      onClick={() => openQc(book)}
                      className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer"
                      style={{ background: 'var(--surface)', color: 'var(--info)' }}
                    >
                      <FileCheck2 className="w-3.5 h-3.5" />
                      {t.library.qcReport}
                    </button>
                    <button
                      type="button"
                      onClick={() => setRewashBook(book)}
                      className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer"
                      style={{ background: 'var(--surface)', color: 'var(--accent)' }}
                    >
                      <Sparkles className="w-3.5 h-3.5" />
                      {t.library.rewash}
                    </button>
                    <a
                      href={buildAuthedUrl(`/api/v1/books/${encodeURIComponent(book.id)}/epub`)}
                      className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 ml-auto"
                      style={{ background: 'var(--surface)', color: 'var(--muted)' }}
                    >
                      <Download className="w-3.5 h-3.5" />
                      {t.library.exportEpub}
                    </a>
                  </div>
                )}
              </motion.div>
            )
          })}
        </div>
      )}

      {/* Interactive v2 Quality Audit Modal */}
      <Modal
        open={Boolean(qcBook)}
        onClose={() => setQcBook(null)}
        title={`${t.library.qcReport} · ${qcBook?.标题 || ''}`}
        wide
      >
        {qcLoading ? (
          <div className="py-8 text-center text-xs" style={{ color: 'var(--muted)' }}>
            {t.common.loading}
          </div>
        ) : !qcData?.exists ? (
          <div className="py-8 text-center text-sm" style={{ color: 'var(--muted)' }}>
            {t.library.noQc}
          </div>
        ) : qcData.format === 'legacy_txt' ? (
          <pre className="text-xs font-mono whitespace-pre-wrap p-3 rounded-xl" style={{ background: 'var(--surface-2)' }}>
            {qcData.legacy_text}
          </pre>
        ) : (
          (() => {
            const rep = qcData.report || {}
            const ov = rep.概览 || {}
            const grade = ov.综合评级 || 'C'
            const hard = rep.硬失败章节 || []
            const soft = rep.软性警告章节 || []
            const denoise = rep.清洗账单?.跨章去噪 || {}
            const recs = rep.修复建议 || []
            return (
              <div className="space-y-5">
                <div className="flex flex-wrap items-center gap-4 p-4 rounded-2xl" style={{ background: 'var(--surface-2)' }}>
                  <div
                    className="w-16 h-16 rounded-2xl flex items-center justify-center text-3xl font-black text-white shrink-0"
                    style={{ background: gradeColor(grade) }}
                  >
                    {grade}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 flex-1 text-xs">
                    <div>
                      <div style={{ color: 'var(--muted)' }}>{t.library.qcAvg}</div>
                      <div className="text-base font-bold font-mono">{ov.平均得分}/100</div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--muted)' }}>{t.library.qcPass}</div>
                      <div className="text-base font-bold font-mono" style={{ color: 'var(--success)' }}>
                        {ov.通过数}/{ov.总章节数}
                      </div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--muted)' }}>{t.library.qcHardFail}</div>
                      <div className="text-base font-bold font-mono" style={{ color: 'var(--danger)' }}>
                        {ov.硬失败数}
                      </div>
                    </div>
                    <div>
                      <div style={{ color: 'var(--muted)' }}>{t.library.qcSoftWarn}</div>
                      <div className="text-base font-bold font-mono" style={{ color: 'var(--warning)' }}>
                        {ov.软警告数}
                      </div>
                    </div>
                  </div>
                </div>

                {hard.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold" style={{ color: 'var(--danger)' }}>
                      {t.library.qcHardFail} ({hard.length})
                    </h3>
                    <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border)' }}>
                      <table className="w-full text-xs text-left">
                        <thead style={{ background: 'var(--surface-2)' }}>
                          <tr>
                            <th className="p-2">#</th>
                            <th className="p-2">Title</th>
                            <th className="p-2">Reasons</th>
                            <th className="p-2">Link</th>
                          </tr>
                        </thead>
                        <tbody>
                          {hard.slice(0, 50).map((item: any, idx: number) => (
                            <tr key={idx} className="border-t" style={{ borderColor: 'var(--border)' }}>
                              <td className="p-2 font-mono">#{item.序号}</td>
                              <td className="p-2">{item.标题}</td>
                              <td className="p-2" style={{ color: 'var(--muted)' }}>
                                {(item.原因 || []).join('; ')}
                                {item.LLM建议 ? ` · ${item.LLM建议}` : ''}
                              </td>
                              <td className="p-2">
                                {item.URL ? (
                                  <a
                                    href={item.URL}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1"
                                    style={{ color: 'var(--info)' }}
                                  >
                                    {t.library.qcOpenLink}
                                    <ExternalLink className="w-3 h-3" />
                                  </a>
                                ) : (
                                  '—'
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}

                {soft.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold" style={{ color: 'var(--warning)' }}>
                      {t.library.qcSoftWarn} ({soft.length})
                    </h3>
                    <div className="space-y-1.5">
                      {soft.slice(0, 30).map((s: any, idx: number) => (
                        <div key={idx} className="text-xs p-2.5 rounded-xl" style={{ background: 'var(--surface-2)' }}>
                          <strong>
                            #{s.序号} {s.标题}
                          </strong>{' '}
                          · {[(s.原因 || []).join('; '), s.疑似过度清洗, s.LLM建议].filter(Boolean).join(' | ')}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {(denoise.模板明细 || []).length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold">{t.library.qcDenoise}</h3>
                    <div className="space-y-1.5">
                      {denoise.模板明细.map((m: any, idx: number) => (
                        <div key={idx} className="text-xs p-2.5 rounded-xl font-mono" style={{ background: 'var(--surface-2)' }}>
                          [{m.位置} · {m.命中章数} ch.] {m.样例}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {recs.length > 0 && (
                  <div className="space-y-1.5">
                    <h3 className="text-xs font-semibold">{t.library.qcRecs}</h3>
                    <ul className="list-disc pl-5 text-xs space-y-1" style={{ color: 'var(--muted)' }}>
                      {recs.map((rc: string, i: number) => (
                        <li key={i}>{rc}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )
          })()
        )}
      </Modal>

      {/* Lossless Rewash Modal */}
      <Modal
        open={Boolean(rewashBook)}
        onClose={() => setRewashBook(null)}
        title={`${t.library.rewashTitle} · ${rewashBook?.标题 || ''}`}
      >
        <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
          {t.library.rewashDesc}
        </p>
        <div className="space-y-3 text-xs">
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={useCross} onChange={(e) => setUseCross(e.target.checked)} className="accent-[var(--accent)]" />
            <span>{t.library.rewashCross}</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={rewashEpub} onChange={(e) => setRewashEpub(e.target.checked)} className="accent-[var(--accent)]" />
            <span>{t.library.rewashEpub}</span>
          </label>
          <label className="block space-y-1">
            <span style={{ color: 'var(--muted)' }}>{t.library.rewashLang}</span>
            <select
              value={rewashLang}
              onChange={(e) => setRewashLang(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border"
              style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
            >
              <option value="auto">Auto</option>
              <option value="zh">中文 (zh)</option>
              <option value="en">English (en)</option>
            </select>
          </label>
        </div>
        <div className="flex justify-end gap-2 pt-2">
          <button
            type="button"
            onClick={() => setRewashBook(null)}
            className="px-4 py-2 rounded-xl text-xs cursor-pointer"
            style={{ background: 'var(--surface-2)' }}
          >
            {t.common.cancel}
          </button>
          <button
            type="button"
            disabled={rewashing}
            onClick={runRewash}
            className="px-4 py-2 rounded-xl text-xs font-medium cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
          >
            {rewashing ? t.common.loading : t.library.rewashRun}
          </button>
        </div>
      </Modal>

      {/* Built-in Offline Reader Modal */}
      <Modal
        open={Boolean(readBook)}
        onClose={() => setReadBook(null)}
        title={`${t.library.readerTitle} · ${readBook?.标题 || ''}`}
        subtitle={chapters[chapIdx]?.标题 || ''}
        wide
      >
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b" style={{ borderColor: 'var(--border)' }}>
          <select
            value={chapIdx}
            onChange={(e) => readBook && loadChapter(readBook.id, Number(e.target.value))}
            className="flex-1 min-w-[200px] px-2.5 py-1.5 rounded-lg border text-xs"
            style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
          >
            {chapters.map((c, i) => (
              <option key={i} value={i}>
                {c.标题}
              </option>
            ))}
          </select>
          <div className="flex items-center gap-1.5 text-xs">
            <button
              type="button"
              onClick={() => setFontSize((f) => Math.max(12, f - 1))}
              className="px-2 py-1 rounded-lg cursor-pointer"
              style={{ background: 'var(--surface-2)' }}
            >
              A-
            </button>
            <span className="font-mono w-8 text-center">{fontSize}</span>
            <button
              type="button"
              onClick={() => setFontSize((f) => Math.min(24, f + 1))}
              className="px-2 py-1 rounded-lg cursor-pointer"
              style={{ background: 'var(--surface-2)' }}
            >
              A+
            </button>
          </div>
        </div>
        <article
          className="h-[52vh] overflow-y-auto px-2 leading-loose whitespace-pre-wrap"
          style={{ fontSize: `${fontSize}px` }}
        >
          {chapText}
        </article>
        <div className="flex justify-between pt-2 border-t" style={{ borderColor: 'var(--border)' }}>
          <button
            type="button"
            disabled={chapIdx <= 0}
            onClick={() => readBook && loadChapter(readBook.id, chapIdx - 1)}
            className="px-3 py-1.5 rounded-xl text-xs inline-flex items-center gap-1 cursor-pointer disabled:opacity-40"
            style={{ background: 'var(--surface-2)' }}
          >
            <ChevronLeft className="w-4 h-4" />
            {t.library.prevChap}
          </button>
          <button
            type="button"
            disabled={chapIdx >= chapters.length - 1}
            onClick={() => readBook && loadChapter(readBook.id, chapIdx + 1)}
            className="px-3 py-1.5 rounded-xl text-xs inline-flex items-center gap-1 cursor-pointer disabled:opacity-40"
            style={{ background: 'var(--surface-2)' }}
          >
            {t.library.nextChap}
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      </Modal>
    </div>
  )
}
