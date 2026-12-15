import * as Tabs from '@radix-ui/react-tabs'
import { Plus } from 'lucide-react'
import { useEffect, useState } from 'react'
import clsx from 'clsx'
import { listConversations } from '../lib/api'
import type { Config, Conversation } from '../lib/types'
import { Cards } from './Cards'
import { Documents } from './Documents'
import { Memory } from './Memory'
import { btn } from './ui'

const tab =
  '-mb-px border-b-2 border-transparent px-2.5 pb-2 pt-1 text-[13px] text-muted data-[state=active]:border-accent data-[state=active]:text-ink'

function Chats({ threadId, version, onOpen }: { threadId: string | null; version: number; onOpen: (id: string) => void }) {
  const [items, setItems] = useState<Conversation[]>([])
  const [page, setPage] = useState(1)
  const [pages, setPages] = useState(1)
  const [loaded, setLoaded] = useState(false)

  // a new version means something was saved: start again from the newest page
  useEffect(() => {
    listConversations(1)
      .then((p) => {
        setItems(p.items)
        setPage(1)
        setPages(p.pages)
      })
      .catch(() => {})
      .finally(() => setLoaded(true))
  }, [version])

  async function more() {
    const next = await listConversations(page + 1)
    setItems((xs) => [...xs, ...next.items])
    setPage(page + 1)
    setPages(next.pages)
  }

  return (
    <ul className="min-h-0 flex-1 overflow-y-auto p-2">
      {items.map((c) => (
        <li key={c.thread_id}>
          <button
            onClick={() => onOpen(c.thread_id)}
            aria-current={c.thread_id === threadId}
            title={c.title ?? undefined}
            className={clsx(
              'block w-full truncate rounded-md px-2.5 py-1.5 text-left text-[13px] hover:bg-accent-soft',
              c.thread_id === threadId && 'bg-accent-soft font-medium',
            )}
          >
            {c.title || 'Untitled'}
          </button>
        </li>
      ))}
      {loaded && !items.length && <li className="px-2.5 py-1.5 text-[13px] text-muted">No conversations yet.</li>}
      {page < pages && (
        <li className="px-2.5 pt-2">
          <button className="text-[13px] text-accent underline underline-offset-2" onClick={more}>
            Show more
          </button>
        </li>
      )}
    </ul>
  )
}

export function Sidebar({
  config,
  threadId,
  version,
  email,
  onOpen,
  onNew,
  onSignOut,
}: {
  config: Config
  threadId: string | null
  version: number
  email: string
  onOpen: (id: string) => void
  onNew: () => void
  onSignOut: () => void
}) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between p-3">
        <span className="font-serif text-xl font-semibold">Cortex</span>
        <button className={btn.quiet} onClick={onNew}>
          <Plus size={14} /> New chat
        </button>
      </div>
      <Tabs.Root defaultValue="chats" className="flex min-h-0 flex-1 flex-col">
        <Tabs.List className="flex border-b border-rule px-2" aria-label="Sidebar">
          <Tabs.Trigger value="chats" className={tab}>
            Chats
          </Tabs.Trigger>
          <Tabs.Trigger value="documents" className={tab}>
            Documents
          </Tabs.Trigger>
          <Tabs.Trigger value="memory" className={tab}>
            Memory
          </Tabs.Trigger>
          <Tabs.Trigger value="cards" className={tab}>
            Cards
          </Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="chats" className="flex min-h-0 flex-1 flex-col">
          <Chats threadId={threadId} version={version} onOpen={onOpen} />
        </Tabs.Content>
        <Tabs.Content value="documents" className="flex min-h-0 flex-1 flex-col">
          <Documents config={config} />
        </Tabs.Content>
        <Tabs.Content value="memory" className="flex min-h-0 flex-1 flex-col">
          <Memory limit={config.memory_limit} />
        </Tabs.Content>
        <Tabs.Content value="cards" className="flex min-h-0 flex-1 flex-col">
          <Cards />
        </Tabs.Content>
      </Tabs.Root>
      <div className="flex items-center justify-between gap-2 border-t border-rule px-3 py-2">
        <span className="min-w-0 truncate text-[13px] text-muted" title={email}>
          {email}
        </span>
        <button className="shrink-0 text-[13px] text-accent underline underline-offset-2" onClick={onSignOut}>
          Sign out
        </button>
      </div>
    </div>
  )
}
