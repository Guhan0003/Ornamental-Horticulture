import { useId, useState } from 'react'
import { STARS, STAR_WORDS, starsLabel } from './model.js'

function Star({ full }) {
  return (
    <svg className={`rv-star${full ? ' is-full' : ''}`} viewBox="0 0 24 24" aria-hidden="true">
      <path d="m12 3.2 2.7 5.6 6.1.9-4.4 4.3 1 6.1-5.4-2.9-5.4 2.9 1-6.1-4.4-4.3 6.1-.9L12 3.2Z" />
    </svg>
  )
}

/** A rating, to read. */
export function StarsShown({ rating }) {
  return (
    <span className="rv-stars" role="img" aria-label={starsLabel(rating)}>
      {STARS.map((n) => (
        <Star key={n} full={n <= rating} />
      ))}
    </span>
  )
}

/**
 * Five stars to choose from. Radio buttons underneath, so the arrow keys and a
 * screen reader work them as any other choice.
 */
export function StarsInput({ value, onChange, invalid = false, describedBy, firstRef }) {
  const name = useId()
  const [over, setOver] = useState(0)
  const shown = over || value

  return (
    <fieldset
      className="rv-rate"
      aria-invalid={invalid || undefined}
      aria-describedby={describedBy}
      onPointerLeave={() => setOver(0)}
    >
      <legend className="acct-label">How many stars?</legend>
      <div className="rv-rate__row">
        {STARS.map((n) => (
          <label
            key={n}
            className="rv-rate__star"
            // A finger has no hover: it would leave the stars lit after lifting.
            onPointerEnter={(event) => event.pointerType === 'mouse' && setOver(n)}
          >
            <input
              ref={n === 1 ? firstRef : undefined}
              className="visually-hidden"
              type="radio"
              name={name}
              value={n}
              checked={value === n}
              onChange={() => onChange(n)}
            />
            <Star full={n <= shown} />
            <span className="visually-hidden">
              {n} {n === 1 ? 'star' : 'stars'}: {STAR_WORDS[n]}
            </span>
          </label>
        ))}
        <span className="rv-rate__word" aria-hidden="true">
          {STAR_WORDS[shown] ?? ''}
        </span>
      </div>
    </fieldset>
  )
}
