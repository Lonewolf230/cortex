import { Plus, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import clsx from 'clsx'
import { deleteDocument, listDocuments, uploadDocument } from '../lib/api'
import { STATUS_LABELS, formatSize, isActive } from '../lib/labels'
import type { Config, Doc } from '../lib/types'
import { btn } from './ui'

const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong.')

export function Documents({ config }: { config: Config }) {
  const [docs, setDocs] = useState<Doc[]>([])
  const [loaded, setLoaded] = useState(false)
  const [uploading, setUploading] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const [confirm, setConfirm] = useState<string | null>(null)
  const [over, setOver] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  const refresh = useCallback(
    () =>
      listDocuments()
        .then((p) => setDocs(p.items))
        .catch((e) => setError(message(e)))
        .finally(() => setLoaded(true)),
    [],
  )
  useEffect(() => {
    refresh()
  }, [refresh])

  // while any document is still being prepared, check on it every few seconds
  const waiting = docs.some((d) => isActive(d.status))
  useEffect(() => {
    if (!waiting) return
    const timer = setInterval(refresh, 3000)
    return () => clearInterval(timer)
  }, [waiting, refresh])

  const maxMb = Math.round(config.max_upload_bytes / 1024 / 1024)

  async function add(files: File[]) {
    setError(null)
    for (const file of files) {
      const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
      if (!config.allowed_file_types.includes(extension)) {
        setError(`${file.name} is not a supported file. Use ${config.allowed_file_types.join(', ')}.`)
        continue
      }
      if (file.size > config.max_upload_bytes) {
        setError(`${file.name} is over ${maxMb} MB.`)
        continue
      }
      setUploading((n) => n + 1)
      try {
        await uploadDocument(file)
      } catch (e) {
        setError(`${file.name}: ${message(e)}`)
      }
      setUploading((n) => n - 1)
      await refresh()
    }
  }

  async function remove(id: string) {
    setConfirm(null)
    try {
      await deleteDocument(id)
      setDocs((ds) => ds.filter((d) => d.id !== id))
    } catch (e) {
      setError(message(e))
    }
  }

  return (
    <div
      className={clsx('flex min-h-0 flex-1 flex-col gap-3 p-3', over && 'outline-1 outline-dashed -outline-offset-4 outline-accent')}
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        add([...e.dataTransfer.files])
      }}
    >
      <div>
        <button className={btn.quiet} onClick={() => input.current?.click()}>
          <Plus size={14} /> Add document
        </button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept={config.allowed_file_types.map((t) => `.${t}`).join(',')}
          onChange={(e) => {
            add([...(e.target.files ?? [])])
            e.target.value = ''
          }}
        />
        <p className="mt-2 text-xs text-muted">
          {config.allowed_file_types.join(', ')} up to {maxMb} MB. You can also drop files here.
        </p>
      </div>

      {error && (
        <p role="alert" className="text-[13px] text-danger">
          {error}
        </p>
      )}

      <ul className="min-h-0 flex-1 overflow-y-auto">
        {uploading > 0 && <li className="working py-2 text-[13px] text-muted">Uploading {uploading === 1 ? 'a file' : `${uploading} files`}</li>}
        {docs.map((d) => (
          <li key={d.id} className="group border-b border-rule py-2">
            {confirm === d.id ? (
              <div className="flex items-center justify-between gap-2">
                <span className="text-[13px]">Delete this document?</span>
                <span className="flex gap-1.5">
                  <button className={clsx(btn.quiet, 'text-danger')} onClick={() => remove(d.id)}>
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
                  <p className="truncate text-[13px] font-medium" title={d.filename}>
                    {d.filename}
                  </p>
                  <p className="text-xs text-muted">
                    {formatSize(d.size_bytes)}{' '}
                    <span className={clsx(d.status === 'ready' && 'text-accent', d.status === 'failed' && 'text-danger')}>{STATUS_LABELS[d.status]}</span>
                  </p>
                  {d.status === 'failed' && d.error && <p className="text-xs text-danger">{d.error}</p>}
                </div>
                <button
                  aria-label={`Delete ${d.filename}`}
                  className="rounded p-1 text-muted hover:text-danger"
                  onClick={() => setConfirm(d.id)}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            )}
          </li>
        ))}
        {loaded && !docs.length && !uploading && <li className="py-2 text-[13px] text-muted">No documents yet.</li>}
      </ul>
    </div>
  )
}
