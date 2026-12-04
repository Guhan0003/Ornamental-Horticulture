import { useState } from 'react'
import { imageSrc } from '../../lib/api.js'
import { pickSummary } from './board.js'

const KEY = 'stomatalworld.orders.picklist'

function startsOpen() {
  try {
    return localStorage.getItem(KEY) === 'open'
  } catch {
    return false
  }
}

/**
 * "To pack": every plant in orders paid and not yet sent to the hub, added up,
 * so the shop can gather them in one go. Folded away until opened; the choice
 * is remembered on this device.
 */
export default function PickList({ list }) {
  const [open, setOpen] = useState(startsOpen)

  function toggle() {
    setOpen((was) => {
      try {
        localStorage.setItem(KEY, was ? 'closed' : 'open')
      } catch {
        /* not remembered, that's all */
      }
      return !was
    })
  }

  const empty = !list || list.items.length === 0

  return (
    <section className="ord-pick" aria-labelledby="ord-pick-title">
      <button type="button" className="ord-pick__toggle" aria-expanded={open} onClick={toggle} disabled={empty}>
        <span id="ord-pick-title" className="ord-pick__title">
          To pack
        </span>
        <span className="ord-pick__sum">{list ? pickSummary(list) : '…'}</span>
        {!empty && <span className="ord-pick__chevron" aria-hidden="true">{open ? '▴' : '▾'}</span>}
      </button>
      {open && !empty && (
        <ul className="ord-pick__list">
          {list.items.map((item) => (
            <li key={`${item.plant_name}|${item.variant_label}`} className="ord-line">
              {item.image_url ? (
                <img className="ord-line__photo" src={imageSrc(item.image_url)} alt="" loading="lazy" width="44" height="44" />
              ) : (
                <span className="ord-line__photo" aria-hidden="true" />
              )}
              <span className="ord-line__name">
                {item.plant_name}
                {item.variant_label && <span className="ord-line__size"> · {item.variant_label}</span>}
                {item.orders > 1 && <span className="ord-pick__orders"> · {item.orders} orders</span>}
              </span>
              <span className="ord-line__qty">×{item.quantity}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
