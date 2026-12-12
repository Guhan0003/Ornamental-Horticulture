import { useState } from 'react'
import { imageSrc } from '../../lib/api.js'
import { StarsShown } from '../../reviews/Stars.jsx'
import { Photo } from '../orders/OrderCard.jsx'
import { indiaWhen } from '../orders/board.js'
import MediaViewer from './MediaViewer.jsx'
import { decisions, shownAs } from './model.js'

/** One review: the plant, what was said about it, the photos, who by, and what to do with it. */
export default function ReviewCard({ review, busy, error, onDecide }) {
  const [viewing, setViewing] = useState(null)

  return (
    <article className="rva-card" aria-label={`${shownAs(review)} on ${review.plant_name}`}>
      <header className="rva-card__head">
        <Photo url={review.plant_image_url} size={48} />
        <div>
          <h2>{review.plant_name}</h2>
          <StarsShown rating={review.rating} />
        </div>
        <time dateTime={review.submitted_at}>{indiaWhen(review.submitted_at)}</time>
      </header>

      {review.body ? <p className="rva-card__body">{review.body}</p> : <p className="admin__hint">No words, only stars.</p>}

      {review.media.length > 0 && (
        <ul className="rva-media">
          {review.media.map((media, index) => (
            <li key={media.id}>
              <button type="button" onClick={() => setViewing(index)} aria-label={media.kind === 'video' ? 'Play the video' : `See photo ${index + 1}`}>
                {media.kind === 'photo' ? (
                  <img src={imageSrc(media.url)} alt="" loading="lazy" />
                ) : (
                  <>
                    <video src={`${imageSrc(media.url)}#t=0.1`} muted playsInline preload="metadata" tabIndex={-1} />
                    <span className="rva-media__play" aria-hidden="true">
                      ▶
                    </span>
                  </>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}

      <p className="rva-card__who">
        <span>
          Shows as <strong>{shownAs(review)}</strong>
        </span>
        {review.order_number && (
          <span>
            {review.customer_name} · {review.order_number}
          </span>
        )}
      </p>

      {error && (
        <p className="form__error" role="alert">
          {error}
        </p>
      )}
      <div className="rva-card__buttons">
        {decisions(review.status).map(({ to, label, primary }) => (
          <button
            key={to}
            type="button"
            className={`btn ${primary ? 'btn--primary' : 'btn--ghost'}`}
            disabled={busy}
            onClick={() => onDecide(review, to)}
          >
            {label}
          </button>
        ))}
      </div>

      {viewing !== null && (
        <MediaViewer media={review.media} index={viewing} onMove={setViewing} onClose={() => setViewing(null)} />
      )}
    </article>
  )
}
