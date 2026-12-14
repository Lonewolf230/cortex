export type Config = {
  modes: string[]
  models: string[]
  default_model: string
  allowed_file_types: string[]
  max_upload_bytes: number
}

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

export type Upload = { url: string; fields: Record<string, string> }

// A tool call the agent is waiting on a yes or no for.
export type Approval = { action: string; args: Record<string, unknown> }

// One tool call and, once it finishes, what came back.
export type Step = {
  id: string
  name: string
  args: Record<string, unknown>
  done: boolean
  error?: boolean
  declined?: boolean
  sources?: string[]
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
