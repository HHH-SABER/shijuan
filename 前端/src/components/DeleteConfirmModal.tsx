import React, { useId } from 'react'
import { AlertTriangle, Trash2 } from 'lucide-react'
import { Modal } from './Modal'

export interface DeleteConfirmModalProps {
  open: boolean
  title: string
  subtitle?: string
  description: string
  deleteFileLabel: string
  deleteFileHint: string
  deleteFileChecked: boolean
  onDeleteFileChange: (checked: boolean) => void
  filePreview?: string
  confirmLabel: string
  confirmDeleteFileLabel?: string
  cancelLabel: string
  closeLabel: string
  busy?: boolean
  onCancel: () => void
  onConfirm: () => void
}

export const DeleteConfirmModal: React.FC<DeleteConfirmModalProps> = ({
  open,
  title,
  subtitle,
  description,
  deleteFileLabel,
  deleteFileHint,
  deleteFileChecked,
  onDeleteFileChange,
  filePreview,
  confirmLabel,
  confirmDeleteFileLabel,
  cancelLabel,
  closeLabel,
  busy = false,
  onCancel,
  onConfirm,
}) => {
  const hintId = useId()

  return (
    <Modal
      open={open}
      onClose={onCancel}
      title={title}
      subtitle={subtitle}
      closeLabel={closeLabel}
      preventClose={busy}
    >
      <p className="text-xs leading-relaxed" style={{ color: 'var(--muted)' }}>
        {description}
      </p>

      <label
        className="flex items-start gap-2.5 p-3 rounded-xl border transition-colors cursor-pointer select-none"
        style={{
          background: deleteFileChecked ? 'rgba(185, 28, 28, 0.08)' : 'var(--surface-2)',
          borderColor: deleteFileChecked ? 'var(--danger)' : 'var(--border)',
        }}
      >
        <input
          type="checkbox"
          checked={deleteFileChecked}
          disabled={busy}
          aria-describedby={hintId}
          onChange={(e) => onDeleteFileChange(e.target.checked)}
          className="mt-0.5 w-4 h-4 shrink-0 cursor-pointer"
          style={{ accentColor: 'var(--danger)' }}
        />
        <div className="min-w-0 space-y-1 text-xs">
          <div className="font-medium flex items-center gap-1.5" style={{ color: deleteFileChecked ? 'var(--danger)' : 'var(--fg)' }}>
            {deleteFileChecked && <AlertTriangle className="w-3.5 h-3.5 shrink-0" />}
            <span>{deleteFileLabel}</span>
          </div>
          <p id={hintId} className="leading-relaxed" style={{ color: 'var(--muted)' }}>
            {deleteFileHint}
          </p>
          {filePreview && (
            <div
              className="font-mono text-[11px] truncate pt-0.5"
              style={{ color: 'var(--muted)' }}
              title={filePreview}
            >
              {filePreview}
            </div>
          )}
        </div>
      </label>

      <div className="flex justify-end gap-2 pt-1">
        <button
          type="button"
          autoFocus
          disabled={busy}
          onClick={onCancel}
          className="px-4 py-2 rounded-xl text-xs cursor-pointer disabled:opacity-40"
          style={{ background: 'var(--surface-2)' }}
        >
          {cancelLabel}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={onConfirm}
          className="px-4 py-2 rounded-xl text-xs font-medium inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          style={{ background: 'var(--danger)', color: '#ffffff' }}
        >
          <Trash2 className="w-3.5 h-3.5" />
          {deleteFileChecked && confirmDeleteFileLabel ? confirmDeleteFileLabel : confirmLabel}
        </button>
      </div>
    </Modal>
  )
}
