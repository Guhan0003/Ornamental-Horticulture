/**
 * Saving a file the API sent (an invoice) to the phone or computer, with the
 * name the server gave it.
 */

/**
 * The file name from a Content-Disposition header, or `fallback`.
 * `attachment; filename="StomatalWorld-invoice-SW-261203-0001.pdf"` gives the
 * quoted name; anything that could reach outside a plain name is cut away.
 */
export function filenameFrom(disposition, fallback) {
  const match = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(String(disposition ?? ''))
  let name = match ? match[1].trim() : ''
  try {
    name = decodeURIComponent(name)
  } catch {
    /* not encoded: keep it as it is */
  }
  name = name.replace(/[\/:*?"<>|\u0000-\u001f]/g, '').replace(/^\.+/, '')
  return name || fallback
}

/**
 * Hand `blob` to the browser as a download named `name`: a link to it, clicked
 * once and taken away. The object URL is let go a moment later, once the
 * browser has started saving.
 */
export function saveBlob(blob, name, doc = document, urls = URL) {
  const url = urls.createObjectURL(blob)
  const link = doc.createElement('a')
  link.href = url
  link.download = name
  link.rel = 'noopener'
  link.style.display = 'none'
  doc.body.appendChild(link)
  link.click()
  link.remove()
  const timer = setTimeout(() => urls.revokeObjectURL(url), 30_000)
  timer?.unref?.() // in tests, never hold Node open
}

/** The invoice's name when the server's can't be read: the server's own pattern. */
export const invoiceName = (number) => (number ? `StomatalWorld-invoice-${number}.pdf` : 'StomatalWorld-invoice.pdf')

/** A downloaded response saved under the name it came with. */
export async function saveResponse(response, fallback, doc = document, urls = URL) {
  const name = filenameFrom(response.headers.get('content-disposition'), fallback)
  saveBlob(await response.blob(), name, doc, urls)
  return name
}
