import { useId, useRef } from 'react'
import { imageSrc } from '../lib/api.js'
import { acceptedTypes, mediaHint } from './model.js'

/** Photos and a video: what has been added, and a tile to add more (useMedia.js does the work). */
export default function MediaPicker({ items, notes, limits, onAdd, onRemove }) {
  const id = useId()
  const inputRef = useRef(null)
  const used = (kind) => items.filter((item) => item.kind === kind && item.status !== 'failed').length
  const full = used('photo') >= limits.max_photos && used('video') >= limits.max_videos

  return (
    <div className="rv-media">
      <label className="acct-label" htmlFor={id}>
        Photos and video <span className="acct-optional">(optional)</span>
      </label>

      <ul className="rv-media__list">
        {items.map((item, index) => (
          <Tile key={item.key} item={item} position={index + 1} onRemove={() => onRemove(item.key)} />
        ))}
        {!full && (
          <li>
            <button type="button" className="rv-media__add" onClick={() => inputRef.current?.click()}>
              <span aria-hidden="true">+</span>
              Add
            </button>
          </li>
        )}
      </ul>
      <input
        id={id}
        ref={inputRef}
        className="visually-hidden"
        type="file"
        multiple
        accept={acceptedTypes(limits)}
        disabled={full}
        // The tile above is what is pressed; this one is for a screen reader's label.
        tabIndex={-1}
        onChange={(event) => {
          onAdd(event.target.files)
          // So choosing the same file again, after taking it out, is heard.
          event.target.value = ''
        }}
      />

      <p className="acct-hint">{mediaHint(limits)}</p>
      <div role="status">
        {notes.map((note) => (
          <p key={note} className="acct-field-error">
            {note}
          </p>
        ))}
      </div>
    </div>
  )
}

function Tile({ item, position, onRemove }) {
  const what = item.kind === 'video' ? 'video' : `photo ${position}`
  // The phone's own copy while it uploads; the stored one when editing.
  const src = item.file ? item.url : imageSrc(item.url)

  return (
    <li className={`rv-tile is-${item.status}`}>
      {item.kind === 'photo' ? (
        <img src={src} alt={`Your ${what}`} />
      ) : (
        // "#t" asks the browser for a picture from the video rather than a blank tile.
        <video src={`${src}#t=0.1`} muted playsInline preload="metadata" aria-label="Your video" />
      )}
      {item.kind === 'video' && <span className="rv-tile__kind">Video</span>}
      {item.status === 'uploading' && (
        <span className="rv-tile__busy" role="status">
          {item.kind === 'video' && item.progress > 0 ? `${Math.round(item.progress * 100)}%` : 'Uploading…'}
        </span>
      )}
      {item.status === 'failed' && (
        <span className="rv-tile__failed" role="alert">
          {item.error || 'It didn’t upload.'}
        </span>
      )}
      <button type="button" className="rv-tile__remove" aria-label={`Remove ${what}`} onClick={onRemove}>
        ×
      </button>
    </li>
  )
}
