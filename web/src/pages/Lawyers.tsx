import { ArrowRight, ArrowUp, MapPin, RotateCcw, Star, Video } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Link, NavLink, useLocation, useNavigate, useParams } from 'react-router'
import { api, message } from '../lib/api'
import { count, when } from '../lib/format'
import { AREAS, useWords } from '../lib/language'
import { useSession, useUser } from '../lib/store'
import type { HireRequest, Hiring, Lawyer, LawyerCase, LawyerProfile, LawyerReply } from '../lib/types'
import { LanguageSwitch, Voice } from '../ui/Composer'
import { Button, Empty, Lines, Modal, Notice, Spinner, useNotify, useTitle, Warning } from '../ui/kit'

const area = (name: string) => AREAS[name] ?? name
const rupees = (amount: number) => `₹${amount.toLocaleString('en-IN')}`

const MadeUp = () => (
  <p className="text-muted text-sm">These 200 lawyers, their cases and their reviews are made up for testing. None of them is a real person.</p>
)

function Head({ children }: { children?: ReactNode }) {
  const t = useWords()
  const tabs = [['/lawyers', 'Lawyer assistant'], ['/lawyers/browse', 'Browse all'], ['/lawyers/requests', 'My requests']] as const
  return (
    <header className="mb-7">
      <h1 className="title">{t('Find a lawyer')}</h1>
      <div className="mt-1.5"><MadeUp /></div>
      <nav aria-label="Lawyers" className="border-line mt-5 flex gap-6 overflow-x-auto border-b">
        {tabs.map(([to, label]) => (
          <NavLink key={to} to={to} end className={({ isActive }) => `-mb-px border-b-2 py-2.5 font-semibold whitespace-nowrap ${isActive ? 'border-brand text-brand' : 'text-muted hover:text-ink border-transparent'}`}>{t(label)}</NavLink>
        ))}
      </nav>
      {children}
    </header>
  )
}

/** Clients look for someone to represent them. Law firms look for someone to work with them. */
function HiringChoice({ value, onChange }: { value: Hiring; onChange: (value: Hiring) => void }) {
  return (
    <fieldset className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
      <legend className="sr-only">Who is hiring</legend>
      {([['client', 'I need a lawyer for a case'], ['firm', 'My law firm is hiring']] as const).map(([key, label]) => (
        <label key={key} className="flex items-center gap-2"><input type="radio" name="hiring" className="accent-brand size-4.5" checked={value === key} onChange={() => onChange(key)} />{label}</label>
      ))}
    </fieldset>
  )
}

export function LawyerRow({ lawyer }: { lawyer: Lawyer }) {
  const t = useWords()
  return (
    <article className="py-5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-5 gap-y-1">
        <h3 className="heading"><Link to={`/lawyers/${lawyer.id}`} className="underline-offset-4 hover:underline">{lawyer.name}</Link></h3>
        {lawyer.fee !== null && <p><span className="font-semibold">{rupees(lawyer.fee)}</span> <span className="text-muted text-sm">per consultation</span></p>}
      </div>
      <p className="mt-0.5">{lawyer.areas.map((name) => t(area(name))).join(', ')}</p>
      <p className="text-muted mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <span className="flex items-center gap-1"><MapPin size={15} aria-hidden="true" />{lawyer.city}, {lawyer.state}</span>
        <span>{count(lawyer.years_experience, 'year')} of practice</span>
        <span>{count(lawyer.case_count, 'case')} listed</span>
        <span>{lawyer.languages.join(', ')}</span>
        {lawyer.online && <span className="flex items-center gap-1"><Video size={15} aria-hidden="true" />Online</span>}
        {!!lawyer.review_count && <span className="flex items-center gap-1"><Star size={15} aria-hidden="true" />{lawyer.rating} from {count(lawyer.review_count, 'review')}</span>}
      </p>
      {lawyer.reasons.length > 0 && <p className="mt-2 text-sm"><span className="bg-tape-soft text-tape rounded-[4px] px-1.5 py-0.5 [box-decoration-break:clone]">{lawyer.reasons.join(' · ')}</span></p>}
    </article>
  )
}

function CaseItem({ item }: { item: LawyerCase }) {
  const t = useWords()
  return (
    <li id={item.id} className="scroll-mt-6 py-4">
      <p className="flex flex-wrap items-baseline justify-between gap-x-4"><span className="font-serif text-[1.12rem]">{item.title}</span><span className="text-sm font-semibold first-letter:uppercase">{t(item.outcome)}</span></p>
      <p className="mt-1">{item.summary}</p>
      <p className="text-muted mt-1 text-sm">{item.year} · {item.court} · {t(area(item.area))} · {item.id}</p>
    </li>
  )
}

// The assistant

interface Turn { question: string; reply?: LawyerReply; problem?: string }

/** Kept until the tab closes, so that opening a profile does not lose the conversation. */
function useTurns() {
  const key = `lawyer-chat-${useUser().id}`
  const [turns, setTurns] = useState<Turn[]>(() => {
    try {
      return (JSON.parse(sessionStorage.getItem(key) ?? '[]') as Turn[]).filter((turn) => turn.reply)
    } catch {
      return []
    }
  })
  useEffect(() => {
    try {
      sessionStorage.setItem(key, JSON.stringify(turns.slice(-20)))
    } catch { /* the conversation still works without it */ }
  }, [key, turns])
  return [turns, setTurns] as const
}

export function LawyerChat() {
  useTitle('Find a lawyer')
  const t = useWords()
  const { options } = useSession()
  const [turns, setTurns] = useTurns()
  const [text, setText] = useState('')
  const [hiring, setHiring] = useState<Hiring>('client')
  const [busy, setBusy] = useState(false)
  const box = useRef<HTMLTextAreaElement>(null)
  const last = useRef<HTMLLIElement>(null)
  const navigate = useNavigate()
  const given = useLocation().state as { about?: { id: string; name: string }; problem?: { question: string; answer: string } } | null
  const about = given?.about
  useEffect(() => { if (about) setText(`${about.name}: `); box.current?.focus({ preventScroll: true }) }, [about])
  const opened = useRef(turns)
  useEffect(() => { if (turns !== opened.current) last.current?.scrollIntoView({ block: 'start' }) }, [turns])

  /** `answer` is what the document assistant said about the same problem. */
  const ask = async (question: string, answer = '') => {
    if (!question.trim() || busy) return
    const before = answer ? [] : turns.filter((turn) => turn.reply)
    // "The first one" means the last list, also after a question about one lawyer in it.
    const lists = before.map((turn) => turn.reply!.lawyers.map((one) => one.id))
    const list = lists.findLast((ids) => ids.length > 1) ?? []
    const shown = [...new Set([...list, ...lists.flat().reverse(), ...(about ? [about.id] : [])])].slice(0, 20)
    setTurns([...before, { question }])
    setText('')
    setBusy(true)
    try {
      const reply = await api<LawyerReply>('POST', '/lawyers/chat', {
        message: question.trim(), hiring, shown,
        history: answer ? [{ role: 'assistant', content: answer.slice(0, 1500) }] : before.slice(-5).flatMap((turn) => [{ role: 'user', content: turn.question }, { role: 'assistant', content: turn.reply!.text }]),
      })
      setTurns([...before, { question, reply }])
    } catch (error) {
      setTurns([...before, { question, problem: message(error) }])
    } finally {
      setBusy(false)
    }
  }
  // A problem brought over from an answer. Cleared from the address, so going back does not ask again.
  const brought = useRef(false)
  useEffect(() => {
    if (!given?.problem || brought.current) return
    brought.current = true
    const { question, answer } = given.problem
    navigate('/lawyers', { replace: true })
    void ask(`${t('Find a lawyer for this problem:')} ${question}`.slice(0, 4000), answer)
  })
  return (
    <>
      <Head />
      {turns.length === 0 ? (
        <section>
          <h2 className="heading">{t('What can I ask?')}</h2>
          <p className="text-muted mt-1 max-w-[62ch]">Describe a problem to get lawyers for it. Then ask about their practice, which cases they have handled, how those ended, or how two of them differ.</p>
          <ul className="mt-4 flex flex-col items-start gap-0.5">
            {['My landlord in Pune will not return my deposit', 'I lost money in a UPI fraud, I live in Surat', 'Which divorce lawyers in Delhi meet online?'].map(t).map((question) => (
              <li key={question}><button type="button" onClick={() => ask(question)} className="text-muted hover:text-brand flex items-start gap-2 rounded py-1 text-left font-serif text-[1.08rem]"><ArrowRight size={16} className="mt-1.5 shrink-0" aria-hidden="true" />{question}</button></li>
            ))}
          </ul>
        </section>
      ) : (
        <ol className="space-y-10">
          {turns.map((turn, index) => (
            <li key={index} ref={index === turns.length - 1 ? last : undefined} className="scroll-mt-6">
              <h2 className="font-serif text-[1.45rem] leading-snug [overflow-wrap:anywhere]">{turn.question}</h2>
              <div className="mt-3" aria-live="polite">
                {turn.problem && <Notice kind="error" title={t('This question was not answered')} action={<Button onClick={() => ask(turn.question)}>{t('Try again')}</Button>}>{turn.problem}</Notice>}
                {turn.reply ? <Reply reply={turn.reply} /> : !turn.problem && <p role="status" className="text-muted flex items-center gap-2"><Spinner />{t('Looking for a lawyer')}</p>}
              </div>
            </li>
          ))}
        </ol>
      )}
      <div className="bg-paper sticky bottom-0 z-10 mt-8 -mb-16 pt-3 pb-6">
        <form onSubmit={(event) => { event.preventDefault(); void ask(text) }} className="bg-surface border-line-strong focus-within:border-brand rounded-panel border transition-colors">
          <textarea ref={box} rows={2} value={text} maxLength={4000} aria-label="Your question about lawyers" placeholder={t('Describe your problem and city, or ask about a lawyer')}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void ask(text) } }}
            className="placeholder:text-muted block w-full resize-none bg-transparent px-4 pt-3 pb-1 font-serif text-[1.15rem] leading-relaxed outline-none" />
          <div className="flex items-center gap-1 p-2">
            <LanguageSwitch />
            {turns.length > 0 && <Button look="quiet" icon={RotateCcw} disabled={busy} onClick={() => setTurns([])}><span className="max-sm:sr-only">{t('Start again')}</span></Button>}
            <span className="flex-1" />
            {options?.voice && <Voice disabled={busy} onText={(heard) => { setText((old) => (old ? `${old} ${heard}` : heard)); box.current?.focus() }} />}
            <button type="submit" aria-label="Ask about lawyers" title="Ask" disabled={!text.trim() || busy} className="btn btn-primary btn-icon">{busy ? <Spinner /> : <ArrowUp size={19} aria-hidden="true" />}</button>
          </div>
        </form>
        <div className="mt-2.5"><HiringChoice value={hiring} onChange={setHiring} /></div>
      </div>
    </>
  )
}

function Reply({ reply }: { reply: LawyerReply }) {
  const numbers = new Map(reply.cases.map((item, index) => [item.id, index + 1]))
  const asked = reply.cases.length > 0
  return (
    <div className="max-w-[72ch] space-y-4">
      {reply.notice && <Notice kind="error">{reply.notice}</Notice>}
      <div className="prose whitespace-pre-line">
        {reply.text.replace(/\*\*|__/g, '').replace(/^\s*[*-] /gm, '• ').split(/\[(CASE-\d{4})\]/).map((part, index) =>
          index % 2 ? <a key={index} href={`#${part}`} className="cite" title={part} onClick={(event) => { event.preventDefault(); document.getElementById(part)?.scrollIntoView({ block: 'center' }) }}>{numbers.get(part)}</a> : part)}
      </div>
      {asked && (
        <section>
          <h3 className="text-sm font-semibold">The cases in this answer</h3>
          <ol className="divide-line border-line mt-1 divide-y border-y">{reply.cases.map((item) => <CaseItem key={item.id} item={item} />)}</ol>
        </section>
      )}
      {reply.lawyers.length > 0 && <div className="divide-line border-line divide-y border-y">{reply.lawyers.map((lawyer) => <LawyerRow key={lawyer.id} lawyer={lawyer} />)}</div>}
    </div>
  )
}

// The list

const NOTHING = { text: '', area: '', city: '', language: '', max_fee: '' }

export function LawyerBrowse() {
  useTitle('All lawyers')
  const t = useWords()
  const [choices, setChoices] = useState<{ areas: string[]; cities: string[]; languages: string[] } | null>(null)
  const [filters, setFilters] = useState(NOTHING)
  const [hiring, setHiring] = useState<Hiring>('client')
  const [found, setFound] = useState<{ total: number; lawyers: Lawyer[] } | null>(null)
  const [problem, setProblem] = useState('')
  const newest = useRef(0)
  const load = useCallback(async (offset: number) => {
    const turn = ++newest.current
    try {
      const query = new URLSearchParams({ ...filters, max_fee: filters.max_fee || '0', hiring, offset: String(offset) })
      const page = await api<{ total: number; lawyers: Lawyer[] }>('GET', `/lawyers?${query}`)
      if (turn !== newest.current) return // the filters changed while this was loading
      setFound((old) => ({ total: page.total, lawyers: offset ? [...old!.lawyers, ...page.lawyers] : page.lawyers }))
      setProblem('')
    } catch (error) {
      if (turn === newest.current) setProblem(message(error))
    }
  }, [filters, hiring])
  useEffect(() => {
    const timer = setTimeout(() => void load(0), 200)
    return () => clearTimeout(timer)
  }, [load])
  useEffect(() => void api<typeof choices>('GET', '/lawyers/options').then(setChoices, () => {}), [])
  const set = (name: keyof typeof NOTHING) => (event: { target: { value: string } }) => setFilters((old) => ({ ...old, [name]: event.target.value }))
  const pick = (name: 'area' | 'city' | 'language', label: string, all: string, values: string[] = [], show = (value: string) => value) => (
    <label className="min-w-0"><span className="mb-1.5 block text-sm font-semibold">{label}</span>
      <select className="field" value={filters[name]} onChange={set(name)}><option value="">{all}</option>{values.map((value) => <option key={value} value={value}>{show(value)}</option>)}</select>
    </label>
  )
  return (
    <>
      <Head />
      <HiringChoice value={hiring} onChange={setHiring} />
      <div className="mt-5 grid grid-cols-2 gap-4 lg:grid-cols-5 max-sm:grid-cols-1">
        {pick('area', 'Type of case', 'Any type', choices?.areas, (value) => t(area(value)))}
        {pick('city', 'City', 'Any city', choices?.cities)}
        {pick('language', 'Language', 'Any language', choices?.languages)}
        <label className="min-w-0"><span className="mb-1.5 block text-sm font-semibold">Highest fee</span><select className="field" value={filters.max_fee} onChange={set('max_fee')}><option value="">Any fee</option>{[500, 1000, 1500, 2000, 3000].map((fee) => <option key={fee} value={fee}>{rupees(fee)}</option>)}</select></label>
        <label className="min-w-0"><span className="mb-1.5 block text-sm font-semibold">Name</span><input type="search" className="field" value={filters.text} maxLength={100} onChange={set('text')} /></label>
      </div>
      <div className="mt-7" aria-live="polite">
        {problem && <Notice kind="error" action={<Button onClick={() => load(0)}>{t('Try again')}</Button>}>{problem}</Notice>}
        {found && <p className="text-muted text-sm">{count(found.total, 'lawyer')}{found.total > 0 && ', most experienced first'}</p>}
      </div>
      {!found ? !problem && <Lines /> : found.total === 0 ? (
        <div className="mt-3"><Empty title="No lawyer fits these filters" action={<Button onClick={() => setFilters(NOTHING)}>Clear filters</Button>}>Try another city, or a higher fee.</Empty></div>
      ) : (
        <>
          <div className="divide-line divide-y">{found.lawyers.map((lawyer) => <LawyerRow key={lawyer.id} lawyer={lawyer} />)}</div>
          {found.lawyers.length < found.total && <Button className="mt-4" onClick={() => load(found.lawyers.length)}>Show more</Button>}
        </>
      )}
    </>
  )
}

// One lawyer

export function LawyerPage() {
  const { id } = useParams()
  const t = useWords()
  const navigate = useNavigate()
  const [lawyer, setLawyer] = useState<LawyerProfile | null>(null)
  const [problem, setProblem] = useState('')
  const [asking, setAsking] = useState<Hiring | null>(null)
  useTitle(lawyer?.name ?? 'Lawyer')
  useEffect(() => void api<LawyerProfile>('GET', `/lawyers/${id}`).then(setLawyer, (error) => setProblem(message(error))), [id])
  if (problem) return <><h1 className="title mb-5">This lawyer could not be shown</h1><Notice kind="error" action={<Link to="/lawyers/browse" className="font-semibold underline underline-offset-4">See all lawyers</Link>}>{problem}</Notice></>
  if (!lawyer) return <Lines count={6} />
  const facts = [
    ['Place', `${lawyer.city}, ${lawyer.state}`],
    ['Practice', `${count(lawyer.years_experience, 'year')}`],
    ['Languages', lawyer.languages.join(', ')],
    ['Meets', lawyer.online ? 'In person or online' : 'In person'],
    ...(lawyer.fee !== null ? [['Consultation', rupees(lawyer.fee)]] : []),
    ...(lawyer.free_legal_aid ? [['Legal aid', 'Takes some free cases']] : []),
    ['Enrolment', lawyer.enrolment_number],
  ]
  return (
    <>
      <MadeUp />
      <h1 className="title mt-3 text-[2.3rem]! max-sm:text-[1.9rem]!">{lawyer.name}</h1>
      <p className="mt-1.5 text-[1.05rem]">{lawyer.areas.map((name) => t(area(name))).join(', ')}</p>
      <div className="mt-8 grid grid-cols-1 gap-x-14 gap-y-10 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <aside className="lg:order-2">
          <div className="flex flex-col gap-2.5">
            <Button look="primary" className="min-h-11" disabled={!lawyer.taking_clients} onClick={() => setAsking('client')}>{lawyer.taking_clients ? 'Ask for a consultation' : 'Not taking clients now'}</Button>
            {lawyer.open_to_law_firms && <Button className="min-h-11" onClick={() => setAsking('firm')}>Invite to your law firm</Button>}
            <Button look="quiet" onClick={() => navigate('/lawyers', { state: { about: { id: lawyer.id, name: lawyer.name } } })}>Ask the assistant about this lawyer</Button>
          </div>
          <dl className="divide-line border-line mt-6 divide-y border-y">
            {facts.map(([name, value]) => <div key={name} className="flex justify-between gap-4 py-2.5"><dt className="text-muted">{name}</dt><dd className="text-right">{value}</dd></div>)}
          </dl>
        </aside>
        <div>
          <section>
            <h2 className="heading">{t('Past cases')}</h2>
            <p className="text-muted mt-1">{count(lawyer.case_count, 'case')} listed: {Object.entries(lawyer.outcomes).map(([name, number]) => `${number} ${t(name)}`).join(', ')}. Past results do not promise a result in your case.</p>
            <ul className="divide-line border-line mt-3 divide-y border-y">{lawyer.cases.map((item) => <CaseItem key={item.id} item={item} />)}</ul>
          </section>
          {lawyer.rating !== null && (
            <section className="mt-10">
              <h2 className="heading">{t('Reviews')}</h2>
              {lawyer.reviews.length === 0 ? <p className="text-muted mt-1">There are no reviews yet.</p> : (
                <>
                  <p className="text-muted mt-1">{lawyer.rating} out of 5, from {count(lawyer.review_count!, 'review')}. Some of them:</p>
                  <ul className="divide-line border-line mt-3 divide-y border-y">
                    {lawyer.reviews.map((review) => <li key={review.text} className="py-3.5"><p className="font-serif text-[1.08rem]">{review.text}</p><p className="text-muted mt-0.5 text-sm">{review.stars} out of 5, {review.year}</p></li>)}
                  </ul>
                </>
              )}
            </section>
          )}
        </div>
      </div>
      {asking && <HireForm lawyer={lawyer} hiring={asking} onClose={() => setAsking(null)} />}
    </>
  )
}

function HireForm({ lawyer, hiring, onClose }: { lawyer: Lawyer; hiring: Hiring; onClose: () => void }) {
  const t = useWords()
  const notify = useNotify()
  const navigate = useNavigate()
  const [about, setAbout] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const send = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    try {
      await api('POST', `/lawyers/${lawyer.id}/requests`, { hiring, about })
      notify('Request saved')
      navigate('/lawyers/requests')
    } catch (error) {
      setProblem(message(error))
      setBusy(false)
    }
  }
  return (
    <Modal title={hiring === 'firm' ? `Invite ${lawyer.name}` : `Consult ${lawyer.name}`} onClose={onClose}>
      <form onSubmit={send}>
        <label><span className="mb-1.5 block text-sm font-semibold">{hiring === 'firm' ? 'The role, the city and the type of work' : 'What do you need help with?'}</span>
          <textarea className="field min-h-32" value={about} minLength={10} maxLength={2000} required autoFocus onChange={(event) => setAbout(event.target.value)} /></label>
        <div className="mt-3"><Warning>This lawyer is made up, so nobody will receive this. It is saved under My requests to show how hiring will work.</Warning></div>
        {problem && <div className="mt-4"><Notice kind="error">{problem}</Notice></div>}
        <div className="mt-6 flex justify-end gap-3"><Button onClick={onClose}>Cancel</Button><Button type="submit" look="primary" busy={busy} disabled={about.trim().length < 10}>{t('Send request')}</Button></div>
      </form>
    </Modal>
  )
}

export function LawyerRequests() {
  useTitle('My requests')
  const notify = useNotify()
  const [rows, setRows] = useState<HireRequest[] | null>(null)
  const [problem, setProblem] = useState('')
  useEffect(() => void api<HireRequest[]>('GET', '/lawyers/requests').then(setRows, (error) => setProblem(message(error))), [])
  const withdraw = async (id: string) => {
    try {
      await api('DELETE', `/lawyers/requests/${id}`)
      setRows((old) => old!.filter((row) => row.id !== id))
      notify('Request withdrawn')
    } catch (error) {
      notify(message(error), 'error')
    }
  }
  return (
    <>
      <Head />
      {problem ? <Notice kind="error">{problem}</Notice> : !rows ? <Lines /> : !rows.length ? (
        <Empty title="No requests yet" action={<Link to="/lawyers" className="btn btn-primary">Find a lawyer</Link>}>When you ask a lawyer for a consultation, or invite one to your law firm, it is kept here.</Empty>
      ) : (
        <ul className="divide-line border-line divide-y border-y">
          {rows.map((row) => (
            <li key={row.id} className="flex flex-wrap items-start justify-between gap-4 py-5">
              <div className="min-w-0 flex-1 basis-72">
                <p className="heading"><Link to={`/lawyers/${row.lawyer_id}`} className="underline-offset-4 hover:underline">{row.lawyer_name}</Link></p>
                <p className="text-muted text-sm">{row.hiring === 'firm' ? 'Invitation to your law firm' : 'Consultation'}, {row.city}, {when(row.created_at)}. Not sent, because this lawyer is made up.</p>
                <p className="mt-2 whitespace-pre-line [overflow-wrap:anywhere]">{row.about}</p>
              </div>
              <Button onClick={() => withdraw(row.id)}>Withdraw</Button>
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
