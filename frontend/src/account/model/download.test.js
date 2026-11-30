// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { saveBlob } from './download.js'

test('a download is saved through a link that is removed, and its address freed', async () => {
  const steps = []
  const link = {
    style: {},
    click: () => steps.push(`click ${link.download} ${link.href}`),
    remove: () => steps.push('remove'),
  }
  const doc = {
    createElement: (tag) => (steps.push(`create ${tag}`), link),
    body: { appendChild: () => steps.push('append') },
  }
  const urls = {
    createObjectURL: () => 'blob:1',
    revokeObjectURL: (href) => steps.push(`revoke ${href}`),
  }

  saveBlob(new Blob(['{}']), 'my-data.json', { document: doc, URL: urls })
  await new Promise((resolve) => setTimeout(resolve, 5))

  assert.deepEqual(steps, ['create a', 'append', 'click my-data.json blob:1', 'remove', 'revoke blob:1'])
})

test('the address is freed even if the click throws', async () => {
  const revoked = []
  const link = {
    style: {},
    click: () => {
      throw new Error('blocked')
    },
    remove: () => {},
  }
  const doc = { createElement: () => link, body: { appendChild: () => {} } }
  const urls = { createObjectURL: () => 'blob:2', revokeObjectURL: (href) => revoked.push(href) }

  assert.throws(() => saveBlob(new Blob([]), 'x.json', { document: doc, URL: urls }), /blocked/)
  await new Promise((resolve) => setTimeout(resolve, 5))
  assert.deepEqual(revoked, ['blob:2'])
})
