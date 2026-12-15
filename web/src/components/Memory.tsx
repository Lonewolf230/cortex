import { Check, Pencil, Plus, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { addMemory, deleteMemory, editMemory, listMemories } from '../lib/api'
import type { Memory as MemoryItem } from '../lib/types'
import { btn } from './ui'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')
const field = 'min-w-0 flex-1 rounded-md border border-rule bg-paper px-2 py-1.5 text-[13px]'

export function Memory({ limit }: { limit: number }) {
  const [items, setItems] = useState<MemoryItem[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null)
  const [confirm, setConfirm] = useState<number | null>(null)

  // the agent saves memories during chats, so the list is read again each time this tab opens
  useEffect(() => {
    listMemories()
      .then((p) => setItems(p.items))
      .catch((e) => setError(message(e)))
      .finally(() => setLoaded(true))
  }, [])

  async function run(action: () => Promise<void>) {
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(message(e))
    }
  }

  const add = () =>
    run(async () => {
      const created = await addMemory(draft)
      setItems((xs) => [...xs, created])
      setDraft('')
    })
  const save = () =>
    run(async () => {
      if (!editing) return
      const changed = await editMemory(editing.id, editing.text)
      setItems((xs) => xs.map((m) => (m.id === changed.id ? changed : m)))
      setEditing(null)
    })
  const remove = (id: number) =>
    run(async () => {
      setConfirm(null)
      await deleteMemory(id)
      setItems((xs) => xs.filter((m) => m.id !== id))
    })

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 p-3">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (draft.trim()) add()
        }}
      >
        <input className={field} value={draft} maxLength={300} onChange={(e) => setDraft(e.target.value)} placeholder="Something to remember" aria-label="New memory" />
        <button className={btn.quiet} disabled={!draft.trim() || items.length >= limit}>
          <Plus size={14} /> Add
        </button>
      </form>
      <p className="text-xs text-muted">
        What Cortex knows about you, used in every chat. {items.length} of {limit}.
      </p>

      {error && (
        <p role="alert" className="text-[13px] text-danger">
          {error}
        </p>
      )}

      <ul className="min-h-0 flex-1 overflow-y-auto">
        {items.map((m) => (
          <li key={m.id} className="border-b border-rule py-2">
            {editing?.id === m.id ? (
              <form
                className="flex items-center gap-1.5"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (editing.text.trim()) save()
                }}
              >
                <input className={field} autoFocus value={editing.text} maxLength={300} aria-label="Edit memory" onChange={(e) => setEditing({ id: m.id, text: e.target.value })} />
                <button aria-label="Save" className="rounded p-1 text-accent" disabled={!editing.text.trim()}>
                  <Check size={15} />
                </button>
                <button type="button" aria-label="Cancel" className="rounded p-1 text-muted" onClick={() => setEditing(null)}>
                  <X size={15} />
                </button>
              </form>
            ) : confirm === m.id ? (
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px]">Delete this memory?</span>
                <span className="flex gap-1.5">
                  <button className={`${btn.quiet} text-danger`} onClick={() => remove(m.id)}>
                    Delete
                  </button>
                  <button className={btn.quiet} onClick={() => setConfirm(null)}>
                    Keep
                  </button>
                </span>
              </div>
            ) : (
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-[13px]">{m.text}</p>
                  <p className="text-xs text-muted">{m.source === 'agent' ? 'Saved by Cortex' : 'Added by you'}</p>
                </div>
                <span className="flex shrink-0">
                  <button aria-label="Edit memory" className="rounded p-1 text-muted hover:text-ink" onClick={() => setEditing({ id: m.id, text: m.text })}>
                    <Pencil size={14} />
                  </button>
                  <button aria-label="Delete memory" className="rounded p-1 text-muted hover:text-danger" onClick={() => setConfirm(m.id)}>
                    <Trash2 size={15} />
                  </button>
                </span>
              </div>
            )}
          </li>
        ))}
        {loaded && !items.length && <li className="py-2 text-[13px] text-muted">Nothing yet. Ask Cortex to remember something, or add it here.</li>}
      </ul>
    </div>
  )
}
