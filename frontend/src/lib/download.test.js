import assert from 'node:assert/strict'
import { test } from 'node:test'
import { filenameFrom, invoiceName, saveBlob } from './download.js'

test('the file keeps the name the server gave it, and only a plain name', () => {
  assert.equal(
    filenameFrom('attachment; filename="StomatalWorld-invoice-SW-261203-0001.pdf"', 'invoice.pdf'),
    'StomatalWorld-invoice-SW-261203-0001.pdf',
  )
  assert.equal(filenameFrom("attachment; filename*=UTF-8''My%20invoice.pdf", 'x.pdf'), 'My invoice.pdf')
  assert.equal(filenameFrom('attachment; filename="../../etc/passwd"', 'x.pdf'), 'etcpasswd')
  assert.equal(filenameFrom(null, 'invoice.pdf'), 'invoice.pdf')
  assert.equal(filenameFrom('attachment', 'invoice.pdf'), 'invoice.pdf')
  assert.equal(invoiceName('SW-261203-0001'), 'StomatalWorld-invoice-SW-261203-0001.pdf')
  assert.equal(invoiceName(''), 'StomatalWorld-invoice.pdf')
})

test('saving clicks a link to the file once, then lets it go', () => {
  const made = []
  const doc = {
    body: { appendChild: (el) => made.push(el) },
    createElement: () => ({ style: {}, clicks: 0, click() { this.clicks += 1 }, remove() { this.removed = true } }),
  }
  const urls = { createObjectURL: () => 'blob:1', revokeObjectURL: () => {} }
  saveBlob(new Blob(['%PDF']), 'a.pdf', doc, urls)
  assert.equal(made.length, 1)
  assert.deepEqual([made[0].href, made[0].download, made[0].clicks, made[0].removed], ['blob:1', 'a.pdf', 1, true])
})
