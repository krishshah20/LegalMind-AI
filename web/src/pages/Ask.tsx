import { History, Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { api, message, stream } from '../lib/api'
import { when } from '../lib/format'
import { useWords } from '../lib/language'
import { roleInfo } from '../lib/roles'
import { useUser, useWorkspace } from '../lib/store'
import type { ChatResult, Citation, Message } from '../lib/types'
import { Answer, AnswerText } from '../ui/Answer'
import { Composer, type Request } from '../ui/Composer'
import { Button, ConfirmDelete, IconButton, Lines, Modal, Notice, Spinner, useNotify, useTitle } from '../ui/kit'
import { SourcePanel } from '../ui/Source'
import { FilePicker } from './Documents'

interface Running extends Request {
  status: string
  text: string
  problem?: string
}
const asked = (content: string): Message => ({ role: 'user', content, citations: [], notes: [], used_fallback: false, approval_id: null })

export function Ask() {
  const { id } = useParams()
  const { state } = useLocation()
  const navigate = useNavigate()
  const notify = useNotify()
  const user = useUser()
  const t = useWords()
  const { documents, conversations, loadConversations, removeConversation, reload } = useWorkspace()
  const [messages, setMessages] = useState<Message[] | null>(id ? null : [])
  const [problem, setProblem] = useState('')
  const [running, setRunning] = useState<Running | null>(null)
  const [deciding, setDeciding] = useState(false)
  const [chosen, setChosen] = useState<string[]>([])
  const [web, setWeb] = useState(false)
  const [draft, setDraft] = useState('')
  const [source, setSource] = useState<{ at: number; marker: string } | null>(null)
  const [dialog, setDialog] = useState<'history' | 'delete' | null>(null)
  const last = useRef<HTMLElement>(null)
  // The conversation on screen. An answer that arrives after the user moved on is not shown here.
  const shown = useRef<string | undefined>(undefined)
  const view = useRef(0)

  const title = conversations?.find((item) => item.id === id)?.title
  useTitle(title ?? 'Ask')

  const load = useCallback(async (conversation: string) => {
    const current = view.current
    setProblem('')
    setMessages(null)
    try {
      const rows = await api<Message[]>('GET', `/conversations/${conversation}`)
      if (view.current === current) setMessages(rows)
    } catch (error) {
      if (view.current === current) setProblem(message(error))
    }
  }, [])

  const send = useCallback(async (request: Request) => {
    const current = view.current
    const mine = () => view.current === current
    const update = (change: Partial<Running>) => mine() && setRunning((old) => old && { ...old, ...change })
    setRunning({ ...request, status: 'Thinking', text: '' })
    setSource(null)
    let text = ''
    try {
      const body = { question: request.question, document_ids: request.documents, web: request.web, ...(shown.current && { conversation_id: shown.current }) }
      for await (const { type, data } of stream('/chat/stream', body)) {
        if (type === 'status') update({ status: data.text })
        else if (type === 'token') update({ text: (text += data.text) })
        else if (type === 'done') {
          const result = data as ChatResult
          if (mine()) {
            shown.current = result.conversation_id
            setMessages((rows) => [...(rows ?? []), asked(request.question), { ...result, role: 'assistant' }])
            setRunning(null)
            navigate(`/ask/${result.conversation_id}`, { replace: true })
          }
          void loadConversations().catch(() => {})
        }
      }
    } catch (error) {
      update({ problem: message(error) })
    }
  }, [loadConversations, navigate])

  // Opens the conversation in the address, unless it is the one that was just started here.
  useEffect(() => {
    if (id && id === shown.current) return
    view.current++
    shown.current = id
    setRunning(null)
    setSource(null)
    if (id) void load(id)
    else {
      setProblem('')
      setMessages([])
    }
  }, [id, load])

  // A question or a choice of documents that came with a link from another page.
  useEffect(() => {
    const given = state as (Partial<Request> & { send?: boolean }) | null
    if (!given) return
    navigate('.', { replace: true, state: null })
    if (given.documents) setChosen(given.documents)
    if (given.web !== undefined) setWeb(given.web)
    if (given.question && given.send) void send({ question: given.question, documents: given.documents ?? [], web: given.web ?? false })
    else if (given.question) setDraft(given.question)
  }, [state, navigate, send])

  // Puts a new question at the top, so its answer has the whole page and does not move while read.
  const question = running?.question
  useEffect(() => { if (question) last.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }) }, [question])
  const loaded = messages !== null
  useEffect(() => { if (loaded && id) last.current?.scrollIntoView({ block: 'start' }) }, [loaded, id])

  const approval = running ? null : messages?.at(-1)?.approval_id
  const decide = async (approved: boolean) => {
    setDeciding(true)
    try {
      const result = await api<ChatResult>('POST', `/chat/approvals/${approval}`, { approved })
      setMessages((rows) => [...rows!.map((row) => ({ ...row, approval_id: null })), { ...result, role: 'assistant' }])
      if (approved) void reload()
    } catch (error) {
      notify(message(error), 'error')
      if (id) void load(id)
    } finally {
      setDeciding(false)
    }
  }

  const cite = (at: number) => (citation: Citation) => setSource({ at, marker: citation.marker })
  const exchanges: { question?: string; answers: { at: number; row: Message }[] }[] = []
  messages?.forEach((row, at) => {
    if (row.role === 'user') exchanges.push({ question: row.content, answers: [] })
    else (exchanges.at(-1) ?? exchanges[exchanges.push({ answers: [] }) - 1])!.answers.push({ at, row })
  })
  const fresh = messages?.length === 0 && !running
  const box = (
    <Composer busy={!!running && !running.problem} locked={!!approval || messages === null} chosen={chosen} onChoose={setChosen} web={web} onWeb={setWeb} draft={draft} autoFocus
      placeholder={approval ? 'Answer the request above first' : t(fresh ? 'Ask about your documents or Indian law' : 'Ask a follow-up question')}
      onSend={(text) => { setDraft(''); void send({ question: text, documents: chosen, web }) }} />
  )
  const heading = 'font-serif text-[1.55rem] leading-snug font-medium tracking-[-0.012em] whitespace-pre-line [overflow-wrap:anywhere]'
  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="no-print border-line flex h-14 shrink-0 items-center gap-1 border-b pr-3 pl-7 max-md:pl-4">
          <p className="min-w-0 flex-1 truncate text-sm font-semibold">{title ?? t('New conversation')}</p>
          <IconButton label="Conversation history" icon={History} onClick={() => setDialog('history')} className="lg:hidden" />
          {id && <IconButton label="Delete this conversation" icon={Trash2} onClick={() => setDialog('delete')} />}
          {id && <Link to="/ask" className="btn btn-quiet"><Plus size={17} aria-hidden="true" /><span className="max-sm:sr-only">New</span></Link>}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="mx-auto max-w-[46rem] px-7 max-md:px-4">
            {problem && <div className="pt-8"><Notice kind="error" title="This conversation did not open" action={<Button onClick={() => load(id!)}>Try again</Button>}>{problem}</Notice></div>}
            {!problem && messages === null && <div className="pt-10"><Lines count={6} /></div>}
            {fresh && (
              <div className="pt-[12vh] pb-8 max-md:pt-10">
                <h1 className="title">{t('What do you want to know?')}</h1>
                {documents?.some((item) => item.status === 'ready') ? (
                  <ul className="border-line divide-line mt-6 divide-y border-y">
                    {roleInfo(user.role).questions.map(t).map((text) => (
                      <li key={text}><button type="button" onClick={() => send({ question: text, documents: chosen, web })} className="hover:bg-sunken/70 w-full px-2 py-3.5 text-left font-serif text-[1.12rem]">{text}</button></li>
                    ))}
                  </ul>
                ) : documents && (
                  <div className="mt-3 space-y-5">
                    <p className="text-muted">{t('Ask about Indian law now, or add a document to ask about it.')}</p>
                    <ul className="border-line divide-line divide-y border-y">
                      {['What is the punishment for theft?', 'My cheque bounced. What can I do?', 'How do I get bail?'].map(t).map((text) => (
                        <li key={text}><button type="button" onClick={() => send({ question: text, documents: [], web })} className="hover:bg-sunken/70 w-full px-2 py-3.5 text-left font-serif text-[1.12rem]">{text}</button></li>
                      ))}
                    </ul>
                    <FilePicker />
                  </div>
                )}
              </div>
            )}
            {exchanges.map((exchange, index) => {
              const isLast = index === exchanges.length - 1 && !running
              return (
                <article key={index} ref={isLast ? last : undefined} className={`border-line scroll-mt-0 border-b py-9 last:border-0 ${isLast && exchanges.length > 1 ? 'min-h-full' : ''}`}>
                  {exchange.question && <h2 className={heading}>{exchange.question}</h2>}
                  {exchange.answers.map(({ at, row }) => (
                    <div key={at} className="mt-5">
                      <Answer answer={row} active={source?.at === at ? source.marker : undefined} onCite={cite(at)} question={exchange.question || undefined} />
                    </div>
                  ))}
                  {isLast && approval && (
                    <div className="mt-6">
                      <Notice kind="warn" title="This cannot be undone" action={
                        <div className="flex gap-3">
                          <Button onClick={() => decide(false)} disabled={deciding}>Keep it</Button>
                          <Button look="danger" busy={deciding} onClick={() => decide(true)}>Delete permanently</Button>
                        </div>
                      }>Do you want to go ahead?</Notice>
                    </div>
                  )}
                </article>
              )
            })}
            {running && (
              <article ref={last} className="min-h-[60vh] py-9">
                <h2 className={heading}>{running.question}</h2>
                {running.text && <div className="mt-5"><AnswerText answer={{ content: running.text, citations: [], notes: [] }} /></div>}
                {running.problem ? (
                  <div className="mt-5"><Notice kind="error" title={t('This question was not answered')} action={<Button onClick={() => send(running)}>{t('Try again')}</Button>}>{running.problem}</Notice></div>
                ) : (
                  <p role="status" className="text-muted mt-5 flex items-center gap-2.5"><Spinner />{t(running.status)}</p>
                )}
              </article>
            )}
          </div>
        </div>

        <div className="no-print mx-auto w-full max-w-[46rem] shrink-0 px-7 pb-5 max-md:px-3 max-md:pb-3">{box}</div>
      </div>

      {source && messages?.[source.at] && (
        <SourcePanel citations={messages[source.at]!.citations} active={source.marker} onSelect={cite(source.at)} onClose={() => setSource(null)} />
      )}
      {dialog === 'history' && (
        <Modal title="Conversations" onClose={() => setDialog(null)} side>
          <ul className="-mx-2">
            {conversations?.map((item) => (
              <li key={item.id}>
                <Link to={`/ask/${item.id}`} onClick={() => setDialog(null)} aria-current={item.id === id ? 'page' : undefined} className="hover:bg-sunken aria-[current]:bg-sunken flex items-baseline gap-3 rounded-control px-2 py-3">
                  <span className="min-w-0 flex-1 truncate">{item.title}</span><span className="text-muted text-sm">{when(item.updated_at)}</span>
                </Link>
              </li>
            ))}
            {!conversations?.length && <li className="text-muted px-2">Your questions are kept here.</li>}
          </ul>
        </Modal>
      )}
      {dialog === 'delete' && id && (
        <ConfirmDelete what="this conversation" detail={`“${title ?? 'This conversation'}” and its answers will be gone. Your documents stay.`} onClose={() => setDialog(null)}
          onConfirm={async () => { await removeConversation(id); notify('Conversation deleted'); navigate('/ask', { replace: true }) }} />
      )}
    </div>
  )
}
