import { AlertTriangle, CheckCircle2, FileText, Image, LoaderCircle, X, XCircle, type LucideIcon } from 'lucide-react'
import {
  createContext, use, useCallback, useEffect, useId, useRef, useState,
  type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode,
} from 'react'
import { BRAND } from '../brand'
import { message } from '../lib/api'

export function useTitle(title: string) {
  useEffect(() => void (document.title = `${title} · ${BRAND}`), [title])
}

export const Spinner = ({ size = 18 }: { size?: number }) => (
  <LoaderCircle size={size} className="shrink-0 animate-spin" aria-hidden="true" />
)

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: 'primary' | 'plain' | 'quiet' | 'danger'
  busy?: boolean
  icon?: LucideIcon
}
export function Button({ look = 'plain', busy, icon: Icon, className = '', children, disabled, ...rest }: ButtonProps) {
  return (
    <button type="button" className={`btn btn-${look} ${className}`} disabled={disabled || busy} aria-busy={busy} {...rest}>
      {busy ? <Spinner size={16} /> : Icon && <Icon size={17} aria-hidden="true" />}
      {children}
    </button>
  )
}

export function IconButton({ label, icon: Icon, className = '', ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; icon: LucideIcon }) {
  return (
    <button type="button" aria-label={label} title={label} className={`btn btn-quiet btn-icon ${className}`} {...rest}>
      <Icon size={18} aria-hidden="true" />
    </button>
  )
}

interface FieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: string
  error?: string
  action?: ReactNode
}
export function Field({ label, hint, error, action, ...rest }: FieldProps) {
  const id = useId()
  const note = error || hint
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-sm font-semibold">{label}</label>
        {action}
      </div>
      <input id={id} className="field" aria-invalid={!!error} aria-describedby={note ? `${id}-note` : undefined} {...rest} />
      {note && <p id={`${id}-note`} className={`mt-1.5 text-sm ${error ? 'text-danger' : 'text-muted'}`}>{note}</p>}
    </div>
  )
}

export function Notice({ kind = 'info', title, children, action }: {
  kind?: 'info' | 'error' | 'warn'
  title?: string
  children?: ReactNode
  action?: ReactNode
}) {
  const look = { info: 'bg-sunken text-ink', error: 'bg-danger-soft text-danger', warn: 'bg-warn-soft text-warn' }[kind]
  return (
    <div role={kind === 'error' ? 'alert' : undefined} className={`flex flex-wrap items-center gap-x-4 gap-y-2 rounded-control px-4 py-3 text-sm ${look}`}>
      <div className="min-w-0 flex-1 basis-56 [overflow-wrap:anywhere]">
        {title && <p className="font-semibold">{title}</p>}
        {children}
      </div>
      {action}
    </div>
  )
}

export function Empty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="border-line-strong/50 rounded-panel border border-dashed px-6 py-10">
      <h2 className="heading">{title}</h2>
      <p className="text-muted mt-1.5 max-w-[52ch]">{children}</p>
      {action && <div className="mt-5 flex flex-wrap gap-3">{action}</div>}
    </div>
  )
}

export const Lines = ({ count = 3 }: { count?: number }) => (
  <div role="status" aria-label="Loading" className="space-y-3 py-2">
    {Array.from({ length: count }, (_, row) => (
      <div key={row} className="bg-sunken breathe h-5 rounded" style={{ width: `${92 - (row % 3) * 14}%` }} />
    ))}
  </div>
)

export const DocIcon = ({ type }: { type: string }) => {
  const Icon = type === 'image' ? Image : FileText
  return <Icon size={18} className="text-muted shrink-0" aria-hidden="true" />
}

export function PageHead({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0 max-w-[62ch]">
        <h1 className="title [overflow-wrap:anywhere]">{title}</h1>
        {children && <p className="text-muted mt-1.5">{children}</p>}
      </div>
      {action}
    </header>
  )
}

/** The browser's own dialog keeps focus inside and closes with Escape. */
export function Modal({ title, onClose, children, side = false }: { title: string; onClose: () => void; children: ReactNode; side?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null)
  const id = useId()
  useEffect(() => {
    const dialog = ref.current!
    dialog.showModal()
    return () => dialog.close()
  }, [])
  const shape = side
    ? 'slide-in ml-auto mr-0 h-dvh max-h-none w-[min(30rem,100vw)] max-w-none rounded-none'
    : 'rise m-auto w-[min(28rem,calc(100vw-2rem))] rounded-panel'
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      onCancel={(event) => { event.preventDefault(); onClose() }}
      onMouseDown={(event) => event.target === event.currentTarget && onClose()}
      className={`bg-surface shadow-float p-0 backdrop:bg-[rgb(8_24_19/0.5)] ${shape}`}
    >
      <div className={side ? 'flex h-full flex-col' : ''}>
        <div className="flex items-center justify-between gap-3 px-6 pt-5 pb-2 max-sm:px-4">
          <h2 id={id} className="heading">{title}</h2>
          <IconButton label="Close" icon={X} onClick={onClose} className="-mr-2" />
        </div>
        <div className={`px-6 pb-6 max-sm:px-4 ${side ? 'min-h-0 flex-1 overflow-y-auto' : ''}`}>{children}</div>
      </div>
    </dialog>
  )
}

export function ConfirmDelete({ what, detail, onConfirm, onClose }: { what: string; detail: string; onConfirm: () => Promise<void>; onClose: () => void }) {
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const run = async () => {
    setBusy(true)
    try {
      await onConfirm()
      onClose()
    } catch (error) {
      setProblem(message(error))
      setBusy(false)
    }
  }
  return (
    <Modal title={`Delete ${what}?`} onClose={onClose}>
      <p className="text-muted [overflow-wrap:anywhere]">{detail}</p>
      {problem && <div className="mt-4"><Notice kind="error">{problem}</Notice></div>}
      <div className="mt-6 flex justify-end gap-3">
        <Button onClick={onClose}>Cancel</Button>
        <Button look="danger" busy={busy} onClick={run}>Delete permanently</Button>
      </div>
    </Modal>
  )
}

// Notifications

type Notify = (text: string, kind?: 'error') => void
const ToastContext = createContext<Notify>(() => {})
export const useNotify = () => use(ToastContext)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; text: string; kind?: 'error' }[]>([])
  const next = useRef(0)
  const remove = useCallback((id: number) => setItems((all) => all.filter((item) => item.id !== id)), [])
  const notify = useCallback<Notify>((text, kind) => {
    const id = next.current++
    setItems((all) => [...all.slice(-2), { id, text, kind }])
    setTimeout(() => remove(id), kind ? 9000 : 4500)
  }, [remove])
  return (
    <ToastContext value={notify}>
      {children}
      <div aria-live="polite" className="no-print pointer-events-none fixed inset-x-4 bottom-20 z-50 flex flex-col items-end gap-2 lg:bottom-6">
        {items.map((item) => {
          const Icon = item.kind ? XCircle : CheckCircle2
          return (
            <div key={item.id} className="rise bg-ink text-paper shadow-float pointer-events-auto flex max-w-md items-start gap-3 rounded-control py-2.5 pr-2 pl-4 text-sm">
              <Icon size={18} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="py-0.5 [overflow-wrap:anywhere]">{item.text}</span>
              <button type="button" aria-label="Dismiss" onClick={() => remove(item.id)} className="rounded p-1 opacity-70 hover:opacity-100"><X size={16} /></button>
            </div>
          )
        })}
      </div>
    </ToastContext>
  )
}

export const Warning = ({ children }: { children: ReactNode }) => (
  <p className="text-warn flex gap-2 text-sm"><AlertTriangle size={16} className="mt-0.5 shrink-0" aria-hidden="true" /><span className="min-w-0 [overflow-wrap:anywhere]">{children}</span></p>
)
