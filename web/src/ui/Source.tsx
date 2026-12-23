import { ChevronLeft, ChevronRight, ExternalLink, X } from 'lucide-react'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Link } from 'react-router'
import { api, message } from '../lib/api'
import { pages } from '../lib/format'
import type { Citation, Section } from '../lib/types'
import { IconButton, Lines, Modal, Notice } from './kit'

function useMedia(query: string) {
  return useSyncExternalStore(
    (changed) => {
      const list = matchMedia(query)
      list.addEventListener('change', changed)
      return () => list.removeEventListener('change', changed)
    },
    () => matchMedia(query).matches,
  )
}

/** The cited passage, shown inside its document. Beside the answer when there is room. */
export function SourcePanel({ citations, active, onSelect, onClose, floating = false }: {
  citations: Citation[]
  active: string
  onSelect: (citation: Citation) => void
  onClose: () => void
  /** Always over the page, for pages without a column for it. */
  floating?: boolean
}) {
  const wide = useMedia('(min-width: 80rem)') && !floating
  const index = citations.findIndex((item) => item.marker === active)
  const citation = citations[index]
  if (!citation) return null
  const body = (
    <>
      <div className="border-line flex items-center gap-2 border-b pb-3">
        <div className="min-w-0 flex-1">
          <p className="font-semibold [overflow-wrap:anywhere]">{citation.filename}</p>
          <p className="text-muted text-sm">{citation.url ? new URL(citation.url).hostname : `Cited on ${pages(citation)}`}</p>
        </div>
        {citations.length > 1 && (
          <div className="flex items-center text-sm">
            <IconButton label="Previous source" icon={ChevronLeft} disabled={index === 0} onClick={() => onSelect(citations[index - 1]!)} />
            <span className="text-muted whitespace-nowrap">{index + 1} of {citations.length}</span>
            <IconButton label="Next source" icon={ChevronRight} disabled={index === citations.length - 1} onClick={() => onSelect(citations[index + 1]!)} />
          </div>
        )}
      </div>
      <Passage key={citation.document_id + citation.marker} citation={citation} />
    </>
  )
  if (!wide) return <Modal title={`Source ${active.slice(1)}`} onClose={onClose} side>{body}</Modal>
  return (
    <aside aria-label="Source" className="slide-in bg-surface border-line flex w-[27rem] shrink-0 flex-col border-l">
      <div className="flex items-center justify-between px-6 pt-4 pb-1">
        <h2 className="heading">Source {active.slice(1)}</h2>
        <IconButton label="Close source" icon={X} onClick={onClose} className="-mr-2" />
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-6 pb-8">{body}</div>
    </aside>
  )
}

function Passage({ citation }: { citation: Citation }) {
  const [sections, setSections] = useState<Section[] | null>(citation.url ? [] : null)
  const [problem, setProblem] = useState('')
  const mark = useRef<HTMLElement>(null)
  useEffect(() => {
    if (citation.url) return
    let current = true
    api<Section[]>('GET', `/documents/${citation.document_id}/sections`).then(
      (rows) => current && setSections(rows),
      (error) => {
        if (!current) return
        setProblem(error.status === 404 ? 'This document was deleted. The cited passage was kept with the answer.' : message(error))
        setSections([])
      },
    )
    return () => void (current = false)
  }, [citation])
  useEffect(() => { mark.current?.scrollIntoView({ block: 'center' }) }, [sections])

  if (!sections) return <div className="pt-5"><Lines count={6} /></div>
  // The cited text is a whole section or a part of one.
  const at = sections.findIndex((section) => section.text.includes(citation.text) || citation.text.includes(section.text))
  const shown = at < 0 ? [] : sections.slice(Math.max(0, at - 1), at + 2)
  return (
    <div className="space-y-5 pt-5">
      {problem && <Notice>{problem}</Notice>}
      {at < 0 ? <Marked text={citation.text} ref={mark} /> : shown.map((section, row) => (
        <div key={row}>
          <p className="text-muted mb-1.5 text-xs">{section.page_start === section.page_end ? 'Page' : 'Pages'} {pages(section).replace(/^pp?\. /, '')}</p>
          {section === sections[at] ? <Marked text={section.text} ref={mark} /> : <LegalText text={section.text} faded />}
        </div>
      ))}
      {citation.url ? (
        <a href={citation.url} target="_blank" rel="noopener noreferrer" className="btn btn-plain">Open the web page <ExternalLink size={16} aria-hidden="true" /></a>
      ) : !problem && (
        <Link to={`/documents/${citation.document_id}#page-${citation.page_start}`} className="btn btn-plain">Read the whole document</Link>
      )}
    </div>
  )
}

const Marked = ({ text, ref }: { text: string; ref: React.Ref<HTMLElement> }) => (
  <mark ref={ref} className="border-tape bg-tape-soft text-ink -ml-4 block rounded-r-control border-l-4 py-2 pr-3 pl-3"><LegalText text={text} /></mark>
)

export const LegalText = ({ text, faded = false }: { text: string; faded?: boolean }) => (
  <div className={`font-serif text-[1.03rem] leading-[1.6] whitespace-pre-line [overflow-wrap:anywhere] ${faded ? 'text-muted' : ''}`}>{text}</div>
)
