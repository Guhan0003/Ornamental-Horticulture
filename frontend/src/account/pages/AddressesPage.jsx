import { useEffect, useRef, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { deleteAddress, listAddresses, makeDefaultAddress } from '../accountApi.js'
import { MAX_ADDRESSES, addressSummary, canAddAddress } from '../model/address.js'
import ConfirmDialog from './parts/ConfirmDialog.jsx'
import { AccountPage, LoadError, Skeleton } from './parts/Layout.jsx'
import { usePageTitle, useResource } from './parts/hooks.js'
import AddressCard from './addresses/AddressCard.jsx'

const NEW_ADDRESS = '/account/addresses/new'

/**
 * /account/addresses: every saved address as a card, the default first (the
 * server lists them that way), and the way to add, change or remove one.
 */
export default function AddressesPage() {
  usePageTitle('Your addresses')
  const addresses = useResource(listAddresses)
  const headingRef = useRef(null)
  const [busyId, setBusyId] = useState(null)
  const [deleting, setDeleting] = useState(null)
  const [said, setSaid] = useState({ text: '', error: false })
  useArrivalNotice((text) => setSaid({ text, error: false }))

  async function makeDefault(address) {
    setBusyId(address.id)
    setSaid({ text: '', error: false })
    try {
      await makeDefaultAddress(address.id)
      // Read again rather than patch the list here: the server reorders it.
      await addresses.reload({ quiet: true })
      setSaid({ text: `${address.label}, ${address.line1} is now your default address.`, error: false })
    } catch (failure) {
      setSaid({ text: failure.message, error: true })
    } finally {
      setBusyId(null)
    }
  }

  async function confirmDelete() {
    await deleteAddress(deleting.id)
    // If it was the default, the server has chosen a new one.
    await addresses.reload({ quiet: true })
    setSaid({ text: 'Address deleted.', error: false })
    // Its card, and the button that opened the dialog, are gone: the heading
    // is the nearest steady place to put focus.
    requestAnimationFrame(() => headingRef.current?.focus())
  }

  const list = addresses.data ?? []
  const full = addresses.status === 'ready' && !canAddAddress(list.length)

  return (
    <AccountPage
      ref={headingRef}
      title="Your addresses"
      lede="Checkout offers your default address first. You can keep up to 10."
      back={{ to: '/account', label: 'Your account' }}
      wide
    >
      <p className={said.error ? 'acct-field-error' : 'acct-done'} aria-live="polite">
        {said.text}
      </p>

      {addresses.status === 'loading' && (
        <div className="acct-cards">
          <div className="acct-card">
            <Skeleton lines={5} label="Loading your addresses…" />
          </div>
        </div>
      )}
      {addresses.status === 'error' && (
        <LoadError error={addresses.error} onRetry={addresses.reload} what="your addresses" />
      )}

      {addresses.status === 'ready' && list.length === 0 && (
        <div className="acct-empty">
          <p className="acct-empty__title">No addresses yet</p>
          <p className="acct-hint">Save one now and checkout will be one step shorter.</p>
          <Link className="acct-button acct-button--primary" to={NEW_ADDRESS}>
            Add your first address
          </Link>
        </div>
      )}

      {addresses.status === 'ready' && list.length > 0 && (
        <>
          <div className="acct-toolbar">
            <p className="acct-dim">
              {list.length} of {MAX_ADDRESSES} saved
            </p>
            {full ? (
              <button type="button" className="acct-button acct-button--primary" disabled aria-describedby="acct-full">
                Add an address
              </button>
            ) : (
              <Link className="acct-button acct-button--primary" to={NEW_ADDRESS}>
                Add an address
              </Link>
            )}
          </div>
          {full && (
            <p id="acct-full" className="acct-hint">
              That’s the most you can keep. Delete one to add another.
            </p>
          )}
          <ul className="acct-cards">
            {list.map((address) => (
              <li key={address.id}>
                <AddressCard
                  address={address}
                  busy={busyId !== null}
                  onMakeDefault={makeDefault}
                  onDelete={setDeleting}
                />
              </li>
            ))}
          </ul>
        </>
      )}

      {deleting && (
        <ConfirmDialog
          title="Delete this address?"
          confirmLabel="Delete address"
          busyLabel="Deleting…"
          danger
          onClose={() => setDeleting(null)}
          onConfirm={confirmDelete}
        >
          <p>
            <strong>{deleting.label}</strong>: {addressSummary(deleting)}
          </p>
          <p>Orders already sent there keep their own copy of it.</p>
        </ConfirmDialog>
      )}
    </AccountPage>
  )
}

/**
 * A message the page before handed over ("Address saved."), said once on
 * arrival and then taken off the history entry, so a reload doesn't repeat it.
 * Said a moment after the page is drawn, because a live region announces what
 * changes in it, not what it starts with.
 */
function useArrivalNotice(say) {
  const location = useLocation()
  const navigate = useNavigate()
  const notice = location.state?.notice

  useEffect(() => {
    if (!notice) return
    navigate(location.pathname, { replace: true, state: null })
    const timer = setTimeout(() => say(notice), 100)
    return () => clearTimeout(timer)
    // Only on arrival: the message is taken off as soon as it is read.
  }, [])
}
