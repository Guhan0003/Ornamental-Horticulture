# Backend — StomatalWorld

FastAPI + SQLAlchemy. Serves the public plant pages and the admin dashboard's API.

## Running

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # set ADMIN_EMAIL and ADMIN_PASSWORD
alembic upgrade head          # create or update the database tables
python scripts/seed.py        # add the Peace Lily (skipped if it's already there)
uvicorn app.main:app --reload
```

- API: http://localhost:8000
- Interactive docs: http://localhost:8000/docs
- Health check: http://localhost:8000/health

Run all commands from inside `backend/`: the app reads `.env` and the SQLite file from the
current directory.

## The API

| | |
|---|---|
| `GET /api/v1/plants` | Every plant, A–Z, as a summary (name, photo, address, price). Public. |
| `GET /api/v1/plants/{slug}` | One plant, with everything its page needs, and three suggestions. Public. |
| `POST /api/v1/plants/{slug}/view` | The page was shown to someone: one scan. Sent by the page as a beacon, answers `204`, counts after the response. Public. |
| `POST /api/v1/plants/{slug}/tap` | The WhatsApp order button was pressed. Same shape as `/view`. Public. |
| `POST /api/v1/plants` | Add a plant. Admin. |
| `PATCH /api/v1/plants/{slug}` | Edit a plant; omitted fields are left alone. The slug can't change. Admin. |
| `DELETE /api/v1/plants/{slug}` | Delete a plant and retire its address for good. Admin. |
| `GET /api/v1/settings` | The shop's contact details, as saved in the dashboard. Public: every page builds its call and WhatsApp buttons from them. |
| `PUT /api/v1/settings` | Save all five contact details at once. Admin. |
| `GET /api/v1/views` | Scans and WhatsApp taps per plant — all time, the last `days` (30), and today. Admin. |
| `GET /api/v1/views/{slug}` | One plant, day by day, with the quiet days as zero. Admin. |
| `POST /api/v1/media` | Upload a photo; returns its URL, a blurred preview and a backdrop colour. Admin. |
| `POST /api/v1/auth/login` · `GET /api/v1/auth/me` | The single admin login. |

The two public reads — the list and a plant — are kept at the CDN for a minute, and
served stale for an hour after that while a fresh copy is fetched, because the server
sleeps and waking it was measured at up to 11 seconds (`api/v1/caching.py`). `?fresh=1`
skips that, and the dashboard always asks that way. Nothing that counts, writes or
belongs to the admin is ever cached. **Scans are counted by `POST /{slug}/view`, not by
reading the plant** — a request the CDN answers never reaches the server. Tests guard
both halves of that.

## A plant

One row in `plants`, shaped like the page. The nested parts are JSON columns whose shape
is enforced by the Pydantic schemas in `app/schemas/plant.py`:

```jsonc
{
  "slug": "peace-lily",                       // permanent address, set once
  "common_name": "Peace Lily",                // required
  "scientific_name": "Spathiphyllum wallisii",
  "image": { "url": "…", "alt": "…", "placeholder": "data:image/webp;base64,…", "background": "#bebfc4" },  // the cover: the thumbnail everywhere
  "gallery": [ { "url": "…", "alt": "…", "placeholder": "…", "background": "…" } ],  // more photos, in swiping order, up to 11
  "profile": {                                // every part optional
    "environment": "Indoor",
    "light": { "label": "…", "note": "…", "ideal": [1, 2], "tolerates": [0] },
    "landscape_use": { "items": ["…"], "note": "…" },
    "home_use": { "items": ["…"], "note": "…" }
  },
  "snap": "…",                                // required
  "deep_dive": [ { "icon": "paw", "title": "Pet Safety", "body": "…" } ],  // 1–12 points
  "price_minor": 39900,                       // paise, so ₹399; null = ask for the price
  "original_price_minor": 49900,              // optional; must be above the price
  "price_note": "with white decor pot",
  "availability": "in_stock",                 // in_stock | ask | sold_out
  "currency": "INR"                           // read-only for now
}
```

Money is a whole number of paise, never a float. Send `price_minor: null` in a
`PATCH` to take a price away; a patch that would leave the original price at or
below the price is refused with a `422`. The list endpoint carries the price fields
too, because the home page shows them without a second request.

Light levels index the scale Low (0), Medium (1), Bright indirect (2), Direct sun (3).
Deep Dive icons: `origin`, `water`, `sun`, `sparkle`, `paw`, `pot`, `landscape`, `home`.

`seed/peace-lily.json` is a complete example.

**Addresses are permanent.** A slug can't be edited, and can't be `admin`, `api`,
`assets`, `order` or any other address in `RESERVED_SLUGS` (`app/schemas/common.py`):
plant pages live at the top level of the site, so a slug must not shadow a route the
site uses itself. When a plant is deleted its slug goes into
`retired_slugs` so no other plant can ever take it — an old QR label may still point
there.

## The admin login

There is **no signup and no users table** — a single login, configured by environment
variable. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `.env`.

For anything deployed, generate a hash instead so no readable password sits in your
hosting dashboard:

```bash
python scripts/hash_password.py
```

Paste the result as `ADMIN_PASSWORD_HASH` and leave `ADMIN_PASSWORD` empty — the hash
takes precedence when both are set.

### Guessing the password

One password guards the whole dashboard, so the login endpoint counts failures per
client: **5 wrong guesses and that client waits 15 minutes**, with a `429` and a
`Retry-After` header. The lock refuses the correct password too, so it can't be used
to tell a guesser when they have found it. A successful sign-in clears the count, and
a client that goes quiet for the same 15 minutes is forgotten.

| Setting | Default | |
|---|---|---|
| `LOGIN_MAX_FAILURES` | `5` | wrong guesses before the lock |
| `LOGIN_LOCKOUT_MINUTES` | `15` | how long the lock lasts, and how long a failure is remembered |
| `TRUST_PROXY_HEADERS` | on Vercel | read the client's address from `X-Forwarded-For` |

Counts live in `login_attempts` rather than in memory because the API runs as serverless
functions: a process-local counter would reset whenever a new instance answered the
request. `TRUST_PROXY_HEADERS` matters for the same reason — the real address only
arrives in a header behind Vercel, but a forged header anywhere else would hand a
guesser a fresh allowance per request, so it is off unless a proxy is known to be in
front. It defaults on when `VERCEL` is set.

### What the API gives away

The interactive docs map the whole admin API, so `/docs`, `/redoc` and
`/openapi.json` are **development-only** — with `ENVIRONMENT=production` they
return 404. Every response also carries `X-Content-Type-Options: nosniff`,
`X-Frame-Options: DENY` and `Referrer-Policy: strict-origin-when-cross-origin`.

`CORS_ORIGINS` lists the sites allowed to call the API, and
`CORS_ORIGIN_REGEX` matches preview deployments, whose hostname changes every
push. Both are environment variables, so another domain needs no code change.

The default list is the shop — `https://www.stomatalworld.app`, plus
`https://stomatalworld.app`, which redirects there but is the origin a browser sends
when it started on the apex — the Vercel addresses the site answered on before the
domain (`stomatalworld.vercel.app`, `ornamental-horticulture.vercel.app`), and
localhost for development. An old address stays on the list as long as an old QR label
might still send someone to it.

## Customer accounts

Being built on `guhan/accounts-cart-orders`; the plan is
[ACCOUNTS_AND_ORDERS.md](../ACCOUNTS_AND_ORDERS.md). Customers have nothing to do with
the admin login above: their own tables, their own token type, and a token of one kind
is refused where the other is expected.

**The switch.** `ACCOUNTS_ENABLED=false` (the default) means the customer routes are not
registered at all, so they answer `404` rather than refusing: the shop runs exactly as
before. Set it to `true` in `.env` to work on them.

**The tables**, from migration `0008` (`app/models/customer.py`):

| | |
|---|---|
| `users` | the customer: name, email and phone (each optional, unique when set, verified separately), status |
| `user_identities` | a Google sign-in, keyed on Google's `sub`, never on the email |
| `user_sessions` | one signed-in device; only a hash of its refresh token is kept, so it can be revoked |
| `otp_challenges` | one code sent, kept as an HMAC; also what the sending limits count |
| `addresses` | where plants go; soft-deleted, because orders will point at them |
| `user_consents` | which version of the terms and privacy policy was agreed to, and when (DPDP Act) |

**The routes**, under `/api/v1/account`:

| | |
|---|---|
| `auth/…` | Continue with Google, send and check a one-time code, renew the session, sign out |
| `me` | read and edit the profile, verify a phone or an email, delete the account |
| `addresses` | list, add, edit and remove addresses, with pincode checks |

**Trying it locally, free.** With `EMAIL_PROVIDER=console` and `PHONE_OTP_PROVIDER=console`
(the defaults) nothing is sent anywhere: the code is printed in the terminal running
`uvicorn`, as a `[console email]` or `[console OTP]` line. Copy it from there into the
sign-in sheet. Console is refused in production, by the settings and again by the
factory that hands out senders.

**The real senders** (`app/services/providers/`), each switched by its env var:

| | |
|---|---|
| `EMAIL_PROVIDER=resend` | Resend, with `RESEND_API_KEY`. The `EMAIL_FROM` domain must be verified in Resend. |
| `PHONE_OTP_PROVIDER=whatsapp` | Meta's WhatsApp Cloud API, an approved authentication template with a copy-code button. |
| `PHONE_OTP_PROVIDER=msg91` | MSG91 SMS. Delivers only after TRAI DLT registration. |
| `EMAIL_PROVIDER=ses` | Not built: it needs boto3, a new dependency, and a decision first. |

A refusal, a timeout or an unreachable provider raises `DeliveryFailed` with the
provider's name and the HTTP status, and is logged at `ERROR`. The code, the key and
the provider's answer are never in either.

**The tables themselves** come from `alembic upgrade head`, like every other table.
New customer pages have their addresses reserved already: no plant can take `account`,
`login`, `cart`, `checkout` or `orders`.

## Cart and variants

Module M3 of [ACCOUNTS_AND_ORDERS.md](../ACCOUNTS_AND_ORDERS.md), backend only: the cart
and wishlist screens are still to be built.

**Sizes** (`plant_variants`, `app/services/variants.py`). Every plant has exactly one
*default* size, held to one by a partial unique index. The default mirrors the plant's
own price columns both ways, inside the same transaction: saving a plant copies its price,
original price, currency, note and availability onto the default; saving a list of sizes
copies the default's back onto the plant. The plant page, the plant list and the baked
catalogue still read only the plant's columns, so their answers are unchanged, with
accounts on or off. `stock_quantity` is null when the shop doesn't count a size, and a
counted size with none left is sold out.

**The cart** (`carts`, `cart_items`, `app/services/cart.py`) keeps My list's rules
(`frontend/src/lib/list.js`): at most 15 plants, 1–9 of each. No price is stored; every
answer reads today's price and stock and lists what is wrong with each line
(`sold_out`, `price_on_request`, `limited_stock`). Sold-out and unpriced lines stay in
the cart but not in the subtotal, and `checkout_ready` is true only with at least one line
and no problems. A plant deleted from the shop, or a size it stops selling, leaves every
cart and wishlist it was in (ON DELETE CASCADE): nothing is kept, so there is nothing to
report.

**The merge at sign-in** adds the phone's list to the server cart, capped at the limits.
It *adds*, so calling it twice doubles the quantities: the frontend must clear its own
list as soon as a merge succeeds. What could not be added comes back in `skipped`.

**The routes**, registered only with `ACCOUNTS_ENABLED`. All of `account/…` answers with
`Cache-Control: private, no-store`, refusals included.

| | |
|---|---|
| `GET /plants/{slug}/variants` | a plant's sizes, in order (public, kept at the CDN like the plant) |
| `PUT /plants/{slug}/variants` | replace them in one go (admin); keep a size by sending its `id` |
| `GET /account/cart` | the cart, its subtotal, count and problems |
| `PUT /account/cart/items/{variant_id}` | `{quantity}`: set it, 0 removes; a sold-out size is a `409` |
| `DELETE /account/cart/items/{variant_id}`, `DELETE /account/cart` | take one out, or empty it |
| `POST /account/cart/merge` | `{items: [{slug, variant_id?, quantity}]}`, at most 30 |
| `GET /account/wishlist`, `PUT`/`DELETE /account/wishlist/{slug}` | saved plants, newest first; both writes idempotent, at most 100 |

Deleting an account empties its cart and wishlist.

## Photos clean up after themselves

Every upload is a new object in storage, so replacing a plant's photo or
deleting the plant would otherwise strand the old file forever.
`services/photos.py` deletes it — but only after checking no other plant still
shows it, and only when the URL is one we stored, since the photo field accepts
any address an admin pastes. Storage trouble is logged, never raised: the
plant really was deleted, and a stranded file is the smaller problem.

That covers the whole gallery, not just the cover: taking a photo out of a plant, or
deleting the plant, clears every photo no plant shows any more. A photo that only
moved — made the cover, say, with the old cover joining the gallery — is still shown
and stays.

## Database migrations

The schema is managed by Alembic, in `migrations/`. After changing a model:

```bash
alembic revision --autogenerate -m "describe the change"
alembic upgrade head
```

Migration `0001` replaced the earlier block-based page builder. Any tables from that
version (`plants`, `content_blocks`, `categories`, `media_assets`) are **renamed to
`legacy_*`, not dropped**, so nothing is lost. Delete them by hand once you're sure they
aren't needed.

Migration `0002` adds `login_attempts`, which holds the failed-login counts.

Migration `0003` adds `plant_views`, one row per plant per day: how often each page was
opened, which is how we tell which printed labels get scanned.

Migration `0004` adds the price columns **and moves data**: a Deep Dive point titled
like `Price-399/- with white decor pot` becomes `price_minor=39900` and
`price_note="with white decor pot"`, and the point is removed from the page. Anything
the point's body said besides "." is kept in the note, and a title that doesn't read
as a price is left alone and named in the output. Downgrading puts each price back as
a Deep Dive point. Take a backup first (`python scripts/backup.py`) and run it before
deploying the code that reads the new columns.

Migration `0005` adds `plants.gallery` (more photos after the cover) with an empty list
for every plant that exists, so the site looks the same until someone adds a second photo.
It only adds a column, so the old code keeps working against it: run it before deploying
the code that reads it.

Migration `0006` adds `plant_taps`, shaped like `plant_views`: how often each plant's
WhatsApp order button was pressed.

Migration `0007` adds `site_settings`, the contact details the dashboard edits. Both
`0006` and `0007` only add a table, and the code that reads them treats a missing table
as "nothing saved yet" rather than an error, so the code can ship a moment before its
migration without a customer feeling it. Run them before deploying all the same.

Migration `0008` adds the six customer tables (see [Customer accounts](#customer-accounts)).
It only adds tables, and nothing reads them unless `ACCOUNTS_ENABLED` is on, so it can
run before the code that uses them. Downgrading drops them and every customer in them:
take a backup first on any database that has real customers.
`tests/test_customer_migration.py` checks the migrated schema against the models with
autogenerate's own comparison, so a model changed without a migration fails the suite.

Migration `0009` adds `plant_variants`, `carts`, `cart_items` and `wishlist_items` (see
[Cart and variants](#cart-and-variants)) **and fills one table**: every existing plant gets
its default size, priced as the plant is, in one `INSERT … SELECT`. Run it before
deploying the code: from then on, saving a plant writes its default size too. Downgrading
drops the four tables, carts and all; the plants keep their prices.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Each test runs against a fresh in-memory database, so they are isolated and fast.

## Structure

```
app/
├── main.py               create_app: CORS, security headers, media, health
├── core/
│   ├── config.py         settings from environment (including the allowed origins)
│   └── security.py       password hashing + JWT
├── db/                   declarative base, engine, get_db
├── models/
│   ├── plant.py          Plant and RetiredSlug
│   ├── plant_variant.py  the sizes a plant is sold in, one of them its default
│   ├── cart.py           carts, their lines, and wishlists
│   ├── customer.py       customers and everything that hangs off them
│   ├── plant_view.py     scans per plant per day
│   ├── plant_tap.py      order-button presses per plant per day
│   ├── site_setting.py   one row per editable contact detail
│   └── login_attempt.py  failed-login counts, per client
├── schemas/              request/response shapes and validation
├── api/v1/
│   ├── caching.py        the one place that decides what the CDN may keep
│   └── endpoints/
│       ├── auth.py       login, me
│       ├── plants.py     public reads, the scan and tap beacons, admin add/edit/delete
│       ├── plant_variants.py  a plant's sizes: read them, and set them (accounts on only)
│       ├── account/      the customer routes: sign-in, profile, addresses, cart, wishlist
│       ├── settings.py   read the contact details, and save them
│       ├── views.py      the dashboard's scan and tap counts
│       └── media.py      photo upload
└── services/
    ├── images.py         resize, WebP, blurred preview, backdrop colour
    ├── login_guard.py    failed-login lockout
    ├── photos.py         delete a photo nothing points at any more
    ├── related.py        the three plants most like this one
    ├── variants.py       a plant's sizes, and its default kept in step with it
    ├── cart.py           the cart's rules, totals and the merge at sign-in
    ├── wishlist.py       plants saved for later
    ├── site_settings.py  read and write the contact details
    ├── views.py          count a scan, and add them up
    ├── taps.py           the same for order-button presses
    └── storage.py        Supabase Storage (upload, delete, list, download), or local disk in development
migrations/               Alembic
scripts/
├── seed.py               load seed/*.json (only ever adds)
├── retext.py             push a seed file's words onto a plant already in the database
├── backup.py             copy the Supabase database and photos to backups/
├── brand_pot.py          print the StomatalWorld mark onto the pot in a photo
├── corner_mark.py        the same mark in a corner, when there is no pot to print on
└── hash_password.py      make ADMIN_PASSWORD_HASH
seed/                     the starter catalogue — one JSON file and one photo per plant
```

## Notes before launch

- Uploaded images go to Supabase Storage when `SUPABASE_URL` and
  `SUPABASE_SERVICE_KEY` are set, and to local disk otherwise. Local disk is
  development only — most hosts wipe the container filesystem on redeploy.
- `SECRET_KEY` must be overridden in production. With `ENVIRONMENT=production` the
  app refuses to start on a default or short key rather than signing tokens with
  something readable in the source. Rotating it logs everyone out.

## Production setup (Supabase)

**Database.** Supabase dashboard → Connect → Session pooler connection string. Change the
scheme to `postgresql+psycopg://` and set it as `DATABASE_URL`, then run
`alembic upgrade head` and `python scripts/seed.py` against it once.

**Image storage.** Storage → New bucket → name it `plant-images` and mark it
**public** (the app returns public URLs). Then Project Settings → API for
`SUPABASE_URL` and the `service_role` key as `SUPABASE_SERVICE_KEY`.

The service_role key bypasses row-level security. It belongs on the server only —
never in the frontend or in a committed file.

## Backing up Supabase

```bash
python scripts/backup.py
```

Copies the production database and every photo to this computer. Each run makes a new
folder under `backups/` (gitignored), named for when it ran:

```
backups/2026-11-09_153012/
├── manifest.json     when, from where, row counts, and a checksum per photo
├── database/         one JSON file per table, every row
└── images/           every file in the plant-images bucket, under its own name
```

It reads the settings in `.env.production` (`ENV_FILE=… python scripts/backup.py` picks
another file) and changes nothing in Supabase: the database is read in a read-only
transaction and photos are only downloaded. A run that fails part-way removes its
half-finished folder, so every folder in `backups/` is a whole copy. Any plant whose photo
the backup could not hold — missing from the bucket, or pasted in from another website —
is listed as a warning, and in `manifest.json`.

`--out DIR` puts the backup somewhere else, such as a synced or external drive. Old
backups are never deleted; remove the folders you don't want.

The free Supabase plan pauses a project after a week with no activity, so a backup is
worth taking before that happens.

## Image handling

Uploads are resized to fit `IMAGE_MAX_DIMENSION` and re-encoded to WebP before being
stored. A 7.5MB phone photo comes out around 64KB. This is not polish: the whole
product is someone standing in a shop on bad Wi-Fi, and an unoptimised photo is the
fastest way to lose them. EXIF rotation is applied first, then metadata is dropped —
which also removes any GPS location from the original.

The upload also returns a ~20px blurred preview (a few hundred bytes, shown while the
photo loads) and a backdrop colour averaged from the photo's edges, so the page around
the photo matches it.
