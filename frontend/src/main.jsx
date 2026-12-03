import { StrictMode } from 'react'
import { LazyMotion } from 'motion/react'
import { createRoot } from 'react-dom/client'
import './index.css'
import "./sidebar-motion.css";
import "./panel-motion.css";
import App from './App.jsx'

// Motion's animation features load after first paint instead of with the main bundle.
// domMax (not domAnimation) because the sidebar's moving lens uses shared layout (layoutId).
const loadMotionFeatures = () => import('motion/react').then((mod) => mod.domMax)

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <LazyMotion features={loadMotionFeatures} strict>
      <App />
    </LazyMotion>
  </StrictMode>,
)
