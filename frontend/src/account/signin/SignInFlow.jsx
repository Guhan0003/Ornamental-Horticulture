import '../../styles/signin.css'
import { useState } from 'react'
import { GOOGLE_CLIENT_ID } from '../../lib/features.js'
import ChooseStep from './ChooseStep.jsx'
import CodeStep from './CodeStep.jsx'
import ForgotStep from './ForgotStep.jsx'
import GoogleStep from './GoogleStep.jsx'
import PasswordStep from './PasswordStep.jsx'
import ResetStep from './ResetStep.jsx'
import SignUpCodesStep from './SignUpCodesStep.jsx'
import SignUpStep from './SignUpStep.jsx'
import TermsStep from './TermsStep.jsx'
import { CHOOSE, CODE, DONE, FORGOT, RESET, SIGNUP, SIGNUP_CODES, TERMS, WITH_GOOGLE } from './flow.js'
import { Heading } from './parts.jsx'
import { useSignInFlow } from './useSignInFlow.js'

/**
 * The whole sign-in, one step at a time: with Google, with a password, with a
 * code, making an account, or resetting a password, as far as methods.js
 * offers them (for now, Google alone). The same component is the sign-in
 * sheet's contents and the /login page's, so the two can never drift apart.
 *
 * `titleId` goes on each step's heading, for the dialog (or page) to be named
 * by; `headingLevel` is 2 in the sheet and 1 on the page. `mode` is the way in
 * to open on (the page reads it from its address). `onSignedIn(user)` is called
 * once, at the end.
 */
export default function SignInFlow({ titleId, headingLevel = 2, reason = '', mode, onSignedIn }) {
  const { state, now, actions } = useSignInFlow({ onSignedIn, mode })

  // Once the customer has left the first step, each new step focuses its first field.
  const [firstStep] = useState(state.step)
  const [moved, setMoved] = useState(false)
  if (!moved && state.step !== firstStep) setMoved(true)

  const shared = { state, now, actions, titleId, headingLevel, focusOnMount: moved }

  switch (state.step) {
    case WITH_GOOGLE:
      return <GoogleStep {...shared} reason={reason} googleClientId={GOOGLE_CLIENT_ID} />
    case CHOOSE:
      return <ChooseStep {...shared} />
    case CODE:
      return <CodeStep {...shared} />
    case SIGNUP:
      return <SignUpStep {...shared} googleClientId={GOOGLE_CLIENT_ID} />
    case SIGNUP_CODES:
      return <SignUpCodesStep {...shared} />
    case FORGOT:
      return <ForgotStep {...shared} />
    case RESET:
      return <ResetStep {...shared} />
    case TERMS:
      return <TermsStep {...shared} />
    case DONE:
      return (
        <Heading level={headingLevel} id={titleId}>
          Signed in
        </Heading>
      )
    default:
      return <PasswordStep {...shared} reason={reason} googleClientId={GOOGLE_CLIENT_ID} />
  }
}
