import * as Dialog from '@radix-ui/react-dialog'
import { Menu } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Chat } from './components/Chat'
import { Sidebar } from './components/Sidebar'
import { Select } from './components/ui'
import { getConfig } from './lib/api'
import { MODE_LABELS } from './lib/labels'
import type { Config } from './lib/types'
import { useChat } from './lib/useChat'

export default function App() {
  const [config, setConfig] = useState<Config | null>(null)
  const [unreachable, setUnreachable] = useState(false)
  const [mode, setMode] = useState('safe')
  const [model, setModel] = useState('')
  const [version, setVersion] = useState(0) // bumps when a conversation is saved, so the sidebar list reloads
  const [menu, setMenu] = useState(false)
  const chat = useChat(mode, model, () => setVersion((v) => v + 1))

  useEffect(() => {
    getConfig()
      .then((c) => {
        setConfig(c)
        setModel(c.default_model)
      })
      .catch(() => setUnreachable(true))
  }, [])

  if (unreachable)
    return (
      <main className="mx-auto max-w-[56ch] p-8">
        <h1 className="font-serif text-2xl font-medium">Can't reach the Cortex API</h1>
        <p className="mt-3 text-muted">
          Start it from the project folder with <code>uv run python -m cortex.api</code>, then reload this page.
        </p>
      </main>
    )
  if (!config) return null

  const open = (id: string) => {
    chat.open(id).catch(chat.reset) // a thread that no longer exists falls back to a new chat
    setMenu(false)
  }
  const sidebar = (
    <Sidebar
      config={config}
      threadId={chat.threadId}
      version={version}
      onOpen={open}
      onNew={() => {
        chat.reset()
        setMenu(false)
      }}
    />
  )

  return (
    <div className="flex h-full">
      <aside className="hidden w-72 shrink-0 border-r border-rule md:block">{sidebar}</aside>

      <Dialog.Root open={menu} onOpenChange={setMenu}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/30 md:hidden" />
          <Dialog.Content className="fixed inset-y-0 left-0 z-50 w-[85%] max-w-80 border-r border-rule bg-paper md:hidden">
            <Dialog.Title className="sr-only">Conversations and documents</Dialog.Title>
            <Dialog.Description className="sr-only">Open a conversation, start a new one, or manage your documents.</Dialog.Description>
            {sidebar}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <main className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center gap-2 border-b border-rule px-4">
          <button className="rounded p-1 md:hidden" aria-label="Open menu" onClick={() => setMenu(true)}>
            <Menu size={18} />
          </button>
          <div className="ml-auto flex gap-2">
            <Select
              label="Mode"
              value={mode}
              onChange={setMode}
              options={config.modes.map((m) => ({ value: m, label: MODE_LABELS[m]?.label ?? m, hint: MODE_LABELS[m]?.hint }))}
            />
            {config.models.length > 1 && (
              <Select label="Model" value={model} onChange={setModel} options={config.models.map((m) => ({ value: m, label: m }))} />
            )}
          </div>
        </header>
        <Chat turns={chat.turns} busy={chat.busy} onSend={chat.send} onResume={chat.resume} />
      </main>
    </div>
  )
}
