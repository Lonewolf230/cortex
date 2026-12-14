import type { DocStatus, Step } from './types'

export const MODE_LABELS: Record<string, { label: string; hint: string }> = {
  safe: { label: 'Ask first', hint: 'Approve notes and web searches' },
  auto: { label: "Don't ask", hint: 'Runs everything on its own' },
  read_only: { label: 'Read only', hint: 'Cannot save notes' },
}

const TOOLS: Record<string, { now: string; past: string; skipped: string }> = {
  search_documents: { now: 'Searching your documents', past: 'searched your documents', skipped: 'did not search your documents' },
  web_search: { now: 'Searching the web', past: 'searched the web', skipped: 'did not search the web' },
  read_note: { now: 'Reading a note', past: 'read a note', skipped: 'did not read a note' },
  write_note: { now: 'Saving a note', past: 'saved a note', skipped: 'did not save the note' },
  list_notes: { now: 'Listing your notes', past: 'listed your notes', skipped: 'did not list your notes' },
}

export const toolNow = (name: string) => TOOLS[name]?.now ?? `Running ${name}`
export const toolPast = (name: string) => TOOLS[name]?.past ?? `ran ${name}`

/** What a finished step did, in the past tense: a declined call did not happen. */
export const toolDone = (step: Step) => (step.declined ? (TOOLS[step.name]?.skipped ?? `did not run ${step.name}`) : toolPast(step.name))

/** What the call was about: the query for a search, the note for a note tool. */
export function stepDetail(step: Step): string {
  const a = step.args
  return String(a.user_query ?? a.query ?? a.name ?? '')
}

export const STATUS_LABELS: Record<DocStatus, string> = {
  pending_upload: 'Waiting',
  uploaded: 'Waiting to process',
  processing: 'Processing',
  ready: 'Ready',
  failed: 'Failed',
}

export const isActive = (s: DocStatus) => s === 'pending_upload' || s === 'uploaded' || s === 'processing'

/** "documents/…" and "uploads/…" are storage paths; show the file name. Web results show their host. */
export function sourceLabel(source: string): string {
  if (/^https?:\/\//.test(source)) {
    try {
      return new URL(source).hostname.replace(/^www\./, '')
    } catch {
      return source
    }
  }
  return source.replace(/^uploads\//, '').replace(/^documents\/[^/]+\//, '')
}

export function formatSize(bytes: number | null): string {
  if (bytes == null) return ''
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}
