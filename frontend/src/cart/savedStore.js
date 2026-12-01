/**
 * Saved plants (the ♡): plants a shopper wants to come back to, or to hear
 * about when they are back in stock. Built like the cart (synced.js): on the
 * phone for a guest, on the server once signed in, merged once at sign-in.
 *
 * A guest's phone keeps only the plants' addresses, newest first; the saved
 * page draws them from the shop's plant list. A signed-in customer's list comes
 * from the server with each plant's price and stock now.
 *
 * Saving and unsaving are both safe to repeat on the server, and so is its
 * merge, so a retry can never save a plant twice.
 */
import { MAX_SAVED } from './storage.js'
import { createSyncedStore, reason } from './synced.js'

export const FULL = `You can save up to ${MAX_SAVED} plants. Remove one to save another.`

/** A plant as the saved list draws it, from a shop plant or a server item. */
export const savedCard = (plant) => ({
  slug: plant.slug,
  common_name: plant.common_name,
  image: plant.image ?? { url: '', background: '' },
  price_minor: plant.price_minor ?? null,
  original_price_minor: plant.original_price_minor ?? null,
  currency: plant.currency || 'INR',
  price_note: plant.price_note || '',
  availability: plant.availability || 'in_stock',
})

const without = (items, slug) => items.filter((item) => item.slug !== slug)

export function createSavedStore({ box, session, loadRemote, locks = null }) {
  const core = createSyncedStore({
    box,
    session,
    loadRemote,
    locks,
    lockName: 'stomatalworld-saved-merge',
    // A guest's items are addresses only, until the page looks them up.
    fromLocal: (slugs) => slugs.map((slug) => ({ slug })),
    fromServer: (items) => items,
    fetchServer: (remote) => remote.listSaved(),
    async mergeLocal(remote, slugs) {
      const answer = await remote.mergeSaved(slugs)
      const missed = answer.skipped?.length ?? 0
      const kept = slugs.length - missed
      const parts = []
      if (kept > 0) parts.push(`The plants you saved on this phone are on your account now.`)
      if (answer.skipped?.some((entry) => entry.reason === 'list_full')) parts.push(FULL)
      return { server: answer.items, message: parts.join(' ') || null }
    },
    loadFailed: 'Could not load your saved plants. Check your connection and try again.',
  })

  const signedIn = () => core.getState().mode === 'account'
  const isSaved = (slug) => core.getState().items.some((item) => item.slug === slug)

  function save(plant) {
    const { slug, common_name: name } = plant
    if (isSaved(slug)) return
    if (core.getState().items.length >= MAX_SAVED) return core.say(FULL, 'error')

    if (!signedIn()) {
      core.changeLocal((slugs) => [slug, ...slugs.filter((other) => other !== slug)])
    } else {
      core.push({
        apply: (items) => [savedCard(plant), ...without(items, slug)],
        async send(remote, server) {
          const item = await remote.savePlant(slug)
          return [item, ...without(server, slug)]
        },
        failed: (error) => `Could not save ${name}. ${reason(error)}`,
      })
    }
    core.say(`${name} saved.`, 'done')
  }

  function unsave(plant) {
    const { slug, common_name: name } = plant
    if (!isSaved(slug)) return

    if (!signedIn()) {
      core.changeLocal((slugs) => slugs.filter((other) => other !== slug))
    } else {
      core.push({
        apply: (items) => without(items, slug),
        async send(remote, server) {
          await remote.unsavePlant(slug)
          return without(server, slug)
        },
        failed: (error) => `Could not remove ${name}. ${reason(error)}`,
      })
    }
    core.say(`${name} removed from your saved plants.`, 'done')
  }

  /** Save it if it is not saved, or the other way round. */
  const toggle = (plant) => (isSaved(plant.slug) ? unsave(plant) : save(plant))

  /**
   * A guest's saved plants that the shop no longer has are forgotten. An empty
   * plant list means it could not load, never that every plant is gone.
   */
  function prune(plants) {
    if (signedIn() || !Array.isArray(plants) || plants.length === 0) return
    const known = new Set(plants.map((plant) => plant.slug))
    core.changeLocal((slugs) => (slugs.every((slug) => known.has(slug)) ? slugs : slugs.filter((slug) => known.has(slug))))
  }

  return {
    getState: core.getState,
    subscribe: core.subscribe,
    isSaved,
    save,
    unsave,
    toggle,
    prune,
    reload: core.reload,
    localChanged: core.localChanged,
    dismiss: core.dismiss,
  }
}
