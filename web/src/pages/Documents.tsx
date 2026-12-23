import { MessageSquareText, Trash2, Upload, type LucideIcon } from 'lucide-react'
import { useEffect, useMemo, useRef, useState, type DragEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, message } from '../lib/api'
import { count, fileSize, when } from '../lib/format'
import { roleInfo, TASKS } from '../lib/roles'
import { useSession, useUser, useWorkspace } from '../lib/store'
import type { Doc, Section } from '../lib/types'
import { Button, ConfirmDelete, DocIcon, Empty, IconButton, Lines, Notice, PageHead, Spinner, useNotify, useTitle, Warning } from '../ui/kit'
import { LegalText } from '../ui/Source'

const ACCEPT = '.pdf,.docx,.txt,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp'

export function FilePicker({ look = 'plain', icon = Upload }: { look?: 'primary' | 'plain' | 'quiet'; icon?: LucideIcon }) {
  const input = useRef<HTMLInputElement>(null)
  const { upload, uploading } = useWorkspace()
  return (
    <>
      <Button look={look} icon={icon} busy={uploading.length > 0} onClick={() => input.current!.click()}>Add documents</Button>
      <input ref={input} type="file" multiple accept={ACCEPT} hidden aria-label="Add documents"
        onChange={(event) => { void upload([...event.target.files!]); event.target.value = '' }} />
    </>
  )
}

export function StatusText({ document }: { document: Doc }) {
  if (document.status === 'processing') return <span className="text-muted inline-flex items-center gap-2 text-sm"><Spinner size={15} />Reading</span>
  if (document.status === 'failed') return <span className="text-danger text-sm font-semibold">Not readable</span>
  return <span className="text-sm">Ready</span>
}

const details = (item: Doc) =>
  [item.pages > 0 && count(item.pages, 'page'), fileSize(item.size), item.ocr_pages > 0 && `${item.ocr_pages === item.pages ? 'text' : `${item.ocr_pages} of the pages`} recognised from images`].filter(Boolean).join(' · ')

export function Documents() {
  useTitle('Documents')
  const { options } = useSession()
  const { documents, upload, uploading, removeDocument } = useWorkspace()
  const [filter, setFilter] = useState('')
  const [deleting, setDeleting] = useState<Doc | null>(null)
  const [over, setOver] = useState(false)
  const notify = useNotify()
  const shown = documents?.filter((item) => item.filename.toLowerCase().includes(filter.toLowerCase()))
  const drag = {
    onDragOver: (event: DragEvent) => { event.preventDefault(); setOver(true) },
    onDragLeave: (event: DragEvent) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false) },
    onDrop: (event: DragEvent) => { event.preventDefault(); setOver(false); void upload([...event.dataTransfer.files]) },
  }
  return (
    <div {...drag} className={over ? 'outline-brand rounded-panel outline-2 outline-offset-8 outline-dashed' : ''}>
      <PageHead title="Documents" action={<FilePicker look="primary" />}>
        PDF, Word, text or images, up to {options?.max_upload_mb} MB each. <span className="max-md:hidden">Drop files anywhere on this page.</span>
      </PageHead>
      {uploading.length > 0 && <p role="status" className="text-muted mb-4 flex items-center gap-2.5 text-sm"><Spinner size={16} /><span className="truncate">Uploading {uploading.join(', ')}</span></p>}
      {!documents ? <Lines count={5} /> : !documents.length ? (
        <Empty title="No documents yet">Add a contract, a lease, a judgment or a photo of a page. Scans are read with text recognition.</Empty>
      ) : (
        <>
          {documents.length > 6 && <input type="search" className="field mb-4 max-w-sm" aria-label="Filter by name" placeholder="Filter by name" value={filter} onChange={(event) => setFilter(event.target.value)} />}
          <table className="w-full table-fixed">
            <thead className="border-line-strong border-b text-left text-sm max-md:sr-only">
              <tr><th className="px-2 py-2 font-semibold">Name</th><th className="w-28 px-2 py-2 font-semibold">Status</th><th className="w-28 px-2 py-2 font-semibold">Added</th><th className="w-14"><span className="sr-only">Actions</span></th></tr>
            </thead>
            <tbody className="divide-line divide-y">
              {shown!.map((item) => (
                <tr key={item.id} className="hover:bg-sunken/60 max-md:relative max-md:flex max-md:flex-wrap max-md:items-center max-md:gap-x-3 max-md:py-2 max-md:pr-12">
                  <td className="px-2 py-3 max-md:w-full max-md:py-1">
                    <div className="flex items-start gap-3">
                      <span className="mt-0.5"><DocIcon type={item.file_type} /></span>
                      <div className="min-w-0">
                        <Link to={`/documents/${item.id}`} className="font-semibold underline-offset-4 [overflow-wrap:anywhere] hover:underline">{item.filename}</Link>
                        <p className="text-muted text-sm">{details(item)}</p>
                        {item.error && <p className="text-danger mt-1 text-sm">{item.error}</p>}
                        {item.warnings.map((text) => <Warning key={text}>{text}</Warning>)}
                      </div>
                    </div>
                  </td>
                  <td className="px-2 py-3 align-top max-md:py-0 max-md:pl-10"><StatusText document={item} /></td>
                  <td className="text-muted px-2 py-3 align-top text-sm max-md:p-0">{when(item.created_at)}</td>
                  <td className="py-1.5 text-right align-top max-md:absolute max-md:top-1 max-md:right-0"><IconButton label={`Delete ${item.filename}`} icon={Trash2} onClick={() => setDeleting(item)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          {!shown!.length && <p className="text-muted px-2 py-6">No document has “{filter}” in its name.</p>}
        </>
      )}
      {deleting && (
        <ConfirmDelete what={deleting.filename} detail="The document and its text will be removed. Answers you already have keep the passages they cite." onClose={() => setDeleting(null)}
          onConfirm={async () => { await removeDocument(deleting.id); notify(`${deleting.filename} deleted`) }} />
      )}
    </div>
  )
}

export function DocumentPage() {
  const { id = '' } = useParams()
  const user = useUser()
  const navigate = useNavigate()
  const notify = useNotify()
  const { documents, removeDocument } = useWorkspace()
  const [sections, setSections] = useState<Section[] | null>(null)
  const [problem, setProblem] = useState('')
  const [deleting, setDeleting] = useState(false)
  const item = documents?.find((row) => row.id === id)
  useTitle(item?.filename ?? 'Document')
  const ready = item?.status === 'ready'
  useEffect(() => {
    if (!ready) return
    let current = true
    api<Section[]>('GET', `/documents/${id}/sections`).then((rows) => current && setSections(rows), (error) => current && setProblem(message(error)))
    return () => void (current = false)
  }, [id, ready])
  useEffect(() => {
    const page = Number(/^#page-(\d+)$/.exec(location.hash)?.[1])
    // A section can span several pages, so this is the last one that starts on or before the page.
    const row = page && sections?.findLast((item) => item.page_start <= page)
    if (row) document.getElementById(`page-${row.page_start}`)?.scrollIntoView()
  }, [sections])
  const starts = useMemo(() => {
    const seen = new Set<number>()
    return sections?.map((row) => (seen.has(row.page_start) ? null : (seen.add(row.page_start), row.page_start)))
  }, [sections])
  if (!documents) return <Lines count={8} />
  if (!item) return <Empty title="This document was not found" action={<Link to="/documents" className="btn btn-plain">All documents</Link>}>It may have been deleted.</Empty>
  const numbers = starts?.filter((page) => page !== null) ?? []
  return (
    <>
      <p className="mb-3 text-sm"><Link to="/documents" className="text-brand font-semibold underline-offset-4 hover:underline">Documents</Link></p>
      <PageHead title={item.filename} action={<IconButton label="Delete document" icon={Trash2} onClick={() => setDeleting(true)} />}>{details(item)}, added {when(item.created_at)}</PageHead>
      {item.status === 'processing' && <Notice><span className="flex items-center gap-2.5"><Spinner size={16} />Reading the document. This page updates by itself.</span></Notice>}
      {item.status === 'failed' && <Notice kind="error" title="This document could not be read">{item.error}</Notice>}
      {ready && (
        <div className="grid grid-cols-1 items-start gap-x-12 gap-y-7 lg:grid-cols-[minmax(0,1fr)_14rem]">
          <aside className="space-y-6 lg:sticky lg:top-6 lg:order-2">
            <div className="flex flex-wrap gap-2 lg:flex-col">
              <Button look="primary" icon={MessageSquareText} onClick={() => navigate('/ask', { state: { documents: [id] } })}>Ask about this</Button>
              {roleInfo(user.role).tasks.map((task) => <Button key={task} onClick={() => navigate(`/analyse/${task}`, { state: { document: id } })}>{TASKS[task].label}</Button>)}
            </div>
            {numbers.length > 1 && (
              <nav aria-label="Pages">
                <h2 className="mb-2 text-sm font-semibold">Go to page</h2>
                <div className="flex max-h-60 flex-wrap gap-1 overflow-y-auto p-0.5">
                  {numbers.map((page) => <a key={page} href={`#page-${page}`} className="hover:bg-sunken text-brand flex h-8 min-w-8 items-center justify-center rounded-control px-1.5 text-sm font-semibold">{page}</a>)}
                </div>
              </nav>
            )}
          </aside>
          <section aria-label="Document text" className="panel min-w-0 px-10 py-9 max-md:px-5 max-md:py-6">
            {item.warnings.length > 0 && <div className="mb-6 space-y-1.5">{item.warnings.map((text) => <Warning key={text}>{text}</Warning>)}</div>}
            {problem ? <Notice kind="error">{problem}</Notice> : !sections ? <Lines count={10} /> : (
              <div className="max-w-[68ch] space-y-5">
                {sections.map((row, index) => (
                  <div key={index}>
                    {starts![index] !== null && <p id={`page-${row.page_start}`} className="text-muted border-line mb-3 scroll-mt-4 border-b pb-1 text-xs">{row.page_end > row.page_start ? `Pages ${row.page_start}–${row.page_end}` : `Page ${row.page_start}`}</p>}
                    <LegalText text={row.text} />
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
      {deleting && (
        <ConfirmDelete what={item.filename} detail="The document and its text will be removed. Answers you already have keep the passages they cite." onClose={() => setDeleting(false)}
          onConfirm={async () => { navigate('/documents', { replace: true }); await removeDocument(id); notify(`${item.filename} deleted`) }} />
      )}
    </>
  )
}
