// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { lockPage, lockStyles } from './scrollLock.js'

test('a classic scrollbar keeps its gutter, so the page does not change width', () => {
  assert.deepEqual(lockStyles({ gap: 17, gutterSupported: true }), {
    html: { overflow: 'hidden', scrollbarGutter: 'stable' },
    body: {},
  })
})

test('without scrollbar-gutter, the scrollbar is put back as padding', () => {
  assert.deepEqual(lockStyles({ gap: 15, gutterSupported: false }), {
    html: { overflow: 'hidden' },
    body: { paddingRight: '15px' },
  })
})

test('no scrollbar to lose: only the overflow is hidden, and no gutter appears', () => {
  for (const gutterSupported of [true, false]) {
    assert.deepEqual(lockStyles({ gap: 0, gutterSupported }), { html: { overflow: 'hidden' }, body: {} })
  }
})

/** Just enough of a document and a window for lockPage. */
function fakePage({ innerWidth, clientWidth, html = {}, body = {} }) {
  return {
    doc: { documentElement: { clientWidth, style: { ...html } }, body: { style: { ...body } } },
    win: { innerWidth },
  }
}

test('locking and unlocking puts back exactly what was there', () => {
  const { doc, win } = fakePage({
    innerWidth: 1280,
    clientWidth: 1263,
    html: { overflow: 'auto', scrollbarGutter: '', color: 'red' },
    body: { paddingRight: '4px' },
  })
  const unlock = lockPage(doc, win)
  assert.equal(doc.documentElement.style.overflow, 'hidden')
  // Node has no CSS.supports, so this takes the padding path.
  assert.equal(doc.body.style.paddingRight, '17px')

  unlock()
  assert.deepEqual(doc.documentElement.style, { overflow: 'auto', scrollbarGutter: '', color: 'red' })
  assert.deepEqual(doc.body.style, { paddingRight: '4px' })
})

test('the gutter is used where the browser has it', () => {
  globalThis.CSS = { supports: (property, value) => property === 'scrollbar-gutter' && value === 'stable' }
  try {
    const { doc, win } = fakePage({ innerWidth: 650, clientWidth: 635 })
    const unlock = lockPage(doc, win)
    assert.equal(doc.documentElement.style.scrollbarGutter, 'stable')
    assert.equal(doc.body.style.paddingRight, undefined)
    unlock()
    assert.equal(doc.documentElement.style.overflow, '')
  } finally {
    delete globalThis.CSS
  }
})
