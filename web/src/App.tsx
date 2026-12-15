import * as Dialog from '@radix-ui/react-dialog'
import { Menu } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Chat } from './components/Chat'
import { Login } from './components/Login'
import { Sidebar } from './components/Sidebar'
import { Select } from './components/ui'
import { getConfig, getMe, setSignedOutHandler, signOut } from './lib/api'
import { MODE_LABELS } from './lib/labels'
import type { Config, User } from './lib/types'
import { useChat } from './lib/useChat'

function Workspace({ config, user, onSignOut }: { config: Config; user: User; onSignOut: () => void }) {
  const [mode, setMode] = useState('safe')
  const [model, setModel] = useState(config.default_model)
  const [version, setVersion] = useState(0) // bumps when a conversation is saved, so the sidebar list reloads
  const [menu, setMenu] = useState(false)
  const chat = useChat(mode, model, () => setVersion((v) => v + 1))

  const open = (id: string) => {
    chat.open(id).catch(chat.reset) // a thread that no longer exists falls back to a new chat
    setMenu(false)
  }
  const sidebar = (
    <Sidebar
      config={config}
      threadId={chat.threadId}
      version={version}
      email={user.email}
      onOpen={open}
      onSignOut={onSignOut}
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
        <Chat turns={chat.turns} vault={config.vault_name} busy={chat.busy} onSend={chat.send} onResume={chat.resume} />
      </main>
    </div>
  )
}

export default function App() {
  const [config, setConfig] = useState<Config | null>(null)
  const [unreachable, setUnreachable] = useState(false)
  const [user, setUser] = useState<User | null | undefined>(undefined) // undefined: still finding out

  useEffect(() => {
    // the session can end under the page (expired, signed out elsewhere): go back to the sign-in screen
    setSignedOutHandler(() => setUser(null))
    getConfig()
      .then((c) => {
        setConfig(c)
        return getMe().then(setUser, () => setUser(null))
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
  if (!config || user === undefined) return null
  if (!user) return <Login canRegister={config.allow_registration} onSignedIn={setUser} />
  // keyed by the account: signing in as someone else starts with no chat, list or draft of the last one
  return (
    <Workspace
      key={user.id}
      config={config}
      user={user}
      onSignOut={() => {
        signOut().catch(() => {})
        setUser(null)
      }}
    />
  )
}
