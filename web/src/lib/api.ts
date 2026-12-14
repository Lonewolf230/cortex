import type { Config, Conversation, Doc, Page, SavedMessage, StreamEvent, Upload } from './types'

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
  throw new ApiError(r.status, typeof detail === 'string' ? detail : r.statusText)
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(BASE + path, init)
  if (!r.ok) return fail(r)
  return (r.status === 204 ? undefined : await r.json()) as T
}

export const getConfig = () => json<Config>('/config')

export const listConversations = (page: number) => json<Page<Conversation>>(`/conversations?page=${page}&page_size=30`)
export const listMessages = (threadId: string, page: number) =>
  json<Page<SavedMessage>>(`/conversations/${threadId}/messages?page=${page}&page_size=100`)
export const getPending = (threadId: string) =>
  json<{ pending: { action: string; args: Record<string, unknown> } | null }>(`/conversations/${threadId}/pending`)

export const listDocuments = () => json<Page<Doc>>('/documents?page=1&page_size=100') // shortcut: one page; add paging past 100 documents
export const deleteDocument = (id: string) => json<void>(`/documents/${id}`, { method: 'DELETE' })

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
  const r = await fetch(BASE + path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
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
