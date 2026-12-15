import * as Dialog from '@radix-ui/react-dialog'
import { Check, Pencil, Trash2, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { deleteCard, deleteDeck, dueCards, editCard, listCards, listDecks, reviewCard } from '../lib/api'
import type { Card, Deck } from '../lib/types'
import { btn } from './ui'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')
const field = 'min-w-0 flex-1 rounded-md border border-rule bg-paper px-2 py-1.5 text-[13px]'
const SOON = 15 * 60 * 1000 // a card that comes back within this many ms goes to the back of today's queue

const RATINGS = [
  { rating: 1, label: 'Again' },
  { rating: 2, label: 'Hard' },
  { rating: 3, label: 'Good' },
  { rating: 4, label: 'Easy' },
]

function Review({ deck, onChange }: { deck: Deck; onChange: () => void }) {
  const [queue, setQueue] = useState<Card[] | null>(null)
  const [shown, setShown] = useState(false)
  const [reviewed, setReviewed] = useState(0)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    dueCards(deck.id)
      .then(setQueue)
      .catch((e) => setError(message(e)))
  }, [deck.id])

  async function rate(card: Card, rating: number) {
    setError(null)
    try {
      const next = await reviewCard(card.id, rating)
      // a card that is due again within minutes (an Again, a first Hard) comes back before the session ends
      const again = new Date(next.due).getTime() - Date.now() < SOON
      setQueue((q) => [...(q ?? []).slice(1), ...(again ? [next] : [])])
      setShown(false)
      setReviewed((n) => n + 1)
      onChange()
    } catch (e) {
      setError(message(e))
    }
  }

  if (error && !queue) return <p role="alert" className="text-[13px] text-danger">{error}</p>
  if (!queue) return null
  const card = queue[0]
  if (!card)
    return (
      <p className="py-8 text-center text-[15px]">
        {reviewed ? `Done for now. You reviewed ${reviewed} ${reviewed === 1 ? 'card' : 'cards'}.` : 'Nothing is due in this deck.'}
      </p>
    )

  return (
    <div className="flex flex-col gap-4">
      <p className="text-xs text-muted">{queue.length} left</p>
      {/* the text of a card can come from a document: it is shown as plain text, never as markup */}
      <div className="min-h-32 whitespace-pre-wrap rounded-md border border-rule bg-surface p-4 text-[15px]">{card.front}</div>
      {shown ? (
        <>
          <div className="whitespace-pre-wrap rounded-md border border-rule bg-accent-soft p-4 text-[15px]">
            {card.back}
            {card.source && <p className="mt-3 text-xs text-muted">Source: {card.source}</p>}
          </div>
          <div className="flex gap-2">
            {RATINGS.map((r) => (
              <button key={r.rating} className={r.rating === 3 ? btn.primary : btn.quiet} onClick={() => rate(card, r.rating)}>
                {r.label}
              </button>
            ))}
          </div>
        </>
      ) : (
        <button className={btn.primary} onClick={() => setShown(true)}>
          Show answer
        </button>
      )}
      {error && <p role="alert" className="text-[13px] text-danger">{error}</p>}
    </div>
  )
}

function Manage({ deck, onChange }: { deck: Deck; onChange: () => void }) {
  const [items, setItems] = useState<Card[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<{ id: string; front: string; back: string } | null>(null)

  useEffect(() => {
    listCards(deck.id)
      .then(setItems)
      .catch((e) => setError(message(e)))
      .finally(() => setLoaded(true))
  }, [deck.id])

  async function run(action: () => Promise<void>) {
    setError(null)
    try {
      await action()
      onChange()
    } catch (e) {
      setError(message(e))
    }
  }
  const save = () =>
    run(async () => {
      if (!editing) return
      const changed = await editCard(editing.id, editing.front, editing.back)
      setItems((xs) => xs.map((c) => (c.id === changed.id ? changed : c)))
      setEditing(null)
    })
  const remove = (id: string) =>
    run(async () => {
      await deleteCard(id)
      setItems((xs) => xs.filter((c) => c.id !== id))
    })

  return (
    <div className="flex flex-col gap-2">
      {error && <p role="alert" className="text-[13px] text-danger">{error}</p>}
      <ul>
        {items.map((c) => (
          <li key={c.id} className="border-b border-rule py-2">
            {editing?.id === c.id ? (
              <form
                className="flex flex-col gap-1.5"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (editing.front.trim() && editing.back.trim()) save()
                }}
              >
                <input className={field} autoFocus value={editing.front} maxLength={500} aria-label="Front" onChange={(e) => setEditing({ ...editing, front: e.target.value })} />
                <input className={field} value={editing.back} maxLength={1000} aria-label="Back" onChange={(e) => setEditing({ ...editing, back: e.target.value })} />
                <span className="flex gap-1.5">
                  <button aria-label="Save" className="rounded p-1 text-accent" disabled={!editing.front.trim() || !editing.back.trim()}>
                    <Check size={15} />
                  </button>
                  <button type="button" aria-label="Cancel" className="rounded p-1 text-muted" onClick={() => setEditing(null)}>
                    <X size={15} />
                  </button>
                </span>
              </form>
            ) : (
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-[13px] font-medium">{c.front}</p>
                  <p className="text-[13px]">{c.back}</p>
                  {c.source && <p className="text-xs text-muted">Source: {c.source}</p>}
                </div>
                <span className="flex shrink-0">
                  <button aria-label="Edit card" className="rounded p-1 text-muted hover:text-ink" onClick={() => setEditing({ id: c.id, front: c.front, back: c.back })}>
                    <Pencil size={14} />
                  </button>
                  <button aria-label="Delete card" className="rounded p-1 text-muted hover:text-danger" onClick={() => remove(c.id)}>
                    <Trash2 size={15} />
                  </button>
                </span>
              </div>
            )}
          </li>
        ))}
        {loaded && !items.length && <li className="py-2 text-[13px] text-muted">No cards left in this deck.</li>}
      </ul>
    </div>
  )
}

export function Cards() {
  const [decks, setDecks] = useState<Deck[]>([])
  const [loaded, setLoaded] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [open, setOpen] = useState<{ deck: Deck; mode: 'review' | 'manage' } | null>(null)
  const [confirm, setConfirm] = useState<string | null>(null)

  const load = () =>
    listDecks()
      .then(setDecks)
      .catch((e) => setError(message(e)))
      .finally(() => setLoaded(true))

  // the agent makes decks during chats, so the list is read again each time this tab opens
  useEffect(() => {
    load()
  }, [])

  async function remove(id: string) {
    setConfirm(null)
    setError(null)
    try {
      await deleteDeck(id)
      setDecks((xs) => xs.filter((d) => d.id !== id))
    } catch (e) {
      setError(message(e))
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 p-3">
      <p className="text-xs text-muted">Ask Cortex to make flashcards from your notes, then review them here.</p>
      {error && <p role="alert" className="text-[13px] text-danger">{error}</p>}
      <ul className="min-h-0 flex-1 overflow-y-auto">
        {decks.map((d) => (
          <li key={d.id} className="border-b border-rule py-2">
            <p className="truncate text-[13px] font-medium" title={d.title}>
              {d.title}
            </p>
            <p className="text-xs text-muted">
              {d.cards} {d.cards === 1 ? 'card' : 'cards'}, {d.due} due
            </p>
            {confirm === d.id ? (
              <div className="mt-1.5 flex items-center justify-between gap-2">
                <span className="text-[13px]">Delete this deck and its cards?</span>
                <span className="flex gap-1.5">
                  <button className={`${btn.quiet} text-danger`} onClick={() => remove(d.id)}>
                    Delete
                  </button>
                  <button className={btn.quiet} onClick={() => setConfirm(null)}>
                    Keep
                  </button>
                </span>
              </div>
            ) : (
              <div className="mt-1.5 flex gap-1.5">
                <button className={btn.primary} disabled={!d.due} onClick={() => setOpen({ deck: d, mode: 'review' })}>
                  Review
                </button>
                <button className={btn.quiet} onClick={() => setOpen({ deck: d, mode: 'manage' })}>
                  Cards
                </button>
                <button aria-label="Delete deck" className="rounded p-1 text-muted hover:text-danger" onClick={() => setConfirm(d.id)}>
                  <Trash2 size={15} />
                </button>
              </div>
            )}
          </li>
        ))}
        {loaded && !decks.length && <li className="py-2 text-[13px] text-muted">No decks yet.</li>}
      </ul>

      <Dialog.Root open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/30" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[85vh] w-[92%] max-w-[560px] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-md border border-rule bg-paper p-5">
            <div className="mb-4 flex items-start justify-between gap-3">
              <Dialog.Title className="font-serif text-xl font-medium">{open?.deck.title}</Dialog.Title>
              <Dialog.Close aria-label="Close" className="rounded p-1 text-muted hover:text-ink">
                <X size={16} />
              </Dialog.Close>
            </div>
            <Dialog.Description className="sr-only">{open?.mode === 'review' ? 'Review the cards that are due.' : 'Edit or delete the cards of this deck.'}</Dialog.Description>
            {open?.mode === 'review' && <Review deck={open.deck} onChange={load} />}
            {open?.mode === 'manage' && <Manage deck={open.deck} onChange={load} />}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  )
}
