import { StrictMode } from 'react'
import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './styles/index.css'

const rootEl = document.getElementById('root')

// #root starts hidden. The built page has already put the shop's words in it,
// as plain HTML, for a crawler that will not run this script. root.render
// waits for a quiet moment before it touches the page, so taking the hide off
// first would let that plain page flash. Draw first, then show it.
const root = createRoot(rootEl)
flushSync(() => {
  root.render(
    <StrictMode>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </StrictMode>,
  )
})
rootEl.classList.remove('booting')
