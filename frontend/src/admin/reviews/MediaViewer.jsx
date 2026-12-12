import { useEffect, useRef } from 'react'
import { imageSrc } from '../../lib/api.js'

/** One of a review's photos, or its video, as large as the screen allows. */
export default function MediaViewer({ media, index, onMove, onClose }) {
  const dialogRef = useRef(null)
  const shown = media[index]
  const many = media.length > 1

  useEffect(() => {
    const dialog = dialogRef.current
    dialog.showModal()
    return () => dialog.close()
  }, [])

  const onKeyDown = (event) => {
    // A video's own arrow keys move through the video.
    if (event.target.tagName === 'VIDEO') return
    if (event.key === 'ArrowRight') onMove((index + 1) % media.length)
    if (event.key === 'ArrowLeft') onMove((index + media.length - 1) % media.length)
  }

  return (
    <dialog
      ref={dialogRef}
      className="rvw"
      aria-label="Photo or video"
      onKeyDown={onKeyDown}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(event) => event.target === dialogRef.current && onClose()}
    >
      {shown.kind === 'photo' ? (
        <img className="rvw__shown" src={imageSrc(shown.url)} alt={`Photo ${index + 1} of ${media.length}`} />
      ) : (
        <video key={shown.id} className="rvw__shown" src={imageSrc(shown.url)} controls playsInline autoPlay />
      )}
      <div className="rvw__bar">
        {many && (
          <button type="button" className="btn btn--glass" onClick={() => onMove((index + media.length - 1) % media.length)}>
            ← Back
          </button>
        )}
        <a className="btn btn--glass" href={imageSrc(shown.url)} target="_blank" rel="noopener noreferrer">
          Open
        </a>
        <button type="button" className="btn btn--glass" onClick={onClose}>
          Close
        </button>
        {many && (
          <button type="button" className="btn btn--glass" onClick={() => onMove((index + 1) % media.length)}>
            Next →
          </button>
        )}
      </div>
    </dialog>
  )
}
