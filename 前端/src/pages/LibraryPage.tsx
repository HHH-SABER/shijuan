import React, { useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'framer-motion'
import {
  ArrowUpDown,
  BookOpen,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  ExternalLink,
  FileCheck2,
  Folder,
  FolderOpen,
  Layers,
  MoreVertical,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  Tag,
  Tags,
  Trash2,
} from 'lucide-react'
import { apiFetch, BookItem, buildAuthedUrl, openLocalFolder } from '../api'
import { ActionMenuItem, FloatingContextMenu } from '../components/ActionMenu'
import { DeleteConfirmModal } from '../components/DeleteConfirmModal'
import { Modal } from '../components/Modal'

type SortKey = 'time_desc' | 'time_asc' | 'title_asc' | 'size_desc' | 'size_asc'
type GroupMode = 'none' | 'custom' | 'time' | 'kind' | 'folder' | 'domain'

interface LibraryPageProps {
  t: any
  overview: any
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

function formatMtime(ts?: number): string {
  if (!ts || ts <= 0) return ''
  const d = new Date(ts * 1000)
  if (Number.isNaN(d.getTime())) return ''
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function timeBucketKey(ts?: number): 'today' | 'week' | 'month' | 'earlier' {
  if (!ts || ts <= 0) return 'earlier'
  const now = new Date()
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000
  if (ts >= startOfToday) return 'today'
  if (ts >= startOfToday - 6 * 86400) return 'week'
  if (ts >= startOfToday - 29 * 86400) return 'month'
  return 'earlier'
}

function safeHttpUrl(raw: any): string {
  const s = String(raw || '').trim()
  return /^https?:\/\//i.test(s) ? s : ''
}

export const LibraryPage: React.FC<LibraryPageProps> = ({ t, overview, notify }) => {
  const isLocal = overview?.本机 !== false
  const [books, setBooks] = useState<BookItem[]>([])
  const [customGroups, setCustomGroups] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')

  const [sortBy, setSortBy] = useState<SortKey>(() => {
    try {
      const saved = localStorage.getItem('shijuan-library-sort') as SortKey | null
      if (saved && ['time_desc', 'time_asc', 'title_asc', 'size_desc', 'size_asc'].includes(saved)) {
        return saved
      }
    } catch {
      // ignore
    }
    return 'time_desc'
  })

  const [groupBy, setGroupBy] = useState<GroupMode>(() => {
    try {
      const saved = localStorage.getItem('shijuan-library-groupby') as GroupMode | null
      if (saved && ['none', 'custom', 'time', 'kind', 'folder', 'domain'].includes(saved)) {
        return saved
      }
    } catch {
      // ignore
    }
    return 'none'
  })

  // Custom group quick filter ('__all__' | '__ungrouped__' | groupName)
  const [activeGroupFilter, setActiveGroupFilter] = useState<string>('__all__')
  const [collapsedSections, setCollapsedSections] = useState<Record<string, boolean>>({})

  // Book right-click / action menu
  const [ctxMenu, setCtxMenu] = useState<{ book: BookItem; x: number; y: number } | null>(null)
  const [pendingDeleteBook, setPendingDeleteBook] = useState<BookItem | null>(null)
  const [deleteLocalFile, setDeleteLocalFile] = useState(false)
  const [deletingBook, setDeletingBook] = useState(false)

  // Manage Custom Groups modal
  const [manageOpen, setManageOpen] = useState(false)
  const [newGroupName, setNewGroupName] = useState('')
  const [renamingGroup, setRenamingGroup] = useState<string | null>(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [groupBusy, setGroupBusy] = useState(false)

  // Assign Group modal (for one book)
  const [assignBook, setAssignBook] = useState<BookItem | null>(null)
  const [quickNewGroup, setQuickNewGroup] = useState('')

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
  const readerArticleRef = useRef<HTMLElement | null>(null)
  const readerReqSeqRef = useRef(0)
  const [updatingMangaId, setUpdatingMangaId] = useState<string | null>(null)

  useEffect(() => {
    try {
      localStorage.setItem('shijuan-library-sort', sortBy)
    } catch {
      // ignore
    }
  }, [sortBy])

  useEffect(() => {
    try {
      localStorage.setItem('shijuan-library-groupby', groupBy)
    } catch {
      // ignore
    }
  }, [groupBy])

  async function loadBooks() {
    setLoading(true)
    try {
      const res = await apiFetch('/api/v1/books')
      setBooks(res.书籍 || res.books || [])
      if (Array.isArray(res.分组列表)) {
        setCustomGroups(res.分组列表)
      }
    } catch (err: any) {
      notify(err?.message || 'Load failed', 'err')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadBooks()
  }, [])

  // Reset active filter if the selected custom group was deleted
  useEffect(() => {
    if (
      activeGroupFilter !== '__all__' &&
      activeGroupFilter !== '__ungrouped__' &&
      !customGroups.includes(activeGroupFilter)
    ) {
      setActiveGroupFilter('__all__')
    }
  }, [customGroups, activeGroupFilter])

  const groupCounts = useMemo(() => {
    const map: Record<string, number> = {}
    let ungrouped = 0
    for (const b of books) {
      const g = (b.分组 || '').trim()
      if (!g) ungrouped += 1
      else map[g] = (map[g] || 0) + 1
    }
    return { map, ungrouped }
  }, [books])

  const filteredAndSorted = useMemo(() => {
    const q = query.trim().toLowerCase()
    const list = books.filter((b) => {
      if (activeGroupFilter === '__ungrouped__' && (b.分组 || '').trim()) return false
      if (
        activeGroupFilter !== '__all__' &&
        activeGroupFilter !== '__ungrouped__' &&
        (b.分组 || '').trim() !== activeGroupFilter
      ) {
        return false
      }
      if (!q) return true
      return (
        (b.标题 || '').toLowerCase().includes(q) ||
        (b.分组 || '').toLowerCase().includes(q) ||
        (b.来源域 || '').toLowerCase().includes(q) ||
        (b.目录名 || '').toLowerCase().includes(q)
      )
    })

    const sorted = [...list]
    sorted.sort((a, b) => {
      if (sortBy === 'time_desc') return (b.修改时间 || 0) - (a.修改时间 || 0)
      if (sortBy === 'time_asc') return (a.修改时间 || 0) - (b.修改时间 || 0)
      if (sortBy === 'size_desc') return (b.大小 || 0) - (a.大小 || 0)
      if (sortBy === 'size_asc') return (a.大小 || 0) - (b.大小 || 0)
      return (a.标题 || '').localeCompare(b.标题 || '', 'zh-CN', { numeric: true, sensitivity: 'base' })
    })
    return sorted
  }, [books, query, activeGroupFilter, sortBy])

  const groupedSections = useMemo(() => {
    if (groupBy === 'none') {
      return [{ key: '__all__', label: '', items: filteredAndSorted }]
    }
    const buckets = new Map<string, { key: string; label: string; order: number; items: BookItem[] }>()

    const addTo = (key: string, label: string, order: number, item: BookItem) => {
      let bucket = buckets.get(key)
      if (!bucket) {
        bucket = { key, label, order, items: [] }
        buckets.set(key, bucket)
      }
      bucket.items.push(item)
    }

    if (groupBy === 'custom') {
      customGroups.forEach((g, idx) => {
        buckets.set(g, { key: g, label: g, order: idx, items: [] })
      })
      for (const b of filteredAndSorted) {
        const g = (b.分组 || '').trim()
        if (g) addTo(g, g, customGroups.indexOf(g) >= 0 ? customGroups.indexOf(g) : 500, b)
        else addTo('__ungrouped__', t.library.ungrouped, 9999, b)
      }
      // Hide empty custom buckets only when a search/filter is active
      const hasFilter = Boolean(query.trim()) || activeGroupFilter !== '__all__'
      return Array.from(buckets.values())
        .filter((s) => (hasFilter ? s.items.length > 0 : s.items.length > 0 || s.key !== '__ungrouped__'))
        .sort((a, b) => a.order - b.order)
    }

    if (groupBy === 'time') {
      const labelMap: Record<string, [string, number]> = {
        today: [t.library.timeToday, 0],
        week: [t.library.timeWeek, 1],
        month: [t.library.timeMonth, 2],
        earlier: [t.library.timeEarlier, 3],
      }
      for (const b of filteredAndSorted) {
        const bk = timeBucketKey(b.修改时间)
        const [lbl, ord] = labelMap[bk]
        addTo(bk, lbl, ord, b)
      }
      return Array.from(buckets.values()).sort((a, b) => a.order - b.order)
    }

    if (groupBy === 'kind') {
      for (const b of filteredAndSorted) {
        const isManga = b.品类 === '漫画'
        addTo(isManga ? 'manga' : 'novel', isManga ? t.library.typeManga : t.library.typeNovel, isManga ? 1 : 0, b)
      }
      return Array.from(buckets.values()).sort((a, b) => a.order - b.order)
    }

    if (groupBy === 'folder') {
      for (const b of filteredAndSorted) {
        const folder = (b.目录名 || '').trim() || t.library.ungrouped
        addTo(folder, folder, 0, b)
      }
      return Array.from(buckets.values()).sort((a, b) => b.items.length - a.items.length || a.label.localeCompare(b.label, 'zh-CN'))
    }

    // groupBy === 'domain'
    for (const b of filteredAndSorted) {
      const dom = (b.来源域 || '').trim()
      addTo(dom || '__unknown__', dom || t.library.unknownSite, dom ? 0 : 9999, b)
    }
    return Array.from(buckets.values()).sort(
      (a, b) => a.order - b.order || b.items.length - a.items.length || a.label.localeCompare(b.label),
    )
  }, [filteredAndSorted, groupBy, customGroups, query, activeGroupFilter, t])

  async function handleCreateGroup(nameRaw: string) {
    const name = nameRaw.trim()
    if (!name) return
    setGroupBusy(true)
    try {
      const res = await apiFetch('/api/v1/admin/library/groups', {
        method: 'POST',
        body: JSON.stringify({ name }),
      })
      if (Array.isArray(res.分组列表)) setCustomGroups(res.分组列表)
      setNewGroupName('')
      notify(t.library.groupUpdated, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Create group failed', 'err')
    } finally {
      setGroupBusy(false)
    }
  }

  async function handleRenameGroup(oldName: string, newNameRaw: string) {
    const newName = newNameRaw.trim()
    if (!newName || newName === oldName) {
      setRenamingGroup(null)
      return
    }
    setGroupBusy(true)
    try {
      const res = await apiFetch('/api/v1/admin/library/groups/rename', {
        method: 'PUT',
        body: JSON.stringify({ old_name: oldName, new_name: newName }),
      })
      if (Array.isArray(res.分组列表)) setCustomGroups(res.分组列表)
      setBooks((prev) => prev.map((b) => (b.分组 === oldName ? { ...b, 分组: newName } : b)))
      if (activeGroupFilter === oldName) setActiveGroupFilter(newName)
      setRenamingGroup(null)
      notify(t.library.groupUpdated, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Rename failed', 'err')
    } finally {
      setGroupBusy(false)
    }
  }

  async function handleDeleteGroup(name: string) {
    setGroupBusy(true)
    try {
      const res = await apiFetch(`/api/v1/admin/library/groups/${encodeURIComponent(name)}`, {
        method: 'DELETE',
      })
      if (Array.isArray(res.分组列表)) setCustomGroups(res.分组列表)
      setBooks((prev) => prev.map((b) => (b.分组 === name ? { ...b, 分组: '' } : b)))
      notify(t.library.groupUpdated, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Delete failed', 'err')
    } finally {
      setGroupBusy(false)
    }
  }

  async function handleAssignBookGroup(book: BookItem, groupName: string) {
    setGroupBusy(true)
    try {
      const res = await apiFetch(`/api/v1/admin/library/books/${encodeURIComponent(book.id)}/group`, {
        method: 'PUT',
        body: JSON.stringify({ group: groupName.trim() }),
      })
      if (Array.isArray(res.分组列表)) setCustomGroups(res.分组列表)
      setBooks((prev) => prev.map((b) => (b.id === book.id ? { ...b, 分组: groupName.trim() } : b)))
      setAssignBook(null)
      setQuickNewGroup('')
      notify(t.library.groupUpdated, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Assign group failed', 'err')
    } finally {
      setGroupBusy(false)
    }
  }

  useEffect(() => {
    const onBooksUpdated = () => {
      loadBooks()
    }
    window.addEventListener('shijuan:books-updated', onBooksUpdated)
    return () => window.removeEventListener('shijuan:books-updated', onBooksUpdated)
  }, [])

  function openDeleteBookDialog(book: BookItem) {
    setDeleteLocalFile(false)
    setPendingDeleteBook(book)
  }

  async function confirmDeleteBook() {
    if (!pendingDeleteBook || deletingBook) return
    setDeletingBook(true)
    try {
      const target = pendingDeleteBook
      const res = await apiFetch(
        `/api/v1/admin/books/${encodeURIComponent(target.id)}?delete_file=${deleteLocalFile ? 'true' : 'false'}`,
        { method: 'DELETE' },
      )
      setPendingDeleteBook(null)
      setBooks((prev) => prev.filter((b) => b.id !== target.id))
      if (deleteLocalFile) {
        const n = Number(res?.已删文件数 ?? 0)
        notify(String(t.library.deletedBookWithFiles || '').replace('{n}', String(n)), 'ok')
      } else {
        notify(t.library.deletedBookOnly, 'ok')
      }
    } catch (err: any) {
      notify(err?.message || 'Delete failed', 'err')
    } finally {
      setDeletingBook(false)
    }
  }

  async function handleOpenBookFolder(book: BookItem) {
    try {
      await openLocalFolder({ bookId: book.id })
      notify(t.workbench.folderOpened, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Open folder failed', 'err')
    }
  }

  async function handleUpdateManga(book: BookItem) {
    if (updatingMangaId === book.id) return
    setUpdatingMangaId(book.id)
    try {
      await apiFetch(`/api/v1/manga/${encodeURIComponent(book.id)}/update`, { method: 'POST' })
      notify(t.library.mangaUpdateStarted, 'ok')
    } catch (err: any) {
      notify(err?.message || 'Update manga failed', 'err')
    } finally {
      setUpdatingMangaId(null)
    }
  }

  function buildBookMenuItems(book: BookItem): ActionMenuItem[] {
    const isManga = book.品类 === '漫画'
    const items: ActionMenuItem[] = []
    if (isLocal) {
      items.push({
        id: 'open-folder',
        label: t.library.openFolder,
        icon: <FolderOpen className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />,
        onSelect: () => handleOpenBookFolder(book),
      })
    }
    items.push({
      id: 'assign-group',
      label: t.library.assignGroup,
      icon: <Tag className="w-3.5 h-3.5" style={{ color: 'var(--info)' }} />,
      onSelect: () => {
        setAssignBook(book)
        setQuickNewGroup('')
      },
    })
    if (isManga) {
      items.push({
        id: 'manga-read',
        label: t.library.mangaRead,
        icon: <BookOpen className="w-3.5 h-3.5" />,
        dividerBefore: true,
        onSelect: () => {
          window.open(buildAuthedUrl(`/manga/${encodeURIComponent(book.id)}`), '_blank', 'noopener,noreferrer')
        },
      })
      if (book.可追更) {
        items.push({
          id: 'manga-update',
          label: t.library.mangaUpdate,
          icon: <RefreshCw className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />,
          onSelect: () => handleUpdateManga(book),
        })
      }
    } else {
      items.push(
        {
          id: 'read',
          label: t.library.read,
          icon: <BookOpen className="w-3.5 h-3.5" />,
          dividerBefore: true,
          onSelect: () => openReader(book),
        },
        {
          id: 'qc',
          label: t.library.qcReport,
          icon: <FileCheck2 className="w-3.5 h-3.5" style={{ color: 'var(--info)' }} />,
          onSelect: () => openQc(book),
        },
        {
          id: 'rewash',
          label: t.library.rewash,
          icon: <Sparkles className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />,
          onSelect: () => setRewashBook(book),
        },
      )
    }
    items.push({
      id: 'delete-book',
      label: t.library.deleteBook,
      icon: <Trash2 className="w-3.5 h-3.5" />,
      danger: true,
      dividerBefore: true,
      onSelect: () => openDeleteBookDialog(book),
    })
    return items
  }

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
      notify(`${t.library.rewashDone}: ${r.章节数 || 0} ${t.library.qcChapterUnit}`, 'ok')
      setRewashBook(null)
      loadBooks()
    } catch (err: any) {
      notify(err?.message || 'Rewash failed', 'err')
    } finally {
      setRewashing(false)
    }
  }

  async function openReader(book: BookItem) {
    const seq = ++readerReqSeqRef.current
    setReadBook(book)
    setChapters([])
    setChapText(t.common.loading)
    try {
      const res = await apiFetch(`/api/v1/books/${encodeURIComponent(book.id)}/chapters`)
      if (seq !== readerReqSeqRef.current) return
      const list = (res.章节 || []).map((c: any, idx: number) => ({
        序号: typeof c === 'object' ? (c.序 ?? c.序号 ?? idx) : idx,
        标题: typeof c === 'object' ? c.标题 : String(c),
      }))
      setChapters(list)
      if (list.length > 0) {
        const saved = typeof res.进度 === 'number' ? Math.max(0, Math.min(list.length - 1, res.进度)) : 0
        await loadChapter(book.id, saved, false)
      } else {
        setChapText(t.common.empty)
      }
    } catch (err: any) {
      if (seq === readerReqSeqRef.current) {
        notify(err?.message || 'Reader error', 'err')
      }
    }
  }

  async function loadChapter(bookId: string, idx: number, persistProgress = true) {
    const seq = ++readerReqSeqRef.current
    setChapIdx(idx)
    setChapText(t.common.loading)
    if (readerArticleRef.current) {
      readerArticleRef.current.scrollTop = 0
    }
    try {
      const res = await apiFetch(`/api/v1/books/${encodeURIComponent(bookId)}/content/${idx}`)
      if (seq !== readerReqSeqRef.current) return
      setChapText(res.内容 || res.content || '')
      if (readerArticleRef.current) {
        readerArticleRef.current.scrollTop = 0
      }
      if (persistProgress) {
        apiFetch(`/api/v1/books/${encodeURIComponent(bookId)}/progress`, {
          method: 'POST',
          body: JSON.stringify({ 章节: idx }),
        }).catch(() => {})
      }
    } catch (err: any) {
      if (seq === readerReqSeqRef.current) {
        setChapText(err?.message || 'Load failed')
      }
    }
  }

  function gradeColor(g: string) {
    if (g === 'A') return 'var(--success)'
    if (g === 'B') return 'var(--info)'
    if (g === 'C') return 'var(--warning)'
    return 'var(--danger)'
  }

  function renderBookCard(book: BookItem) {
    const isManga = book.品类 === '漫画'
    const kb = book.大小 ? `${(book.大小 / 1024).toFixed(1)} KB` : ''
    const mtimeText = formatMtime(book.修改时间)
    return (
      <motion.div
        key={book.id}
        whileHover={{ y: -3 }}
        transition={{ type: 'spring', stiffness: 380, damping: 26 }}
        onContextMenu={(e) => {
          e.preventDefault()
          setCtxMenu({ book, x: e.clientX, y: e.clientY })
        }}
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
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="flex items-start justify-between gap-1.5">
              <h3 className="text-sm font-semibold line-clamp-2 leading-snug">{book.标题}</h3>
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={ctxMenu?.book.id === book.id}
                aria-label={`${t.workbench.moreActions}: ${book.标题}`}
                onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect()
                  setCtxMenu({ book, x: rect.right - 180, y: rect.bottom + 6 })
                }}
                className="w-6 h-6 rounded-lg inline-flex items-center justify-center shrink-0 cursor-pointer hover:bg-[var(--surface-2)]"
                style={{ color: 'var(--muted)' }}
              >
                <MoreVertical className="w-3.5 h-3.5" />
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[11px] font-mono" style={{ color: 'var(--muted)' }}>
              <span>{kb || `${book.话数 || book.章节数 || 0} ${t.library.qcChapterUnit}`}</span>
              {mtimeText && (
                <span className="inline-flex items-center gap-1">
                  <Clock className="w-3 h-3 opacity-70" />
                  {mtimeText}
                </span>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <button
                type="button"
                onClick={() => {
                  setAssignBook(book)
                  setQuickNewGroup('')
                }}
                className="px-2 py-0.5 rounded-md text-[11px] inline-flex items-center gap-1 cursor-pointer transition-colors"
                style={{
                  background: book.分组 ? 'var(--accent-soft)' : 'var(--surface-2)',
                  color: book.分组 ? 'var(--accent)' : 'var(--muted)',
                }}
                title={t.library.assignGroup}
              >
                <Tag className="w-2.5 h-2.5" />
                <span className="truncate max-w-[110px]">{book.分组 || t.library.ungrouped}</span>
              </button>
              {book.目录名 && (
                <span
                  className="px-2 py-0.5 rounded-md text-[11px] inline-flex items-center gap-1 max-w-[110px]"
                  style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
                  title={book.目录名}
                >
                  <Folder className="w-2.5 h-2.5 shrink-0 opacity-75" />
                  <span className="truncate">{book.目录名}</span>
                </span>
              )}
            </div>
          </div>
        </div>

        <div
          className="px-3 py-2.5 border-t flex flex-wrap items-center gap-1.5 text-xs"
          style={{ borderColor: 'var(--border)', background: 'var(--surface-2)' }}
        >
          {isManga ? (
            <>
              <a
                href={buildAuthedUrl(`/manga/${encodeURIComponent(book.id)}`)}
                target="_blank"
                rel="noopener noreferrer"
                className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 font-medium"
                style={{ background: 'var(--surface)', color: 'var(--fg)' }}
              >
                <BookOpen className="w-3.5 h-3.5" />
                {t.library.mangaRead}
              </a>
              {book.可追更 && (
                <button
                  type="button"
                  disabled={updatingMangaId === book.id}
                  onClick={() => handleUpdateManga(book)}
                  className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1 cursor-pointer disabled:opacity-50"
                  style={{ background: 'var(--surface)', color: 'var(--accent)' }}
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${updatingMangaId === book.id ? 'animate-spin' : ''}`} />
                  {t.library.mangaUpdate}
                </button>
              )}
            </>
          ) : (
            <>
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
            </>
          )}
          <div className="ml-auto flex items-center gap-1.5">
            {isLocal && (
              <button
                type="button"
                onClick={() => handleOpenBookFolder(book)}
                className="p-1.5 rounded-lg inline-flex items-center cursor-pointer"
                style={{ background: 'var(--surface)', color: 'var(--muted)' }}
                title={t.library.openFolder}
                aria-label={t.library.openFolder}
              >
                <FolderOpen className="w-3.5 h-3.5" />
              </button>
            )}
            {!isManga && (
              <a
                href={buildAuthedUrl(`/api/v1/books/${encodeURIComponent(book.id)}/epub`)}
                className="px-2.5 py-1 rounded-lg inline-flex items-center gap-1"
                style={{ background: 'var(--surface)', color: 'var(--muted)' }}
              >
                <Download className="w-3.5 h-3.5" />
                {t.library.exportEpub}
              </a>
            )}
            <button
              type="button"
              onClick={() => openDeleteBookDialog(book)}
              className="p-1.5 rounded-lg inline-flex items-center cursor-pointer"
              style={{ background: 'var(--surface)', color: 'var(--muted)' }}
              title={t.library.deleteBook}
              aria-label={`${t.library.deleteBook}: ${book.标题}`}
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </motion.div>
    )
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

      {/* Sort & Group Control Strip */}
      <div className="glass-panel rounded-2xl p-3 sm:p-3.5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5 text-xs">
          <div className="flex flex-wrap items-center gap-2.5">
            <label className="inline-flex items-center gap-1.5">
              <ArrowUpDown className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
              <span style={{ color: 'var(--muted)' }}>{t.library.sortLabel}</span>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as SortKey)}
                className="px-2.5 py-1.5 rounded-lg border outline-none cursor-pointer"
                style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)', color: 'var(--fg)' }}
              >
                <option value="time_desc">{t.library.sortTimeDesc}</option>
                <option value="time_asc">{t.library.sortTimeAsc}</option>
                <option value="title_asc">{t.library.sortTitleAsc}</option>
                <option value="size_desc">{t.library.sortSizeDesc}</option>
                <option value="size_asc">{t.library.sortSizeAsc}</option>
              </select>
            </label>

            <label className="inline-flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5" style={{ color: 'var(--info)' }} />
              <span style={{ color: 'var(--muted)' }}>{t.library.groupByLabel}</span>
              <select
                value={groupBy}
                onChange={(e) => setGroupBy(e.target.value as GroupMode)}
                className="px-2.5 py-1.5 rounded-lg border outline-none cursor-pointer"
                style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)', color: 'var(--fg)' }}
              >
                <option value="none">{t.library.groupNone}</option>
                <option value="custom">{t.library.groupCustom}</option>
                <option value="time">{t.library.groupTime}</option>
                <option value="kind">{t.library.groupKind}</option>
                <option value="folder">{t.library.groupFolder}</option>
                <option value="domain">{t.library.groupDomain}</option>
              </select>
            </label>
          </div>

          <button
            type="button"
            onClick={() => setManageOpen(true)}
            className="px-3 py-1.5 rounded-lg border inline-flex items-center gap-1.5 cursor-pointer"
            style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)', color: 'var(--fg)' }}
          >
            <Tags className="w-3.5 h-3.5" style={{ color: 'var(--accent)' }} />
            {t.library.manageGroups}
            {customGroups.length > 0 && (
              <span
                className="px-1.5 py-0.2 rounded-full text-[10px] font-mono"
                style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
              >
                {customGroups.length}
              </span>
            )}
          </button>
        </div>

        {/* Custom Group Quick Filter Pills */}
        {(customGroups.length > 0 || groupBy === 'custom') && (
          <div className="flex flex-wrap items-center gap-1.5 pt-2 border-t text-xs" style={{ borderColor: 'var(--border)' }}>
            {(
              [
                ['__all__', `${t.library.allGroups} (${books.length})`],
                ...customGroups.map((g) => [g, `${g} (${groupCounts.map[g] || 0})`] as [string, string]),
                ['__ungrouped__', `${t.library.ungrouped} (${groupCounts.ungrouped})`],
              ] as [string, string][]
            ).map(([key, label]) => {
              const active = activeGroupFilter === key
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setActiveGroupFilter(key)}
                  className="px-2.5 py-1 rounded-full border transition-colors cursor-pointer"
                  style={{
                    background: active ? 'var(--accent-soft)' : 'var(--surface)',
                    borderColor: active ? 'var(--accent)' : 'var(--border)',
                    color: active ? 'var(--accent)' : 'var(--muted)',
                  }}
                >
                  {label}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {loading ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="card-surface rounded-2xl h-40 animate-pulse opacity-60" />
          ))}
        </div>
      ) : filteredAndSorted.length === 0 ? (
        <div className="card-surface rounded-2xl p-10 text-center text-sm" style={{ color: 'var(--muted)' }}>
          {t.common.empty}
        </div>
      ) : groupBy === 'none' ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {filteredAndSorted.map((book) => renderBookCard(book))}
        </div>
      ) : (
        <div className="space-y-5">
          {groupedSections.map((sec) => {
            const collapsed = Boolean(collapsedSections[sec.key])
            return (
              <section key={sec.key} className="space-y-3">
                <button
                  type="button"
                  onClick={() => setCollapsedSections((prev) => ({ ...prev, [sec.key]: !prev[sec.key] }))}
                  className="w-full flex items-center justify-between px-3 py-2 rounded-xl border text-xs font-semibold cursor-pointer"
                  style={{ background: 'var(--surface)', borderColor: 'var(--border)' }}
                >
                  <span className="inline-flex items-center gap-2">
                    {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    <span>{sec.label}</span>
                  </span>
                  <span
                    className="px-2 py-0.5 rounded-full font-mono text-[11px]"
                    style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
                  >
                    {sec.items.length} {t.library.booksCountUnit}
                  </span>
                </button>
                {!collapsed &&
                  (sec.items.length === 0 ? (
                    <div className="text-xs px-4 py-3 rounded-xl" style={{ color: 'var(--muted)', background: 'var(--surface-2)' }}>
                      {t.common.empty}
                    </div>
                  ) : (
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                      {sec.items.map((book) => renderBookCard(book))}
                    </div>
                  ))}
              </section>
            )
          })}
        </div>
      )}

      {/* Book Right-Click / Action Popover Menu */}
      <FloatingContextMenu
        open={Boolean(ctxMenu)}
        x={ctxMenu?.x ?? 0}
        y={ctxMenu?.y ?? 0}
        ariaLabel={ctxMenu ? `${t.workbench.moreActions}: ${ctxMenu.book.标题}` : t.workbench.moreActions}
        items={ctxMenu ? buildBookMenuItems(ctxMenu.book) : []}
        onClose={() => setCtxMenu(null)}
      />

      {/* Manage Custom Groups Modal */}
      <Modal
        open={manageOpen}
        onClose={() => {
          setManageOpen(false)
          setRenamingGroup(null)
        }}
        title={t.library.manageGroups}
      >
        <div className="space-y-4 text-xs">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              handleCreateGroup(newGroupName)
            }}
            className="flex gap-2"
          >
            <input
              type="text"
              value={newGroupName}
              onChange={(e) => setNewGroupName(e.target.value)}
              placeholder={t.library.newGroupPlaceholder}
              maxLength={40}
              className="flex-1 min-w-0 px-3 py-2 rounded-xl border outline-none"
              style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
            />
            <button
              type="submit"
              disabled={groupBusy || !newGroupName.trim()}
              className="px-3.5 py-2 rounded-xl font-medium inline-flex items-center gap-1 shrink-0 cursor-pointer disabled:opacity-50"
              style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
            >
              <Plus className="w-3.5 h-3.5" />
              {t.library.addGroup}
            </button>
          </form>

          <p style={{ color: 'var(--muted)' }}>{t.library.deleteGroupTip}</p>

          {customGroups.length === 0 ? (
            <div className="p-6 rounded-xl text-center" style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}>
              {t.library.noGroupsYet}
            </div>
          ) : (
            <div className="space-y-2 max-h-[45vh] overflow-y-auto">
              {customGroups.map((g) => (
                <div
                  key={g}
                  className="flex items-center justify-between gap-2 p-2.5 rounded-xl"
                  style={{ background: 'var(--surface-2)' }}
                >
                  {renamingGroup === g ? (
                    <form
                      className="flex items-center gap-1.5 flex-1 min-w-0"
                      onSubmit={(e) => {
                        e.preventDefault()
                        handleRenameGroup(g, renameDraft)
                      }}
                    >
                      <input
                        autoFocus
                        value={renameDraft}
                        onChange={(e) => setRenameDraft(e.target.value)}
                        maxLength={40}
                        className="flex-1 min-w-0 px-2.5 py-1 rounded-lg border outline-none"
                        style={{ background: 'var(--surface)', borderColor: 'var(--accent)' }}
                      />
                      <button
                        type="submit"
                        disabled={groupBusy}
                        className="p-1.5 rounded-lg cursor-pointer"
                        style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
                      >
                        <Check className="w-3.5 h-3.5" />
                      </button>
                    </form>
                  ) : (
                    <>
                      <div className="flex items-center gap-2 min-w-0">
                        <Tag className="w-3.5 h-3.5 shrink-0" style={{ color: 'var(--accent)' }} />
                        <span className="font-medium truncate">{g}</span>
                        <span className="font-mono text-[11px]" style={{ color: 'var(--muted)' }}>
                          ({groupCounts.map[g] || 0})
                        </span>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <button
                          type="button"
                          onClick={() => {
                            setRenamingGroup(g)
                            setRenameDraft(g)
                          }}
                          className="p-1.5 rounded-lg cursor-pointer"
                          style={{ background: 'var(--surface)', color: 'var(--fg)' }}
                          title={t.library.renameGroup}
                        >
                          <Pencil className="w-3.5 h-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={groupBusy}
                          onClick={() => handleDeleteGroup(g)}
                          className="p-1.5 rounded-lg cursor-pointer"
                          style={{ background: 'var(--surface)', color: 'var(--danger)' }}
                          title={t.library.deleteGroup}
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </Modal>

      {/* Quick Assign Group Modal */}
      <Modal
        open={Boolean(assignBook)}
        onClose={() => setAssignBook(null)}
        title={`${t.library.assignGroup} · ${assignBook?.标题 || ''}`}
      >
        {assignBook && (
          <div className="space-y-3 text-xs">
            <div className="space-y-1.5 max-h-[36vh] overflow-y-auto">
              <button
                type="button"
                disabled={groupBusy}
                onClick={() => handleAssignBookGroup(assignBook, '')}
                className="w-full px-3 py-2 rounded-xl border text-left flex items-center justify-between cursor-pointer"
                style={{
                  background: !assignBook.分组 ? 'var(--accent-soft)' : 'var(--surface)',
                  borderColor: !assignBook.分组 ? 'var(--accent)' : 'var(--border)',
                  color: !assignBook.分组 ? 'var(--accent)' : 'var(--muted)',
                }}
              >
                <span>{t.library.clearGroup}</span>
                {!assignBook.分组 && <Check className="w-3.5 h-3.5" />}
              </button>
              {customGroups.map((g) => {
                const active = assignBook.分组 === g
                return (
                  <button
                    key={g}
                    type="button"
                    disabled={groupBusy}
                    onClick={() => handleAssignBookGroup(assignBook, g)}
                    className="w-full px-3 py-2 rounded-xl border text-left flex items-center justify-between cursor-pointer"
                    style={{
                      background: active ? 'var(--accent-soft)' : 'var(--surface)',
                      borderColor: active ? 'var(--accent)' : 'var(--border)',
                      color: active ? 'var(--accent)' : 'var(--fg)',
                    }}
                  >
                    <span className="inline-flex items-center gap-2">
                      <Tag className="w-3.5 h-3.5" />
                      {g}
                    </span>
                    {active && <Check className="w-3.5 h-3.5" />}
                  </button>
                )
              })}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (quickNewGroup.trim()) {
                  handleAssignBookGroup(assignBook, quickNewGroup)
                }
              }}
              className="flex gap-2 pt-2 border-t"
              style={{ borderColor: 'var(--border)' }}
            >
              <input
                type="text"
                value={quickNewGroup}
                onChange={(e) => setQuickNewGroup(e.target.value)}
                placeholder={t.library.newGroupPlaceholder}
                maxLength={40}
                className="flex-1 min-w-0 px-3 py-2 rounded-xl border outline-none"
                style={{ background: 'var(--surface)', borderColor: 'var(--border-strong)' }}
              />
              <button
                type="submit"
                disabled={groupBusy || !quickNewGroup.trim()}
                className="px-3.5 py-2 rounded-xl font-medium inline-flex items-center gap-1 shrink-0 cursor-pointer disabled:opacity-50"
                style={{ background: 'var(--accent)', color: 'var(--accent-fg)' }}
              >
                <Plus className="w-3.5 h-3.5" />
                {t.library.addGroup}
              </button>
            </form>
          </div>
        )}
      </Modal>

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
            const dups = rep.重复章 || rep.重复章节 || []
            const truncs = rep.截断行 || rep.截断章节 || []
            const denoise = rep.清洗账单?.跨章去噪 || {}
            const recs = rep.修复建议 || []
            return (
              <div className="space-y-5">
                <div className="flex flex-wrap items-center gap-4 p-4 rounded-2xl" style={{ background: 'var(--surface-2)' }}>
                  <div
                    className="w-16 h-16 rounded-2xl flex items-center justify-center text-3xl font-black shrink-0"
                    style={{ background: gradeColor(grade), color: 'var(--badge-fg)' }}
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
                            <th className="p-2">{t.library.qcColTitle}</th>
                            <th className="p-2">{t.library.qcColReasons}</th>
                            <th className="p-2">{t.library.qcColLink}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {hard.slice(0, 50).map((item: any, idx: number) => {
                            const href = safeHttpUrl(item.URL)
                            return (
                              <tr key={idx} className="border-t" style={{ borderColor: 'var(--border)' }}>
                                <td className="p-2 font-mono">#{item.序号}</td>
                                <td className="p-2">{item.标题}</td>
                                <td className="p-2" style={{ color: 'var(--muted)' }}>
                                  {(item.原因 || []).join('; ')}
                                  {item.LLM建议 ? ` · ${item.LLM建议}` : ''}
                                </td>
                                <td className="p-2">
                                  {href ? (
                                    <a
                                      href={href}
                                      target="_blank"
                                      rel="noopener noreferrer"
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
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                    {hard.length > 50 && (
                      <div className="text-[11px]" style={{ color: 'var(--muted)' }}>
                        {t.library.qcMoreItems.replace('{shown}', '50').replace('{total}', String(hard.length))}
                      </div>
                    )}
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
                    {soft.length > 30 && (
                      <div className="text-[11px]" style={{ color: 'var(--muted)' }}>
                        {t.library.qcMoreItems.replace('{shown}', '30').replace('{total}', String(soft.length))}
                      </div>
                    )}
                  </div>
                )}

                {dups.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold" style={{ color: 'var(--warning)' }}>
                      {t.library.qcDup} ({dups.length})
                    </h3>
                    <div className="space-y-1">
                      {dups.slice(0, 20).map((d: any, idx: number) => (
                        <div key={idx} className="text-xs p-2 rounded-xl font-mono" style={{ background: 'var(--surface-2)' }}>
                          {Array.isArray(d) ? `#${d[0]} ${d[1]} = #${d[2]} ${d[3]}` : JSON.stringify(d)}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {truncs.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold" style={{ color: 'var(--warning)' }}>
                      {t.library.qcTrunc} ({truncs.length})
                    </h3>
                    <div className="space-y-1">
                      {truncs.slice(0, 20).map((tr: any, idx: number) => (
                        <div key={idx} className="text-xs p-2 rounded-xl font-mono" style={{ background: 'var(--surface-2)' }}>
                          {typeof tr === 'string' ? tr : `${tr.章 || tr.章节 || ''} · ${tr.文 || tr.行 || JSON.stringify(tr)}`}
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
                          [{m.位置} · {m.命中章数} {t.library.qcChapterUnit}] {m.样例}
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
          ref={readerArticleRef}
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

      <DeleteConfirmModal
        open={Boolean(pendingDeleteBook)}
        title={t.library.deleteBookTitle}
        subtitle={pendingDeleteBook?.标题 || ''}
        description={t.library.deleteBookDesc}
        deleteFileLabel={t.workbench.deleteFileOption}
        deleteFileHint={t.library.deleteBookFileHint}
        deleteFileChecked={deleteLocalFile}
        onDeleteFileChange={setDeleteLocalFile}
        filePreview={pendingDeleteBook?.文件 || pendingDeleteBook?.目录名 || ''}
        confirmLabel={t.library.deleteBook}
        confirmDeleteFileLabel={t.workbench.deleteConfirmWithFile}
        cancelLabel={t.common.cancel}
        closeLabel={t.common.close}
        busy={deletingBook}
        onCancel={() => !deletingBook && setPendingDeleteBook(null)}
        onConfirm={confirmDeleteBook}
      />
    </div>
  )
}
