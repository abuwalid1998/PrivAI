import { createTheme } from '@mui/material/styles'

export const ink = {
  text: '#14252b', soft: '#50646b', line: '#d3dde0', paper: '#ffffff', ground: '#eef3f4',
  petrol: '#0b4a55', petrolSoft: '#dcebec', carbon: '#2f47b8', carbonSoft: '#e5e9fb',
  good: '#0aac23', warn: '#fbb315', serious: '#f18a59', bad: '#dc3c3d', series: '#257de0',
}
const family = '"IBM Plex Sans Arabic", system-ui, sans-serif'

export const theme = createTheme({
  palette: {
    primary: { main: ink.petrol }, secondary: { main: ink.carbon }, error: { main: '#b3261e' },
    text: { primary: ink.text, secondary: ink.soft }, background: { default: ink.ground, paper: ink.paper }, divider: ink.line,
  },
  shape: { borderRadius: 4 },
  typography: {
    fontFamily: family, fontSize: 14.5,
    h1: { fontSize: '1.875rem', fontWeight: 600, lineHeight: 1.2, letterSpacing: '-0.01em' },
    h2: { fontSize: '1.25rem', fontWeight: 600, lineHeight: 1.3 },
    h3: { fontSize: '1rem', fontWeight: 600, lineHeight: 1.4 },
    button: { textTransform: 'none', fontWeight: 600 },
  },
  components: {
    MuiButton: { defaultProps: { disableElevation: true } },
    MuiPaper: { defaultProps: { elevation: 0 } },
    MuiTableCell: { styleOverrides: { root: { borderColor: ink.line, padding: '8px 12px' }, head: { color: ink.soft, fontWeight: 500 } } },
    MuiCssBaseline: {
      styleOverrides: {
        body: { fontVariantNumeric: 'tabular-nums' },
        ':focus-visible': { outline: `2px solid ${ink.carbon}`, outlineOffset: 2 },
        '@media (prefers-reduced-motion: reduce)': { '*': { animation: 'none !important', transition: 'none !important' } },
      },
    },
  },
})
