import { useState } from 'react'
import { Link } from 'react-router-dom'
import { getProfile, listAddresses, signOut } from '../accountApi.js'
import { displayName, signedInAs } from '../model/profile.js'
import { AccountPage, LoadError, Section, Skeleton } from './parts/Layout.jsx'
import { usePageTitle, useResource } from './parts/hooks.js'
import { useLeave } from './parts/leaving.js'
import AddressSummary from './overview/AddressSummary.jsx'
import Checklist from './overview/Checklist.jsx'
import ConsentNotice from './overview/ConsentNotice.jsx'
import ContactSection from './overview/ContactSection.jsx'
import PrivacySection from './overview/PrivacySection.jsx'
import ProfileSection from './overview/ProfileSection.jsx'

/**
 * /account: who the customer is, what a first order still needs, and their
 * rights over their data.
 *
 * The profile and the addresses load side by side, and each part of the page
 * waits only for what it shows, so a slow address list never holds up the name.
 */
export default function AccountOverview() {
  usePageTitle('Your account')
  const profile = useResource(getProfile)
  const addresses = useResource(listAddresses)

  const p = profile.data
  return (
    <AccountPage
      title={p ? displayName(p) : 'Your account'}
      lede={p ? signedInAsLine(p) : null}
      back={{ to: '/', label: 'Back to the plants' }}
      actions={<SignOutButton />}
    >
      {profile.status === 'loading' && <OverviewSkeleton />}
      {profile.status === 'error' && (
        <LoadError error={profile.error} onRetry={profile.reload} what="your account" />
      )}
      {p && (
        <>
          <Checklist profile={p} />
          <Section title="Your orders" description="What you’ve ordered here, where it has got to, and paying for it.">
            <Link className="acct-button acct-button--quiet" to="/orders">
              My orders
            </Link>
          </Section>
          {p.consent_required && (
            <ConsentNotice
              onAccepted={(state) => profile.setData((current) => ({ ...current, consent_required: state.consent_required }))}
            />
          )}
          <ProfileSection profile={p} onSaved={profile.setData} />
          {/* A new email or phone changes the verified flags and the checklist,
              which only the full profile has: read it again, quietly. */}
          <ContactSection profile={p} onVerified={() => profile.reload({ quiet: true })} />
          <AddressSummary addresses={addresses} />
          <PrivacySection />
        </>
      )}
    </AccountPage>
  )
}

function signedInAsLine(profile) {
  const who = signedInAs(profile)
  return who ? `Signed in as ${who}` : null
}

function SignOutButton() {
  const leave = useLeave()
  const [busy, setBusy] = useState(false)

  return (
    <button
      type="button"
      className="acct-button acct-button--quiet"
      disabled={busy}
      onClick={() => {
        setBusy(true)
        // Signing out always forgets the session here, even when the server
        // can't be reached, so the customer is taken out either way.
        leave(signOut, {
          notice: 'You’re signed out.',
          failedNotice: () => 'You’re signed out.',
        }).catch(() => setBusy(false))
      }}
    >
      {busy ? 'Signing out…' : 'Sign out'}
    </button>
  )
}

/** The page's outline while the profile loads, the height of what is coming. */
function OverviewSkeleton() {
  return (
    <>
      <Section title="Your details">
        <Skeleton lines={2} label="Loading your details…" />
      </Section>
      <Section title="Email and phone">
        <Skeleton lines={3} label="Loading your email and phone…" />
      </Section>
    </>
  )
}
