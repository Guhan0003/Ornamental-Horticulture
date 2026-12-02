import { useCallback, useState } from 'react'
import { Link } from 'react-router-dom'
import { listOrders } from '../account/accountApi.js'
import { AccountPage, LoadError, Skeleton } from '../account/pages/parts/Layout.jsx'
import { usePageTitle, useResource } from '../account/pages/parts/hooks.js'
import { imageSrc } from '../lib/api.js'
import { formatIST, itemsLine, money, paymentWords, statusWords } from './model.js'

/**
 * /orders: the customer's orders, newest first, twenty at a time with "Load more".
 */
export default function OrdersPage() {
  usePageTitle('Your orders')
  const first = useResource(useCallback(() => listOrders(), []))
  const [more, setMore] = useState({ items: [], cursor: undefined, busy: false, error: null })

  const back = { to: '/account', label: 'Your account' }

  if (first.status !== 'ready') {
    return (
      <AccountPage title="Your orders" back={back}>
        {first.status === 'loading' ? (
          <Skeleton lines={4} label="Loading your orders…" />
        ) : (
          <LoadError error={first.error} onRetry={first.reload} what="your orders" />
        )}
      </AccountPage>
    )
  }

  const items = [...first.data.items, ...more.items]
  const cursor = more.cursor === undefined ? first.data.next_cursor : more.cursor

  async function loadMore() {
    setMore((current) => ({ ...current, busy: true, error: null }))
    try {
      const page = await listOrders(cursor)
      setMore((current) => ({ items: [...current.items, ...page.items], cursor: page.next_cursor, busy: false, error: null }))
    } catch (error) {
      setMore((current) => ({ ...current, busy: false, error: error.message }))
    }
  }

  return (
    <AccountPage title="Your orders" back={back}>
      {items.length === 0 ? (
        <div className="acct-empty">
          <p className="acct-empty__title">No orders yet</p>
          <p className="acct-hint">Plants you order here will be listed on this page.</p>
          <Link className="acct-button acct-button--primary" to="/">
            See the plants
          </Link>
        </div>
      ) : (
        <ul className="ord-list">
          {items.map((order) => (
            <li key={order.public_id}>
              <Link className="ord-row" to={`/orders/${order.public_id}`}>
                <span className="ord-line__thumb">
                  {order.first_item_image_url && <img src={imageSrc(order.first_item_image_url)} alt="" loading="lazy" />}
                </span>
                <span className="ord-row__info">
                  <span className="ord-row__number">{order.number}</span>
                  <span className="ord-row__items">{itemsLine(order)}</span>
                  <span className="ord-row__when">{formatIST(order.placed_at)}</span>
                </span>
                <span className="ord-row__side">
                  <span className="ord-row__total">{money(order.total_minor, order.currency)}</span>
                  <span className={`ord-status ord-status--${order.status}`}>{statusWords(order.status)}</span>
                  {order.status !== 'cancelled' && (
                    <span className="ord-row__payment">{order.can_pay ? 'Pay now' : paymentWords(order.payment_status)}</span>
                  )}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}

      {cursor && (
        <div className="acct-actions">
          <button type="button" className="acct-button acct-button--quiet" onClick={loadMore} disabled={more.busy}>
            {more.busy ? 'Loading…' : 'Load more'}
          </button>
        </div>
      )}
      {more.error && (
        <p className="acct-field-error" role="alert">
          {more.error}
        </p>
      )}
    </AccountPage>
  )
}
