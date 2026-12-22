import { useEffect, useState, type FormEvent } from 'react'
import { api } from '../api'
import type { Config } from '../App'
import { Button, Notice, TextField } from '../components/kit'
import Lens from '../components/Lens'

export default function SignIn({ cfg, onDone }: { cfg: Config; onDone: () => void }) {
  const [f, setF] = useState({ institution: '', email: '', password: '' })
  const [error, setError] = useState(new URLSearchParams(location.search).get('login_error') ?? '')
  const [busy, setBusy] = useState(false)
  useEffect(() => { document.title = 'Sign in · PrivAI Guard'; if (location.search.includes('login_error')) history.replaceState(null, '', '/') }, [])
  const set = (k: string) => (v: string) => setF({ ...f, [k]: v })
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('')
    try { await api('/auth/login', { body: cfg.ask_institution ? f : { email: f.email, password: f.password } }); onDone() } catch (e) { setError((e as Error).message); setBusy(false) }
  }
  return <div className="sign">
    <div className="sign-show"><h1>Your AI reads the numbers, not the names</h1><div style={{ maxWidth: '36rem' }}><Lens /></div></div>
    <main className="sign-form"><form onSubmit={submit}>
      <div className="row"><img src="/icon.svg" width={40} height={40} alt="" /><h2 style={{ fontSize: '1.625rem' }}>Sign in</h2></div>
      {error && <Notice tone="bad">{error}</Notice>}
      {cfg.sso && <Button look="main-act" size="big" href="/api/v1/auth/oidc/login">Sign in with single sign-on</Button>}
      {cfg.password_login && <>
        {cfg.ask_institution && <TextField label="Institution code" value={f.institution} onChange={set('institution')} required autoComplete="organization" />}
        <TextField label="Email" type="email" value={f.email} onChange={set('email')} required autoComplete="username" />
        <TextField label="Password" type="password" value={f.password} onChange={set('password')} required autoComplete="current-password" />
        <Button type="submit" look={cfg.sso ? '' : 'main-act'} size="big" disabled={busy}>{busy ? 'Signing in' : 'Sign in'}</Button></>}
    </form></main>
  </div>
}
