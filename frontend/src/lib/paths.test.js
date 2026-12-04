// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { pagePath } from './paths.js'
import { FOOTER_LINKS, PROMISES } from '../data/pages.js'

// Amplify answers /peace-lily with a 301 to /peace-lily/, and Google will not index
// an address that redirects, so the app links to the form that answers 200.
test('a plant or policy page is linked with its closing slash', () => {
  assert.equal(pagePath('peace-lily'), '/peace-lily/')
})

test('the footer and the promises link to the slash form of each policy page', () => {
  for (const { to } of [...FOOTER_LINKS, ...PROMISES]) assert.match(to, /^\/[a-z-]+\/$/, to)
})
