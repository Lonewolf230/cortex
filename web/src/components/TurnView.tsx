import clsx from 'clsx'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { sourceLabel, stepDetail, toolDone, toolNow } from '../lib/labels'
import type { Approval, Step, Turn } from '../lib/types'
import { btn } from './ui'

const quoted = (s: string) => `“${s}”`

function describe(a: Approval): { title: string; body?: string } {
  const name = String(a.args.name ?? '')
  if (a.action === 'write_note') {
    const verb = { create: 'Save a new note', append: 'Add to the note', replace: 'Replace the note' }[String(a.args.mode)] ?? 'Write the note'
    return { title: `${verb} ${quoted(name)}`, body: String(a.args.content ?? '') }
  }
  if (a.action === 'web_search') return { title: `Search the web for ${quoted(String(a.args.query ?? ''))}` }
  return { title: `Run ${a.action}`, body: JSON.stringify(a.args, null, 2) }
}

function ApprovalView({ approval, busy, onResume }: { approval: Approval; busy: boolean; onResume: (approve: boolean) => void }) {
  const { title, body } = describe(approval)
  return (
    <div role="group" aria-label="Approval needed" className="mt-5 max-w-[66ch] border-l-2 border-accent pl-4">
      <p className="font-medium">{title}</p>
      {body && <p className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap text-[13px] text-muted">{body}</p>}
      <div className="mt-3 flex gap-2">
        <button className={btn.primary} disabled={busy} onClick={() => onResume(true)}>
          Approve
        </button>
        <button className={btn.quiet} disabled={busy} onClick={() => onResume(false)}>
          Decline
        </button>
      </div>
    </div>
  )
}

function Steps({ steps, answered }: { steps: Step[]; answered: boolean }) {
  if (!steps.length) return null
  if (answered) {
    // once the answer is there the trail folds into one line
    const counts = new Map<string, number>()
    steps.forEach((s) => counts.set(toolDone(s), (counts.get(toolDone(s)) ?? 0) + 1))
    const text = [...counts].map(([did, n]) => (n > 1 ? `${did} ${n} times` : did)).join(', ')
    return (
      <details className="mt-2 max-w-[66ch] text-[13px] text-muted">
        <summary className="cursor-pointer select-none">{text.charAt(0).toUpperCase() + text.slice(1)}</summary>
        <StepList steps={steps} />
      </details>
    )
  }
  return <StepList steps={steps} />
}

function StepList({ steps }: { steps: Step[] }) {
  return (
    <ul className="mt-2 max-w-[66ch] space-y-1 text-[13px] text-muted">
      {steps.map((s) => (
        <li key={s.id} className={clsx('flex gap-2', !s.done && 'working')}>
          <span className="shrink-0">{s.done ? toolDone(s).replace(/^./, (c) => c.toUpperCase()) : toolNow(s.name)}</span>
          <span className="truncate text-ink/70">{stepDetail(s)}</span>
          {s.error && <span className="shrink-0 text-danger">did not finish</span>}
        </li>
      ))}
    </ul>
  )
}

export function TurnView({ turn, busy, onResume }: { turn: Turn; busy: boolean; onResume: (approve: boolean) => void }) {
  const sources = [...new Set(turn.steps.flatMap((s) => s.sources ?? []))]
  const idle = !turn.steps.some((s) => !s.done)
  return (
    <section className="border-b border-rule py-7 first:pt-1">
      {turn.question && <h2 className="max-w-[66ch] text-[15px] font-semibold">{turn.question}</h2>}
      <Steps steps={turn.steps} answered={!!turn.answer} />
      {turn.note && <p className="working mt-2 text-[13px] text-muted">{turn.note}</p>}
      {turn.working && idle && !turn.answer && !turn.note && <p className="working mt-2 text-[13px] text-muted">Thinking</p>}
      {turn.answer && (
        <div className="answer mt-3">
          <Markdown
            remarkPlugins={[remarkGfm]}
            components={{ a: (props) => <a {...props} target="_blank" rel="noreferrer" /> }}
          >
            {turn.answer}
          </Markdown>
        </div>
      )}
      {turn.answer && sources.length > 0 && (
        <p className="mt-3 max-w-[66ch] text-[13px] text-muted">
          From{' '}
          {sources.map((s, i) => (
            <span key={s}>
              {i > 0 && ', '}
              {/^https?:\/\//.test(s) ? (
                <a href={s} target="_blank" rel="noreferrer" className="text-accent underline underline-offset-2">
                  {sourceLabel(s)}
                </a>
              ) : (
                <span className="text-ink/80">{sourceLabel(s)}</span>
              )}
            </span>
          ))}
        </p>
      )}
      {turn.approval && <ApprovalView approval={turn.approval} busy={busy} onResume={onResume} />}
      {turn.error && (
        <p role="alert" className="mt-3 max-w-[66ch] text-danger">
          {turn.error}
        </p>
      )}
    </section>
  )
}
