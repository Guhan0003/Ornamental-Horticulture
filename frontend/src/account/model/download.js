/**
 * Saving a file the server sent (the customer's data export) to their device.
 *
 * A browser saves a download from a link, not from a fetch, so the file is given
 * a temporary address of its own (an object URL), clicked through a link that is
 * never shown, and the address is let go of straight after so the file's memory
 * is freed. The document and URL are passed in so the steps can be tested
 * without a browser.
 */
export function saveBlob(blob, filename, { document: doc = globalThis.document, URL: urls = globalThis.URL } = {}) {
  const href = urls.createObjectURL(blob)
  const link = doc.createElement('a')
  link.href = href
  link.download = filename
  // Some browsers only follow a link that is in the page.
  link.style.display = 'none'
  doc.body.appendChild(link)
  try {
    link.click()
  } finally {
    link.remove()
    // Revoked on the next turn rather than at once: a browser that starts the
    // download asynchronously would otherwise find the address already gone.
    setTimeout(() => urls.revokeObjectURL(href), 0)
  }
}
