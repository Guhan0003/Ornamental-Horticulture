import '../../styles/signin.css'
import { useState } from 'react'
import { GOOGLE_CLIENT_ID } from '../../lib/features.js'
import ChooseStep from './ChooseStep.jsx'
import CodeStep from './CodeStep.jsx'
import TermsStep from './TermsStep.jsx'
import { CHOOSE, CODE, DONE, TERMS } from './flow.js'
import { Heading } from './parts.jsx'
import { useSignInFlow } from './useSignInFlow.js'

/**
 * The whole sign-in, one step at a time. The same component is the sign-in
 * sheet's contents and the /login page's, so the two can never drift apart.
 *
 * `titleId` goes on each step's heading, for the dialog (or page) to be named
 * by; `headingLevel` is 2 in the sheet and 1 on the page. `onSignedIn(user)`
 * is called once, at the end.
 */
export default function SignInFlow({ titleId, headingLevel = 2, reason = '', onSignedIn }) {
  const { state, now, actions } = useSignInFlow({ onSignedIn })

  // Once the customer has left the first step, coming back to it focuses its field.
  const [moved, setMoved] = useState(false)
  if (!moved && state.step !== CHOOSE) setMoved(true)

  const shared = { state, now, actions, titleId, headingLevel }

  switch (state.step) {
    case CODE:
      return <CodeStep {...shared} />
    case TERMS:
      return <TermsStep {...shared} />
    case DONE:
      return (
        <Heading level={headingLevel} id={titleId}>
          Signed in
        </Heading>
      )
    default:
      return <ChooseStep {...shared} reason={reason} googleClientId={GOOGLE_CLIENT_ID} focusOnMount={moved} />
  }
}
