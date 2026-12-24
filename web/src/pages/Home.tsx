import { ArrowRight, Upload } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { when } from '../lib/format'
import { useWords } from '../lib/language'
import { roleInfo, TASKS } from '../lib/roles'
import { useUser, useWorkspace } from '../lib/store'
import { Composer } from '../ui/Composer'
import { DocIcon, Empty, Lines, Notice, useTitle } from '../ui/kit'
import { FilePicker, StatusText } from './Documents'

export function Home() {
  useTitle('Home')
  const user = useUser()
  const role = roleInfo(user.role)
  const t = useWords()
  const navigate = useNavigate()
  const { documents, conversations } = useWorkspace()
  const [chosen, setChosen] = useState<string[]>([])
  const [web, setWeb] = useState(false)
  const hour = new Date().getHours()
  const greeting = hour < 5 ? 'Good evening' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  const ask = (question: string) => navigate('/ask', { state: { question, documents: chosen, web, send: true } })
  const failed = documents?.filter((item) => item.status === 'failed') ?? []
  const ready = documents?.some((item) => item.status === 'ready')
  return (
    <>
      <h1 className="title text-[2.3rem]! max-sm:text-[1.9rem]!">{greeting}{user.name && `, ${user.name.split(' ')[0]}`}</h1>
      <p className="text-muted mt-1.5">
        Answers are written for: {role.label.toLowerCase()}. <Link to="/settings" className="text-brand font-semibold underline-offset-4 hover:underline">Change</Link>
      </p>

      {documents?.length === 0 ? (
        <div className="mt-8">
          <Empty title={t('Add your first document')} action={<FilePicker look="primary" />}>
            Start with a contract, a lease, a judgment or a photo of a page. Then ask about it, and every answer shows where it came from.
          </Empty>
        </div>
      ) : (
        <div className="mt-8">
          <Composer onSend={ask} chosen={chosen} onChoose={setChosen} web={web} onWeb={setWeb} placeholder={t('Ask about your documents or Indian law')} autoFocus />
          {ready && (
            <ul className="mt-3 flex flex-col items-start gap-0.5">
              {role.questions.map(t).map((question) => (
                <li key={question}>
                  <button type="button" onClick={() => ask(question)} className="text-muted hover:text-brand group flex items-start gap-2 rounded py-1 text-left font-serif text-[1.08rem]">
                    <ArrowRight size={16} className="mt-1.5 shrink-0" aria-hidden="true" />{question}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {failed.length > 0 && (
        <div className="mt-6">
          <Notice kind="warn" action={<Link to="/documents" className="font-semibold underline underline-offset-4">See why</Link>}>
            {failed.length === 1 ? `${failed[0]!.filename} could not be read.` : `${failed.length} documents could not be read.`}
          </Notice>
        </div>
      )}

      <div className="mt-12 grid gap-x-14 grid-cols-1 gap-y-11 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section>
          <div className="mb-2 flex min-h-10 items-center justify-between">
            <h2 className="heading">{t('Recent documents')}</h2>
            {!!documents?.length && <FilePicker look="quiet" icon={Upload} />}
          </div>
          {!documents ? <Lines /> : !documents.length ? <p className="text-muted">Documents you add appear here.</p> : (
            <ul className="divide-line border-line divide-y border-y">
              {documents.slice(0, 5).map((item) => (
                <li key={item.id}>
                  <Link to={`/documents/${item.id}`} className="hover:bg-sunken/70 flex items-center gap-3 px-2 py-3">
                    <DocIcon type={item.file_type} />
                    <span className="min-w-0 flex-1 truncate font-medium">{item.filename}</span>
                    {item.status === 'ready' ? <span className="text-muted text-sm">{when(item.created_at)}</span> : <StatusText document={item} />}
                  </Link>
                </li>
              ))}
            </ul>
          )}
          {(documents?.length ?? 0) > 5 && <Link to="/documents" className="text-brand mt-3 inline-block font-semibold underline-offset-4 hover:underline">All {documents!.length} documents</Link>}

          <h2 className="heading mt-11 mb-2">{t('Recent conversations')}</h2>
          {!conversations ? <Lines /> : !conversations.length ? <p className="text-muted">Questions you ask are kept here, with their sources.</p> : (
            <ul className="divide-line border-line divide-y border-y">
              {conversations.slice(0, 5).map((item) => (
                <li key={item.id}>
                  <Link to={`/ask/${item.id}`} className="hover:bg-sunken/70 flex items-baseline gap-4 px-2 py-3">
                    <span className="min-w-0 flex-1 truncate font-serif text-[1.08rem]">{item.title}</span>
                    <span className="text-muted text-sm">{when(item.updated_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section>
          <h2 className="heading mb-2 flex min-h-10 items-center">{t('Find a lawyer')}</h2>
          <Link to="/lawyers" className="hover:bg-sunken -mx-3 mb-8 block rounded-control px-3 py-3">
            <span className="text-brand flex items-center gap-2 font-semibold">{t('Lawyer assistant')}<ArrowRight size={16} aria-hidden="true" /></span>
            <span className="text-muted mt-0.5 block text-sm">Describe a problem to find lawyers for it, and ask about their practice and past cases.</span>
          </Link>
          <h2 className="heading mb-2 flex min-h-10 items-center">{t('Work on a document')}</h2>
          <ul className="space-y-1">
            {role.tasks.map((task) => (
              <li key={task}>
                <Link to={`/analyse/${task}`} className="hover:bg-sunken -mx-3 block rounded-control px-3 py-3">
                  <span className="text-brand flex items-center gap-2 font-semibold">{TASKS[task].label}<ArrowRight size={16} aria-hidden="true" /></span>
                  <span className="text-muted mt-0.5 block text-sm">{TASKS[task].detail}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  )
}
