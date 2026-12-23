import { useEffect, useRef, useState, type FormEvent } from 'react'
import { NavLink, useLocation, useParams } from 'react-router'
import { api, message } from '../lib/api'
import { roleInfo, TASKS, type Task } from '../lib/roles'
import { useUser, useWorkspace } from '../lib/store'
import type { Answer as AnswerData } from '../lib/types'
import { Answer } from '../ui/Answer'
import { Button, Empty, Lines, Notice, PageHead, Spinner, useTitle } from '../ui/kit'
import { SourcePanel } from '../ui/Source'
import { FilePicker } from './Documents'

const ACTION: Record<Task, string> = { summary: 'Summarise', review: 'Review contract', facts: 'Extract facts', compare: 'Compare' }

export function Analyse() {
  const { task: given } = useParams()
  const user = useUser()
  const first = roleInfo(user.role).tasks
  const order = [...first, ...(Object.keys(TASKS) as Task[]).filter((task) => !first.includes(task))]
  const task = given && given in TASKS ? (given as Task) : order[0]!
  useTitle(TASKS[task].label)
  const { documents } = useWorkspace()
  return (
    <>
      <PageHead title="Analyse">Run one task on a document. Every point links to its source.</PageHead>
      <nav aria-label="Tasks" className="border-line mb-8 flex gap-x-7 overflow-x-auto border-b">
        {order.map((item) => (
          <NavLink key={item} to={`/analyse/${item}`} replace aria-current={item === task ? 'page' : undefined}
            className={`-mb-px shrink-0 border-b-2 pt-1 pb-3 font-semibold ${item === task ? 'border-brand text-ink' : 'text-muted hover:text-ink border-transparent'}`}>
            {TASKS[item].label}
          </NavLink>
        ))}
      </nav>
      {!documents ? <Lines /> : documents.some((item) => item.status === 'ready')
        ? <TaskForm key={task} task={task} />
        : <Empty title="Add a document first" action={<FilePicker look="primary" />}>{documents.length ? 'None of your documents is ready yet.' : 'Then come back here to work on it.'}</Empty>}
    </>
  )
}

function TaskForm({ task }: { task: Task }) {
  const { documents } = useWorkspace()
  const ready = documents!.filter((item) => item.status === 'ready')
  const given = (useLocation().state as { document?: string } | null)?.document
  const start = ready.find((item) => item.id === given) ?? ready[0]!
  const [one, setOne] = useState(start.id)
  const [two, setTwo] = useState(ready.find((item) => item.id !== start.id)?.id ?? '')
  const [query, setQuery] = useState('Dates, parties and amounts')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [result, setResult] = useState<(AnswerData & { title: string }) | null>(null)
  const [marker, setMarker] = useState<string | null>(null)
  const output = useRef<HTMLElement>(null)
  useEffect(() => { if (result) output.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }) }, [result])
  const same = task === 'compare' && one === two
  const name = (id: string) => ready.find((item) => item.id === id)?.filename ?? ''

  const run = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setProblem('')
    setResult(null)
    setMarker(null)
    const calls: Record<Task, [string, object]> = {
      summary: ['/summaries', { document_id: one }],
      review: ['/contract-reviews', { document_id: one }],
      facts: ['/extractions', { document_id: one, query: query.trim() }],
      compare: ['/comparisons', { document_ids: [one, two] }],
    }
    try {
      const answer = await api<AnswerData>('POST', ...calls[task])
      setResult({ ...answer, title: task === 'compare' ? `${name(one)} and ${name(two)}` : name(one) })
    } catch (error) {
      setProblem(message(error))
    } finally {
      setBusy(false)
    }
  }
  const select = (label: string, value: string, change: (id: string) => void) => (
    <label className="block min-w-0 flex-1 basis-60">
      <span className="mb-1.5 block text-sm font-semibold">{label}</span>
      <select className="field truncate" value={value} onChange={(event) => change(event.target.value)}>
        {ready.map((item) => <option key={item.id} value={item.id}>{item.filename}</option>)}
      </select>
    </label>
  )
  if (task === 'compare' && ready.length < 2) return <Empty title="Comparing needs two documents" action={<FilePicker look="primary" />}>You have one that is ready. Add another to compare them.</Empty>
  return (
    <>
      <p className="text-muted mb-5">{TASKS[task].detail}.</p>
      <form onSubmit={run} className="flex flex-wrap items-end gap-4">
        {select(task === 'compare' ? 'First document' : 'Document', one, setOne)}
        {task === 'compare' && select('Second document', two, setTwo)}
        {task === 'facts' && (
          <label className="block min-w-0 flex-1 basis-60">
            <span className="mb-1.5 block text-sm font-semibold">What to extract</span>
            <input className="field" value={query} maxLength={4000} required onChange={(event) => setQuery(event.target.value)} />
          </label>
        )}
        <Button type="submit" look="primary" busy={busy} disabled={same || (task === 'facts' && !query.trim())} className="min-h-11">{ACTION[task]}</Button>
      </form>
      {same && <p className="text-danger mt-2 text-sm">Choose two different documents.</p>}
      <div aria-live="polite" className="mt-9">
        {busy && <p className="text-muted flex items-center gap-2.5"><Spinner />Reading the whole document. A long one can take a minute or more.</p>}
        {problem && <Notice kind="error" title="This did not finish">{problem}</Notice>}
      </div>
      {result && (
        <section ref={output} aria-label="Result" className="panel rise scroll-my-4 px-10 py-9 max-md:px-4 max-md:py-6">
          <h2 className="heading mb-5 [overflow-wrap:anywhere]">{result.title}</h2>
          <div className="max-w-[52rem]"><Answer answer={result} active={marker ?? undefined} onCite={(citation) => setMarker(citation.marker)} /></div>
        </section>
      )}
      {result && marker && <SourcePanel floating citations={result.citations} active={marker} onSelect={(citation) => setMarker(citation.marker)} onClose={() => setMarker(null)} />}
    </>
  )
}
