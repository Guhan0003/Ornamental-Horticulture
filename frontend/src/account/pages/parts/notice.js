/**
 * A short message that outlives the page that showed it.
 *
 * Deleting an account or signing out ends on the home page, which knows nothing
 * of accounts, yet the customer should still be told it worked. So the message
 * is put straight on the document, outside React and the routes, and takes
 * itself away after a while or when closed. Its look is in styles/account.css,
 * which stays loaded once an account page has been opened.
 *
 * It is a polite live region: created empty and filled a moment later, because
 * a screen reader announces a change to a region it already knows about, not a
 * region that arrives with its words already in it.
 */
const SHOWN_FOR_MS = 8000

let current = null

export function showNotice(message) {
  current?.remove()

  const box = document.createElement('div')
  box.className = 'acct-notice'
  box.setAttribute('role', 'status')
  box.setAttribute('aria-live', 'polite')

  const text = document.createElement('p')
  text.className = 'acct-notice__text'

  const close = document.createElement('button')
  close.type = 'button'
  close.className = 'acct-notice__close'
  close.setAttribute('aria-label', 'Dismiss')
  close.textContent = '×'

  box.append(text, close)
  document.body.append(box)
  current = box

  const remove = () => {
    clearTimeout(timer)
    box.remove()
    if (current === box) current = null
  }
  close.addEventListener('click', remove)
  const timer = setTimeout(remove, SHOWN_FOR_MS)
  setTimeout(() => {
    text.textContent = message
  }, 100)
}
