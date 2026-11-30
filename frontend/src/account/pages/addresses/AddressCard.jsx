import { useId } from 'react'
import { Link } from 'react-router-dom'
import { addressLines, formatPhone } from '../../model/address.js'
import Icon from '../../../components/Icon.jsx'

/**
 * One saved address: who it is for, where, and when plants get there, with its
 * actions. `busy` disables the actions while one of them is on its way.
 */
export default function AddressCard({ address, busy, onDelete, onMakeDefault }) {
  const titleId = useId()
  return (
    <article className="acct-card" aria-labelledby={titleId}>
      <header className="acct-card__head">
        <h2 id={titleId} className="acct-card__title">
          {address.label}
        </h2>
        {address.is_default && <span className="acct-badge acct-badge--ok">Default</span>}
      </header>

      <address className="acct-card__body">
        <span className="acct-card__name">{address.recipient_name}</span>
        <span className="acct-dim">{formatPhone(address.recipient_phone)}</span>
        {addressLines(address).map((line) => (
          <span key={line}>{line}</span>
        ))}
      </address>

      {address.delivery?.estimate && (
        <p className="acct-card__delivery">
          <Icon name="truck" className="acct-icon" />
          Delivery in {address.delivery.estimate}
        </p>
      )}

      <div className="acct-card__actions">
        <Link
          className="acct-button acct-button--quiet"
          to={`/account/addresses/${address.id}/edit`}
          aria-label={`Edit ${address.label}, ${address.line1}`}
        >
          Edit
        </Link>
        {!address.is_default && (
          <button
            type="button"
            className="acct-button acct-button--quiet"
            onClick={() => onMakeDefault(address)}
            disabled={busy}
            aria-label={`Make ${address.label}, ${address.line1} the default`}
          >
            Make default
          </button>
        )}
        <button
          type="button"
          className="acct-button acct-button--danger-quiet"
          onClick={() => onDelete(address)}
          disabled={busy}
          aria-label={`Delete ${address.label}, ${address.line1}`}
        >
          Delete
        </button>
      </div>
    </article>
  )
}
