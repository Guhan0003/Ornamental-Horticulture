import { useEffect } from 'react'

/**
 * Where keyboard focus goes on a step.
 *
 * When the step appears, its first field takes focus, except on the very first
 * step of a fresh sheet (`focusOnMount` false), where a keyboard springing up
 * would cover half the sheet before it is read. Whenever an error about a field
 * is set (on pressing the button, or when the server answers), that field takes
 * focus, so the customer lands on what needs fixing; its message is tied to it
 * with aria-describedby and is read out there.
 *
 * `fields` maps an error's field name to a ref; `first` is the field to start on.
 */
export function useStepFocus({ focusOnMount, first, error, fields }) {
  useEffect(() => {
    if (focusOnMount) first?.current?.focus()
    // Only when the step appears.
  }, [])

  useEffect(() => {
    const field = error?.field
    if (field) fields[field]?.current?.focus()
    // On each new error, not on every render.
  }, [error])
}
