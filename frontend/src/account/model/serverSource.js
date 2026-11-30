/**
 * Tests only: read a file from the backend in this repository, so a test can
 * check that a list or a limit copied from the server still matches it.
 *
 * Returns null when the backend isn't there (the frontend checked out on its
 * own), and the test that asked is skipped rather than failed.
 */
import { existsSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const BACKEND = new URL('../../../../backend/app/', import.meta.url)

export function readServerFile(relative) {
  const path = fileURLToPath(new URL(relative, BACKEND))
  return existsSync(path) ? readFileSync(path, 'utf8') : null
}

/** The quoted strings inside a Python tuple assigned to `name`, e.g. STATES = ( "a", "b", ). */
export function pythonTuple(source, name) {
  const match = new RegExp(`^${name} = \\(([\\s\\S]*?)^\\)`, 'm').exec(source)
  if (!match) return null
  return [...match[1].matchAll(/"([^"]+)"/g)].map((found) => found[1])
}
