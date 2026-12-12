# Reviews

What customers say about the plants they were sent: stars, words, photos and a video.
**Every review is private until the shop publishes it, and nothing on the site shows
published ones yet.** That is the next step (see "Adding to it" below).

## How it works

1. The shop marks an order **Delivered**. Each plant on the customer's order page gets
   **Rate this plant**, and the site asks "How is your Peace Lily?" on every page until
   they do or say not now.
2. The customer gives 1 to 5 stars and, if they like, words, up to 5 photos and a video.
   One review per plant per customer; they can change it later.
3. It waits in the dashboard's **Reviews** tab ("Reviews 2"). The shop publishes or hides
   it. If the customer changes it, it goes back to waiting, even if it was published.
4. Eight hours after delivery, a customer who hasn't reviewed gets one email, between
   9 am and 8 pm in India. On a delivered order, the dashboard also has **Ask for a review
   on WhatsApp**, which opens a chat with the message typed.

## Where everything is

```
backend/app/
  models/review.py                    the tables
  schemas/review.py                   what the API takes and returns
  services/reviews/                   the rules, one job per file (see its __init__.py)
  api/v1/endpoints/account/reviews.py the customer's routes
  api/v1/endpoints/reviews.py         the dashboard's routes
  api/v1/endpoints/review_files.py    development's stand-in for S3
backend/migrations/versions/0014_reviews.py
backend/scripts/review_storage.py     sets up the S3 bucket
frontend/src/
  reviews/                            the customer's pages (model.js holds the rules)
  admin/reviews/, admin/pages/Reviews.jsx   the dashboard's
```

Reviews read orders; orders know nothing of reviews.

## Tables (migration 0014)

| Table | Holds |
|---|---|
| `reviews` | the stars and words; `status` `pending` / `published` / `hidden`; `source` `order` / `whatsapp`; the plant's name and the name and city to show, copied in. One per customer per plant. `revision` goes up each time the customer changes it, so the shop can't publish words it hasn't read. |
| `review_media` | one row per photo or video: which review, what kind, and where the file is in storage |
| `review_reminders` | the email asking for a review, one per order, so nobody is asked twice |

## Photos and videos

Kept in a **private** bucket, `REVIEW_S3_BUCKET`, as `photos/2026/12/<id>.webp` and
`videos/2026/12/<id>.mp4`. Not in the plant photos' bucket: every file there can be read
by anyone who has its address. A file opens only through a link the API signs, which
runs out after an hour.

- A photo goes through the API: shrunk, turned into WebP, and stripped of where it was taken.
- A video is too big for that, so the phone sends it straight to S3 with a signed ticket
  naming the one file, its type and its largest size.
- A file that ends up in no review (taken out, never posted, its account deleted) is
  deleted by the minute's housekeeping.

**A video keeps whatever the phone wrote into it, which may include where it was taken.
Clean that out (ffmpeg) before any video is shown publicly.**

## Switching it on

1. **The bucket, once.** Put a new name in `REVIEW_S3_BUCKET` and run, from `backend/`:
   `python scripts/review_storage.py` to look, then `--apply`. Set the same name in the
   API server's environment. Until it is set, live reviews are stars and words only.
2. **The migration** runs with the deploy, as for any change (`alembic upgrade head`).
3. **The email** needs `EMAIL_PROVIDER=resend` on the API server and the housekeeping
   timer running (DEPLOY.md, "Housekeeping"). `REVIEW_ASK_AFTER_HOURS=0` turns it off.
4. If the bucket isn't in `ap-south-1`, change `media-src` in `customHttp.yml`, or the
   dashboard won't play its videos.

## Adding to it

- **Reviews on the plant page:** read the `published` rows in a new module in
  `services/reviews/`, and ask for a rebuild in `moderation.decide`. Clean videos first.
- **WhatsApp reviews:** a form on the dashboard that writes a review with `source`
  `whatsapp` and no account. Show it as "Shared on WhatsApp", never as a verified buyer,
  and only with the customer's say-so.
