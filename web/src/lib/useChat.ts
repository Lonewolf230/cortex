import { useCallback, useRef, useState } from 'react'
import { getPending, listMessages, stream } from './api'
import type { StreamEvent, Turn } from './types'

// the start of the message the server sends for a call the user declined or the mode blocked
const DENIED = /^(The user declined|This call was blocked)/

/** Folds one server event into the turn it belongs to. */
function apply(turn: Turn, { event, data }: StreamEvent): Turn {
  switch (event) {
    case 'thinking':
      return { ...turn, working: true }
    case 'status':
      return { ...turn, note: data.status === 'compacting' ? 'Summarizing earlier messages to make room' : undefined }
    case 'tool_call':
      return { ...turn, steps: [...turn.steps, { id: data.id, name: data.name, args: data.args, done: false }] }
    case 'tool_result':
      return {
        ...turn,
        steps: turn.steps.map((s) =>
          s.id === data.id
            ? { ...s, done: true, error: data.error, sources: data.sources, preview: data.preview, declined: DENIED.test(data.preview ?? '') }
            : s,
        ),
      }
    case 'answer':
      return { ...turn, answer: data.text, working: false }
    case 'interrupt':
      return { ...turn, approval: data, working: false }
    case 'error':
      return { ...turn, error: data.detail, working: false }
    default:
      return turn
  }
}

export function useChat(mode: string, model: string, onChanged: () => void) {
  const [threadId, setThreadId] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [busy, setBusy] = useState(false)
  const thread = useRef<string | null>(null)
  const latest = useRef<string | null>(null) // id of the turn the stream is writing to

  const setThread = (id: string | null) => {
    thread.current = id
    setThreadId(id)
  }
  const update = (id: string, fn: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.id === id ? fn(t) : t)))

  async function run(path: string, body: object, turnId: string) {
    setBusy(true)
    latest.current = turnId
    try {
      await stream(path, body, (e) => {
        if (e.event === 'start') setThread(e.data.thread_id)
        update(turnId, (t) => apply(t, e))
      })
    } catch (e) {
      update(turnId, (t) => ({ ...t, error: e instanceof Error ? e.message : 'Something went wrong.' }))
    } finally {
      update(turnId, (t) => ({ ...t, working: false, note: undefined }))
      setBusy(false)
      onChanged()
    }
  }

  const send = (question: string) => {
    const id = crypto.randomUUID()
    setTurns((ts) => [...ts, { id, question, steps: [], answer: '', working: true }])
    return run('/chat', { question, thread_id: thread.current ?? undefined, mode, model }, id)
  }

  const resume = (approve: boolean) => {
    const id = latest.current
    if (!id || !thread.current) return
    update(id, (t) => ({ ...t, approval: undefined, working: true }))
    return run('/resume', { thread_id: thread.current, approve, mode, model }, id)
  }

  const reset = () => {
    setThread(null)
    setTurns([])
  }

  /** Opens a saved conversation. The history keeps questions and answers only; the tool steps are not saved. */
  const open = useCallback(async (id: string) => {
    const first = await listMessages(id, 1)
    const page = first.pages > 1 ? await listMessages(id, first.pages) : first // shortcut: the newest 100 messages only
    const opened: Turn[] = []
    for (const m of page.items) {
      if (m.role === 'user') opened.push({ id: String(m.id), question: m.content, steps: [], answer: '', working: false })
      else if (opened.length) opened[opened.length - 1].answer = m.content
    }
    const { pending } = await getPending(id)
    if (pending) {
      if (!opened.length) opened.push({ id: 'pending', question: '', steps: [], answer: '', working: false })
      opened[opened.length - 1].approval = pending
      latest.current = opened[opened.length - 1].id
    }
    thread.current = id
    setThreadId(id)
    setTurns(opened)
  }, [])

  return { threadId, turns, busy, send, resume, reset, open }
}
