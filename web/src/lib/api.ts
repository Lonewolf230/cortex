import type { Card, Config, Conversation, Deck, Doc, Memory, Page, SavedMessage, StreamEvent, Upload, User } from './types'

const BASE = '/api' // Vite forwards this to the FastAPI server (see vite.config.ts)

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function fail(r: Response): Promise<never> {
  const body = await r.json().catch(() => null)
  const detail = body?.detail
  // a string is the server's own message; a list is the form check (too short, wrong shape) and its first line reads fine
  throw new ApiError(r.status, typeof detail === 'string' ? detail : (detail?.[0]?.msg?.replace(/^Value error, /, '') ?? r.statusText))
}

// The server sets the sign-in cookies; the page never sees them. Every request to the API carries this marker, which the server
// asks of all writes: a page on another site cannot add it, so it cannot make your browser act as you.
const MARKER = { 'X-Requested-With': 'cortex' }
const SIGN_IN_CALLS = ['/auth/login', '/auth/register', '/auth/refresh', '/auth/logout'] // a 401 here is an answer, not an expired session

let onSignedOut: () => void = () => {}
/** Called when the session cannot be renewed: the app goes back to the sign-in screen. */
export const setSignedOutHandler = (fn: () => void) => (onSignedOut = fn)

let renewing: Promise<boolean> | null = null
/** Swaps the refresh cookie for a new pair. One call at a time: parallel requests that all got a 401 share it. */
function renewSession(): Promise<boolean> {
  renewing ??= (async () => {
    for (const wait of [0, 600]) {
      // the second try: another tab may have renewed a moment ago, and the cookie it got is shared with this tab
      if (wait) await new Promise((done) => setTimeout(done, wait))
      const r = await fetch(BASE + '/auth/refresh', { method: 'POST', headers: MARKER })
      if (r.ok) return true
      if (r.status !== 401) return false
    }
    return false
  })().finally(() => (renewing = null))
  return renewing
}

/** fetch for the API: adds the marker, and on a 401 renews the session once and tries again. */
async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const send = () => fetch(BASE + path, { ...init, headers: { ...MARKER, ...init.headers } })
  let r = await send()
  if (r.status === 401 && !SIGN_IN_CALLS.includes(path)) {
    if (await renewSession()) r = await send()
    if (r.status === 401) onSignedOut()
  }
  return r
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await request(path, init)
  if (!r.ok) return fail(r)
  return (r.status === 204 ? undefined : await r.json()) as T
}

export const getConfig = () => json<Config>('/config')

const credentials = (email: string, password: string) => ({
  method: 'POST',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify({ email, password }),
})
export const getMe = () => json<User>('/auth/me')
export const signIn = (email: string, password: string) => json<User>('/auth/login', credentials(email, password))
export const signUp = (email: string, password: string) => json<User>('/auth/register', credentials(email, password))
export const signOut = () => json<void>('/auth/logout', { method: 'POST' })

export const listConversations = (page: number) => json<Page<Conversation>>(`/conversations?page=${page}&page_size=30`)
export const listMessages = (threadId: string, page: number) =>
  json<Page<SavedMessage>>(`/conversations/${threadId}/messages?page=${page}&page_size=100`)
export const getPending = (threadId: string) =>
  json<{ pending: { action: string; args: Record<string, unknown> } | null }>(`/conversations/${threadId}/pending`)

export const listDocuments = () => json<Page<Doc>>('/documents?page=1&page_size=100') // shortcut: one page; add paging past 100 documents
/** A link that opens the file for a few minutes. Ask for it on click: it expires. */
export const getDownloadUrl = (id: string) => json<{ url: string }>(`/documents/${id}/download`)
export const deleteDocument = (id: string) => json<void>(`/documents/${id}`, { method: 'DELETE' })

export const listMemories = () => json<{ items: Memory[]; limit: number }>('/memories')
const memoryBody = (text: string) => ({ method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ text }) })
export const addMemory = (text: string) => json<Memory>('/memories', memoryBody(text))
export const editMemory = (id: number, text: string) => json<Memory>(`/memories/${id}`, { ...memoryBody(text), method: 'PATCH' })
export const deleteMemory = (id: number) => json<void>(`/memories/${id}`, { method: 'DELETE' })

export const listDecks = () => json<{ items: Deck[] }>('/decks').then((r) => r.items)
export const deleteDeck = (id: string) => json<void>(`/decks/${id}`, { method: 'DELETE' })
export const listCards = (deckId: string) => json<{ items: Card[] }>(`/decks/${deckId}/cards`).then((r) => r.items)
export const dueCards = (deckId: string) => json<{ items: Card[] }>(`/decks/${deckId}/review`).then((r) => r.items)
const post = (method: string, body: unknown) => ({ method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
/** rating: 1 Again, 2 Hard, 3 Good, 4 Easy. Returns the card with its new due date. */
export const reviewCard = (id: string, rating: number) => json<Card>(`/cards/${id}/review`, post('POST', { rating }))
export const editCard = (id: string, front: string, back: string) => json<Card>(`/cards/${id}`, post('PATCH', { front, back }))
export const deleteCard = (id: string) => json<void>(`/cards/${id}`, { method: 'DELETE' })

/** Two steps: ask the API for a presigned form, then send the file straight to S3. */
export async function uploadDocument(file: File): Promise<void> {
  const created = await json<{ document_id: string; upload: Upload }>('/documents', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ filename: file.name, size_bytes: file.size, content_type: file.type || 'application/octet-stream' }),
  })
  const form = new FormData()
  // the fields go in the order given and the file goes last: S3 ignores anything after the file
  Object.entries(created.upload.fields).forEach(([k, v]) => form.append(k, v))
  form.append('file', file)
  const r = await fetch(created.upload.url, { method: 'POST', body: form })
  if (!r.ok) throw new Error(`The upload to storage failed (${r.status}).`)
}

/** POSTs and reads the response as server-sent events, calling onEvent for each one. */
export async function stream(path: string, body: unknown, onEvent: (e: StreamEvent) => void): Promise<void> {
  const r = await request(path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) return fail(r)
  const reader = r.body!.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let end: number
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      const event = /^event: (.*)$/m.exec(block)?.[1]
      const data = /^data: (.*)$/m.exec(block)?.[1]
      if (event && data) onEvent({ event, data: JSON.parse(data) })
    }
  }
}
