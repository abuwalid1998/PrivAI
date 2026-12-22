import { Alert, Badge, Box, Button, CircularProgress, Drawer, IconButton, List, ListItemButton, ListItemText, Snackbar, Typography, useMediaQuery } from '@mui/material'
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api, type Me } from './api'
import { ink } from './theme'
import Admin from './pages/Admin'
import Approvals from './pages/Approvals'
import Audit from './pages/Audit'
import Dashboards from './pages/Dashboards'
import Policies from './pages/Policies'
import SignIn from './pages/SignIn'
import TaskPage from './pages/TaskPage'
import Tasks from './pages/Tasks'

type Ctx = { me: Me; can: (p: string) => boolean; say: (m: string) => void; refreshCount: () => void }
const AppCtx = createContext<Ctx>(null as any)
export const useApp = () => useContext(AppCtx)

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [note, setNote] = useState('')
  const [pending, setPending] = useState(0)
  const load = useCallback(() => api<Me>('/auth/me').then(setMe, () => setMe(null)), [])
  useEffect(() => { load(); const out = () => setMe(null); window.addEventListener('signed-out', out); return () => window.removeEventListener('signed-out', out) }, [load])
  const refreshCount = useCallback(() => { api<any[]>('/approvals').then(a => setPending(a.length), () => {}) }, [])
  useEffect(() => { if (me) { refreshCount(); const t = setInterval(refreshCount, 30000); return () => clearInterval(t) } }, [me, refreshCount])

  if (me === undefined) return <Box sx={{ display: 'grid', placeItems: 'center', height: '100vh' }}><CircularProgress aria-label="Loading" /></Box>
  if (me === null) return <SignIn onDone={load} />
  const can = (p: string) => me.permissions.includes(p)
  const nav = [
    can('task.read') && ['/', 'Reports'],
    ['/approvals', 'Approvals'],
    can('policy.read') && ['/policies', 'Policies'],
    can('dashboard.read') && ['/dashboards', 'Dashboards'],
    can('audit.read') && ['/audit', 'Audit trail'],
    can('admin') && ['/admin', 'Administration'],
  ].filter(Boolean) as [string, string][]
  return (
    <AppCtx.Provider value={{ me, can, say: setNote, refreshCount }}>
      <Shell nav={nav} me={me} pending={pending} onOut={() => api('/auth/logout', { method: 'POST' }).finally(() => setMe(null))}>
        <Routes>
          {can('task.read') && <Route path="/" element={<Tasks />} />}
          {can('task.read') && <Route path="/tasks/:id" element={<TaskPage />} />}
          <Route path="/approvals" element={<Approvals />} />
          {can('policy.read') && <Route path="/policies" element={<Policies />} />}
          {can('dashboard.read') && <Route path="/dashboards" element={<Dashboards />} />}
          {can('audit.read') && <Route path="/audit" element={<Audit />} />}
          {can('admin') && <Route path="/admin" element={<Admin />} />}
          <Route path="*" element={<Navigate to={nav[0][0]} replace />} />
        </Routes>
      </Shell>
      <Snackbar open={!!note} autoHideDuration={5000} onClose={() => setNote('')}><Alert severity="success" onClose={() => setNote('')}>{note}</Alert></Snackbar>
    </AppCtx.Provider>
  )
}

function Shell({ nav, me, pending, onOut, children }: { nav: [string, string][]; me: Me; pending: number; onOut: () => void; children: ReactNode }) {
  const wide = useMediaQuery('(min-width:900px)')
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => { setOpen(false); window.scrollTo(0, 0) }, [loc.pathname])
  const side = (
    <Box component="nav" aria-label="Main" sx={{ width: 224, height: '100%', bgcolor: ink.petrol, color: '#fff', display: 'flex', flexDirection: 'column', p: 2 }}>
      <Box sx={{ display: 'flex', gap: 1.25, alignItems: 'center', px: 1, mb: 3, mt: .5 }}>
        <img src="/icon.svg" width={28} height={28} alt="" style={{ outline: '1px solid #ffffff40', borderRadius: 5 }} />
        <Typography sx={{ fontWeight: 600, fontSize: '1.1rem' }}>PrivAI Guard</Typography>
      </Box>
      <List disablePadding sx={{ display: 'grid', gap: .25 }}>
        {nav.map(([to, label]) => (
          <ListItemButton key={to} component={NavLink} to={to} selected={to === '/' ? loc.pathname === '/' || loc.pathname.startsWith('/tasks') : loc.pathname.startsWith(to)}
            sx={{ borderRadius: 1, py: .75, '&.Mui-selected, &.Mui-selected:hover': { bgcolor: '#ffffff24' }, '&:hover': { bgcolor: '#ffffff14' }, '&:focus-visible': { outlineColor: '#fff' } }}>
            <ListItemText primary={label} slotProps={{ primary: { sx: { fontWeight: 500 } } }} />
            {to === '/approvals' && pending > 0 && <Badge badgeContent={pending} sx={{ mr: 1, '& .MuiBadge-badge': { bgcolor: ink.warn, color: '#14252b' } }} aria-label={`${pending} waiting`} />}
          </ListItemButton>
        ))}
      </List>
      <Box sx={{ mt: 'auto', px: 1, fontSize: '.85rem', lineHeight: 1.5 }}>
        <Box sx={{ fontWeight: 600 }}>{me.institution}</Box>
        <Box sx={{ color: '#cfe3e4', overflowWrap: 'anywhere' }}>{me.email}</Box>
        {me.department && <Box sx={{ color: '#cfe3e4' }}>{me.department}</Box>}
        <Button size="small" onClick={onOut} sx={{ color: '#fff', px: 0, mt: .5, minWidth: 0, textDecoration: 'underline' }}>Sign out</Button>
      </Box>
    </Box>
  )
  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      {wide ? <Box sx={{ position: 'sticky', top: 0, height: '100vh', flexShrink: 0 }}>{side}</Box> : <Drawer open={open} onClose={() => setOpen(false)}>{side}</Drawer>}
      <Box component="main" sx={{ flex: 1, minWidth: 0, p: { xs: 2, md: 4 }, maxWidth: 1240 }}>
        {!wide && <IconButton aria-label="Open menu" onClick={() => setOpen(true)} sx={{ mb: 1, ml: -1 }}>
          <svg width="22" height="22" stroke="currentColor" strokeWidth="2"><path d="M3 6h16M3 11h16M3 16h16" /></svg></IconButton>}
        {children}
      </Box>
    </Box>
  )
}
