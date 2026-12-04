# Accounts, cart and orders — the plan

**Status: planning, on branch `guhan/accounts-cart-orders`. Nothing here is built yet.**
This is the next step after [COMMERCE.md](COMMERCE.md)'s stage 1: the shop stops ending
in a WhatsApp message and starts taking orders itself. The order is: accounts, then
cart, then orders, then payment, then shipping, returns and chat. Each one is a module
that ships *dark* behind a switch, so `main` can take it without the live shop changing.

---

## 0. What the shop is today (so nothing here breaks it)

| Piece | Today |
|---|---|
| Frontend | React 19 + Vite 7 on Amplify. The catalogue is **baked at build time** into `/catalogue/*.json`, and a dashboard save asks Amplify to rebuild. |
| Backend | FastAPI + SQLAlchemy 2 + Alembic on Lightsail. RDS Postgres, photos in S3. |
| Auth | One admin login (env vars), JWT bearer token in `localStorage`, lockout in `login_attempts`. **No users table.** CORS has `allow_credentials=False`. |
| Buying | Order button and **My list** both open WhatsApp. My list lives in `localStorage` (`listStore.js`, rules in `list.js`, max 15 plants, max 9 each). The `/order?p=` page shows a list's photos. |
| Money | Paise as integers (`price_minor`), `availability` = `in_stock` / `ask` / `sold_out`. No stock count, no sizes. |
| Rules that must survive | A plant's slug never changes (printed QR labels). The plant page stands on its own, mobile-first, fast on poor networks, **no login to read**. New top-level routes go into `RESERVED_SLUGS`. |

## 1. The rules for this work

1. **Reading stays free.** Nobody is asked to sign in to look at a plant or build a cart.
   Sign-in is asked for at checkout, and for order history and addresses.
2. **Unfinished modules ship dark.** Customer accounts are always on. Ordering on the
   site is `CHECKOUT_ENABLED` (default off: the cart offers WhatsApp only, and checkout
   answers 503). How an order is paid for is `PAYMENT_PROVIDER`: `none` (paid on
   confirmation), `payu` (what the shop uses), `razorpay` (built, unused) or `simulated`
   (a test payment step, refused in production). The account code is still lazy-loaded,
   so a plant page's first load stays light.
3. **The server decides the price.** The cart and checkout re-read prices and stock from
   the database. The baked catalogue and the phone's copy are only for display.
4. **Providers sit behind an interface.** Email, phone OTP, payments and shipping each
   have a `console`/`none` implementation for local testing and a real one switched by an
   env var. Moving from free to paid is a config change, not a rewrite.
5. **Money stays in paise.** Order lines copy the name, photo and price at the moment of
   ordering, so editing a plant never rewrites an old order.
6. **Every state change is recorded.** Orders, payments and refunds keep an event log;
   webhooks are stored before they are acted on, and acted on once.
7. **Each module lands with tests**, in the existing `backend/tests` and `node --test`
   style, and CI stays green.

## 2. Costs — what is free and what is not

| Need | Pick | Cost | Notes |
|---|---|---|---|
| Continue with Google | Google Identity Services (ID-token flow) | **Free** | No per-login charge. Needs a Google Cloud project and an OAuth consent screen. Only `openid email profile` are asked for, which needs no Google security review. |
| Email OTP | Resend, later Amazon SES | **Free** to start | Resend free is 3,000/month, 100/day. SES is about $0.10 per 1,000 after that. Needs SPF/DKIM records on `stomatalworld.app`. |
| Phone OTP | **WhatsApp authentication template** (Meta Cloud API) | about ₹0.12 per code | No DLT registration, the customer already talks to the shop there, and it costs about half as much as SMS. Needs Meta Business verification and an approved template. |
| Phone OTP fallback | MSG91 SMS | about ₹0.18–0.25 per SMS + GST | Needs **TRAI DLT registration** (entity, sender ID, template) first: one to three weeks of paperwork. Firebase phone auth avoids DLT but costs about $0.07 per SMS in India, after 10 free a day. |
| Local testing of all of it | `console` provider | **Free** | The code is printed in the backend terminal. Nothing needs signing up for before we start. |
| Payments | PayU hosted checkout. Razorpay Standard Checkout stays in the code, unused until `PAYMENT_PROVIDER=razorpay` | PayU’s own rate on the verified account | Switching provider is `PAYMENT_PROVIDER` (`none`, `payu`, `razorpay`). Default `none`, so the live shop keeps WhatsApp. |
| Hosting | Amplify, Lightsail, RDS, S3 | the current AWS account | The shop, API, database and photos are already there. See [DEPLOY.md](DEPLOY.md). |

Prices change; check the providers' own pages before budgeting:
[Identity Platform pricing](https://cloud.google.com/identity-platform/pricing),
[WhatsApp pricing](https://developers.facebook.com/docs/whatsapp/pricing),
[Resend pricing](https://resend.com/pricing),
[Razorpay pricing](https://razorpay.com/pricing).

## 3. Architecture decisions

**Customer auth is separate from the admin login.** The admin login stays exactly as it
is. Customers get their own token type (`"typ": "customer"`) so an admin token can never
be used as a customer one, or the other way round.

**Sessions.** A 15-minute access token sent as a bearer header, as the admin one is today,
plus a 30-day refresh session stored *hashed* in `user_sessions`, so a lost phone can be
signed out from another device. The refresh token goes in an `HttpOnly; Secure;
SameSite=Lax` cookie. For that cookie to work in Safari, the API should answer from
**`api.stomatalworld.app`** (the same site as the shop) instead of the Lightsail
address, and CORS must allow credentials for the shop's origins only. Until that
name exists, local dev runs on `localhost` with the same cookie.

**Google sign-in.** The browser loads Google's button, gets a signed ID token and posts it
to `POST /api/v1/account/auth/google`. The server checks the signature against Google's
public keys (PyJWT's `PyJWKClient`, already installed), the audience (our client ID),
the issuer and `email_verified`. A Google email that matches an existing verified email
signs in to that account; it never creates a second one.

**OTP.** A six-digit code, stored as an HMAC (`OTP_HASH_KEY`), valid 10 minutes, 5 tries,
one resend per 60 seconds, plus limits per destination and per IP per hour, counted in
the database, for the same reason `login_attempts` is: a restart of the API must not wipe the count.
The "send code" answer is the same whether or not an account exists.

**An order needs a verified mobile only**, because the courier rings it. A verified
email is optional: when there is one, order confirmations go to it, and every order is on
the account page either way.

**The shop's content security policy must allow Google's button:**
`https://accounts.google.com/gsi/client` in `script-src`, `frame-src` and `style-src`.
Razorpay, if it is switched on later, needs `https://checkout.razorpay.com` in `script-src`
and `frame-src`, and `https://api.razorpay.com` in `connect-src`. PayU is a top-level
form POST, so `form-action` allows `https://test.payu.in/`, `https://secure.payu.in/` and `https://*.payu.in/`. The trailing slash matters: without it Chrome matches only the host's root and blocks the post to `/_payment`.

**Cart.** A guest's cart lives on the phone, exactly where My list lives now; My list
*becomes* the cart (same store, same limits, same rules file). At sign-in the phone's
cart is merged into the server cart (adding counts, capped at the limits). After that the
server cart is the truth and the phone keeps a copy for speed.

**Stock.** Rare plants are often one of one. When stock is tracked, a checkout *reserves*
it for 15 minutes; the reservation is turned into a sale when payment succeeds, or
released by a scheduled job on the API server when it does not.

## 4. Tables

New migrations start at `0008`. Postgres is the target; anything that needs Postgres
(partial unique indexes, `citext`) must still run on SQLite for the test suite, or the
tests move to Postgres.

### Accounts (module 1)

| Table | Columns | Why |
|---|---|---|
| `users` | `id`, `public_id` (random, used in URLs and tokens), `name`, `email` (unique, lowercased, nullable), `email_verified_at`, `phone_e164` (unique, nullable, `+91…`), `phone_verified_at`, `avatar_url`, `status` (`active` / `blocked` / `deleted`), `marketing_opt_in`, `created_at`, `updated_at`, `last_login_at` | The customer. Nullable email and phone because a person may arrive with either one first. |
| `user_identities` | `id`, `user_id`, `provider` (`google`, later `apple`), `provider_subject` (Google's `sub`), `email_at_provider`, `created_at`; unique (`provider`, `provider_subject`) | Keyed on Google's stable `sub`, not the email, which can change. A second provider is a row, not a migration. |
| `user_sessions` | `id`, `user_id`, `token_hash`, `created_at`, `last_used_at`, `expires_at`, `revoked_at`, `user_agent`, `ip` | Revocable sign-ins, "sign out everywhere". |
| `otp_challenges` | `id`, `channel` (`email` / `whatsapp` / `sms`), `destination`, `purpose` (`sign_in` / `verify_email` / `verify_phone`), `code_hash`, `attempts`, `expires_at`, `consumed_at`, `ip`, `user_id` (nullable), `created_at` | One row per code sent; also what the rate limits count. |
| `addresses` | `id`, `user_id`, `label` (Home / Work / Other), `recipient_name`, `recipient_phone`, `line1` (door / flat no., building), `line2` (street, area), `landmark`, `city`, `district`, `state`, `pincode`, `country` (`IN`), `latitude`, `longitude` (nullable), `is_default`, `created_at`, `updated_at`, `deleted_at` | Soft-deleted, because past orders point at them. Latitude and longitude are there now so the climate check (§7) needs no migration. Pincode is checked against the delivery rules in `lib/delivery.js`, and city, district and state can be filled in from it. |
| `user_consents` | `id`, `user_id`, `document` (`terms` / `privacy`), `version`, `accepted_at`, `ip` | India's DPDP Act 2023 needs a record of what was agreed to and when. |

### Cart (module 2)

| Table | Columns | Why |
|---|---|---|
| `plant_variants` *(decision D1)* | `id`, `plant_id`, `label` ("6-inch pot"), `sku`, `price_minor`, `original_price_minor`, `availability`, `stock_quantity` (nullable = not counted), `sort_order`, `is_default` | COMMERCE.md §2.1: sizes are the one thing expensive to add later. Every plant gets one default variant, backfilled from its current price columns, so nothing on the page changes. |
| `carts` | `id`, `user_id` (unique), `updated_at` | One cart per customer. |
| `cart_items` | `id`, `cart_id`, `variant_id`, `quantity`, `added_at`; unique (`cart_id`, `variant_id`) | No price stored: a cart always shows today's price. |
| `wishlist_items` | `user_id`, `plant_id`, `added_at` | "Save for later" and "tell me when it's back in stock". |

### Orders (module 3)

| Table | Columns | Why |
|---|---|---|
| `orders` | `id`, `number` (`SW-26-000123`, for people), `user_id`, `status`, `shipping_address` (JSON copy), `subtotal_minor`, `shipping_minor`, `discount_minor`, `tax_minor`, `total_minor`, `currency`, `customer_note`, `channel` (`web` / `whatsapp`), `idempotency_key` (unique), `placed_at`, `cancelled_at`, `cancel_reason`, `created_at`, `updated_at` | The address is copied, not linked, so editing an address never changes where an old order went. |
| `order_items` | `id`, `order_id`, `plant_id`, `variant_id`, `slug`, `name`, `variant_label`, `image_url`, `unit_price_minor`, `quantity`, `line_total_minor` | A snapshot of what was bought. |
| `order_events` | `id`, `order_id`, `from_status`, `to_status`, `actor` (`customer` / `admin` / `system` / `webhook`), `note`, `created_at` | The timeline on the order page, and the audit trail. |
| `stock_reservations` | `id`, `variant_id`, `order_id`, `quantity`, `expires_at`, `released_at` | Holds a one-of-one plant while someone pays. |

**Order statuses:** `pending_payment` → `confirmed` → `packed` → `shipped` →
`out_for_delivery` → `delivered`. Side exits: `cancelled` (before shipping),
`payment_failed`, `return_requested` → `returned` / `replaced`, and `refunded`. The
allowed moves are one table in code, tested; nothing jumps a status directly.

**Order history can fill up before payments exist** *(decision D4)*. Checkout can place
the order with `channel = whatsapp` and status `pending_confirmation`, then open WhatsApp
with the order number. The shop confirms it in the dashboard. That keeps the way the shop
sells today, gives the customer a real order page from day one, and gives us real data
before a payment provider is switched on.

### Payments (module 4)

PayU is the provider the shop uses. Razorpay Standard Checkout stays implemented
in `app/services/providers/payments.py` and is unused until `PAYMENT_PROVIDER=razorpay`.
Switching is that one setting, not a rewrite. A payment always belongs to an order:
the customer places the order at checkout, then pays for it. `CHECKOUT_ENABLED` off
(the default) keeps the cart on WhatsApp; the live shop takes payment only once it is
on with `PAYMENT_PROVIDER=payu`, `PAYU_MODE=live` and PayU's production key and salt.

| Table | Columns |
|---|---|
| `payments` | one row per attempt (migration 0011, with the orders): `id`, `order_id` (FK, cascade), `provider` (`payu` / `razorpay` / `simulated` / `manual`), `provider_order_id` (unique; PayU’s txnid, ours, `sw` + 20 hex, new for every attempt), `provider_payment_id` (PayU’s mihpayid, or Razorpay’s payment id), `amount_minor`, `currency`, `status` (`created` / `succeeded` / `failed`), `method`, `failure_reason`, `created_at`, `updated_at` |
| `payment_events` | every provider message believed: webhooks (kept once by their event id), PayU's returns, and PayU's answers to our checks. `id`, `provider`, `event_id` (unique), `type` (e.g. `payu.return.captured`), `payload` (JSON, no card field or contact detail), `received_at`, `processed_at` |
| `payment_records` | one per payment received, written once in the same transaction as the payment: who paid (`customer_name`, `customer_phone`, `customer_email`, `customer_user_id`), where it goes (recipient and the full address), what for (`items` with prices, `subtotal_minor`, `delivery_fee_minor`, `order_total_minor`, `item_count`), how much (`amount_minor`, `currency`, `provider_debited_minor`), how (`provider`, `provider_txn_id`, `provider_payment_id`, `bank_ref` (UTR), `method`, `bank_code`, `card_network`, `issuing_bank`, `gateway`, `provider_time`), when (`paid_at`, UTC), how we knew (`confirmed_via`: return / webhook / check / browser / test / shop), `order_status_before`, `refund_due`, and `provider_payload` (PayU's message, no card field or contact detail). Database triggers refuse any change to its money, ids, times or name and any delete; account deletion may only blank the phone, email, door, landmark and note. |
| `after_payment_tasks` | the after-payment trigger: one row per thing a payment sets off (`trigger`: order_paid / paid_after_cancel / paid_twice / paid_by_hand; `action`: today only `email_order_received`), written with the payment, run until it succeeds (1, 2, 4 … minutes apart, 8 tries), then `failed` on the dashboard with a "Try again". `payment_id` + `action` unique, so nothing runs twice. |
| `refunds` | later, with the refund work in M5. Not part of the provider. |

The money is guarded in the database itself, not only in code (CHECK constraints in
0011): an order's total is subtotal + delivery, its subtotal and item count are above
zero, a line is unit price × quantity at a price above zero, a payment is for more
than zero, and every status column holds only its known values. What the database
can't check row by row (the lines adding up to the subtotal) is checked in code
(`orders/money.py`) when an order is placed, before it is sent to PayU, and when its
payment is recorded. An order that doesn't add up is never sent to PayU; money that
arrives for one is still recorded, and logged loudly.

To make a payment set off something new (a WhatsApp to the shop, an SMS): write the
action in `app/services/orders/after_payment.py`, add it to `ACTIONS`, and name it
under its trigger in `TRIGGERS`. Nothing else changes.

Money stays integer paise until the PayU boundary, where it becomes a two-decimal
rupee string (`"100.00"`), never a float. Card, UPI and netbanking details never
reach this server: PayU is a hosted form POST, Razorpay is Standard Checkout.

Flow: the order is placed `awaiting_payment` at the price checkout showed. "Pay" opens
a new attempt for the order's total and posts PayU's signed form; PayU posts the
browser back to `/api/v1/payments/payu/return`, which redirects to the order's page,
and PayU's webhook (`/api/v1/payments/payu/webhook`) reports the same result
server to server. PayU’s reply is trusted only after the SHA-512 hash matches
(`success` only then; a missing or wrong hash is not a success), and only for the
amount we started. Every believed result goes through one function
(`app/services/orders/payments.py: apply`), so the return and the webhook can both
arrive and the order is paid once and emailed once. A payment that arrives after the
order expired (30 minutes) is kept, the order stays cancelled, and its timeline says
"Refund due". Razorpay’s browser signature and its webhook are both HMAC-SHA256, the
webhook over the raw body. A webhook for the provider that is not selected is 404,
and each webhook event is stored and processed once.

When neither the return nor the webhook arrives (the customer closed PayU's page
after paying, or lost signal), the server asks PayU itself: `verify_payment` on
PayU's API, signed `sha512(key|verify_payment|txnid|salt)`
(`check_with_provider`). It asks when the customer opens the order or presses Pay
or Cancel on it, at most once every 15 seconds per attempt, and before an order
that ran out of time is cancelled. Paid at PayU: the order is placed and paid
through the same `apply`. A failure is written for the newest attempt only.
While PayU can't be reached, or says a payment is still going through, an expired
order waits up to 30 minutes more, then is cancelled anyway so its plants go back
on sale; a payment that lands after that is still kept for a refund.

### The Orders screen (`/admin/orders`)

The shop's private page for its orders, behind the same admin login, one column so
it reads on a phone. The bar shows "Orders 3": orders the shop hasn't noted yet.

**Five stages, one button at a time.** Each stage is one stored status:

| The screen says | Stored | Who | The button that gets it there |
|---|---|---|---|
| Paid | `placed` | the payment, by itself (or the shop's "Mark paid") | none |
| Noted | `confirmed` | the shop, once it has seen the order | Noted |
| At nursery | `packed` | the shop: the order's plants have reached the nursery | At nursery |
| Out from nursery | `shipped` | the shop: on its way from the nursery to the door | Out from nursery |
| Delivered | `delivered` | the shop | Delivered |

The screen shows only the next button, never a jump, and each asks first in plain
words ("Has SW-… reached the nursery?"). The mapping lives on the server only
(`app/services/orders/views.py`: `STAGES`, `SHOP_NEXT`), so changing a step later is
a server change. Every admin order, row and detail, carries `stage` (`awaiting` /
`paid` / `noted` / `nursery` / `out` / `delivered` / `cancelled`), `shop_next`
(`confirmed` / `packed` / `shipped` / `delivered` / null), `refund_due` and
`paid_at`; `next_status` stays for older callers.
`shop_next` is null while awaiting payment and once cancelled or delivered. A refund
due doesn't stop it: an order paid twice is still a real order to send (and stays on
the pick list); only its second payment goes back. `refund_due` is worked out, never
stored: cancelled while paid, or any payment record with `refund_due`. It is a flag
with a link to Payments; refunds themselves are not built yet. Each button asks first, and the status route
refuses any other move (409) and writes the history with actor `admin`.

**A step back, a stale screen, Select.** Each stage but Paid has "↩ Back to …" in the
order's detail, asked first, to undo a press: one step back only (`shop_back`:
`placed` / `confirmed` / `packed` / `shipped` / null), never before Paid. Going back
clears the undone step's time (`shipped_at` after "Out from nursery", and so on),
keeps the earlier ones, and writes a history line "Moved back a step."; back from
Noted makes the order unseen again. Right after a single step forward the message
offers Undo, which goes straight back without asking again. Every button sends
`from_status`, the status its screen showed: if the order moved meanwhile (another
phone), nothing is done (409 `order_moved`), so a stale Noted never becomes a step
back. "Select" ticks orders on any list (or "Select all" for a list) and moves each
one step forward from a bar at the bottom, asked first with a line per stage ("2
orders · Noted → At nursery"). Each is moved or refused on its own, and the refused
are listed with why.

**What the customer sees.** The customer's tracker has four steps, like any shop's:
Ordered, Shipped, Out for delivery, Delivered. Noted and At nursery are the shop's
own business: until Out from nursery the order is simply "Ordered", and its
`confirmed_at` / `packed_at` are sent as null. Out from nursery lights Shipped and
Out for delivery together (the nursery takes it to the door itself); Delivered
lights the last. The customer's history folds the shop's steps away, and a step
the shop undid leaves no line (`views.customer_eyes`, `views.customer_events`, for the
order page and the list).

**The invoice.** A paid order (not cancelled) has a PDF invoice: "Download invoice"
on the customer's order page and "Invoice" in the shop's order detail
(`GET /api/v1/account/orders/{id}/invoice`, `GET /api/v1/orders/{id}/invoice`; 409
`invoice_not_ready` before payment; orders carry `can_invoice`). It is one A4 page
(more for a long order): the leaf logo, invoice no. `INV-` + the order number's
date and serial, the invoice date (when paid, IST), the order's number and date,
the shop's name, phone, email and website, Bill to and Ship to, each plant with
its MRP when it was on offer, price, quantity and amount, then Items at MRP, Offer
discount, Subtotal, Delivery (Free), Total, Paid and Balance due, and the payment:
PayU and the method, the transaction id, PayU's payment id, the bank reference and
when (or "Collected by the shop"). Every figure is the order's own, checked to add
up first. It is drawn by `app/services/pdf.py`, a small PDF writer with no library
to install, in the fonts every PDF reader has, so amounts read "Rs. 1,197.00".
`INVOICE_ADDRESS` and `INVOICE_GSTIN` print the shop's address and GST number once
set; nothing is printed until then.

**Unseen is "not yet Noted".** An order is unseen while it is `placed`: paid (or to be
paid to the shop) and not yet Noted. Pressing Noted moves it to `confirmed` and
stamps `confirmed_at`, the time it was noted. Opening or reading an order doesn't
count; only the shop saying so does. Nothing new is stored for this.

**Days in India.** The list is read a day at a time in IST (UTC+05:30, no summer
time): "Still unseen" (unseen orders from earlier days), "Today" (newest first), a
quiet "2 started, not paid", then earlier days ("2 Dec · 4 orders") to open. The
board leaves out orders awaiting payment and orders cancelled before they were ever
paid for (cancelled with payment pending or failed); the search and status filters
still find them. Earlier days are grouped by the date in the order number
(SW-YYMMDD-NNNN), which `numbering.py` builds from the India date of `placed_at`, so
no time-zone SQL is needed on SQLite or Postgres.

**The page** polls every 15 seconds while open (the bar's count every minute and on
each page change), and raises a notice for each new paid order ("New order · Priya
Sharma · ₹928 · 2 plants"), a browser notification only once the shop has allowed
them, and a two-note chime only with "Sound: on". Never for what was there when the
page opened, never twice. Also: a search box (every status: the order number, with
or without its dashes, or its id; the customer's or recipient's name, phone or
email; or a plant in it), a
folding "To pack" pick list, a packing slip to print (no prices or payment: the box
may be a gift), and a WhatsApp button with a ready message for the stage, sent by the
shop from WhatsApp itself. Never shown: row ids, card details, PayU's stored message,
the email retry (that is the Payments page's).

Routes added under `/api/v1/orders` (admin):

- `GET ?day=YYYY-MM-DD&unseen=true&board=true` beside the existing `status`, `q`,
  `cursor`, `limit`. Rows gain `lines` (every item's name, size, photo, quantity).
- `GET /summary` gains `unseen` and `awaiting_today`.
- `POST /{public_id}/status` takes `from_status` (optional): 409 `order_moved` if the
  order is no longer there.
- `POST /bulk-status` `{moves: [{public_id, from_status, to}]}` (1–100) →
  `{moved: [public_id], refused: [{public_id, number, message}]}`: each the next step
  forward only, never a jump, a step back or a cancel; saved together.
- `GET /days?before=YYYY-MM-DD&limit=14` → `[{day, count}]`, earlier India days with
  board orders, newest first.
- `GET /picklist` → `{items: [{plant_name, variant_label, image_url, quantity,
  orders}], total_plants, total_orders}`: plants in orders Paid or Noted (placed or
  confirmed: not at the nursery yet), any day; a cancelled order never.
- The detail's payments gain `bank_ref`, `confirmed_via`, `paid_at` and `refund_due`
  from their payment record (never `provider_payload`).

### Shipping, returns, support (modules 5–7)

| Table | Columns |
|---|---|
| `shipments` | `id`, `order_id`, `carrier`, `awb` / tracking number, `tracking_url`, `status`, `shipped_at`, `delivered_at`, `events` (JSON) |
| `return_requests` | `id`, `order_id`, `items` (JSON), `reason`, `photos` (JSON list of storage URLs), `status`, `resolution` (`replace` / `refund`), `created_at`, `resolved_at` — the 48-hour "damaged on arrival" promise on `/returns` |
| `notifications` | `id`, `user_id`, `channel` (`email` / `whatsapp`), `template`, `payload`, `status`, `sent_at`, `error` — an outbox, so a failed email is retried rather than lost |
| `conversations`, `messages` | for the in-site chat that replaces WhatsApp support later |

## 5. API, new routes

Under `/api/v1/account/…` (always registered):

`POST auth/google` · `POST auth/otp/send` · `POST auth/otp/verify` · `POST auth/refresh` ·
`POST auth/logout` · `GET/PATCH me` · `POST me/verify-phone` · `POST me/verify-email` ·
`DELETE me` (DPDP) · `GET/POST/PATCH/DELETE addresses` · `GET/PUT cart` ·
`POST cart/merge` · `GET orders` · `GET orders/{number}` · `POST orders` (checkout,
needs an `Idempotency-Key` header) · `POST orders/{number}/cancel`.

Admin (behind the existing login): `GET /admin/orders`, `PATCH /admin/orders/{number}`
(status, tracking), `GET /admin/customers`.

Frontend routes, all added to `RESERVED_SLUGS`: `/account`, `/login`, `/cart`,
`/checkout`, `/orders`. Check the slugs table first: a plant already at one of these
addresses would lose its page.

## 6. What we would otherwise miss

- **Legal:** update `/privacy` (we now keep names, phones and addresses), `/terms`,
  `/returns` and `/shipping`, plus a cancellation policy. Razorpay checks these pages
  before going live. DPDP: consent records, account deletion, data export, and a named
  grievance contact.
- **GST:** live plants (HSN 0602) are GST-exempt, pots and decor are not. A plant sold
  "with white decor pot" needs a decision from the accountant. Invoices need a GSTIN once
  registered.
- **Cash on delivery:** common in India, risky for live plants (refused parcels die in
  transit). Decide yes, no, or only on small orders.
- **Shipping partner:** Shiprocket or Delhivery for pincode serviceability, rates, AWB
  and tracking webhooks. The delivery estimate in `lib/delivery.js` becomes a fallback.
- **Admin:** an Orders tab (list, status, tracking, refund), a Customers tab, stock counts
  on the plant form, and later staff accounts with roles instead of one shared password.
- **Abuse:** OTP flooding costs money per message. Per-number, per-IP and global daily
  caps, and Cloudflare Turnstile (free) on "send code" if it is abused.
- **Environments:** local development uses SQLite. A preview of the backend must not
  be pointed at the production RDS database.
- **Email deliverability:** SPF, DKIM and DMARC records for `stomatalworld.app`, and a
  `hello@` mailbox that is read.
- **Jobs:** a scheduler on the Lightsail instance for releasing stock reservations,
  expiring unpaid orders and retrying the notification outbox.
- **Monitoring:** Sentry (free tier) on both ends; an alert when a webhook fails.
- **Catalogue rebuilds:** stock changes from orders must not trigger a rebuild for every
  sale; the baked catalogue shows availability, the cart and checkout check live stock.
- **Messages to the customer:** order placed, confirmed, shipped (with tracking), out for
  delivery, delivered, refund issued. One template list, sent by email and WhatsApp.

## 7. What makes it more than another plant shop

The plant page is a reference page that happens to sell, and the ideas below keep it that
way. They are listed so the tables leave room for them; none of them is in V1.

1. **"Will it thrive at your address?"** (V1.1, the next thing after V1 is stable.) From
   the saved address's pincode: temperature, humidity and rainfall from Open-Meteo (free,
   no key), groundwater TDS from the Central Ground Water Board's district data, plus a
   question or two about the spot (balcony facing, AC room). The plant page shows a fit
   score, and the cart warns before someone buys a Calathea for a 42 °C terrace.
2. **The photo of your actual plant.** Every plant photo says *Reference image* today.
   Before dispatch, the shop uploads a photo of the exact plant being sent; the order page
   shows it, and the customer can approve or ask for another.
3. **Care that follows the weather.** Each delivered plant goes into the customer's
   "My plants", with a care calendar that shifts with the local forecast ("41 °C in Chennai
   tomorrow: move your Calathea out of the afternoon sun"). This is how "Lifetime plant
   care support" becomes a product and not a promise.
4. **Damaged-on-arrival claims in two taps.** Photos and the claim straight from the order
   page, inside the 48 hours the returns policy promises.
5. **Scan in the shop, check out on the phone.** The QR label on the shelf adds the plant to
   the cart, for pickup or delivery.
6. **Gift a plant** to another address, with the care card printed in the box.

## 8. Modules and to-do

Each module is built by one agent at a time on this branch, reviewed and tested before
the next one starts. Nothing is pushed or merged to `main` without asking, because a push
to `main` deploys the live shop.

**M0 — Foundations**
- [x] Branch `guhan/accounts-cart-orders`
- [x] `backend/.env`, `frontend/.env.local` (local, ignored by git) and the new keys in both `.env.example` files
- [x] Settings in `app/core/config.py` for every new key, with production checks (no `console` provider, `OTP_HASH_KEY` set, Google client ID set)
- [x] Provider interfaces: `EmailSender`, `PhoneOtpSender`, `PaymentProvider` with `console` / `none` implementations
- [ ] Decide the dev database: SQLite for speed, plus a second RDS database for checking migrations on Postgres

*Note:* `cryptography` is pinned in `requirements.txt` because PyJWT needs it to check Google's RS256 signatures.

**M1 — Accounts (backend)**
- [x] Migrations `0008`+: `users`, `user_identities`, `user_sessions`, `otp_challenges`, `addresses`, `user_consents`
- [x] Google ID-token verification, OTP send and verify with rate limits, refresh sessions, sign out
- [x] Profile, verify phone and email, addresses CRUD with pincode checks, delete account
- [x] Reserve the new routes in `RESERVED_SLUGS`; tests for each endpoint

*Notes:* `0008` is checked against the models by autogenerate's own comparison. On 2026-11-29 it was also run on PostgreSQL 16 (up, down to 0007, down to base, up again) with no differences from the models, and every sign-in, profile and address flow was run end to end there.
The five customer addresses are in `RESERVED_SLUGS`, and every endpoint is tested with accounts on and off.
Real senders are built: Resend for email, WhatsApp Cloud API and MSG91 for phone codes. Amazon SES is not, because it needs boto3.

**M2 — Accounts (frontend)**
- [x] Sign-in sheet: Continue with Google, or email / phone with a code
- [x] Continue with Google on top of the sign-in and create-account forms, then "or" and the email / mobile ways in. The ways offered are `SIGN_IN_METHODS` in `frontend/src/account/signin/methods.js` (`['google']` alone gives one Google screen).
- [x] Signing up proves **one** contact, the customer's choice of email or mobile, with one code (`POST auth/signup` takes `channel`, `destination`, `code`); the other can be added from `/account`.
- [x] An order needs a verified mobile: `profile.ensure_can_order` refuses with 409 `phone_required` (and `not_ready_to_order` for the checklist's other gaps). The "Before your first order" checklist asks for it, and its link opens the add-and-verify box. Checkout will call it.
- [x] `/account`: name, email, phone (with verify), addresses (door no., building, street, landmark, city, state, pincode)
- [x] Content security policy allows Google's sign-in script; the account code is in its own lazy chunk

*Notes:* built on the shared client in `frontend/src/account/` (token in memory, one renewal shared across callers and tabs, no request for visitors who never signed in). Not yet run against the real backend or with a real Google client ID; follow-ups: let `/auth/otp/send` say the code length (the screens assume 6), and give one-off notices one shared home instead of `account/pages/parts/notice.js`.

**M3 — Cart**
- [x] `plant_variants` with one default per plant, backfilled (if D1 is yes)
- [x] Server cart, merge at sign-in, live price and stock check (backend)
- [x] Wishlist (backend); admin API for a plant's sizes
- [x] Turn My list into the cart on the phone; the merge call at sign-in
- [x] The cart sheet (no separate `/cart` page yet) and `/saved`; "Send on WhatsApp" kept for everyone
- [ ] Sizes on the dashboard's plant form

*Notes:* migration `0009` adds `plant_variants`, `carts`, `cart_items` and
`wishlist_items`, and gives every plant its default size from its own prices. The
default stays in step with the plant both ways (`app/services/variants.py`), so the plant
page and the baked catalogue are unchanged. A deleted plant or size leaves every cart and
wishlist (ON DELETE CASCADE) rather than lingering as "removed". The merge *adds*, so the
phone must clear its list after a successful merge. Variant prices follow the plant's
rule: at least ₹0.01, never 0 (no price is null). Not yet run on Postgres: the partial unique index and the backfill should be.

*Cart and saved plants on the phone* (`frontend/src/cart/`): one store each, read by the whole
shop. A guest's lives in localStorage (`stomatalworld.cart` and `stomatalworld.saved`, versioned;
My list's old `stomatalworld.list` is moved across once). Signed in, the server is the truth:
changes show at once and are taken back, with a plain message, if the server refuses. At sign-in
the phone's lines go to `cart/merge` and `wishlist/merge` once, inside a Web Lock and read inside
it so two tabs cannot both merge, and the phone forgets them only after the server answers. The
size picker reads `/plants/{slug}/variants` live and shows only for a plant with two or more sizes.

**M4 — Orders without payment**
- [ ] `orders`, `order_items`, `order_events`, status table with tests
- [ ] Checkout: address, review, place order (`channel = whatsapp`, D4), idempotency
- [ ] `/orders` and order page with the status timeline; customer cancel before packing
- [x] Admin Orders screen (`/admin/orders`, see “The Orders screen” above)

**M5 — Payments**
- [x] PayU hosted checkout is the provider the shop will use; Razorpay Standard Checkout is implemented and left unused until `PAYMENT_PROVIDER=razorpay`
- [x] The switches: `CHECKOUT_ENABLED` (default off, WhatsApp only) and `PAYMENT_PROVIDER` (`none` / `payu` / `razorpay`, `simulated` in development)
- [x] Pay for an order on PayU: signed form, return, webhook, failure and retry, late payment kept for a refund; PayU hash (including `additionalCharges`) and the Razorpay signatures verified; idempotent
- [x] Ask PayU how a payment ended (`verify_payment`) when the customer never came back: on opening the order, and before an expired order is cancelled
- [x] A payment record for every payment received, written once and guarded by the database; every PayU message kept (no card or contact details)
- [x] Money rules in the database (totals, lines, amounts, statuses) and in code before PayU is asked
- [x] The after-payment trigger: tasks saved with the payment, retried until done, failed ones shown with "Try again"
- [x] Dashboard Payments list (order, amount, status, method, PayU id, bank reference, refund due)
- [x] Content security policy: Razorpay’s script and frame, PayU’s form POST
- [ ] The API on HTTPS before live keys
- [ ] Stock reservations and the expiry cron; refunds from the dashboard

**M6 — Shipping, cancellation, returns**
- [ ] Shipments with tracking, courier integration
- [ ] Return / damaged-on-arrival requests with photos; refund or replace

**M7 — Notifications** — outbox, email and WhatsApp templates for every status

**M8 — Chat** — conversations and messages in the site, replacing WhatsApp support

**V1.1 — Climate fit** — §7.1

## Launch checklist (grows as modules land)

Before this branch's code reaches the live shop:

1. **Run the migrations first.** `ENV_FILE=.env.production alembic upgrade head` (0008, 0009) *before* the deploy: from 0009 on, every plant save in the dashboard also writes the plant's default size, so new code against the old database would fail on the first save.
2. Accounts are always on, so production must have `GOOGLE_CLIENT_ID` (and `VITE_GOOGLE_CLIENT_ID` in the Amplify build) and an `OTP_HASH_KEY` of at least 32 characters, or the API will not start. Real email and phone senders are optional for now: while one is `console`, codes on that channel answer 503 in production instead of being logged.
3. The shop's content security policy (`customHttp.yml` on Amplify) allows Google's sign-in script; it only loads when someone opens sign-in.

## 9. Decisions needed before M1 starts

| # | Question | Recommendation |
|---|---|---|
| D1 | Pot sizes: one price per plant, or several? | Add `plant_variants` now with one default each. Cheap now, a painful migration later. |
| D2 | Phone OTP channel | WhatsApp authentication template, with `console` until Meta approves it. SMS (MSG91 + DLT) only if WhatsApp delivery proves poor. |
| D3 | Stock: counted, or in stock / ask / sold out? | Count it, optionally per variant (null = not counted), because rare plants are one of one. |
| D4 | Place orders before payments exist? | Yes, as `pending_confirmation` orders handed to WhatsApp, so order history works from M4. |
| D5 | Cash on delivery? | Not at launch. |
| D6 | API on `api.stomatalworld.app`? | Yes, before M2 ships, so the sign-in cookie works in Safari. |
| D7 | Development database | SQLite for the test suite. Postgres checks run against RDS, not a second hosted project. |
