/**
 * The small hooks every account page shares: the window title, loading
 * something from the server, and a countdown.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { pageTitle } from '../../model/navigation.js'
import { secondsLeft } from '../../model/verify.js'

/**
 * Names the window after the page, and puts the old title back on leaving:
 * every page of this site is the same page to the browser (as InfoPage says).
 */
export function usePageTitle(title) {
  useEffect(() => {
    const previous = document.title
    document.title = pageTitle(title)
    return () => {
      document.title = previous
    }
  }, [title])
}

/**
 * Something the page reads from the server when it opens:
 * `{status: 'loading'|'ready'|'error', data, error, reload, setData}`.
 *
 * `reload()` shows the loading state again, for the "Try again" button.
 * `reload({quiet: true})` keeps what is on screen while it asks, for refreshing
 * after a change, so the page doesn't jump. `setData` replaces the data with
 * what a save answered, which saves asking again.
 *
 * An answer that arrives after a newer request, or after the page has gone, is
 * dropped, so a slow first load can never overwrite a quick second one.
 */
export function useResource(load) {
  const [state, setState] = useState({ status: 'loading', data: null, error: null })
  const loadRef = useRef(load)
  const latest = useRef(0)

  useEffect(() => {
    loadRef.current = load
  })

  const reload = useCallback(async ({ quiet = false } = {}) => {
    const ticket = ++latest.current
    if (!quiet) setState((current) => ({ ...current, status: 'loading', error: null }))
    try {
      const data = await loadRef.current()
      if (ticket === latest.current) setState({ status: 'ready', data, error: null })
    } catch (error) {
      if (ticket !== latest.current) return
      // A quiet refresh that fails leaves the page as it was; only a first load
      // (or a retry) has nothing better to show than the error.
      setState((current) =>
        quiet && current.status === 'ready' ? current : { status: 'error', data: null, error },
      )
    }
  }, [])

  useEffect(() => {
    // Quiet, because the state already says loading; nothing to show first.
    reload({ quiet: true })
    return () => {
      // Anything still on its way is for a page that is no longer here.
      latest.current += 1
    }
  }, [reload])

  const setData = useCallback((update) => {
    latest.current += 1
    setState((current) => ({
      status: 'ready',
      error: null,
      data: typeof update === 'function' ? update(current.data) : update,
    }))
  }, [])

  return { ...state, reload, setData }
}

/**
 * Seconds left until a moment, ticking once a second: `[left, start]`.
 * `start(seconds)` begins a new countdown; `start(null)` stops it.
 *
 * Counted from a deadline, not by subtracting one per tick, so a phone that
 * slept with the page open shows the right number when it wakes.
 */
export function useCountdown() {
  const [deadline, setDeadline] = useState(null)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (deadline === null) return
    const timer = setInterval(() => {
      const time = Date.now()
      setNow(time)
      if (time >= deadline) setDeadline(null)
    }, 1000)
    return () => clearInterval(timer)
  }, [deadline])

  const start = useCallback((seconds) => {
    const time = Date.now()
    setNow(time)
    setDeadline(seconds ? time + seconds * 1000 : null)
  }, [])

  return [deadline === null ? 0 : secondsLeft(deadline, now), start]
}
