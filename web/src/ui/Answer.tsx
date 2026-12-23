import { Check, Copy, Globe, Square, Volume2 } from 'lucide-react'
import { memo, useEffect, useId, useMemo, useState, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { pages, spoken } from '../lib/format'
import { LANGUAGES, languageOf, readAloud, useWords } from '../lib/language'
import type { Answer as AnswerData, Citation } from '../lib/types'
import { Button, useNotify, Warning } from './kit'

const slug = (text: string) => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-')
const plain = (node: ReactNode): string =>
  typeof node === 'string' ? node : Array.isArray(node) ? node.map(plain).join('') : ''
/** The headings of a long answer, so a reader can jump between its parts. */
const outline = (content: string) =>
  [...content.matchAll(/^#{1,4}\s+(.+?)\s*#*$/gm)].map((match) => match[1]!.replace(/\*\*|\[S\d+\]|[*_`]/g, '').trim())

interface Props {
  answer: AnswerData
  active?: string
  onCite?: (citation: Citation) => void
}

export const AnswerText = memo(function AnswerText({ answer, active, onCite }: Props) {
  const scope = useId()
  const t = useWords()
  const components = useMemo<Components>(() => {
    const heading = ({ children }: { children?: ReactNode }) => <h3 id={scope + slug(plain(children).trim())}>{children}</h3>
    return {
      h1: heading, h2: heading, h3: heading, h4: heading,
      // An image address written by a model could carry document text to another server.
      img: ({ alt }) => <>{alt}</>,
      table: ({ children }) => (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table"><table>{children}</table></div>
      ),
      a: ({ href = '', children }) => {
        if (!href.startsWith('#source-')) {
          return /^https?:/.test(href)
            ? <a href={href} className="link" target="_blank" rel="noopener noreferrer">{children}</a>
            : <>{children}</>
        }
        const marker = href.slice(8)
        const citation = answer.citations.find((item) => item.marker === marker)
        const number = marker.slice(1)
        if (!citation || !onCite) return <span className="cite">{number}</span>
        const where = citation.url ? citation.filename : `${citation.filename}, ${pages(citation)}`
        return (
          <button type="button" className="cite" title={where} aria-label={`Source ${number}: ${where}`} aria-pressed={active === marker} onClick={() => onCite(citation)}>
            {number}
          </button>
        )
      },
    }
  }, [answer.citations, active, onCite, scope])
  const headings = useMemo(() => outline(answer.content), [answer.content])
  return (
    <>
      {headings.length > 2 && (
        <nav aria-label="Parts of this answer" className="no-print mb-5 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm">
          <span className="text-muted">{t('Jump to')}</span>
          {headings.map((text, index) => (
            <button key={index} type="button" className="text-brand py-1 text-left font-semibold underline-offset-4 hover:underline"
              onClick={() => document.getElementById(scope + slug(text))?.scrollIntoView({ behavior: 'smooth' })}>
              {text}
            </button>
          ))}
        </nav>
      )}
      <div className="prose">
        <Markdown remarkPlugins={[remarkGfm]} components={components}>
          {answer.content.replace(/\[(S\d+)\]/g, '[$1](#source-$1)')}
        </Markdown>
      </div>
    </>
  )
})

export function Answer({ answer, active, onCite }: Props) {
  const t = useWords()
  return (
    <div className="space-y-5">
      <AnswerText answer={answer} active={active} onCite={onCite} />
      {answer.citations.length > 0 && onCite && (
        <section aria-label="Sources">
          <h3 className="text-sm font-semibold">{t('Sources')}</h3>
          <ul className="mt-1.5 -ml-2">
            {answer.citations.map((citation) => (
              <li key={citation.marker}>
                <button type="button" aria-pressed={active === citation.marker} onClick={() => onCite(citation)}
                  className="hover:bg-sunken aria-pressed:bg-tape-soft flex w-full items-center gap-2.5 rounded-control px-2 py-1.5 text-left text-sm">
                  <span className="cite m-0! text-[0.72rem]!">{citation.marker.slice(1)}</span>
                  {citation.url && <Globe size={15} className="text-muted shrink-0" aria-label="Web page" />}
                  <span className="truncate">{citation.filename}</span>
                  {!citation.url && <span className="text-muted shrink-0">{pages(citation)}</span>}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {answer.notes.length > 0 && <div className="space-y-1.5">{answer.notes.map((note) => <Warning key={note}>{note}</Warning>)}</div>}
      <Actions content={answer.content} />
    </div>
  )
}

function Actions({ content }: { content: string }) {
  const t = useWords()
  const notify = useNotify()
  const [copied, setCopied] = useState(false)
  const [speaking, setSpeaking] = useState(false)
  useEffect(() => () => { if (speaking) speechSynthesis.cancel() }, [speaking])
  const copy = async () => {
    await navigator.clipboard.writeText(content)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  const speak = async () => {
    speechSynthesis.cancel()
    if (speaking) return setSpeaking(false)
    setSpeaking(true)
    if (await readAloud(spoken(content), () => setSpeaking(false))) return
    setSpeaking(false)
    notify(`This device has no ${LANGUAGES[languageOf(content)]} voice. Add one in its speech settings, or try Edge or an Android phone.`, 'error')
  }
  return (
    <div className="no-print -ml-3 flex">
      <Button look="quiet" icon={copied ? Check : Copy} onClick={copy}>{t(copied ? 'Copied' : 'Copy')}</Button>
      {'speechSynthesis' in window && (
        <Button look="quiet" icon={speaking ? Square : Volume2} onClick={speak}>{t(speaking ? 'Stop reading' : 'Read aloud')}</Button>
      )}
    </div>
  )
}
