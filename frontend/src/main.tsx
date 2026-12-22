import '@fontsource-variable/handjet/wght.css'
import '@fontsource-variable/readex-pro/wght.css'
import './styles.css'
import { MotionConfig } from 'motion/react'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { applyTheme } from './theme'

applyTheme()
createRoot(document.getElementById('root')!).render(<StrictMode><MotionConfig reducedMotion="user"><BrowserRouter><App /></BrowserRouter></MotionConfig></StrictMode>)
