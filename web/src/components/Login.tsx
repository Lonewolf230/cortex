import { useState } from 'react'
import { signIn, signUp } from '../lib/api'
import type { User } from '../lib/types'
import { btn } from './ui'

const field = 'mt-1 block h-10 w-full rounded-md border border-rule bg-surface px-3 text-[15px]'

export function Login({ canRegister, onSignedIn }: { canRegister: boolean; onSignedIn: (user: User) => void }) {
  const [creating, setCreating] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onSignedIn(await (creating ? signUp : signIn)(email, password))
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong.')
      setBusy(false)
    }
  }

  return (
    <main className="mx-auto flex min-h-full w-full max-w-[22rem] flex-col justify-center px-4 py-10">
      <h1 className="font-serif text-3xl font-semibold">Cortex</h1>
      <p className="mt-1 text-muted">{creating ? 'Create an account to start.' : 'Sign in to continue.'}</p>

      <form onSubmit={submit} className="mt-8 space-y-4">
        <label className="block text-[13px] font-medium">
          Email
          <input className={field} type="email" autoComplete="email" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="block text-[13px] font-medium">
          Password
          <input
            className={field}
            type="password"
            autoComplete={creating ? 'new-password' : 'current-password'}
            required
            minLength={creating ? 8 : undefined}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
          {creating && <span className="mt-1 block text-xs font-normal text-muted">At least 8 characters, with an uppercase letter and a special character after the first. It cannot start with a number.</span>}
        </label>
        {error && (
          <p role="alert" className="text-[13px] text-danger">
            {error}
          </p>
        )}
        <button className={`${btn.primary} h-10 w-full`} disabled={busy}>
          {creating ? 'Create account' : 'Sign in'}
        </button>
      </form>

      {canRegister && (
        <p className="mt-6 text-[13px] text-muted">
          {creating ? 'Already have an account? ' : 'New here? '}
          <button
            type="button"
            className="text-accent underline underline-offset-2"
            onClick={() => {
              setCreating(!creating)
              setError(null)
            }}
          >
            {creating ? 'Sign in' : 'Create an account'}
          </button>
        </p>
      )}
    </main>
  )
}
