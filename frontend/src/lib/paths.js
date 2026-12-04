/**
 * The address of one of the shop's own pages — a plant or a policy — with the
 * closing slash: /peace-lily/, /returns/.
 *
 * The build writes each of those pages as a folder (peace-lily/index.html), and
 * Amplify answers /peace-lily with a 301 to /peace-lily/. Google renders the app
 * and follows its links, and it will not index an address that redirects, so a
 * link to one of these pages names the slash form, the one that answers 200.
 * The crawler pages and the sitemap use the same form (server/share.js, pageUrl).
 */
export const pagePath = (slug) => `/${slug}/`
