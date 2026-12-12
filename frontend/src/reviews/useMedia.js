import { useCallback, useEffect, useRef, useState } from 'react'
import { chooseFiles, videoTooLong } from './model.js'
import { discardUpload } from './reviewsApi.js'
import { uploadPhoto, uploadVideo, videoSeconds } from './upload.js'

let nextKey = 0

/** A file the review already has, as the page's list holds it. */
const saved = (media) => ({ key: media.id, id: media.id, kind: media.kind, url: media.url, status: 'ready', saved: true })

/**
 * The photos and video on a review's page: `{items, notes, add, remove}`.
 *
 * Each is uploaded as soon as it is chosen, one after another so a weak
 * connection is never asked for six at once, and posted with the review later.
 * An item is `{key, kind, url, status, progress, error, id, saved}`; `url` is the
 * phone's own copy until it has been saved.
 */
export function useMedia(slug, media, limits) {
  const [items, setItems] = useState(() => media.map(saved))
  const [notes, setNotes] = useState([])
  const itemsRef = useRef(items)
  const queue = useRef(Promise.resolve())
  const stop = useRef(null)

  const change = useCallback((update) => {
    itemsRef.current = update(itemsRef.current)
    setItems(itemsRef.current)
  }, [])

  const patch = useCallback(
    (key, fields) => change((now) => now.map((item) => (item.key === key ? { ...item, ...fields } : item))),
    [change],
  )

  // Leaving the page stops whatever is still uploading, and lets go of the previews.
  useEffect(() => {
    stop.current = new AbortController()
    return () => {
      stop.current.abort()
      for (const item of itemsRef.current) if (item.file) URL.revokeObjectURL(item.url)
    }
  }, [])

  const upload = useCallback(
    async (item) => {
      const signal = stop.current.signal
      // Taken out, or the page left, before its turn came.
      const gone = () => signal.aborted || !itemsRef.current.some((now) => now.key === item.key)
      if (gone()) return
      try {
        if (item.kind === 'video' && videoTooLong(await videoSeconds(item.file), limits)) {
          throw new Error(`That video is too long. Choose one of up to ${limits.max_video_seconds} seconds.`)
        }
        const arrived =
          item.kind === 'photo'
            ? await uploadPhoto(slug, item.file)
            : await uploadVideo(slug, item.file, item.type, {
                signal,
                onProgress: (progress) => patch(item.key, { progress }),
              })
        if (gone()) discardUpload(arrived.id).catch(() => {})
        else patch(item.key, { status: 'ready', id: arrived.id, progress: 1 })
      } catch (error) {
        if (!gone()) patch(item.key, { status: 'failed', error: error.message })
      }
    },
    [slug, limits, patch],
  )

  const add = useCallback(
    (files) => {
      const { take, notes: said } = chooseFiles(Array.from(files ?? []), itemsRef.current.filter((item) => item.status !== 'failed'), limits)
      setNotes(said)
      const added = take.map(({ file, kind, type }) => ({
        key: `new-${++nextKey}`,
        kind,
        type,
        file,
        url: URL.createObjectURL(file),
        status: 'uploading',
        progress: 0,
      }))
      change((now) => [...now, ...added])
      for (const item of added) queue.current = queue.current.then(() => upload(item))
    },
    [change, limits, upload],
  )

  const remove = useCallback(
    (key) => {
      const item = itemsRef.current.find((now) => now.key === key)
      if (!item) return
      change((now) => now.filter((other) => other.key !== key))
      setNotes([])
      if (item.file) URL.revokeObjectURL(item.url)
      // One the review already has is only taken out when the review is saved.
      if (item.id && !item.saved) discardUpload(item.id).catch(() => {})
    },
    [change],
  )

  return { items, notes, add, remove }
}
