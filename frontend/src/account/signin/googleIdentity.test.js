// Run with `npm test`.
import assert from 'node:assert/strict'
import { afterEach, beforeEach, mock, test } from 'node:test'
import {
  GSI_SRC,
  buttonOptions,
  buttonWidth,
  initializeGoogle,
  isDarkScheme,
  loadGoogleIdentity,
  resetForTests,
  setCredentialHandler,
} from './googleIdentity.js'

/** A document with just enough of a <head> to take a script tag. */
function fakeDocument() {
  const scripts = []
  return {
    scripts,
    createElement: (tag) => {
      const element = { tag, removed: false, remove() { this.removed = true } }
      return element
    },
    head: { appendChild: (element) => scripts.push(element) },
  }
}

const fakeId = () => ({ calls: [], initialize(options) { this.calls.push(options) } })

beforeEach(() => {
  resetForTests()
  mock.timers.enable({ apis: ['setTimeout'] })
})
afterEach(() => mock.timers.reset())

test('one script tag, shared by everyone who asks while it loads', async () => {
  const doc = fakeDocument()
  const win = {}
  const first = loadGoogleIdentity({ doc, win })
  const second = loadGoogleIdentity({ doc, win })
  assert.equal(first, second)
  assert.equal(doc.scripts.length, 1)
  assert.equal(doc.scripts[0].src, GSI_SRC)
  assert.equal(doc.scripts[0].async, true)

  const id = fakeId()
  win.google = { accounts: { id } }
  doc.scripts[0].onload()
  assert.equal(await first, id)
  assert.equal(await second, id)
})

test('already on the page: no script tag at all', async () => {
  const doc = fakeDocument()
  const id = fakeId()
  assert.equal(await loadGoogleIdentity({ doc, win: { google: { accounts: { id } } } }), id)
  assert.equal(doc.scripts.length, 0)
})

test('a failed load is reported, the tag removed, and the next try starts again', async () => {
  const doc = fakeDocument()
  const win = {}
  const first = loadGoogleIdentity({ doc, win })
  doc.scripts[0].onerror()
  await assert.rejects(first, /could not be loaded/)
  assert.equal(doc.scripts[0].removed, true)

  const again = loadGoogleIdentity({ doc, win })
  assert.notEqual(again, first)
  assert.equal(doc.scripts.length, 2)
  win.google = { accounts: { id: fakeId() } }
  doc.scripts[1].onload()
  await again
})

test('a script that never answers times out', async () => {
  const doc = fakeDocument()
  const loading = loadGoogleIdentity({ doc, win: {}, timeoutMs: 1000 })
  mock.timers.tick(1000)
  await assert.rejects(loading, /too long/)
})

test('a script that loads without Google in it is a failure', async () => {
  const doc = fakeDocument()
  const loading = loadGoogleIdentity({ doc, win: {} })
  doc.scripts[0].onload()
  await assert.rejects(loading, /did not start/)
})

test('initialize is called once per client ID, as a popup, with no auto-select', () => {
  const id = fakeId()
  initializeGoogle(id, 'client-1')
  initializeGoogle(id, 'client-1')
  assert.equal(id.calls.length, 1)
  const [options] = id.calls
  assert.equal(options.client_id, 'client-1')
  assert.equal(options.ux_mode, 'popup')
  assert.equal(options.use_fedcm_for_prompt, true)
  assert.equal(options.auto_select, false)
})

test('the credential goes to the button showing now, and to nobody after it stops', () => {
  const id = fakeId()
  initializeGoogle(id, 'client-1')
  const got = []
  const stop = setCredentialHandler((credential) => got.push(credential))
  id.calls[0].callback({ credential: 'jwt-1' })
  stop()
  id.calls[0].callback({ credential: 'jwt-2' })
  assert.deepEqual(got, ['jwt-1'])
})

test('a stale stop does not unhook a newer button', () => {
  const id = fakeId()
  initializeGoogle(id, 'client-1')
  const got = []
  const stopOld = setCredentialHandler(() => got.push('old'))
  setCredentialHandler(() => got.push('new'))
  stopOld()
  id.calls[0].callback({ credential: 'jwt' })
  assert.deepEqual(got, ['new'])
})

test('the button fits Google’s limits', () => {
  assert.equal(buttonWidth(320.4), 320)
  assert.equal(buttonWidth(120), 200)
  assert.equal(buttonWidth(900), 400)
  assert.equal(buttonWidth(undefined), 200)
})

test('the theme follows the surface it sits on', () => {
  assert.equal(isDarkScheme('light'), false)
  assert.equal(isDarkScheme('normal'), false)
  assert.equal(isDarkScheme('dark'), true)
  assert.equal(isDarkScheme('light dark', false), false)
  assert.equal(isDarkScheme('light dark', true), true)
  assert.equal(buttonOptions({ dark: true, width: 300 }).theme, 'filled_black')
  assert.deepEqual(buttonOptions({ dark: false, width: 300 }), {
    type: 'standard',
    theme: 'outline',
    size: 'large',
    text: 'continue_with',
    shape: 'pill',
    logo_alignment: 'left',
    width: 300,
  })
})
