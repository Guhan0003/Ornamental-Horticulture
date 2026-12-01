// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { isLoginPage, pageTitle, safeNext } from './navigation.js'

test('a path on this site is followed', () => {
  assert.equal(safeNext('/account', '/x'), '/account')
  assert.equal(safeNext('/checkout?step=address', '/x'), '/checkout?step=address')
})

test('anything that could lead off the site falls back', () => {
  for (const next of [
    null,
    undefined,
    '',
    'account',
    'https://evil.example',
    '//evil.example',
    '/\\evil.example',
    'javascript:alert(1)',
    '/account\nSet-Cookie: x',
    '/ account',
  ]) {
    assert.equal(safeNext(next, '/fallback'), '/fallback', JSON.stringify(next))
  }
})

test('every account page names the shop in its title', () => {
  assert.equal(pageTitle('Your addresses'), 'Your addresses — StomatalWorld')
})

test('the sign-in page is /login, with or without the slash the host adds', () => {
  assert.equal(isLoginPage('/login'), true)
  assert.equal(isLoginPage('/login/'), true)
  for (const path of ['/', '/account', '/login/x', '/loginx', '/admin/login', '', null]) {
    assert.equal(isLoginPage(path), false, String(path))
  }
})
