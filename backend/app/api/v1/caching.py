"""
How the public reads are kept at the CDN, shared by the plants and the shop's settings.
"""

from fastapi import Response

# Nobody in the shop waits on these any more.
#
# They used to be what every page waited for, from a server in Sydney serving
# people mostly in India, so they were kept at the CDN for a minute and then
# handed out stale for an hour while the sleeping function woke up in the
# background. That hour was the cost of never making a visitor wait eleven
# seconds — and it was paid by customers, who could be shown, and quoted on
# WhatsApp, a price that had been changed up to an hour earlier.
#
# The shop now bakes its plants in at build time instead and reads files, not
# this (frontend/scripts/build-catalogue.js), and every save asks it to rebuild
# (app/services/rebuild.py). So a price is never stale: it changes when the
# shop is rebuilt, about ninety seconds after it is saved.
#
# What still reads these:
#   - the shop, but only if a baked file is missing — the old, slower path, kept
#     as a way to degrade rather than break;
#   - anything else that asks the public API.
# The build and the dashboard both pass ?fresh=1 and are never given a copy.
#
# For those, "stale but instant" is still the right trade, so the numbers are
# left as they were. They no longer decide what a customer is charged.
EDGE_CACHE = "public, max-age=0, s-maxage=60, stale-while-revalidate=3600"


def cache_at_the_edge(response: Response, fresh: bool) -> None:
    """
    Let the CDN keep this answer, or (`fresh`) not.

    Varies on Origin whoever asks. The API tells each website whether it may read
    the answer, and the cache has to keep a separate copy for each one, and one for
    a caller that sends no origin at all (a crawler, a sitemap build), or that copy
    would be handed to a browser with no permission in it.

    Set here and not left to the CORS middleware, which adds nothing at all to a
    request that carries no origin — a crawler, or the sitemap build. When there
    is an origin the middleware appends the same header again, so the answer says
    `Vary: Origin, Origin`. That is the same list twice and every cache reads it
    as one field, so it is left alone rather than chased with another middleware.
    """
    response.headers["Vary"] = "Origin"
    response.headers["Cache-Control"] = "no-store" if fresh else EDGE_CACHE
