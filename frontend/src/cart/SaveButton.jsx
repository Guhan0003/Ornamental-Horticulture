import { saved, useIsSaved } from './index.js'
import '../styles/mylist.css'

export const Heart = ({ filled = false }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path
      d="M12 20.3s-7.3-4.4-8.8-9.2C2.2 7.8 4.2 4.8 7.4 4.8c2 0 3.6 1.1 4.6 2.7 1-1.6 2.6-2.7 4.6-2.7 3.2 0 5.2 3 4.2 6.3-1.5 4.8-8.8 9.2-8.8 9.2Z"
      fill={filled ? 'currentColor' : 'none'}
    />
  </svg>
)

/**
 * The ♡ that saves a plant for later: on a plant's card (`card`) and on its own
 * page. A toggle button: its name stays "Save <plant>" and `aria-pressed` says
 * whether it is saved, which is how a screen reader announces a toggle. Shown
 * for sold-out plants too: saving one is how to come back when it is in again.
 */
export default function SaveButton({ plant, card = false }) {
  const isSaved = useIsSaved(plant.slug)

  return (
    <button
      type="button"
      className={`${card ? 'card-save' : 'pl-save'}${isSaved ? ' is-saved' : ''}`}
      aria-pressed={isSaved}
      aria-label={`Save ${plant.common_name}`}
      title={isSaved ? 'Saved' : 'Save for later'}
      onClick={() => saved.toggle(plant)}
    >
      <Heart filled={isSaved} />
    </button>
  )
}
