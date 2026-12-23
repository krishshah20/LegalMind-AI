import type { User } from './types'

const BASE = '/api/v1'

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code = '') {
    super(message)
  }
}

interface Session {
  access_token: string
  user: User
}

// Kept in memory only. The long-lived token is in a cookie that scripts cannot read.
let accessToken: string | null = null
let renewing: Promise<User> | null = null
let onLoggedOut: () => void = () => {}
export const whenLoggedOut = (callback: () => void) => void (onLoggedOut = callback)

async function send(method: string, path: string, body?: unknown, again = method === 'GET'): Promise<Response> {
  const headers: Record<string, string> = {}
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  try {
    return await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
  } catch {
    // Reading twice is harmless, so a dropped connection is tried once more.
    if (again) {
      await new Promise((done) => setTimeout(done, 400))
      return send(method, path, body, false)
    }
    throw new ApiError('The server cannot be reached. Check your connection and try again.', 0)
  }
}

async function check(response: Response): Promise<Response> {
  if (response.ok) return response
  const error = (await response.json().catch(() => null))?.error
  throw new ApiError(
    error?.message ?? 'The server gave an unexpected reply. Please try again.',
    response.status,
    error?.code,
  )
}

/** One renewal at a time, however many requests are waiting for it. */
export function resume(): Promise<User> {
  renewing ??= (async () => {
    try {
      accessToken = null
      const session: Session = await (await check(await send('POST', '/auth/browser/session'))).json()
      accessToken = session.access_token
      return session.user
    } finally {
      renewing = null
    }
  })()
  return renewing
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  let response = await send(method, path, body)
  if (response.status === 401 && accessToken) {
    try {
      await resume()
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) onLoggedOut()
      throw error
    }
    response = await send(method, path, body)
  }
  return check(response)
}

export async function api<T = void>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await request(method, path, body)
  return (response.status === 204 ? undefined : await response.json()) as T
}

export async function openSession(kind: 'login' | 'register', email: string, password: string): Promise<User> {
  accessToken = null
  const session = await api<Session>('POST', `/auth/browser/${kind}`, { email, password })
  accessToken = session.access_token
  return session.user
}

export async function closeSession(): Promise<void> {
  await api('POST', '/auth/browser/logout')
  accessToken = null
}

/** Sound that can be played while it is still arriving. */
export const soundOf = async (text: string) => (await request('POST', '/speech', { text })).body!.getReader()

export interface StreamEvent {
  type: string
  data: any
}

/** Server-Sent Events from a POST request, which the browser's EventSource cannot send. */
export async function* stream(path: string, body: unknown): AsyncGenerator<StreamEvent> {
  const response = await request('POST', path, body)
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let finished = false
  while (true) {
    const { value, done } = await reader.read().catch(() => ({ value: undefined, done: true }))
    if (done) break
    buffer += value
    const parts = buffer.split('\n\n')
    buffer = parts.pop()!
    for (const part of parts) {
      const type = /^event: (.*)$/m.exec(part)?.[1] ?? ''
      const data = JSON.parse(/^data: (.*)$/m.exec(part)?.[1] ?? 'null')
      if (type === 'error') throw new ApiError(data.error.message, 500, data.error.code)
      if (type === 'done') finished = true
      yield { type, data }
    }
  }
  if (!finished) {
    throw new ApiError('The connection was lost. The answer may still be saved in this conversation.', 0)
  }
}

export const message = (error: unknown) =>
  error instanceof Error ? error.message : 'Something went wrong. Please try again.'
