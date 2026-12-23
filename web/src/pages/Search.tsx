import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { api, ApiError, message } from '../lib/api'
import { count, pages } from '../lib/format'
import type { SearchResult } from '../lib/types'
import { Button, Notice, PageHead, useTitle } from '../ui/kit'
import { LegalText } from '../ui/Source'

const METHODS: Record<string, string> = {
  hybrid_rrf_rerank: 'Best match: meaning, words and reranking',
  hybrid_rrf: 'Meaning and words, by rank',
  hybrid_weighted: 'Meaning and words, by score',
  dense: 'Meaning only',
  bm25: 'Words only',
}
const TYPES: Record<string, string> = { pdf: 'PDF', docx: 'Word', text: 'Text', image: 'Image' }

export function SearchPage() {
  useTitle('Search')
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState('hybrid_rrf_rerank')
  const [types, setTypes] = useState<string[]>([])
  const [after, setAfter] = useState('')
  const [before, setBefore] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState('')
  const [unmatched, setUnmatched] = useState('')
  const [result, setResult] = useState<SearchResult | null>(null)
  const run = async (event: FormEvent) => {
    event.preventDefault()
    if (!query.trim()) return
    setBusy(true)
    setProblem('')
    setUnmatched('')
    try {
      setResult(await api<SearchResult>('POST', '/retrieval/diagnose', {
        query: query.trim(), mode, top_k: 10, file_types: types,
        ...(after && { uploaded_after: new Date(`${after}T00:00:00`).toISOString() }),
        ...(before && { uploaded_before: new Date(`${before}T23:59:59`).toISOString() }),
      }))
    } catch (error) {
      setResult(null)
      // No document fits the filters. That is an answer, not a failure.
      if (error instanceof ApiError && error.status === 404) setUnmatched(error.message)
      else setProblem(message(error))
    } finally {
      setBusy(false)
    }
  }
  const filters = types.length + Number(!!after) + Number(!!before) + Number(mode !== 'hybrid_rrf_rerank')
  return (
    <>
      <PageHead title="Search">Find passages across your documents. This shows the original text and does not write an answer.</PageHead>
      <form onSubmit={run}>
        <div className="flex gap-3">
          <input type="search" className="field" aria-label="Search for" placeholder="Such as: notice period for termination" value={query} maxLength={4000} autoFocus onChange={(event) => setQuery(event.target.value)} />
          <Button type="submit" look="primary" busy={busy} disabled={!query.trim()} className="min-h-11">Search</Button>
        </div>
        <details className="mt-3">
          <summary className="text-brand w-fit rounded text-sm font-semibold">Filters{filters > 0 && ` (${filters})`}</summary>
          <div className="mt-4 flex flex-wrap items-start gap-x-8 gap-y-5">
            <fieldset>
              <legend className="mb-1.5 text-sm font-semibold">File type</legend>
              <div className="flex min-h-11 flex-wrap items-center gap-x-5 gap-y-2">
                {Object.entries(TYPES).map(([type, label]) => (
                  <label key={type} className="flex items-center gap-2"><input type="checkbox" className="accent-brand size-4.5" checked={types.includes(type)} onChange={(event) => setTypes(event.target.checked ? [...types, type] : types.filter((item) => item !== type))} />{label}</label>
                ))}
              </div>
            </fieldset>
            <label><span className="mb-1.5 block text-sm font-semibold">Added from</span><input type="date" className="field" value={after} max={before || undefined} onChange={(event) => setAfter(event.target.value)} /></label>
            <label><span className="mb-1.5 block text-sm font-semibold">Added until</span><input type="date" className="field" value={before} min={after || undefined} onChange={(event) => setBefore(event.target.value)} /></label>
            <label><span className="mb-1.5 block text-sm font-semibold">How to match</span>
              <select className="field" value={mode} onChange={(event) => setMode(event.target.value)}>{Object.entries(METHODS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          </div>
        </details>
      </form>
      <div className="mt-8" aria-live="polite">
        {problem && <Notice kind="error">{problem}</Notice>}
        {unmatched && <p>{unmatched}</p>}
        {result && result.skipped.length > 0 && <Notice kind="warn">Part of the search was not available, so these results may be weaker ({result.skipped.join(', ')}).</Notice>}
        {result && (result.chunks.length ? <p className="text-muted text-sm">{count(result.chunks.length, 'passage')}, best match first</p> : <p>Nothing was found. Try other words, or fewer filters.</p>)}
      </div>
      {result && result.chunks.length > 0 && (
        <>
          <ol className="divide-line mt-2 divide-y">
            {result.chunks.map((chunk, index) => (
              <li key={index} className="py-6">
                <p className="mb-2 flex flex-wrap items-baseline gap-x-3">
                  <Link to={`/documents/${chunk.document_id}#page-${chunk.page_start}`} className="font-semibold underline-offset-4 [overflow-wrap:anywhere] hover:underline">{chunk.filename}</Link>
                  <span className="text-muted text-sm">{pages(chunk)}</span>
                </p>
                <div className="max-w-[72ch]"><LegalText text={chunk.text} /></div>
              </li>
            ))}
          </ol>
          <details className="border-line border-t pt-4">
            <summary className="text-brand w-fit rounded text-sm font-semibold">How these were found</summary>
            <div className="mt-3 overflow-x-auto" tabIndex={0} role="region" aria-label="Search stages">
              <table className="text-sm">
                <thead><tr className="border-line-strong border-b text-left"><th className="py-2 pr-6 font-semibold">Passage</th>{Object.keys(result.chunks[0]!.stages).map((stage) => <th key={stage} className="py-2 pr-6 font-semibold">{stage}</th>)}</tr></thead>
                <tbody>{result.chunks.map((chunk, index) => (
                  <tr key={index} className="border-line border-b"><td className="max-w-72 truncate py-2 pr-6">{chunk.filename}, {pages(chunk)}</td>{Object.keys(result.chunks[0]!.stages).map((stage) => <td key={stage} className="py-2 pr-6 tabular-nums">{chunk.stages[stage]?.toFixed(3) ?? '–'}</td>)}</tr>
                ))}</tbody>
              </table>
            </div>
            <p className="text-muted mt-3 text-sm">Time: {Object.entries(result.seconds).map(([stage, seconds]) => `${stage} ${Math.round(seconds * 1000)} ms`).join(', ')}</p>
          </details>
        </>
      )}
    </>
  )
}
