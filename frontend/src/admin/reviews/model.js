/**
 * The dashboard's Reviews screen: the words behind it, as plain functions
 * (model.test.js). What a status means and who may change it is the server's
 * (app/services/reviews/moderation.py).
 */

/** The lists, in the order of the buttons along the top. */
export const LISTS = Object.freeze([
  { status: 'pending', label: 'Waiting', empty: 'No reviews waiting', hint: 'A review shows up here as soon as a customer posts one.' },
  { status: 'published', label: 'Published', empty: 'Nothing published yet', hint: 'Reviews you publish are kept here.' },
  { status: 'hidden', label: 'Hidden', empty: 'Nothing hidden', hint: 'Reviews you hide are kept here, where only you can see them.' },
])

export const listFor = (status) => LISTS.find((list) => list.status === status) ?? LISTS[0]

/** The buttons a review has: what it could become. */
export function decisions(status) {
  const publish = { to: 'published', label: 'Publish', primary: true }
  const hide = { to: 'hidden', label: 'Hide', primary: false }
  if (status === 'published') return [hide]
  if (status === 'hidden') return [publish]
  return [publish, hide]
}

/** "Asha, Chennai": who it is shown as. */
export const shownAs = (review) => [review.author_name, review.author_city].filter(Boolean).join(', ') || 'A customer'

/** Said once it is done: "Published: Asha's review of Peace Lily." */
export function decidedText(review) {
  const word = review.status === 'published' ? 'Published' : 'Hidden'
  return `${word}: ${review.author_name || 'a customer'}’s review of ${review.plant_name}.`
}

/** The counts after one review moves from `from` to `to`, before the server is asked again. */
export function moved(counts, from, to) {
  if (!counts || from === to) return counts
  return { ...counts, [from]: Math.max(0, counts[from] - 1), [to]: counts[to] + 1 }
}

/** A list with more of it added, each review once (one edited meanwhile moves up the list). */
export function appended(items, more) {
  const have = new Set(items.map((review) => review.id))
  return [...items, ...more.filter((review) => !have.has(review.id))]
}
