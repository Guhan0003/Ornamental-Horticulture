/**
 * The brief "Signed in as …" line.
 *
 * Its own small store because whoever signs the customer in (the sheet, or the
 * /login page, which is gone the moment they are signed in) is not what shows
 * the line: AccountShell does, on every page, so it outlives both.
 */
import { useSyncExternalStore } from 'react'

/** Long enough to read, short enough not to linger. */
export const NOTICE_MS = 4000

let text = ''
let timer = null
const listeners = new Set()

function commit(next) {
  text = next
  listeners.forEach((listener) => listener())
}

export const subscribe = (listener) => {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export const getNotice = () => text

/** Show `message` for a few seconds. A newer one replaces it and restarts the clock. */
export function showNotice(message, ms = NOTICE_MS) {
  clearTimeout(timer)
  commit(String(message || ''))
  timer = setTimeout(() => {
    timer = null
    commit('')
  }, ms)
}

export function clearNotice() {
  clearTimeout(timer)
  timer = null
  commit('')
}

export const useNotice = () => useSyncExternalStore(subscribe, getNotice, getNotice)
