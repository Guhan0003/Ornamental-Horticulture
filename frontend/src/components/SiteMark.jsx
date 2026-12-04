import { Link, useLocation } from 'react-router-dom'
import Leaf from './Leaf.jsx'

/**
 * The glass bar at the top of every public page. The mark on the left is the
 * way home. The account control is placed into the slot on the right.
 */
export default function SiteMark() {
  const { pathname } = useLocation()
  if (pathname.startsWith('/admin')) return null
  const home = pathname === '/'

  return (
    <header className="topbar">
      <Link to="/" className="site-mark" aria-label="StomatalWorld, home" aria-current={home ? 'page' : undefined}>
        <Leaf className="site-mark__leaf" />
        <span>StomatalWorld</span>
      </Link>
      <div id="topbar-account" className="topbar__account" />
    </header>
  )
}
