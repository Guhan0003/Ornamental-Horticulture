/**
 * One list with two homes: the phone for a guest, the server for a signed-in
 * customer. The cart and the saved plants are both built on this.
 *
 *   guest          The list lives in localStorage (a "box", see storage.js).
 *                  Changes are made at once and written back.
 *
 *   signed in      The server's copy is the truth. Each change is shown at once
 *                  (optimistically), sent, and replaced by the server's answer.
 *                  If the server refuses or cannot be reached, only that change
 *                  is taken back and the customer is told in plain words.
 *
 *   signing in     Whatever the guest had on the phone is sent to the server's
 *                  merge endpoint, once, and the phone forgets it only after the
 *                  server has confirmed it.
 *
 *   signing out    The view goes back to the phone's list, which is empty after a
 *                  merge. The server's copy is never written to the phone.
 *
 * Merging exactly once. The cart's merge adds quantities, so sending the same
 * list twice would double it. Three guards stop that:
 *
 *  1. A merge starts only when the session *becomes* signed in for a customer
 *     (a token renewal, which re-announces the same customer, starts nothing),
 *     and a merge already running is shared rather than started again.
 *  2. The merge runs inside a Web Lock named for the list, and reads the phone's
 *     list *inside* the lock. Two tabs signing in at once take turns: the second
 *     finds the list already emptied by the first and only reads the server.
 *  3. The phone's list is emptied only after the server answers, so a failure
 *     loses nothing; the next change, or opening the cart, tries again.
 *
 * Where a browser has no Web Locks (Safari before 15.4), guard 2 is missing, and
 * two tabs signing in in the same instant could both merge. Quantities stay
 * within the cart's limits even then.
 *
 * Changes on the server are sent one at a time, in the order they were made, so
 * the last answer is always the latest state.
 *
 * Nothing here knows about React or the DOM; `index.js` wires it to the page.
 */

// Shared by every store, so the newest message on the page is the one with the highest id.
let ids = 0

/** Runs tasks one at a time, in order. A failing task does not stop the next. */
export function createQueue() {
  let tail = Promise.resolve()
  return (task) => {
    const run = tail.then(task)
    tail = run.catch(() => {})
    return run
  }
}

/** Run `task` holding the named Web Lock, where the browser has them. */
export const withLock = (locks, name, task) => (locks ? locks.request(name, task) : task())

/** The words for a failed request: the server's own sentence, or a fallback. */
export const reason = (error, fallback = 'Something went wrong. Please try again.') =>
  (error && typeof error.message === 'string' && error.message) || fallback

/**
 * @param {object} options
 * @param {{read(): any[], write(data: any[]): boolean}} options.box  the phone's copy
 * @param {{subscribe(fn): Function, getState(): {status: string, user: object|null}}} options.session
 * @param {() => Promise<object>} options.loadRemote  the server calls (loaded when first needed)
 * @param {object|null} options.locks  navigator.locks, or null
 * @param {string} options.lockName  the Web Lock that guards this list's merge
 * @param {(local: any[]) => any[]} options.fromLocal  the phone's copy, as items to draw
 * @param {(server: any) => any[]} options.fromServer  the server's copy, as items to draw
 * @param {(remote: object) => Promise<any>} options.fetchServer  read the server's copy
 * @param {(remote: object, local: any[]) => Promise<{server: any, message?: string|null}>} options.mergeLocal
 * @param {(server: any) => string|null} [options.noticeOf]  something the server says the customer should know
 * @param {string} options.loadFailed  shown when the server's copy cannot be read
 */
export function createSyncedStore({
  box,
  session,
  loadRemote,
  locks = null,
  lockName,
  fromLocal,
  fromServer,
  fetchServer,
  mergeLocal,
  noticeOf = () => null,
  loadFailed,
}) {
  const listeners = new Set()
  const queue = createQueue()

  // Bumped whenever the customer changes (signing in or out). Work started for
  // one customer checks it before touching the state, so a slow answer never
  // lands in someone else's list.
  let epoch = 0
  let syncing = null
  let customer = null

  /**
   * mode     'guest' | 'account'
   * local    the phone's copy
   * server   the server's copy, null until it has been read (account only)
   * ops      changes shown but not yet confirmed by the server
   * status   'ready' | 'loading' | 'failed'   (the server's copy, account only)
   * message  { id, text, tone: 'done'|'info'|'error' } | null
   * items    what to draw: the base copy with every unconfirmed change applied
   */
  let state = derive({ mode: 'guest', local: box.read(), server: null, ops: [], status: 'ready', message: null })

  function derive(next) {
    const base = next.mode === 'account' && next.server ? fromServer(next.server) : fromLocal(next.local)
    return { ...next, items: next.ops.reduce((items, op) => op.apply(items), base) }
  }

  function commit(patch) {
    state = derive({ ...state, ...patch })
    listeners.forEach((listener) => listener())
  }

  function say(text, tone = 'info') {
    if (text) commit({ message: { id: (ids += 1), text, tone } })
  }

  /* ---------------- signing in and out ---------------- */

  function sync() {
    if (syncing) return syncing
    const mine = epoch
    commit({ status: 'loading' })

    syncing = (async () => {
      try {
        const remote = await loadRemote()
        const result = await withLock(locks, lockName, async () => {
          // Read inside the lock: another tab may have merged and emptied it.
          const local = box.read()
          if (local.length === 0) return { server: await fetchServer(remote), message: null }
          const merged = await mergeLocal(remote, local)
          // The server has it now; only now may the phone forget it.
          box.write([])
          return merged
        })
        if (mine !== epoch) {
          // Signed out while it ran: the phone's list is what is shown again.
          if (state.mode === 'guest') commit({ local: box.read() })
          return
        }
        commit({ server: result.server, local: [], status: 'ready' })
        say(result.message || noticeOf(result.server))
      } catch (error) {
        if (mine === epoch) {
          commit({ status: 'failed' })
          say(reason(error, loadFailed), 'error')
        }
        throw error
      } finally {
        if (mine === epoch) syncing = null
      }
    })()
    return syncing
  }

  function enterAccount() {
    epoch += 1
    syncing = null
    commit({ mode: 'account', server: null, ops: [], status: 'loading', message: null })
    sync().catch(() => {})
  }

  function leaveAccount() {
    epoch += 1
    syncing = null
    commit({ mode: 'guest', server: null, ops: [], status: 'ready', local: box.read(), message: null })
  }

  /** Follow the session: a customer arriving starts a merge; leaving goes back to the phone. */
  function follow() {
    const { status, user } = session.getState()
    if (status === 'signed_in' && user) {
      const id = user.public_id ?? user.email ?? 'customer'
      if (id === customer) return
      if (customer !== null) leaveAccount()
      customer = id
      enterAccount()
    } else if (status === 'signed_out' && customer !== null) {
      customer = null
      leaveAccount()
    }
  }

  session.subscribe(follow)
  follow()

  /* ---------------- changing it ---------------- */

  /** A guest's change: `change(local)` returns the new list, or the same one for no change. */
  function changeLocal(change) {
    const next = change(state.local)
    if (next === state.local) return false
    box.write(next)
    commit({ local: next })
    return true
  }

  /**
   * A signed-in customer's change: shown at once by `apply(items)`, then sent by
   * `send(remote, server)`, which resolves to the server's new copy. If it fails,
   * only this change is taken back, and `failed(error)` says why.
   */
  function push({ apply, send, failed }) {
    const mine = epoch
    const op = { id: (ids += 1), apply }
    commit({ ops: [...state.ops, op] })

    return queue(async () => {
      if (mine !== epoch) return
      try {
        if (!state.server || box.read().length > 0) await sync()
        if (mine !== epoch) return
        const server = await send(await loadRemote(), state.server)
        if (mine !== epoch) return
        commit({ server, ops: state.ops.filter((other) => other !== op), status: 'ready' })
        say(noticeOf(server))
      } catch (error) {
        if (mine !== epoch) return
        commit({ ops: state.ops.filter((other) => other !== op) })
        say(failed(error), 'error')
      }
    })
  }

  /**
   * Read the server's copy again (the cart is opened: prices may have changed).
   * Merges first if the phone still holds something a failed merge left behind.
   */
  function reload() {
    if (state.mode !== 'account') return Promise.resolve()
    const mine = epoch
    return queue(async () => {
      if (mine !== epoch) return
      try {
        if (!state.server || box.read().length > 0) {
          await sync()
          return
        }
        const server = await fetchServer(await loadRemote())
        if (mine === epoch) commit({ server, status: 'ready' })
      } catch {
        /* the copy on screen stays; sync() has already said what went wrong */
      }
    })
  }

  /** Another tab changed the phone's copy. */
  function localChanged() {
    commit({ local: box.read() })
  }

  return {
    getState: () => state,
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    changeLocal,
    push,
    reload,
    localChanged,
    say,
    dismiss(id) {
      if (state.message?.id === id) commit({ message: null })
    },
    /** For the cart's own fields (whether its sheet is open). */
    set: (patch) => commit(patch),
  }
}
