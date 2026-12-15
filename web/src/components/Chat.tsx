import { useEffect, useRef, useState } from 'react'
import type { Turn } from '../lib/types'
import { TurnView } from './TurnView'
import { btn } from './ui'

function Composer({ busy, onSend }: { busy: boolean; onSend: (text: string) => void }) {
  const [text, setText] = useState('')
  const box = useRef<HTMLTextAreaElement>(null)

  function grow() {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`
  }

  function submit() {
    const question = text.trim()
    if (!question || busy) return
    onSend(question)
    setText('')
    requestAnimationFrame(grow)
  }

  return (
    <form
      className="border-t border-rule px-4 py-3"
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="mx-auto flex max-w-[760px] items-end gap-2 rounded-md border border-rule bg-surface p-2 focus-within:border-accent">
        <textarea
          ref={box}
          rows={1}
          value={text}
          aria-label="Your question"
          placeholder="Ask a question"
          className="max-h-[200px] flex-1 resize-none bg-transparent px-1 py-1 text-[15px] outline-none placeholder:text-muted"
          onChange={(e) => {
            setText(e.target.value)
            grow()
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              submit()
            }
          }}
        />
        <button type="submit" className={btn.primary} disabled={busy || !text.trim()}>
          Send
        </button>
      </div>
    </form>
  )
}

export function Chat({
  turns,
  vault,
  busy,
  onSend,
  onResume,
}: {
  turns: Turn[]
  vault: string
  busy: boolean
  onSend: (text: string) => void
  onResume: (approve: boolean) => void
}) {
  const scroller = useRef<HTMLDivElement>(null)
  const pinned = useRef(true) // follow new text only while the reader is at the bottom

  useEffect(() => {
    const el = scroller.current
    if (el && pinned.current) el.scrollTop = el.scrollHeight
  }, [turns])

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div
        ref={scroller}
        className="min-h-0 flex-1 overflow-y-auto px-4"
        onScroll={(e) => {
          const el = e.currentTarget
          pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
        }}
      >
        <div className="mx-auto max-w-[760px] py-6">
          {turns.length === 0 ? (
            <div className="max-w-[56ch] pt-16">
              <h1 className="font-serif text-3xl font-medium">Ask about your notes</h1>
              <p className="mt-3 text-muted">
                Cortex searches your vault and the documents you add, and can look things up on the web. Add documents from the sidebar.
              </p>
            </div>
          ) : (
            turns.map((t) => <TurnView key={t.id} turn={t} vault={vault} busy={busy} onResume={onResume} />)
          )}
        </div>
      </div>
      <Composer busy={busy} onSend={onSend} />
    </div>
  )
}
