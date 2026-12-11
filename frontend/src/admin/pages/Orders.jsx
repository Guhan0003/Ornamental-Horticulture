import { useCallback, useEffect, useRef, useState } from 'react'
import * as api from '../../lib/api.js'
import { useAuth } from '../AuthContext.jsx'
import {
  STAGE_LABEL,
  bulkPlan,
  bulkResultText,
  bulkText,
  confirmText,
  dayLabel,
  detectNew,
  groupBoard,
  noticeText,
  orderCount,
  searchTerm,
  todayInIndia,
} from '../orders/board.js'
import ConfirmDialog from '../orders/ConfirmDialog.jsx'
import OrderCard from '../orders/OrderCard.jsx'
import OrderDetail from '../orders/OrderDetail.jsx'
import PickList from '../orders/PickList.jsx'
import { chime, rememberSound, soundWanted, unlock } from '../orders/sound.js'

// How often the open page looks for new orders.
const POLL_MS = 15_000
const DAYS_PAGE = 14
const LIST_LIMIT = 100
const SEARCH_DELAY_MS = 300

// What a move changes on a row, copied from the order the server sends back.
const MOVED_FIELDS = [
  'status',
  'payment_status',
  'stage',
  'shop_next',
  'shop_back',
  'refund_due',
  'paid_at',
  'can_pay',
]

/** Tell the bar how many orders are unseen, without waiting for its own check. */
const announceUnseen = (count) => window.dispatchEvent(new CustomEvent('orders:unseen', { detail: count }))

const canNotify = () => typeof window !== 'undefined' && 'Notification' in window

/** `select` is null, or, while Select is on, { has, toggle, all }. */
function Cards({ rows, onOpen, onAsk, select }) {
  return (
    <div className="ord-cards">
      {rows.map((order) => (
        <OrderCard
          key={order.public_id}
          order={order}
          onOpen={onOpen}
          onAsk={onAsk}
          selecting={Boolean(select)}
          selected={select ? select.has(order.public_id) : false}
          onToggle={select?.toggle}
        />
      ))}
    </div>
  )
}

/** A list's heading and, while Select is on, a way to tick (or untick) the whole list. */
function GroupHead({ id, title, rows, select }) {
  const every = select && rows.length > 0 && rows.every((row) => select.has(row.public_id))
  return (
    <div className="ord-group__head">
      {title && (
        <h2 id={id} className="ord-group__title">
          {title}
        </h2>
      )}
      {select && rows.length > 0 && (
        <button type="button" className="ord-linkbtn" onClick={() => select.all(rows, !every)}>
          {every ? 'Untick all' : 'Select all'}
        </button>
      )}
    </div>
  )
}

/**
 * The shop's orders, a day at a time, in India time: what is still unseen from
 * earlier days, today's, a quiet count of orders started and not paid, and
 * earlier days to open. Each order shows its stage (Paid, Noted, At nursery, Out from nursery,
 * Delivered) and the one button for the next; tapping it opens everything
 * about it over the list.
 *
 * While open, it looks again every 15 seconds and raises a notice at the bottom
 * for each new paid order (and a browser notice and a chime, if the shop turned
 * them on). Never for what was already there when the page opened.
 */
export default function Orders() {
  const { signOut } = useAuth()
  const [today, setToday] = useState(todayInIndia)
  const [summary, setSummary] = useState(null)
  const [todayRows, setTodayRows] = useState(null)
  const [unseenRows, setUnseenRows] = useState([])
  const [pick, setPick] = useState(null)
  const [days, setDays] = useState([])
  const [moreDays, setMoreDays] = useState(false)
  const [openDays, setOpenDays] = useState({})
  const [error, setError] = useState('')

  const [query, setQuery] = useState('')
  const [search, setSearch] = useState(null)

  const [detail, setDetail] = useState(null)
  const [ask, setAsk] = useState(null)
  const [message, setMessage] = useState('')
  // The last single move, for Undo beside its message: { publicId, number, from, to }.
  const [lastMove, setLastMove] = useState(null)
  // Why each order Select couldn't move was refused, under the message.
  const [refused, setRefused] = useState([])
  const [selecting, setSelecting] = useState(false)
  const [picked, setPicked] = useState(() => new Set())
  const [bulk, setBulk] = useState(null)
  const [notice, setNotice] = useState(null)
  const [permission, setPermission] = useState(() => (canNotify() ? Notification.permission : 'unsupported'))
  const [sound, setSound] = useState(soundWanted)

  const known = useRef(new Set())
  const primed = useRef(false)
  const stopped = useRef(false)
  const soundOn = useRef(sound)
  soundOn.current = sound
  const dayRef = useRef(today)

  /** A rejected session ends polling quietly; signing out sends the shop to log in. */
  const failed = useCallback(
    (err) => {
      if (err?.status === 401) {
        stopped.current = true
        signOut()
        return true
      }
      return false
    },
    [signOut],
  )

  const loadDays = useCallback(
    (before, append = false) =>
      api
        .listOrderDays({ before, limit: DAYS_PAGE })
        .then((found) => {
          setDays((had) => (append ? [...had, ...found] : found))
          setMoreDays(found.length === DAYS_PAGE)
        })
        .catch((err) => failed(err)),
    [failed],
  )

  const announce = useCallback((fresh) => {
    if (fresh.length === 0) return
    const newest = fresh[0]
    setNotice({ order: newest, text: noticeText(newest), more: fresh.length - 1 })
    if (canNotify() && Notification.permission === 'granted') {
      for (const order of fresh) {
        try {
          new Notification(noticeText(order), { tag: order.public_id })
        } catch {
          /* some phones only notify from a service worker; the in-page notice is there */
        }
      }
    }
    if (soundOn.current) chime()
  }, [])

  const refresh = useCallback(async () => {
    if (stopped.current) return
    const day = todayInIndia()
    try {
      const [counts, todays, unseen, picking] = await Promise.all([
        api.getOrderSummary(),
        api.listOrders({ day, board: true, limit: LIST_LIMIT }),
        api.listOrders({ unseen: true, limit: LIST_LIMIT }),
        api.getPickList(),
      ])
      if (stopped.current) return
      const found = detectNew(known.current, [...todays.items, ...unseen.items], primed.current)
      known.current = found.known
      primed.current = true

      setSummary(counts)
      setTodayRows(todays.items)
      setUnseenRows(unseen.items)
      setPick(picking)
      setError('')
      announceUnseen(counts.unseen)
      if (day !== dayRef.current) {
        // Past midnight in India: yesterday joins the earlier days.
        dayRef.current = day
        setToday(day)
        setOpenDays({})
        loadDays(day)
      }
      announce(found.fresh)
    } catch (err) {
      // A missed look is tried again in 15 seconds; only the first one shows.
      if (!failed(err) && !primed.current) setError(err.message)
    }
  }, [announce, failed, loadDays])

  useEffect(() => {
    stopped.current = false
    refresh()
    loadDays(dayRef.current)
    const timer = setInterval(() => {
      if (stopped.current) clearInterval(timer)
      else refresh()
    }, POLL_MS)
    return () => {
      stopped.current = true
      clearInterval(timer)
    }
  }, [refresh, loadDays])

  /* ---------------- search ---------------- */

  const term = searchTerm(query)
  useEffect(() => {
    if (!term) {
      setSearch(null)
      return undefined
    }
    let gone = false
    const timer = setTimeout(() => {
      setSearch((was) => ({ term, items: was?.term === term ? was.items : null, next_cursor: null }))
      api
        .listOrders({ q: term, limit: 20 })
        .then((found) => !gone && setSearch({ term, ...found }))
        .catch((err) => !gone && !failed(err) && setSearch({ term, items: [], next_cursor: null, error: err.message }))
    }, SEARCH_DELAY_MS)
    return () => {
      gone = true
      clearTimeout(timer)
    }
  }, [term, failed])

  function searchMore() {
    if (!search?.next_cursor) return
    const { term: q, next_cursor: cursor } = search
    setSearch((was) => ({ ...was, loadingMore: true }))
    api
      .listOrders({ q, cursor, limit: 20 })
      .then((found) =>
        setSearch((was) =>
          was?.term === q ? { term: q, items: [...was.items, ...found.items], next_cursor: found.next_cursor } : was,
        ),
      )
      .catch((err) => !failed(err) && setSearch((was) => ({ ...was, loadingMore: false, error: err.message })))
  }

  /* ---------------- earlier days ---------------- */

  function toggleDay(day) {
    if (openDays[day]) {
      setOpenDays(({ [day]: _, ...rest }) => rest)
      return
    }
    setOpenDays((had) => ({ ...had, [day]: 'loading' }))
    api
      .listOrders({ day, board: true, limit: LIST_LIMIT })
      .then((found) => setOpenDays((had) => (had[day] ? { ...had, [day]: found.items } : had)))
      .catch((err) => {
        if (!failed(err)) setOpenDays((had) => ({ ...had, [day]: [] }))
      })
  }

  /* ---------------- one order ---------------- */

  /** Put an order the server sent back everywhere it shows. */
  const applyOrder = useCallback((order) => {
    const update = (row) => {
      if (row.public_id !== order.public_id) return row
      const next = { ...row }
      for (const field of MOVED_FIELDS) if (field in order) next[field] = order[field]
      return next
    }
    const updateAll = (rows) => (Array.isArray(rows) ? rows.map(update) : rows)
    setTodayRows(updateAll)
    setUnseenRows(updateAll)
    setOpenDays((had) => Object.fromEntries(Object.entries(had).map(([day, rows]) => [day, updateAll(rows)])))
    setSearch((was) => (was?.items ? { ...was, items: updateAll(was.items) } : was))
    setDetail((was) => (was?.publicId === order.public_id ? { ...was, order, error: '' } : was))
  }, [])

  const clearMessage = useCallback(() => {
    setMessage('')
    setLastMove(null)
    setRefused([])
  }, [])

  const openOrder = useCallback(
    (row) => {
      clearMessage()
      setNotice((was) => (was?.order.public_id === row.public_id ? null : was))
      setDetail({ publicId: row.public_id, order: null, error: '' })
      // Opening it only reads it: the shop says it has seen it with Noted.
      api
        .getOrder(row.public_id)
        .then(applyOrder)
        .catch((err) => {
          if (!failed(err)) setDetail((was) => (was?.publicId === row.public_id ? { ...was, error: err.message } : was))
        })
    },
    [applyOrder, failed, clearMessage],
  )

  const closeOrder = useCallback(() => {
    setDetail(null)
    clearMessage()
  }, [clearMessage])

  useEffect(() => {
    if (!detail) return undefined
    document.body.classList.add('has-sheet')
    const onKey = (event) => {
      if (event.key === 'Escape' && !ask && !bulk) closeOrder()
    }
    window.addEventListener('keydown', onKey)
    return () => {
      document.body.classList.remove('has-sheet')
      window.removeEventListener('keydown', onKey)
    }
  }, [detail, ask, bulk, closeOrder])

  /* ---------------- the buttons, asked first ---------------- */

  const askTo = useCallback(
    (order, to, { back = false } = {}) => setAsk({ order, to, back, busy: false, error: '' }),
    [],
  )
  const notNow = useCallback(() => setAsk(null), [])

  async function yes(reason) {
    if (!ask || ask.busy) return
    const { order, to, back } = ask
    setAsk((was) => ({ ...was, busy: true, error: '' }))
    try {
      const updated =
        to === 'paid'
          ? await api.markOrderPaid(order.public_id)
          : await api.changeOrderStatus(order.public_id, to, { reason, fromStatus: order.status })
      applyOrder(updated)
      setAsk(null)
      setRefused([])
      if (to === 'paid') {
        setLastMove(null)
        setMessage(`${updated.number} marked paid.`)
      } else if (to === 'cancelled') {
        setLastMove(null)
        setMessage(`${updated.number} cancelled.`)
      } else {
        const now = STAGE_LABEL[updated.stage] ?? updated.stage
        setMessage(back ? `${updated.number} moved back to ${now}.` : `${updated.number} is now ${now}.`)
        // A step forward can be undone at once; a step back is itself the undo.
        setLastMove(
          back ? null : { publicId: updated.public_id, number: updated.number, from: updated.status, to: order.status },
        )
      }
      refresh()
    } catch (err) {
      if (failed(err)) return
      if (err.status === 409) {
        // Moved meanwhile (another phone, another tab): show it as it is now.
        setAsk(null)
        setLastMove(null)
        setRefused([])
        setMessage(`${order.number} was already changed, so nothing was done. It’s shown as it is now.`)
        api.getOrder(order.public_id).then(applyOrder).catch(() => {})
        refresh()
      } else {
        setAsk((was) => ({ ...was, busy: false, error: err.message }))
      }
    }
  }

  /**
   * Write down a refund the shop has already made. Throws on refusal so the form
   * can show why (too much, already recorded, nothing paid) and stay open.
   */
  async function recordRefund(order, { amountMinor, reference, note }) {
    const updated = await api.recordOrderRefund(order.public_id, { amountMinor, reference, note })
    applyOrder(updated)
    setMessage(
      updated.payment_status === 'refunded'
        ? `${updated.number} refunded in full.`
        : `${updated.number}: refund recorded.`,
    )
    refresh()
    return updated
  }

  /** Undo the last single step forward: straight back, no question (Undo is the answer). */
  async function undo() {
    const move = lastMove
    if (!move) return
    setLastMove(null)
    try {
      const updated = await api.changeOrderStatus(move.publicId, move.to, { fromStatus: move.from })
      applyOrder(updated)
      setMessage(`${updated.number} is back at ${STAGE_LABEL[updated.stage] ?? updated.stage}.`)
      refresh()
    } catch (err) {
      if (failed(err)) return
      setMessage(err.status === 409 ? `${move.number} was changed meanwhile, so it wasn’t undone.` : err.message)
      api.getOrder(move.publicId).then(applyOrder).catch(() => {})
      refresh()
    }
  }

  // A message goes after 10 seconds, unless it lists orders Select couldn't move.
  useEffect(() => {
    if (!message || detail || refused.length > 0) return undefined
    const timer = setTimeout(clearMessage, 10_000)
    return () => clearTimeout(timer)
  }, [message, detail, refused, clearMessage])

  /* ---------------- Select: many at once ---------------- */

  function toggleSelecting() {
    setSelecting((on) => !on)
    setPicked(new Set())
  }

  const toggleOne = useCallback(
    (order) =>
      setPicked((had) => {
        const next = new Set(had)
        if (next.has(order.public_id)) next.delete(order.public_id)
        else next.add(order.public_id)
        return next
      }),
    [],
  )

  const tickAll = useCallback(
    (rows, on) =>
      setPicked((had) => {
        const next = new Set(had)
        for (const row of rows) {
          if (on) next.add(row.public_id)
          else next.delete(row.public_id)
        }
        return next
      }),
    [],
  )

  /** Every order on screen, by id, as it is shown now. */
  function shownRows() {
    const rows = new Map()
    for (const list of [todayRows, unseenRows, search?.items, ...Object.values(openDays)]) {
      if (Array.isArray(list)) for (const row of list) rows.set(row.public_id, row)
    }
    return rows
  }

  /** Look again at everything on screen: the lists, open days, and the search. */
  function reloadShown() {
    refresh()
    for (const [day, rows] of Object.entries(openDays)) {
      if (!Array.isArray(rows)) continue
      api
        .listOrders({ day, board: true, limit: LIST_LIMIT })
        .then((found) => setOpenDays((had) => (had[day] ? { ...had, [day]: found.items } : had)))
        .catch((err) => failed(err))
    }
    if (search?.term) {
      const q = search.term
      api
        .listOrders({ q, limit: 20 })
        .then((found) => setSearch((was) => (was?.term === q ? { term: q, ...found } : was)))
        .catch((err) => failed(err))
    }
  }

  async function bulkYes() {
    if (!bulk || bulk.busy) return
    setBulk((was) => ({ ...was, busy: true, error: '' }))
    try {
      const words = bulkResultText(await api.bulkOrderStatus(bulk.plan.moves))
      setBulk(null)
      setPicked(new Set())
      setLastMove(null)
      setMessage(words.head)
      setRefused(words.refused)
      reloadShown()
    } catch (err) {
      if (failed(err)) return
      setBulk((was) => ({ ...was, busy: false, error: err.message }))
    }
  }

  /* ---------------- notices and sound ---------------- */

  function turnOnNotices() {
    if (!canNotify()) return
    Notification.requestPermission()
      .then((answer) => setPermission(answer))
      .catch(() => {})
  }

  function toggleSound() {
    const on = !sound
    setSound(on)
    rememberSound(on)
    if (on) {
      unlock()
      chime()
    }
  }

  // With the sound remembered on, the first tap anywhere wakes the audio.
  useEffect(() => {
    if (!sound) return undefined
    const wake = () => unlock()
    window.addEventListener('pointerdown', wake, { once: true })
    return () => window.removeEventListener('pointerdown', wake)
  }, [sound])

  /* ---------------- the page ---------------- */

  if (error && !todayRows) return <p className="form__error" role="alert">{error}</p>
  if (!todayRows) return <div className="admin-loading">Loading orders…</div>

  const board = groupBoard(todayRows, unseenRows, today)
  const unseen = summary?.unseen ?? 0
  const select = selecting ? { has: (id) => picked.has(id), toggle: toggleOne, all: tickAll } : null
  const byId = selecting ? shownRows() : null
  const plan = selecting ? bulkPlan([...picked].map((id) => byId.get(id)).filter(Boolean)) : null

  return (
    <div className={`ord-page${selecting ? ' is-selecting' : ''}`}>
      <div className="admin__head ord-head">
        <div>
          <h1>
            Orders {unseen > 0 && <span className="ord-head__unseen">{unseen} unseen</span>}
          </h1>
          <p className="admin__sub">Today, {dayLabel(today)} · times in India</p>
        </div>
        <div className="ord-head__tools">
          <button
            type="button"
            className={`btn btn--small ${selecting ? 'btn--primary' : 'btn--ghost'}`}
            aria-pressed={selecting}
            onClick={toggleSelecting}
          >
            {selecting ? 'Done' : 'Select'}
          </button>
          {permission === 'default' && (
            <button type="button" className="btn btn--ghost btn--small" onClick={turnOnNotices}>
              Turn on notices
            </button>
          )}
          <button type="button" className="btn btn--ghost btn--small" aria-pressed={sound} onClick={toggleSound}>
            Sound: {sound ? 'on' : 'off'}
          </button>
        </div>
      </div>

      <label className="ord-search">
        <span className="visually-hidden">Search orders</span>
        <input
          type="search"
          placeholder="Search order no., name, phone, email or plant"
          value={query}
          maxLength={100}
          onChange={(event) => setQuery(event.target.value)}
        />
      </label>

      {message && !detail && (
        <div className="ord-message" role="status">
          <p>
            {message}
            {lastMove && (
              <button type="button" className="ord-linkbtn ord-message__undo" onClick={undo}>
                Undo
              </button>
            )}
          </p>
          {refused.length > 0 && (
            <ul className="ord-message__list">
              {refused.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          )}
          <button type="button" className="ord-message__close" aria-label="Dismiss" onClick={clearMessage}>
            ×
          </button>
        </div>
      )}

      {search ? (
        <section className="ord-group" aria-label="Search results">
          {search.items === null ? (
            <div className="admin-loading">Searching…</div>
          ) : search.items.length === 0 ? (
            <p className="admin__hint">{search.error || `No orders match “${search.term}”.`}</p>
          ) : (
            <>
              <GroupHead
                title={`${search.items.length}${search.next_cursor ? '+' : ''} found`}
                rows={search.items}
                select={select}
              />
              <Cards rows={search.items} onOpen={openOrder} onAsk={askTo} select={select} />
              {search.next_cursor && (
                <button type="button" className="btn btn--ghost ord-more" onClick={searchMore} disabled={search.loadingMore}>
                  {search.loadingMore ? 'Loading…' : 'Load more'}
                </button>
              )}
            </>
          )}
        </section>
      ) : (
        <>
          <PickList list={pick} />

          {board.stillUnseen.length > 0 && (
            <section className="ord-group" aria-labelledby="ord-still-unseen">
              <GroupHead id="ord-still-unseen" title="Still unseen" rows={board.stillUnseen} select={select} />
              <Cards rows={board.stillUnseen} onOpen={openOrder} onAsk={askTo} select={select} />
            </section>
          )}

          <section className="ord-group" aria-labelledby="ord-today">
            <GroupHead id="ord-today" title="Today" rows={board.today} select={select} />
            {board.today.length === 0 ? (
              <p className="admin__hint">No orders yet today.</p>
            ) : (
              <Cards rows={board.today} onOpen={openOrder} onAsk={askTo} select={select} />
            )}
          </section>

          {summary?.awaiting_today > 0 && (
            <p className="ord-waiting">
              Waiting for payment: {summary.awaiting_today} started, not paid
            </p>
          )}

          {days.length > 0 && (
            <section className="ord-group" aria-labelledby="ord-earlier">
              <h2 id="ord-earlier" className="ord-group__title">
                Earlier
              </h2>
              <ul className="ord-days">
                {days.map(({ day, count }) => (
                  <li key={day}>
                    <button
                      type="button"
                      className="ord-days__row"
                      aria-expanded={Boolean(openDays[day])}
                      onClick={() => toggleDay(day)}
                    >
                      <span>
                        {dayLabel(day)} · {orderCount(count)}
                      </span>
                      <span aria-hidden="true">{openDays[day] ? '▾' : '›'}</span>
                    </button>
                    {openDays[day] === 'loading' && <div className="admin-loading">Loading…</div>}
                    {Array.isArray(openDays[day]) && (
                      <>
                        {select && openDays[day].length > 0 && (
                          <div className="ord-days__select">
                            <GroupHead rows={openDays[day]} select={select} />
                          </div>
                        )}
                        <Cards rows={openDays[day]} onOpen={openOrder} onAsk={askTo} select={select} />
                      </>
                    )}
                  </li>
                ))}
              </ul>
              {moreDays && (
                <button
                  type="button"
                  className="btn btn--ghost ord-more"
                  onClick={() => loadDays(days[days.length - 1].day, true)}
                >
                  More days
                </button>
              )}
            </section>
          )}
        </>
      )}

      {detail && (
        <OrderDetail
          order={detail.order}
          error={detail.error}
          message={message}
          onUndo={lastMove ? undo : null}
          onBack={closeOrder}
          onAsk={askTo}
          onRefund={recordRefund}
        />
      )}

      {ask && (
        <ConfirmDialog
          key={`${ask.order.public_id}-${ask.to}-${ask.back}`}
          text={confirmText(ask.order, ask.to, { back: ask.back })}
          needsReason={ask.to === 'cancelled'}
          busy={ask.busy}
          error={ask.error}
          onYes={yes}
          onNo={notNow}
        />
      )}

      {bulk && (
        <ConfirmDialog
          key="bulk"
          text={bulkText(bulk.plan)}
          busy={bulk.busy}
          error={bulk.error}
          onYes={bulkYes}
          onNo={() => setBulk(null)}
        />
      )}

      {selecting && !detail && (
        <div className="ord-selectbar" role="region" aria-label="Selected orders">
          <span className="ord-selectbar__count">{picked.size} selected</span>
          <button
            type="button"
            className="btn btn--ghost btn--small"
            onClick={() => setPicked(new Set())}
            disabled={picked.size === 0}
          >
            Clear
          </button>
          <button
            type="button"
            className="btn btn--primary btn--small"
            onClick={() => setBulk({ plan, busy: false, error: '' })}
            disabled={plan.moves.length === 0}
          >
            Move one step forward
          </button>
        </div>
      )}

      {notice && (
        <div className="ord-notice" role="status">
          <span>
            {notice.text}
            {notice.more > 0 && ` (+${notice.more} more)`}
          </span>
          <button type="button" className="btn btn--primary btn--small" onClick={() => openOrder(notice.order)}>
            Open
          </button>
          <button type="button" className="ord-notice__close" aria-label="Dismiss" onClick={() => setNotice(null)}>
            ×
          </button>
        </div>
      )}
    </div>
  )
}
