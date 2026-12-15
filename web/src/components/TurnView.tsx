import clsx from 'clsx'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useState } from 'react'
import { getDownloadUrl } from '../lib/api'
import { stepDetail, toolDone, toolNow } from '../lib/labels'
import type { Approval, Source, Step, Turn } from '../lib/types'
import { btn } from './ui'

const quoted = (s: string) => `“${s}”`

function describe(a: Approval): { title: string; body?: string } {
  const name = String(a.args.name ?? '')
  if (a.action === 'write_note') {
    const verb = { create: 'Save a new note', append: 'Add to the note', replace: 'Replace the note' }[String(a.args.mode)] ?? 'Write the note'
    return { title: `${verb} ${quoted(name)}`, body: String(a.args.content ?? '') }
  }
  if (a.action === 'remember') return { title: a.args.replaces ? 'Change a memory' : 'Remember this', body: String(a.args.fact ?? '') }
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

const sourceKey = (s: Source) => (s.kind === 'upload' ? s.document_id : s.kind === 'web' ? s.url : s.path)

/** One entry per source across the steps of a turn; the pages of an upload add up. */
function merge(all: Source[]): Source[] {
  const merged = new Map<string, Source>()
  for (const s of all) {
    const seen = merged.get(sourceKey(s))
    merged.set(sourceKey(s), seen?.kind === 'upload' && s.kind === 'upload' ? { ...s, pages: [...new Set([...seen.pages, ...s.pages])].sort((a, b) => a - b) } : (seen ?? s))
  }
  return [...merged.values()]
}
const link = 'text-accent underline underline-offset-2'

function SourceLink({ source, vault }: { source: Source; vault: string }) {
  const [failed, setFailed] = useState(false)
  if (source.kind === 'web') {
    return (
      <a href={source.url} target="_blank" rel="noreferrer" className={link}>
        {new URL(source.url).hostname.replace(/^www\./, '')}
      </a>
    )
  }
  if (source.kind === 'note') {
    // the Obsidian app opens it, so this works only where Obsidian is installed; its path has no .md
    const href = `obsidian://open?vault=${encodeURIComponent(vault)}&file=${encodeURIComponent(source.path.replace(/\.md$/i, ''))}`
    return (
      <a href={href} className={link}>
        {source.label}
      </a>
    )
  }
  if (source.kind === 'file') return <span className="text-ink/80">{source.label}</span>
  const { document_id, pages } = source
  async function open(page?: number) {
    setFailed(false)
    // the tab opens now, inside the click, so a popup blocker allows it; the link arrives after
    const tab = window.open('about:blank', '_blank')
    try {
      const { url } = await getDownloadUrl(document_id)
      if (!tab) throw new Error('blocked')
      tab.opener = null
      tab.location.href = page ? `${url}#page=${page}` : url
    } catch {
      tab?.close()
      setFailed(true)
    }
  }
  return (
    <>
      <button type="button" onClick={() => open(pages[0])} className={link}>
        {source.label}
      </button>
      {pages.length > 0 && (
        <>
          , p.{' '}
          {pages.map((p, i) => (
            <span key={p}>
              {i > 0 && ', '}
              <button type="button" onClick={() => open(p)} className={link}>
                {p}
              </button>
            </span>
          ))}
        </>
      )}
      {failed && <span className="text-danger"> (could not open)</span>}
    </>
  )
}

export function TurnView({ turn, vault, busy, onResume }: { turn: Turn; vault: string; busy: boolean; onResume: (approve: boolean) => void }) {
  const sources = merge(turn.steps.flatMap((s) => s.sources ?? []))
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
            <span key={sourceKey(s)}>
              {i > 0 && ', '}
              <SourceLink source={s} vault={vault} />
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
