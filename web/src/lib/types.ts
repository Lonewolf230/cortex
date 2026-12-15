export type Config = {
  modes: string[]
  models: string[]
  default_model: string
  allowed_file_types: string[]
  max_upload_bytes: number
  vault_name: string
  memory_limit: number
  allow_registration: boolean
}

export type User = { id: string; email: string }

export type Page<T> = { items: T[]; total: number; page: number; page_size: number; pages: number }

export type Conversation = { thread_id: string; title: string | null; created_at: string; updated_at: string }

export type SavedMessage = { id: number; role: 'user' | 'assistant'; content: string; created_at: string }

export type DocStatus = 'pending_upload' | 'uploaded' | 'processing' | 'ready' | 'failed'

export type Doc = {
  id: string
  filename: string
  size_bytes: number | null
  status: DocStatus
  error: string | null
  chunk_count: number | null
  created_at: string
}

export type Memory = { id: number; text: string; source: 'agent' | 'user'; created_at: string; updated_at: string }

export type Deck = { id: string; title: string; created_at: string; cards: number; due: number }

// One flashcard. `due` is when it next comes up for review.
export type Card = { id: string; deck_id: string; front: string; back: string; source: string; due: string; created_at: string }

export type Upload = { url: string; fields: Record<string, string> }

// A tool call the agent is waiting on a yes or no for.
export type Approval = { action: string; args: Record<string, unknown> }

// Where an answer came from: an uploaded file, a note in the vault, an older indexed file with nothing to open, or a web page.
export type Source =
  | { kind: 'upload'; label: string; document_id: string; pages: number[] }
  | { kind: 'note'; label: string; path: string }
  | { kind: 'file'; label: string; path: string }
  | { kind: 'web'; label: string; url: string }

// One tool call and, once it finishes, what came back.
export type Step = {
  id: string
  name: string
  args: Record<string, unknown>
  done: boolean
  error?: boolean
  declined?: boolean
  sources?: Source[]
  preview?: string
}

// One question and everything the agent did to answer it.
export type Turn = {
  id: string
  question: string
  steps: Step[]
  answer: string
  working: boolean
  note?: string
  approval?: Approval
  error?: string
}

export type StreamEvent = { event: string; data: any }
