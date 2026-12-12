/**
 * Getting a photo or a video from the phone to where it is kept.
 *
 * A photo goes to the API, shrunk here first, which shrinks it again and takes out
 * where it was taken. A video is too big for that: the API says where to send it
 * (in production, straight to the private S3 bucket) and the phone sends it there.
 */
import { imageSrc } from '../lib/api.js'
import { MAX_UPLOAD_BYTES, prepareImage } from '../lib/prepareImage.js'
import { addPhoto, finishVideo, startVideo } from './reviewsApi.js'

export async function uploadPhoto(slug, file) {
  const prepared = await prepareImage(file)
  if (prepared.size > MAX_UPLOAD_BYTES) throw new Error('That photo is too large.')
  return addPhoto(slug, prepared)
}

/** `onProgress` hears 0 to 1 as it goes. Aborting `signal` stops it. */
export async function uploadVideo(slug, file, type, { onProgress, signal } = {}) {
  const ticket = await startVideo(slug, type, file.size)
  await send(ticket, file, { onProgress, signal })
  return finishVideo(ticket.id)
}

// XMLHttpRequest, because fetch can't say how far an upload has got.
function send({ url, fields }, file, { onProgress, signal }) {
  return new Promise((resolve, reject) => {
    const form = new FormData()
    for (const [name, value] of Object.entries(fields)) form.append(name, value)
    // S3 ignores anything after the file, so it goes last.
    form.append('file', file)

    const request = new XMLHttpRequest()
    const failed = () => reject(new Error('The video didn’t upload. Check your connection and try again.'))
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress?.(event.loaded / event.total)
    }
    request.onload = () => (request.status >= 200 && request.status < 300 ? resolve() : failed())
    request.onerror = failed
    request.onabort = () => reject(new DOMException('Stopped', 'AbortError'))
    signal?.addEventListener('abort', () => request.abort())
    // In development the address is a path on the API; imageSrc completes it.
    request.open('POST', imageSrc(url))
    request.send(form)
  })
}

/** How long a video is, in seconds, or null when this browser can't tell. */
export function videoSeconds(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file)
    const video = document.createElement('video')
    const done = (seconds) => {
      clearTimeout(timer)
      URL.revokeObjectURL(url)
      resolve(Number.isFinite(seconds) && seconds > 0 ? seconds : null)
    }
    // A phone that never answers mustn't hold up the review.
    const timer = setTimeout(() => done(null), 5000)
    video.preload = 'metadata'
    video.onloadedmetadata = () => done(video.duration)
    video.onerror = () => done(null)
    video.src = url
  })
}
