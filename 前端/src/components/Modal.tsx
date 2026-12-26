import React, { useEffect, useId, useRef } from 'react'
import { X } from 'lucide-react'

interface ModalProps {
  open: boolean
  onClose: () => void
  title: string
  subtitle?: string
  children: React.ReactNode
  wide?: boolean
  closeLabel?: string
  preventClose?: boolean
}

export const Modal: React.FC<ModalProps> = ({
  open,
  onClose,
  title,
  subtitle,
  children,
  wide,
  closeLabel = 'Close',
  preventClose = false,
}) => {
  const ref = useRef<HTMLDialogElement | null>(null)
  const onCloseRef = useRef(onClose)
  const preventCloseRef = useRef(preventClose)
  onCloseRef.current = onClose
  preventCloseRef.current = preventClose
  const titleId = useId()

  useEffect(() => {
    const dlg = ref.current
    if (!dlg) return
    if (open && !dlg.open) {
      dlg.showModal()
    } else if (!open && dlg.open) {
      dlg.close()
    }
  }, [open])

  useEffect(() => {
    const dlg = ref.current
    if (!dlg) return
    const handleCancel = (e: Event) => {
      if (preventCloseRef.current) {
        e.preventDefault()
      }
    }
    const handleClose = () => {
      dlg.returnValue = ''
      if (preventCloseRef.current) {
        // 若宿主浏览器强制关闭了 busy 中的弹窗，立刻重开保持 DOM 与状态同步
        if (!dlg.open) {
          try {
            dlg.showModal()
          } catch {
            // ignore
          }
        }
        return
      }
      onCloseRef.current()
    }
    const supportsClosedBy = typeof HTMLDialogElement !== 'undefined' && 'closedBy' in HTMLDialogElement.prototype
    let pressedOutside = false
    const isOutside = (e: PointerEvent) => {
      const r = dlg.getBoundingClientRect()
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom
    }
    const onDown = (e: PointerEvent) => {
      pressedOutside = !preventCloseRef.current && isOutside(e)
    }
    const onUp = (e: PointerEvent) => {
      if (!supportsClosedBy && !preventCloseRef.current && pressedOutside && isOutside(e)) {
        dlg.close()
      }
      pressedOutside = false
    }
    dlg.addEventListener('cancel', handleCancel)
    dlg.addEventListener('close', handleClose)
    dlg.addEventListener('pointerdown', onDown)
    dlg.addEventListener('pointerup', onUp)
    return () => {
      dlg.removeEventListener('cancel', handleCancel)
      dlg.removeEventListener('close', handleClose)
      dlg.removeEventListener('pointerdown', onDown)
      dlg.removeEventListener('pointerup', onUp)
    }
  }, [])

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      {...({ closedby: preventClose ? 'none' : 'any' } as any)}
      className={wide ? 'w-[min(92vw,880px)]' : 'w-[min(92vw,600px)]'}
    >
      <div className="card-surface rounded-2xl overflow-hidden flex flex-col max-h-[86vh]">
        <div
          className="flex items-start justify-between gap-4 px-5 py-4 border-b"
          style={{ borderColor: 'var(--border)' }}
        >
          <div className="min-w-0">
            <h1 id={titleId} className="text-base font-semibold truncate">
              {title}
            </h1>
            {subtitle && (
              <p className="text-xs mt-0.5 truncate" style={{ color: 'var(--muted)' }}>
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            disabled={preventClose}
            onClick={() => !preventClose && ref.current?.close()}
            aria-label={closeLabel}
            className="p-1.5 rounded-lg hover:opacity-80 transition-opacity cursor-pointer disabled:opacity-40"
            style={{ background: 'var(--surface-2)', color: 'var(--muted)' }}
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5 overflow-y-auto space-y-4">{children}</div>
      </div>
    </dialog>
  )
}
