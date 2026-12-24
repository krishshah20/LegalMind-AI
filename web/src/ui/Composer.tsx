import { ArrowUp, FileText, Globe, Mic, Square, X } from 'lucide-react'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { api, message } from '../lib/api'
import { count } from '../lib/format'
import { LANGUAGES, useWords, type Language } from '../lib/language'
import { clearSpeech } from '../lib/recording'
import { useSession, useUser, useWorkspace } from '../lib/store'
import type { User } from '../lib/types'
import { Button, DocIcon, Modal, Spinner, useNotify } from './kit'

export interface Request {
  question: string
  documents: string[]
  web: boolean
}

export function Composer({ onSend, busy = false, locked = false, chosen, onChoose, web, onWeb, draft = '', placeholder, autoFocus = false }: {
  onSend: (question: string) => void
  busy?: boolean
  locked?: boolean
  chosen: string[]
  onChoose: (ids: string[]) => void
  web: boolean
  onWeb: (on: boolean) => void
  draft?: string
  placeholder: string
  autoFocus?: boolean
}) {
  const { options } = useSession()
  const { documents } = useWorkspace()
  const t = useWords()
  const [text, setText] = useState(draft)
  const [picking, setPicking] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { if (draft) setText(draft) }, [draft])
  useEffect(() => { if (autoFocus && matchMedia('(hover: hover)').matches) box.current?.focus() }, [autoFocus])
  useLayoutEffect(() => {
    const area = box.current!
    area.style.height = 'auto'
    area.style.height = `${Math.min(area.scrollHeight, 220)}px`
  }, [text])

  const ready = documents?.filter((item) => item.status === 'ready') ?? []
  const selected = ready.filter((item) => chosen.includes(item.id))
  const send = () => {
    if (!text.trim() || busy || locked) return
    onSend(text.trim())
    setText('')
  }
  return (
    <form onSubmit={(event) => { event.preventDefault(); send() }}
      className="bg-surface border-line-strong focus-within:border-brand rounded-panel border transition-colors">
      {selected.length > 0 && (
        <ul aria-label="Documents used" className="flex flex-wrap gap-2 px-3 pt-3">
          {selected.map((item) => (
            <li key={item.id} className="bg-sunken flex max-w-full items-center gap-1 rounded-control pl-2.5 text-sm">
              <span className="truncate">{item.filename}</span>
              <button type="button" aria-label={`Stop using ${item.filename}`} onClick={() => onChoose(chosen.filter((id) => id !== item.id))}
                className="text-muted hover:text-ink rounded p-1.5"><X size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      <textarea ref={box} rows={1} value={text} maxLength={4000} disabled={locked} aria-label="Your question" placeholder={placeholder}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); send() }
        }}
        className="placeholder:text-muted block w-full resize-none bg-transparent px-4 pt-3.5 pb-1.5 font-serif text-[1.15rem] leading-relaxed outline-none" />
      <div className="flex items-center gap-1 p-2">
        <Button look="quiet" icon={FileText} disabled={!ready.length || locked} onClick={() => setPicking(true)} className="min-w-0">
          <span className="truncate">{selected.length ? count(selected.length, 'document') : t(ready.length ? 'All documents' : 'No documents yet')}</span>
        </Button>
        {options?.web_search && (
          <button type="button" aria-pressed={web} onClick={() => onWeb(!web)} disabled={locked}
            title="Also search public web pages. Your documents are not sent, but the search words are."
            className={`btn btn-quiet ${web ? 'bg-sunken text-brand!' : ''}`}>
            <Globe size={17} aria-hidden="true" /><span className="max-sm:sr-only">{t(web ? 'Web on' : 'Web off')}</span>
          </button>
        )}
        <LanguageSwitch />
        <span className="flex-1" />
        {options?.voice && <Voice disabled={locked || busy} onText={(heard) => { setText((old) => (old ? `${old} ${heard}` : heard)); box.current?.focus() }} />}
        <button type="submit" aria-label="Ask" title="Ask" disabled={!text.trim() || busy || locked} className="btn btn-primary btn-icon">
          {busy ? <Spinner /> : <ArrowUp size={19} aria-hidden="true" />}
        </button>
      </div>
      {picking && <DocumentPicker chosen={selected.map((item) => item.id)} onDone={(ids) => { onChoose(ids); setPicking(false) }} onClose={() => setPicking(false)} />}
    </form>
  )
}

function DocumentPicker({ chosen, onDone, onClose }: { chosen: string[]; onDone: (ids: string[]) => void; onClose: () => void }) {
  const { documents } = useWorkspace()
  const [ids, setIds] = useState(chosen)
  const [filter, setFilter] = useState('')
  const ready = documents?.filter((item) => item.status === 'ready') ?? []
  const shown = ready.filter((item) => item.filename.toLowerCase().includes(filter.toLowerCase()))
  return (
    <Modal title="Documents to use" onClose={onClose}>
      <p className="text-muted text-sm">Choose none to use all of them.</p>
      {ready.length > 6 && <input className="field mt-4" type="search" aria-label="Filter by name" placeholder="Filter by name" value={filter} onChange={(event) => setFilter(event.target.value)} />}
      <ul className="-mx-2 mt-3 max-h-[45dvh] overflow-y-auto">
        {shown.map((item) => (
          <li key={item.id}>
            <label className="hover:bg-sunken flex items-center gap-3 rounded-control px-2 py-2.5">
              <input type="checkbox" className="accent-brand size-4.5" checked={ids.includes(item.id)}
                onChange={(event) => setIds(event.target.checked ? [...ids, item.id] : ids.filter((id) => id !== item.id))} />
              <DocIcon type={item.file_type} />
              <span className="min-w-0 flex-1 truncate">{item.filename}</span>
            </label>
          </li>
        ))}
        {!shown.length && <li className="text-muted px-2 py-3">No document has this in its name.</li>}
      </ul>
      <div className="mt-5 flex justify-end gap-3">
        <Button look="quiet" onClick={() => setIds([])} disabled={!ids.length}>Clear</Button>
        <Button look="primary" onClick={() => onDone(ids)}>{ids.length ? `Use ${count(ids.length, 'document')}` : 'Use all documents'}</Button>
      </div>
    </Modal>
  )
}

/** The language of the answers, of voice questions and of the main screens. Saved for every device. */
export function LanguageSwitch() {
  const user = useUser()
  const { setUser } = useSession()
  const notify = useNotify()
  const change = async (language: Language) => {
    try {
      setUser(await api<User>('PATCH', '/auth/me', { language }))
    } catch (error) {
      notify(message(error), 'error')
    }
  }
  return (
    <select aria-label="Language" title="Language" value={user.language} onChange={(event) => void change(event.target.value as Language)}
      className="text-muted hover:text-ink h-9 rounded-control bg-transparent px-1.5 text-sm font-semibold">
      {(Object.keys(LANGUAGES) as Language[]).map((code) => <option key={code} value={code} lang={code} className="text-ink bg-surface">{LANGUAGES[code]}</option>)}
    </select>
  )
}

/** The text goes into the question box to be checked. It is never sent by itself. */
const LONGEST_QUESTION = 120_000

export function Voice({ onText, disabled }: { onText: (text: string) => void; disabled: boolean }) {
  const [state, setState] = useState<'idle' | 'recording' | 'reading'>('idle')
  const recorder = useRef<MediaRecorder | null>(null)
  const notify = useNotify()
  const t = useWords()
  useEffect(() => () => recorder.current?.stream.getTracks().forEach((track) => track.stop()), [])
  if (!navigator.mediaDevices || !('MediaRecorder' in window)) return null
  const start = async () => {
    let media: MediaStream
    try {
      media = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    } catch {
      return notify('The microphone is not available. Allow it for this page in your browser.', 'error')
    }
    const parts: Blob[] = []
    const active = (recorder.current = new MediaRecorder(media))
    active.ondataavailable = (event) => parts.push(event.data)
    active.onstop = async () => {
      media.getTracks().forEach((track) => track.stop())
      setState('reading')
      try {
        const form = new FormData()
        form.append('file', await clearSpeech(new Blob(parts, { type: active.mimeType })), 'question')
        onText((await api<{ text: string }>('POST', '/transcriptions', form)).text)
      } catch (error) {
        notify(message(error), 'error')
      } finally {
        setState('idle')
      }
    }
    active.start()
    setState('recording')
    setTimeout(() => active.state === 'recording' && active.stop(), LONGEST_QUESTION)
  }
  // People press stop while still saying the last word.
  const stop = () => setTimeout(() => recorder.current?.state === 'recording' && recorder.current.stop(), 400)
  if (state === 'recording') return <Button look="danger" icon={Square} onClick={stop}>{t('Stop recording')}</Button>
  return (
    <button type="button" className="btn btn-quiet btn-icon" aria-label={t('Ask by voice')} title={t('Ask by voice')} disabled={disabled || state === 'reading'} onClick={start}>
      {state === 'reading' ? <Spinner /> : <Mic size={18} aria-hidden="true" />}
    </button>
  )
}
