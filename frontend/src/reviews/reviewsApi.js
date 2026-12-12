/** The customer's reviews, /api/v1/account/reviews. Every call needs them signed in. */
import { authed } from '../account/accountApi.js'

const plant = (slug) => `/reviews/plants/${encodeURIComponent(slug)}`

/** The plants that have been delivered to them, newest first, with the stars they gave each. */
export const listReviewable = () => authed('/reviews')

/** The page they write one on: the plant, what they wrote before, and the limits. */
export const getReviewForm = (slug) => authed(plant(slug))

/** Post it, or change it: `{rating, body, media}`, where media lists every file to keep. */
export const submitReview = (slug, review) => authed(plant(slug), { method: 'PUT', body: review })

/** Upload a photo. Resolves it as it will be listed on the review. */
export function addPhoto(slug, file) {
  const form = new FormData()
  form.append('file', file)
  return authed(`${plant(slug)}/photos`, { method: 'POST', body: form })
}

/** Where to send a video: `{id, url, fields}`. See upload.js. */
export const startVideo = (slug, contentType, size) =>
  authed(`${plant(slug)}/videos`, { method: 'POST', body: { content_type: contentType, size_bytes: size } })

/** The video has been sent. */
export const finishVideo = (id) => authed(`/reviews/uploads/${encodeURIComponent(id)}/done`, { method: 'POST' })

/** Take out a file that hasn't been posted. */
export const discardUpload = (id) => authed(`/reviews/uploads/${encodeURIComponent(id)}`, { method: 'DELETE' })
