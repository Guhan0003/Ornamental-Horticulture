import { Link } from 'react-router-dom'
import { FIRST_ADDRESS_HREF } from '../../model/checklist.js'
import { addressLines, defaultAddress } from '../../model/address.js'
import { LoadError, Section, Skeleton } from '../parts/Layout.jsx'

/** The default address and how many are saved, with the way to all of them. */
export default function AddressSummary({ addresses }) {
  return (
    <Section title="Addresses">
      <Body addresses={addresses} />
    </Section>
  )
}

function Body({ addresses }) {
  if (addresses.status === 'loading') return <Skeleton lines={3} label="Loading your addresses…" />
  if (addresses.status === 'error') {
    return <LoadError error={addresses.error} onRetry={addresses.reload} what="your addresses" />
  }

  const list = addresses.data
  if (!list.length) {
    return (
      <div className="acct-empty acct-empty--small">
        <p>No addresses saved yet.</p>
        <Link className="acct-button acct-button--primary" to={FIRST_ADDRESS_HREF}>
          Add an address
        </Link>
      </div>
    )
  }

  const main = defaultAddress(list)
  return (
    <>
      <div className="acct-address-brief">
        <p className="acct-value__label">
          {main.label} <span className="acct-badge acct-badge--ok">Default</span>
        </p>
        <address className="acct-address-brief__lines">
          <span>{main.recipient_name}</span>
          {addressLines(main).map((line) => (
            <span key={line}>{line}</span>
          ))}
        </address>
      </div>
      <div className="acct-actions">
        <Link className="acct-button acct-button--quiet" to="/account/addresses">
          {list.length === 1 ? 'Manage your address' : `All ${list.length} addresses`}
        </Link>
      </div>
    </>
  )
}
