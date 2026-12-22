import { Alert, Box, Button, TextField, Typography } from '@mui/material'
import { useEffect, useState, type FormEvent } from 'react'
import { api, useApi } from '../api'
import { Token } from '../components/ui'
import { ink } from '../theme'

export default function SignIn({ onDone }: { onDone: () => void }) {
  const { data: cfg, error: down } = useApi('/auth/config')
  const [f, setF] = useState({ institution: '', email: '', password: '' })
  const [error, setError] = useState(new URLSearchParams(location.search).get('login_error') ?? '')
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (location.search.includes('login_error')) history.replaceState(null, '', '/') }, [])
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value })
  const setup = cfg?.needs_setup
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError('')
    try {
      await api(setup ? '/auth/setup' : '/auth/login', { body: setup || cfg.ask_institution ? f : { email: f.email, password: f.password } })
      onDone()
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', gridTemplateColumns: { md: '1.1fr 1fr' } }}>
      <Box sx={{ bgcolor: ink.petrol, color: '#fff', p: { xs: 3, md: 7 }, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 4 }}>
        <Typography variant="h1" sx={{ fontSize: { xs: '1.75rem', md: '2.6rem' }, maxWidth: '15ch' }}>Your AI reads the numbers, not the names</Typography>
        <Box sx={{ display: { xs: 'none', md: 'block' }, bgcolor: '#fff', color: ink.text, p: 3, maxWidth: 480, lineHeight: 2.1, borderRadius: 1 }} aria-hidden>
          <Token>PERSON_7K2M9QXA</Token> holds account <Token>ACCOUNT_4F8TRW2N</Token> with a balance of 4,500. The balance rose by 12% in March, more than any other customer in Palestine.
        </Box>
        <Typography sx={{ maxWidth: '46ch', color: '#dcebec' }}>PrivAI Guard replaces identities with tokens before an AI model sees your data. Only authorised people can put them back.</Typography>
      </Box>
      <Box sx={{ display: 'grid', placeItems: 'center', p: 3, bgcolor: ink.paper }}>
        <Box component="form" onSubmit={submit} sx={{ width: '100%', maxWidth: 380, display: 'grid', gap: 2 }}>
          <Typography variant="h2" component="h2" sx={{ fontSize: '1.5rem' }}>{setup ? 'Set up PrivAI on this computer' : 'Sign in'}</Typography>
          {setup && <Typography color="text.secondary">Create the first account. It stays on this computer.</Typography>}
          {(error || down) && <Alert severity="error">{error || down}</Alert>}
          {cfg?.sso && <Button variant="contained" size="large" href="/api/v1/auth/oidc/login">Sign in with single sign-on</Button>}
          {(cfg?.password_login || setup) && <>
            {(setup || cfg.ask_institution) && <TextField label={setup ? 'Institution name' : 'Institution code'} value={f.institution} onChange={set('institution')} required autoComplete="organization" />}
            <TextField label="Email" type="email" value={f.email} onChange={set('email')} required autoComplete="username" />
            <TextField label="Password" type="password" value={f.password} onChange={set('password')} required autoComplete={setup ? 'new-password' : 'current-password'} helperText={setup ? 'At least 12 characters' : undefined} />
            <Button type="submit" variant={cfg?.sso ? 'outlined' : 'contained'} size="large" disabled={busy}>{setup ? 'Create account' : 'Sign in'}</Button>
          </>}
        </Box>
      </Box>
    </Box>
  )
}
