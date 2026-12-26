import React, { useEffect, useId, useLayoutEffect, useRef, useState } from 'react'

export interface ActionMenuItem {
  id: string
  label: string
  icon?: React.ReactNode
  danger?: boolean
  disabled?: boolean
  dividerBefore?: boolean
  onSelect: () => void
}

export interface FloatingContextMenuProps {
  open: boolean
  x: number
  y: number
  ariaLabel: string
  items: ActionMenuItem[]
  onClose: () => void
}

/**
 * Native Popover top-layer context / action menu (Modern Web Guidance: context-menu).
 * - Uses native `popover="auto"` when supported for top-layer promotion, Escape & light-dismiss.
 * - Clamps coordinates inside the viewport synchronously before paint to prevent visual flicker.
 * - Supports keyboard ArrowUp / ArrowDown / Home / End navigation and returns cleanly on close.
 */
export const FloatingContextMenu: React.FC<FloatingContextMenuProps> = ({
  open,
  x,
  y,
  ariaLabel,
  items,
  onClose,
}) => {
  const menuId = useId()
  const ref = useRef<HTMLDivElement | null>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  const [pos, setPos] = useState<{ left: number; top: number }>({ left: x, top: y })
  const supportsPopover =
    typeof HTMLElement !== 'undefined' && Object.prototype.hasOwnProperty.call(HTMLElement.prototype, 'popover')

  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    let rafId = 0

    if (open) {
      if (supportsPopover) {
        try {
          if (!el.matches(':popover-open')) {
            el.showPopover()
          }
        } catch {
          // ignore if already open
        }
      }
      const rect = el.getBoundingClientRect()
      const vw = window.innerWidth
      const vh = window.innerHeight
      const margin = 10
      const width = rect.width || 200
      const height = rect.height || items.length * 36 + 16
      const clampedLeft = Math.max(margin, Math.min(x, vw - width - margin))
      const clampedTop = Math.max(margin, Math.min(y, vh - height - margin))
      setPos({ left: clampedLeft, top: clampedTop })

      rafId = requestAnimationFrame(() => {
        const firstBtn = el.querySelector<HTMLButtonElement>('button[role="menuitem"]:not(:disabled)')
        firstBtn?.focus()
      })
    } else if (supportsPopover) {
      try {
        if (el.matches(':popover-open')) {
          el.hidePopover()
        }
      } catch {
        // ignore
      }
    }
    return () => {
      if (rafId) cancelAnimationFrame(rafId)
    }
  }, [open, x, y, items.length, supportsPopover])

  useEffect(() => {
    const el = ref.current
    if (!el || !supportsPopover) return
    const handleToggle = (ev: Event) => {
      const te = ev as ToggleEvent
      if (te.newState === 'closed') {
        onCloseRef.current()
      }
    }
    el.addEventListener('toggle', handleToggle)
    return () => el.removeEventListener('toggle', handleToggle)
  }, [supportsPopover])

  // Fallback light-dismiss & Escape for browsers without native Popover API
  useEffect(() => {
    if (!open || supportsPopover) return
    const handlePointerDown = (ev: PointerEvent) => {
      if (ref.current && !ref.current.contains(ev.target as Node)) {
        onCloseRef.current()
      }
    }
    const handleKey = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') onCloseRef.current()
    }
    window.addEventListener('pointerdown', handlePointerDown)
    window.addEventListener('keydown', handleKey)
    return () => {
      window.removeEventListener('pointerdown', handlePointerDown)
      window.removeEventListener('keydown', handleKey)
    }
  }, [open, supportsPopover])

  function handleMenuKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    const buttons = Array.from(
      ref.current?.querySelectorAll<HTMLButtonElement>('button[role="menuitem"]:not(:disabled)') || [],
    )
    if (buttons.length === 0) return
    const idx = buttons.indexOf(document.activeElement as HTMLButtonElement)
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      buttons[(idx + 1 + buttons.length) % buttons.length]?.focus()
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      buttons[(idx - 1 + buttons.length) % buttons.length]?.focus()
    } else if (e.key === 'Home') {
      e.preventDefault()
      buttons[0]?.focus()
    } else if (e.key === 'End') {
      e.preventDefault()
      buttons[buttons.length - 1]?.focus()
    } else if (e.key === 'Escape') {
      e.preventDefault()
      onClose()
    }
  }

  return (
    <div
      id={menuId}
      ref={ref}
      {...(supportsPopover ? ({ popover: 'auto' } as any) : {})}
      role="menu"
      aria-label={ariaLabel}
      onKeyDown={handleMenuKeyDown}
      className="context-popover"
      style={{
        position: 'fixed',
        left: `${pos.left}px`,
        top: `${pos.top}px`,
        ...(supportsPopover ? {} : { display: open ? 'block' : 'none', zIndex: 80 }),
      }}
    >
      <div className="flex flex-col gap-0.5">
        {items.map((item) => (
          <React.Fragment key={item.id}>
            {item.dividerBefore && (
              <div className="my-1 border-t" style={{ borderColor: 'var(--border)' }} />
            )}
            <button
              type="button"
              role="menuitem"
              disabled={item.disabled}
              onClick={() => {
                onClose()
                item.onSelect()
              }}
              className="w-full px-2.5 py-2 rounded-lg text-xs text-left flex items-center gap-2 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed hover:bg-[var(--surface-2)] focus-visible:outline-none focus-visible:bg-[var(--surface-2)]"
              style={{
                color: item.danger ? 'var(--danger)' : 'var(--fg)',
              }}
            >
              {item.icon && <span className="shrink-0 opacity-85">{item.icon}</span>}
              <span className="truncate">{item.label}</span>
            </button>
          </React.Fragment>
        ))}
      </div>
    </div>
  )
}
