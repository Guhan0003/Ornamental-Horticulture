import { createContext, useContext } from 'react'

/**
 * Leaving the account pages on purpose: signing out, or deleting the account.
 *
 * `leave(action, {to, notice, failedNotice})` runs the action (which signs the
 * customer out) and then goes to `to` with `notice` shown there. AccountRoutes provides it,
 * because without it the sign-out itself would make RequireCustomer send the
 * customer to the sign-in page, as it does for a session that simply ran out.
 * If the action fails while the customer is still signed in, the error is
 * thrown back and nothing moves.
 */
export const LeaveContext = createContext(null)

export function useLeave() {
  const leave = useContext(LeaveContext)
  if (!leave) throw new Error('useLeave() is only for pages inside AccountRoutes')
  return leave
}
