/**
 * Reviews: the rules behind the pages, as plain functions so they are tested
 * without a browser (model.test.js).
 *
 * The server decides who may review what and how much a review holds
 * (app/services/reviews/); it sends the numbers as `limits`, so none are here.
 */
import { parseServerTime } from '../orders/model.js'

export const STARS = Object.freeze([1, 2, 3, 4, 5])

/** What each number of stars means, said beside them as they are chosen. */
export const STAR_WORDS = Object.freeze({
  1: 'Very poor',
  2: 'Poor',
  3: 'Okay',
  4: 'Good',
  5: 'Excellent',
})

/** "4 out of 5 stars", for a screen reader. */
export const starsLabel = (rating) => `${rating} out of 5 stars`

/** Few enough stars that something may be wrong with the plant. */
export const isUnhappy = (rating) => rating >= 1 && rating <= 2

/* ---------------- where things are ---------------- */

export const reviewPath = (orderId, slug) =>
  `/orders/${encodeURIComponent(orderId)}/review/${encodeURIComponent(slug)}`

/* ---------------- photos and video ---------------- */

// A file's type when the phone doesn't say: some leave it out for videos.
const TYPE_BY_ENDING = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  avif: 'image/avif',
  mp4: 'video/mp4',
  m4v: 'video/mp4',
  mov: 'video/quicktime',
  webm: 'video/webm',
}

export function fileType(file) {
  const said = String(file?.type ?? '').toLowerCase()
  // An iPhone's .m4v is an MP4 by another name.
  if (said === 'video/x-m4v') return 'video/mp4'
  if (said) return said
  return TYPE_BY_ENDING[String(file?.name ?? '').split('.').pop().toLowerCase()] ?? ''
}

const megabytes = (bytes) => Math.round(bytes / (1024 * 1024))

const count = (n, one, many) => `${n} ${n === 1 ? one : many}`

/**
 * Which of the files just chosen can be added to the ones already there
 * (`have`: [{kind}]), and what to say about the ones that can't.
 * `{take: [{file, kind, type}], notes: [text]}`.
 */
export function chooseFiles(files, have, limits) {
  const take = []
  const notes = []
  const room = {
    photo: limits.max_photos - have.filter((item) => item.kind === 'photo').length,
    video: limits.max_videos - have.filter((item) => item.kind === 'video').length,
  }
  let wrongKind = 0
  let photosLeft = 0
  let videosLeft = 0
  for (const file of files) {
    const type = fileType(file)
    const kind = limits.photo_types.includes(type) ? 'photo' : limits.video_types.includes(type) ? 'video' : null
    if (!kind) wrongKind += 1
    else if (kind === 'video' && file.size > limits.max_video_bytes) {
      notes.push(`That video is too large. Choose one under ${megabytes(limits.max_video_bytes)} MB.`)
    } else if (room[kind] <= 0) {
      if (kind === 'photo') photosLeft += 1
      else videosLeft += 1
    } else {
      room[kind] -= 1
      take.push({ file, kind, type })
    }
  }
  if (wrongKind) notes.push(`${count(wrongKind, 'file isn’t', 'files aren’t')} a photo or video we can use.`)
  if (photosLeft) notes.push(`You can add ${count(limits.max_photos, 'photo', 'photos')}, so ${count(photosLeft, 'was', 'were')} left out.`)
  if (videosLeft) notes.push(`You can add ${count(limits.max_videos, 'video', 'videos')}, so ${count(videosLeft, 'was', 'were')} left out.`)
  return { take, notes }
}

/** A video's length is checked here: the server never opens it. Null when the phone can't tell. */
export function videoTooLong(seconds, limits) {
  // Half a second's grace: a "30 second" clip is rarely exactly that.
  return seconds != null && seconds > limits.max_video_seconds + 0.5
}

/** "Up to 5 photos and a video of 30 seconds". */
export function mediaHint(limits) {
  const photos = limits.max_photos > 0 ? `up to ${count(limits.max_photos, 'photo', 'photos')}` : ''
  const video = limits.max_videos > 0 ? `a video of up to ${limits.max_video_seconds} seconds` : ''
  const text = [photos, video].filter(Boolean).join(' and ')
  return text ? `${text[0].toUpperCase()}${text.slice(1)}.` : ''
}

/** Everything the file chooser may offer. */
export const acceptedTypes = (limits) =>
  [...(limits.max_photos > 0 ? limits.photo_types : []), ...(limits.max_videos > 0 ? limits.video_types : [])].join(',')

/* ---------------- posting it ---------------- */

/**
 * What stops the review being posted, or null: `{field, message}`. `items` are
 * the photos and video on the page, each 'uploading', 'ready' or 'failed'.
 */
export function problem({ rating, body, items }, limits) {
  if (!rating) return { field: 'rating', message: 'Choose how many stars.' }
  if (body.trim().length > limits.max_body) {
    return { field: 'body', message: `Use at most ${limits.max_body} characters.` }
  }
  if (items.some((item) => item.status === 'uploading')) {
    return { field: 'media', message: 'Wait for your photos to finish uploading.' }
  }
  return null
}

/** What is sent: the stars, the words, and the files that arrived, in order. */
export const submission = ({ rating, body, items }) => ({
  rating,
  body: body.trim(),
  media: items.filter((item) => item.status === 'ready').map((item) => item.id),
})

/* ---------------- the notice on the site ---------------- */

/** How long after a delivery the site still asks. */
export const ASK_FOR_DAYS = 30
export const LATER_KEY = 'stomatalworld.reviewLater'

const DAY_MS = 24 * 60 * 60 * 1000
const laterKey = (plant) => `${plant.order_id}/${plant.plant_slug}`

/** The plants to ask about: delivered lately, not reviewed, and not put off. */
export function toAsk(plants, putOff = [], now = Date.now()) {
  return plants.filter((plant) => {
    const delivered = parseServerTime(plant.delivered_at)?.getTime()
    return (
      plant.rating == null &&
      delivered != null &&
      now - delivered < ASK_FOR_DAYS * DAY_MS &&
      !putOff.includes(laterKey(plant))
    )
  })
}

/**
 * What the notice says and where it goes: `{title, button, to}`. One plant goes
 * straight to its form; several go to the order the newest came in.
 */
export function askWords(plants) {
  const [first] = plants
  return plants.length === 1
    ? { title: `How is your ${first.plant_name}?`, button: 'Rate it', to: reviewPath(first.order_id, first.plant_slug) }
    : { title: 'How are your new plants?', button: 'Rate them', to: `/orders/${encodeURIComponent(first.order_id)}` }
}

/** The plants the customer said "not now" to, on this device. */
export function readPutOff(storage) {
  try {
    const kept = JSON.parse(storage?.getItem(LATER_KEY) ?? '[]')
    return Array.isArray(kept) ? kept.filter((key) => typeof key === 'string') : []
  } catch {
    return []
  }
}

/** "Not now": don't ask about these again. Asks again once another plant arrives. */
export function putOff(storage, plants) {
  const kept = [...new Set([...readPutOff(storage), ...plants.map(laterKey)])].slice(-100)
  try {
    storage?.setItem(LATER_KEY, JSON.stringify(kept))
  } catch {
    /* private mode: it is put off until the page is reloaded */
  }
  return kept
}
