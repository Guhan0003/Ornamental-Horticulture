// Run with `npm test`.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { STATES, STATES_AND_UNION_TERRITORIES, UNION_TERRITORIES, isState } from './states.js'
import { pythonTuple, readServerFile } from './serverSource.js'

const server = readServerFile('services/accounts/pincode.py')

test('28 states and 8 union territories, none twice', () => {
  assert.equal(STATES.length, 28)
  assert.equal(UNION_TERRITORIES.length, 8)
  assert.equal(new Set(STATES_AND_UNION_TERRITORIES).size, 36)
})

test('the lists are spelt and ordered exactly as the server stores them', { skip: !server && 'no backend here' }, () => {
  assert.deepEqual([...STATES], pythonTuple(server, 'STATES'))
  assert.deepEqual([...UNION_TERRITORIES], pythonTuple(server, 'UNION_TERRITORIES'))
})

test('the spellings people get wrong are the ones the server keeps', () => {
  for (const name of ['Odisha', 'Puducherry', 'Uttarakhand', 'Delhi', 'Dadra and Nagar Haveli and Daman and Diu']) {
    assert.ok(isState(name), name)
  }
  for (const name of ['Orissa', 'Pondicherry', 'New Delhi', 'tamil nadu', 'Tamil Nadu ', '']) {
    assert.equal(isState(name), false, name)
  }
})

test('the lists cannot be changed by whoever imports them', () => {
  assert.throws(() => STATES.push('Atlantis'))
  assert.equal(isState('Atlantis'), false)
})
