import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, closeSession, message, resume, ApiError, whenLoggedOut } from './api'
import type { Conversation, Doc, Options, User } from './types'

// Who is logged in

interface SessionState {
  user: User | null
  setUser: (user: User | null) => void
  options: Options | null
  logOut: () => Promise<void>
}
const SessionContext = createContext<SessionState>(null!)
export const useSession = () => use(SessionContext)
/** For pages that are only shown to a logged-in user. */
export const useUser = () => useSession().user!

export function SessionProvider({ children, loading, failed }: {
  children: ReactNode
  loading: ReactNode
  failed: (text: string, retry: () => void) => ReactNode
}) {
  const [user, setUser] = useState<User | null>()
  const [options, setOptions] = useState<Options | null>(null)
  const [problem, setProblem] = useState('')

  const start = useCallback(async () => {
    setProblem('')
    try {
      setOptions(await api<Options>('GET', '/auth/options'))
      setUser(await resume())
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) setUser(null)
      else setProblem(message(error))
    }
  }, [])
  useEffect(() => {
    whenLoggedOut(() => setUser(null))
    void start()
  }, [start])

  const logOut = useCallback(async () => {
    await closeSession()
    setUser(null)
  }, [])
  const value = useMemo(() => ({ user: user ?? null, setUser, options, logOut }), [user, options, logOut])
  if (problem) return failed(problem, start)
  if (user === undefined) return loading
  return <SessionContext value={value}>{children}</SessionContext>
}

// Documents and conversations, shared by every page

interface WorkspaceState {
  documents: Doc[] | null
  conversations: Conversation[] | null
  problem: string
  reload: () => Promise<void>
  loadConversations: () => Promise<void>
  upload: (files: Iterable<File>) => Promise<void>
  uploading: string[]
  removeDocument: (id: string) => Promise<void>
  removeConversation: (id: string) => Promise<void>
}
const WorkspaceContext = createContext<WorkspaceState>(null!)
export const useWorkspace = () => use(WorkspaceContext)

export function WorkspaceProvider({ children, notify }: {
  children: ReactNode
  notify: (text: string, kind?: 'error') => void
}) {
  const [documents, setDocuments] = useState<Doc[] | null>(null)
  const [conversations, setConversations] = useState<Conversation[] | null>(null)
  const [problem, setProblem] = useState('')
  const [uploading, setUploading] = useState<string[]>([])
  const waiting = useRef(new Set<string>())

  const loadDocuments = useCallback(async () => {
    const rows = await api<Doc[]>('GET', '/documents')
    for (const row of rows) {
      if (row.status === 'processing') waiting.current.add(row.id)
      else if (waiting.current.delete(row.id)) {
        if (row.status === 'ready') notify(`${row.filename} is ready`)
        else notify(`${row.filename} could not be read. ${row.error ?? ''}`, 'error')
      }
    }
    setDocuments(rows)
  }, [notify])
  const loadConversations = useCallback(async () => {
    setConversations(await api<Conversation[]>('GET', '/conversations'))
  }, [])
  const reload = useCallback(async () => {
    try {
      await Promise.all([loadDocuments(), loadConversations()])
      setProblem('')
    } catch (error) {
      setProblem(message(error))
    }
  }, [loadDocuments, loadConversations])
  useEffect(() => void reload(), [reload])

  const processing = documents?.some((row) => row.status === 'processing')
  useEffect(() => {
    if (!processing) return
    const timer = setInterval(() => void loadDocuments().catch(() => {}), 2500)
    return () => clearInterval(timer)
  }, [processing, loadDocuments])

  const upload = useCallback(async (files: Iterable<File>) => {
    for (const file of files) {
      setUploading((names) => [...names, file.name])
      try {
        const form = new FormData()
        form.append('file', file)
        const row = await api<Doc>('POST', '/documents', form)
        // Repeating an upload returns the document that is already there.
        if (row.status === 'ready') notify(`${row.filename} is already in your documents`)
        else waiting.current.add(row.id)
        await loadDocuments()
      } catch (error) {
        notify(`${file.name}: ${message(error)}`, 'error')
      } finally {
        setUploading((names) => names.filter((name) => name !== file.name))
      }
    }
  }, [loadDocuments, notify])

  const removeDocument = useCallback(async (id: string) => {
    await api('DELETE', `/documents/${id}`)
    waiting.current.delete(id)
    setDocuments((rows) => rows?.filter((row) => row.id !== id) ?? null)
  }, [])
  const removeConversation = useCallback(async (id: string) => {
    await api('DELETE', `/conversations/${id}`)
    setConversations((rows) => rows?.filter((row) => row.id !== id) ?? null)
  }, [])

  const value = useMemo(
    () => ({ documents, conversations, problem, reload, loadConversations, upload, uploading, removeDocument, removeConversation }),
    [documents, conversations, problem, reload, loadConversations, upload, uploading, removeDocument, removeConversation],
  )
  return <WorkspaceContext value={value}>{children}</WorkspaceContext>
}

// Appearance, kept on this device

export type Theme = 'light' | 'dark' | 'system'
const dark = matchMedia('(prefers-color-scheme: dark)')
export const getTheme = () => (localStorage.getItem('theme') as Theme | null) ?? 'light'
export function applyTheme(theme: Theme = getTheme()) {
  localStorage.setItem('theme', theme)
  document.documentElement.classList.toggle('dark', theme === 'dark' || (theme === 'system' && dark.matches))
}
dark.addEventListener('change', () => applyTheme())
