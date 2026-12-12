import { useCallback, useId, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AccountPage, LoadError, Skeleton } from '../account/pages/parts/Layout.jsx'
import { usePageTitle, useResource } from '../account/pages/parts/hooks.js'
import { imageSrc } from '../lib/api.js'
import { whatsappLink } from '../lib/commerce.js'
import { useContact } from '../lib/contactStore.js'
import MediaPicker from './MediaPicker.jsx'
import { StarsInput } from './Stars.jsx'
import { isUnhappy, problem, submission } from './model.js'
import { getReviewForm, submitReview } from './reviewsApi.js'
import { useMedia } from './useMedia.js'
import '../styles/reviews.css'

/**
 * /orders/:id/review/:slug — a customer rates a plant from an order: stars,
 * words, photos and a video. Only the shop sees it until it is published.
 *
 * A page of its own rather than a dialog, like the address form: on a phone it
 * fills the screen either way, it survives a reload (choosing a video can make a
 * phone throw the page away), and the back button does what people expect.
 */
export default function ReviewPage() {
  const { id, slug } = useParams()
  const form = useResource(useCallback(() => getReviewForm(slug), [slug]))
  const back = { to: `/orders/${id}`, label: 'Your order' }
  usePageTitle(form.data ? `Rate your ${form.data.plant_name}` : 'Rate your plant')

  if (form.status !== 'ready') {
    return (
      <AccountPage title="Rate your plant" back={back}>
        {form.status === 'loading' ? (
          <Skeleton lines={5} label="Loading…" />
        ) : form.error?.status === 404 ? (
          <div className="acct-empty">
            <p className="acct-empty__title">Not yet</p>
            <p className="acct-hint">You can rate a plant once it has been delivered to you.</p>
          </div>
        ) : (
          <LoadError error={form.error} onRetry={form.reload} what="this page" />
        )}
      </AccountPage>
    )
  }

  return (
    <AccountPage title={`${form.data.review ? 'Your review of' : 'Rate your'} ${form.data.plant_name}`} back={back}>
      <ReviewForm key={slug} slug={slug} orderId={id} data={form.data} />
    </AccountPage>
  )
}

function ReviewForm({ slug, orderId, data }) {
  const navigate = useNavigate()
  const base = useId()
  const { review, limits } = data
  const [rating, setRating] = useState(review?.rating ?? 0)
  const [body, setBody] = useState(review?.body ?? '')
  const media = useMedia(slug, review?.media ?? [], limits)
  const [tried, setTried] = useState(false)
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(null)
  const starsRef = useRef(null)
  const bodyRef = useRef(null)

  const draft = { rating, body, items: media.items }
  const wrong = tried ? problem(draft, limits) : null

  async function submit(event) {
    event.preventDefault()
    if (saving) return
    setTried(true)
    const found = problem(draft, limits)
    if (found) {
      const field = { rating: starsRef, body: bodyRef }[found.field]
      field?.current?.focus()
      return
    }
    setSaving(true)
    setFailed(null)
    try {
      await submitReview(slug, submission(draft))
    } catch (error) {
      setFailed(error.message || 'Something went wrong. Please try again.')
      setSaving(false)
      return
    }
    navigate(`/orders/${orderId}`, {
      replace: true,
      state: { notice: `Thank you! Your review of ${data.plant_name} has been sent to the shop.` },
    })
  }

  return (
    <form className="rv-form" onSubmit={submit} noValidate>
      <p className="rv-form__plant">
        {data.plant_image_url && <img src={imageSrc(data.plant_image_url)} alt="" />}
        <span>{data.plant_name}</span>
      </p>

      <div>
        <StarsInput
          value={rating}
          onChange={setRating}
          firstRef={starsRef}
          invalid={wrong?.field === 'rating'}
          describedBy={`${base}-rating-error`}
        />
        <p id={`${base}-rating-error`} className="acct-field-error" role="alert">
          {wrong?.field === 'rating' ? wrong.message : ''}
        </p>
        {isUnhappy(rating) && <PutItRight plant={data.plant_name} />}
      </div>

      <div>
        <label className="acct-label" htmlFor={`${base}-body`}>
          Your review <span className="acct-optional">(optional)</span>
        </label>
        <textarea
          id={`${base}-body`}
          ref={bodyRef}
          className="acct-input rv-form__body"
          rows={5}
          maxLength={limits.max_body}
          placeholder="How did it arrive? How is it doing?"
          value={body}
          onChange={(event) => setBody(event.target.value)}
        />
      </div>

      {(limits.max_photos > 0 || limits.max_videos > 0) && (
        <MediaPicker items={media.items} notes={media.notes} limits={limits} onAdd={media.add} onRemove={media.remove} />
      )}

      <p className="acct-hint">
        We read every review first. If we publish yours, it will show as{' '}
        <strong>{[data.author_name, data.author_city].filter(Boolean).join(', ')}</strong>.
      </p>

      <div>
        {(failed || (wrong && wrong.field !== 'rating')) && (
          <p className="acct-field-error" role="alert">
            {failed || wrong.message}
          </p>
        )}
        <button type="submit" className="acct-button acct-button--primary rv-form__post" aria-busy={saving || undefined} disabled={saving}>
          {saving ? 'Sending…' : review ? 'Save changes' : 'Post review'}
        </button>
      </div>
    </form>
  )
}

/** Few stars usually mean something is wrong with the plant, and there are 48 hours to say so. */
function PutItRight({ plant }) {
  useContact()
  const link = whatsappLink(`Hi! Something is wrong with my ${plant}.`)
  return (
    <p className="rv-form__wrong">
      Sorry to hear that. If it arrived damaged, tell us within 48 hours and we’ll replace it or refund you.{' '}
      {link && (
        <a href={link} target="_blank" rel="noreferrer">
          Message us on WhatsApp
        </a>
      )}
    </p>
  )
}
