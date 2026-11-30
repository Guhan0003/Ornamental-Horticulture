import { useCallback } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { createAddress, getProfile, listAddresses, updateAddress } from '../accountApi.js'
import {
  canAddAddress,
  changedFields,
  draftFromAddress,
  emptyDraft,
  MAX_ADDRESSES,
  toPayload,
} from '../model/address.js'
import { safeNext } from '../model/navigation.js'
import { AccountPage, LoadError, Skeleton } from './parts/Layout.jsx'
import { usePageTitle, useResource } from './parts/hooks.js'
import AddressForm from './addresses/AddressForm.jsx'

const LIST = '/account/addresses'

/**
 * /account/addresses/new and /account/addresses/:id/edit.
 *
 * There is no "read one address" route, so both read the list: a new address
 * needs its count (for the limit of ten), an edit needs the address itself. A new
 * one also reads the profile, to fill in the customer's own name and phone; if
 * that fails the form simply starts blank.
 *
 * After saving, the customer goes back to `?next=` if it was given and is on this
 * site (the checklist sends them here and wants them back), or to the list.
 */
export default function AddressFormPage() {
  const { id } = useParams()
  // Going from one address to another (or to a new one) keeps this page on
  // screen, so the key makes it a fresh one: its own load, its own form.
  return <AddressFormScreen key={id ?? 'new'} id={id} />
}

function AddressFormScreen({ id }) {
  const editing = id !== undefined
  usePageTitle(editing ? 'Edit address' : 'Add an address')
  const navigate = useNavigate()
  const [search] = useSearchParams()
  const next = safeNext(search.get('next'), LIST)

  const load = useCallback(async () => {
    const [addresses, profile] = await Promise.all([
      listAddresses(),
      editing ? null : getProfile().catch(() => null),
    ])
    return { addresses, profile }
  }, [editing])
  const data = useResource(load)

  const title = editing ? 'Edit address' : 'Add an address'
  const back = { to: next, label: next === LIST ? 'Your addresses' : 'Back' }

  if (data.status !== 'ready') {
    return (
      <AccountPage title={title} back={back}>
        {data.status === 'loading' ? (
          <div className="acct-form">
            <Skeleton lines={6} label="Loading the form…" />
          </div>
        ) : (
          <LoadError error={data.error} onRetry={data.reload} what="the form" />
        )}
      </AccountPage>
    )
  }

  const { addresses, profile } = data.data
  const address = editing ? addresses.find((each) => String(each.id) === id) : null

  if (editing && !address) {
    return (
      <AccountPage title="Address not found" back={back}>
        <div className="acct-empty">
          <p className="acct-hint">It may have been deleted, perhaps on another device.</p>
          <Link className="acct-button acct-button--primary" to={LIST}>
            Your addresses
          </Link>
        </div>
      </AccountPage>
    )
  }

  if (!editing && !canAddAddress(addresses.length)) {
    return (
      <AccountPage title={title} back={back}>
        <div className="acct-empty">
          <p className="acct-empty__title">You have {MAX_ADDRESSES} addresses</p>
          <p className="acct-hint">That’s the most you can keep. Delete one to add another.</p>
          <Link className="acct-button acct-button--primary" to={LIST}>
            Your addresses
          </Link>
        </div>
      </AccountPage>
    )
  }

  async function save(draft) {
    const payload = toPayload(draft)
    if (editing) {
      const changes = changedFields(address, payload)
      if (Object.keys(changes).length) await updateAddress(address.id, changes)
    } else {
      await createAddress(payload)
    }
    navigate(next, { replace: true, state: { notice: editing ? 'Address updated.' : 'Address saved.' } })
  }

  return (
    <AccountPage
      title={title}
      lede={editing ? null : 'Where should we bring your plants?'}
      back={back}
    >
      <AddressForm
        initial={address ? draftFromAddress(address) : emptyDraft(profile)}
        submitLabel={editing ? 'Save changes' : 'Save address'}
        cancelTo={next}
        onSubmit={save}
      />
    </AccountPage>
  )
}
