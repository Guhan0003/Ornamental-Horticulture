import { useState } from 'react'
import { AVAILABILITY } from '../../lib/commerce.js'
import {
  LABEL_MAX,
  MAX_SIZES,
  NOTE_MAX,
  SKU_MAX,
  addSize,
  moveSize,
  ownDetails,
  priceSummary,
  removeSize,
  updateSize,
  withPlantPrices,
} from '../sizes.js'

/**
 * Pot sizes, at the foot of "Price & availability".
 *
 * A plant sold in one size shows one quiet line and nothing to fill in: its
 * price is the price above, as it always was. Only once a second size is added
 * does the list open, and even then the default size's price stays in the
 * fields above (it is the plant's price); its card here holds only what the
 * plant has no field for.
 *
 * `sizes` is null for a plant not saved yet, or when its sizes could not be
 * read; either way nothing about them is sent.
 */
export default function SizesField({ sizes, plant, onChange, onMakeDefault, errors, isNew, loadError }) {
  const [open, setOpen] = useState(false)

  if (isNew) {
    return (
      <p className="sizes-note">
        Sold in one size. Once the plant is saved, you can add more pot sizes here.
      </p>
    )
  }
  if (!sizes) {
    return (
      <p className="sizes-note field__warn" role="status">
        The pot sizes could not be loaded ({loadError}), so they are left as they are. Price changes
        above still save. Reload the page to edit the sizes.
      </p>
    )
  }

  const hasErrors = Object.keys(errors).some(
    (key) => key === 'sizes' || sizes.some((size) => key.startsWith(`${size.key}.`)),
  )
  const several = sizes.length > 1

  if (!several && !open && !hasErrors) {
    const details = ownDetails(sizes[0])
    return (
      <div className="sizes-one">
        <p>
          <strong>Sold in one size</strong>
          {details && <> · {details}</>}. Add sizes only if this plant comes in more than one pot.
        </p>
        <div className="sizes-one__actions">
          <button
            type="button"
            className="btn btn--ghost btn--small"
            onClick={() => {
              setOpen(true)
              onChange(addSize(sizes))
            }}
          >
            + Add a size
          </button>
          <button type="button" className="btn btn--ghost btn--small" onClick={() => setOpen(true)}>
            Name, SKU or stock
          </button>
        </div>
      </div>
    )
  }

  const shown = withPlantPrices(sizes, plant)
  const error = (size, field) => errors[`${size.key}.${field}`]

  function remove(size, index) {
    const name = size.label.trim() || `Size ${index + 1}`
    if (
      size.id != null &&
      !window.confirm(`Remove “${name}”?\n\nWhen you save, it is taken out of any cart it is in.`)
    ) {
      return
    }
    onChange(removeSize(sizes, size.key))
  }

  return (
    <fieldset className="subgroup sizes">
      <legend>Pot sizes</legend>
      <small className="sizes__hint">
        {several
          ? 'Each size is a choice on the plant’s page. The default size is the one shown first; its price is the one above.'
          : 'One size: its price is the one above. A name is only needed once there are two.'}
      </small>
      {errors.sizes && (
        <p className="form__error" role="alert">
          {errors.sizes}
        </p>
      )}

      <ol className="sizes__list">
        {shown.map((size, index) => {
          const name = size.label.trim() || `Size ${index + 1}`
          const id = `size-${size.key}`
          return (
            <li className={`size-card${size.is_default ? ' is-default' : ''}`} key={size.key}>
              <div className="size-card__head">
                <span className="size-card__number">{index + 1}</span>
                {size.is_default ? (
                  <span className="size-card__badge">Default</span>
                ) : (
                  <button
                    type="button"
                    className="btn btn--ghost btn--small"
                    onClick={() => onMakeDefault(size.key)}
                    aria-label={`Make ${name} the default size`}
                  >
                    Make default
                  </button>
                )}
                <div className="size-card__actions">
                  <button
                    type="button"
                    className="btn btn--icon"
                    onClick={() => onChange(moveSize(sizes, size.key, -1))}
                    disabled={index === 0}
                    aria-label={`Move ${name} up`}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="btn btn--icon"
                    onClick={() => onChange(moveSize(sizes, size.key, 1))}
                    disabled={index === sizes.length - 1}
                    aria-label={`Move ${name} down`}
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    className="btn btn--icon btn--danger"
                    onClick={() => remove(size, index)}
                    disabled={size.is_default}
                    title={size.is_default ? 'Make another size the default first' : undefined}
                    aria-label={`Remove ${name}`}
                  >
                    ×
                  </button>
                </div>
              </div>

              <div className="form-grid">
                <Text
                  id={`${id}-label`}
                  label={several ? 'Name *' : 'Name (optional)'}
                  value={size.label}
                  onChange={(label) => onChange(updateSize(sizes, size.key, { label }))}
                  placeholder="6-inch pot"
                  maxLength={LABEL_MAX}
                  error={error(size, 'label')}
                />

                {!size.is_default && (
                  <Money
                    id={`${id}-price`}
                    label="Price"
                    value={size.price}
                    onChange={(price) => onChange(updateSize(sizes, size.key, { price }))}
                    placeholder="599"
                    error={error(size, 'price')}
                    help="Empty: “Ask for the price”."
                  />
                )}
              </div>

              {size.is_default ? (
                <p className="size-card__price">
                  {priceSummary(size)}
                  <small>Set in the price fields above.</small>
                </p>
              ) : (
                <>
                  <div className="form-grid">
                    <Money
                      id={`${id}-original`}
                      label="Original price (optional)"
                      value={size.original_price}
                      onChange={(original_price) => onChange(updateSize(sizes, size.key, { original_price }))}
                      placeholder="699"
                      error={error(size, 'original_price')}
                      help="Shown struck through."
                    />
                    <Text
                      id={`${id}-note`}
                      label="What the price includes"
                      value={size.price_note}
                      onChange={(price_note) => onChange(updateSize(sizes, size.key, { price_note }))}
                      placeholder="with white decor pot"
                      maxLength={NOTE_MAX}
                      error={error(size, 'price_note')}
                    />
                  </div>

                  <div className="field">
                    <span id={`${id}-availability`}>Availability</span>
                    <div className="segmented" role="radiogroup" aria-labelledby={`${id}-availability`}>
                      {AVAILABILITY.map(({ value, label }) => (
                        <button
                          key={value}
                          type="button"
                          role="radio"
                          aria-checked={size.availability === value}
                          className={size.availability === value ? 'is-selected' : ''}
                          onClick={() => onChange(updateSize(sizes, size.key, { availability: value }))}
                        >
                          {label}
                        </button>
                      ))}
                    </div>
                    {error(size, 'availability') && (
                      <em className="field__error">{error(size, 'availability')}</em>
                    )}
                  </div>
                </>
              )}

              <div className="form-grid">
                <Text
                  id={`${id}-stock`}
                  label="Stock (optional)"
                  value={size.stock}
                  onChange={(stock) => onChange(updateSize(sizes, size.key, { stock }))}
                  placeholder="Not counted"
                  inputMode="numeric"
                  maxLength={7}
                  error={error(size, 'stock')}
                  help="Leave empty if you don’t count them. 0 shows it as sold out."
                />
                <Text
                  id={`${id}-sku`}
                  label="SKU (optional)"
                  value={size.sku}
                  onChange={(sku) => onChange(updateSize(sizes, size.key, { sku }))}
                  placeholder="PL-6"
                  maxLength={SKU_MAX}
                  error={error(size, 'sku')}
                  help="Your own code for it. No two sizes can share one."
                />
              </div>
            </li>
          )
        })}
      </ol>

      <div className="sizes__foot">
        {sizes.length < MAX_SIZES && (
          <button type="button" className="btn btn--ghost" onClick={() => onChange(addSize(sizes))}>
            + Add a size
          </button>
        )}
        {!several && !hasErrors && (
          <button type="button" className="btn btn--ghost" onClick={() => setOpen(false)}>
            Done
          </button>
        )}
      </div>
    </fieldset>
  )
}

function Text({ id, label, value, onChange, error, help, ...input }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={Boolean(error)}
        aria-describedby={error || help ? `${id}-help` : undefined}
        {...input}
      />
      {error ? (
        <em className="field__error" id={`${id}-help`}>{error}</em>
      ) : (
        help && <small id={`${id}-help`}>{help}</small>
      )}
    </div>
  )
}

function Money({ id, label, value, onChange, error, help, placeholder }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className={`money-input${error ? ' is-invalid' : ''}`}>
        <span className="money-input__symbol" aria-hidden="true">₹</span>
        <input
          id={id}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          inputMode="decimal"
          placeholder={placeholder}
          maxLength={10}
          aria-invalid={Boolean(error)}
          aria-describedby={error || help ? `${id}-help` : undefined}
        />
      </div>
      {error ? (
        <em className="field__error" id={`${id}-help`}>{error}</em>
      ) : (
        help && <small id={`${id}-help`}>{help}</small>
      )}
    </div>
  )
}
