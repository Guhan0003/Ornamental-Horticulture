/**
 * Holding the page still behind the open sign-in sheet, without changing its width.
 *
 * Hiding the page's overflow takes its scrollbar away. On Windows that scrollbar
 * is 15 to 17 pixels wide, so the page would widen by that much the moment the
 * sheet opens and narrow again when it closes, and anything laid out from the
 * page's width (the photo row on a plant page, which re-snaps to its new width;
 * everything fixed to the window) would move with it. Worse, anything that
 * reacts to that move can set off another, and the sheet is seen to shake.
 *
 * So the space the scrollbar took is kept: `scrollbar-gutter: stable` on the
 * root holds the gutter open while the overflow is hidden, and nothing on the
 * page changes width at all. Where the browser has no scrollbar-gutter, the
 * old way stands in: the scrollbar's width put back as padding on the body.
 * A page with no classic scrollbar to lose (a phone, a Mac, a short page)
 * only has its overflow hidden, so no gutter appears that was not there.
 *
 * The overflow is hidden on <html> rather than <body>: the window takes its
 * overflow from <html> directly, and from <body> only while <html> leaves its
 * own visible, which a stylesheet could change.
 */

/**
 * The inline styles that lock the page, for `gap` pixels of scrollbar (the
 * window's width less the page's), as `{html, body}` maps of style properties.
 */
export function lockStyles({ gap, gutterSupported }) {
  const html = { overflow: 'hidden' }
  const body = {}
  if (gap > 0) {
    if (gutterSupported) html.scrollbarGutter = 'stable'
    else body.paddingRight = `${gap}px`
  }
  return { html, body }
}

/** Whether this browser keeps a scrollbar's gutter when told to. */
export const gutterSupported = () => Boolean(globalThis.CSS?.supports?.('scrollbar-gutter', 'stable'))

/**
 * Lock the page and return the function that puts it back as it was. Only the
 * properties set here are touched, each restored to its own earlier value.
 */
export function lockPage(doc = document, win = window) {
  const { documentElement: html, body } = doc
  const styles = lockStyles({ gap: win.innerWidth - html.clientWidth, gutterSupported: gutterSupported() })
  const restores = [apply(html, styles.html), apply(body, styles.body)]
  return () => restores.forEach((restore) => restore())
}

function apply(element, styles) {
  const before = Object.fromEntries(Object.keys(styles).map((name) => [name, element.style[name] ?? '']))
  Object.assign(element.style, styles)
  return () => Object.assign(element.style, before)
}
