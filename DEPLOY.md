# Deploying

The shop, the API, the database and the photos are on AWS, in Mumbai (`ap-south-1`).

```
www.stomatalworld.app                         shop       Amplify Hosting, CloudFront d2bmf20iob64hc.cloudfront.net
http://65.0.217.115                           API        Lightsail, FastAPI
stomatalworld.ctqkgm2i8uu6.ap-south-1.rds.amazonaws.com   database   RDS PostgreSQL, database stomatalworld
stomatalworld-general-bucket/images           photos     S3
```

**The shop is live at [https://www.stomatalworld.app](https://www.stomatalworld.app).**
DNS is at Name.com. `www` is a CNAME to `d2bmf20iob64hc.cloudfront.net`. The apex
name `stomatalworld.app` has no record yet, so only `www` answers.

The API is the Lightsail instance at `http://65.0.217.115`. It has no domain and no
HTTPS. The Amplify build sets `VITE_API_URL` to that address. A browser on the HTTPS
shop will not call an HTTP API, so admin sign-in, scan counts and saves from the
public site stay blocked until the API is served at `https://api.stomatalworld.app`.

---

## Shop (Amplify)

Amplify builds the repository and publishes the static site. The catalogue is baked
during that build by `frontend/scripts/build-catalogue.js`, which reads the API and
writes:

```
/catalogue/index.json            every plant, for the home page
/catalogue/settings.json         the contact details
/catalogue/plants/<slug>.json    one plant, for its own page
```

A visitor reads those files from CloudFront. The files change only when Amplify
builds again.

Set `VITE_API_URL` on the Amplify app to the API address, with no trailing slash.
Without it, the build falls back to the old API host in `frontend/src/lib/api.js`
and `frontend/scripts/build-catalogue.js`.

## API (Lightsail)

The FastAPI app from `backend/` runs on the Lightsail instance. Its environment:

| Key | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | `postgresql+psycopg://stomatal:PASSWORD@stomatalworld.ctqkgm2i8uu6.ap-south-1.rds.amazonaws.com:5432/stomatalworld?sslmode=require` |
| `SECRET_KEY` | a long random value |
| `ADMIN_EMAIL` | the dashboard login |
| `ADMIN_PASSWORD_HASH` | from `python scripts/hash_password.py` |
| `S3_BUCKET` | `stomatalworld-general-bucket` |
| `S3_PREFIX` | `images` |
| `S3_PUBLIC_BASE_URL` | `https://stomatalworld-general-bucket.s3.ap-south-1.amazonaws.com` |
| `AWS_REGION` | `ap-south-1` |
| `REBUILD_HOOK_URL` | the Amplify incoming webhook |

`AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` are needed when the instance has no
role that can write to the bucket. The laptop uses an IAM user, `stomatal-photos`,
for the same two variables. Neither value belongs in the frontend or in git.

`ALERT_EMAIL` is where the shop is told that money needs a person: an
after-payment task that gave up, or a refund that is owed. Left empty it falls
back to `ADMIN_EMAIL`, so the alerts reach the dashboard login rather than
nobody. They are only as good as `EMAIL_PROVIDER`, so that has to be a real
sender, not `console`.

**`TRUST_PROXY_HEADERS` stays off — and leave it off.** Caddy now terminates TLS
in front of uvicorn, so this instance is *not* reached directly any more. It still
keys the lockout on the real client address, because uvicorn's own
`--proxy-headers` (on by default, trusting `127.0.0.1`) rewrites `request.client`
to the right-most untrusted hop before the app sees it. Turning
`TRUST_PROXY_HEADERS` on would make `login_guard.client_key` read the *left-most*
`X-Forwarded-For` entry instead, which Caddy lets the caller prepend — handing a
password guesser a fresh allowance on every request. Two things to keep true:

- uvicorn must not be started with `--forwarded-allow-ips '*'`. Check with
  `systemctl cat stomatal-api | grep -i forwarded-allow-ips`. With `*`, uvicorn
  takes the left-most entry too, and the lockout can be stepped around the same way.
- Caddy must keep setting `X-Forwarded-For` itself (its `reverse_proxy` default).

## Housekeeping (the tick)

Three things have to happen without a customer, and nothing on the host did them
until the timer existed: unpaid orders that waited past `PAYMENT_WINDOW` were only
expired when somebody happened to read an order, a confirmation email that failed
was never retried, and a customer who paid and closed the tab before PayU sent
them back (with the webhook missed too) sat `awaiting_payment` until they came
back by themselves.

`backend/scripts/tick.py` does all three, plus the alert sweep. Install it once:

```bash
sudo cp deploy/stomatal-tick.service deploy/stomatal-tick.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now stomatal-tick.timer
```

Check it:

```bash
systemctl list-timers stomatal-tick.timer
```

```bash
journalctl -u stomatal-tick.service -n 50
```

A round that finds nothing to do logs nothing and costs two indexed queries. The
unit runs as `ubuntu` from `/opt/stomatalworld/backend` with the API's own
interpreter and `.env`, so it can never work on a different database from the one
serving customers.

## Refunds

The shop refunds in PayU's own dashboard; nothing in this code moves money. What
the code does is **record** that it moved, which is what makes an order stop
saying "Refund due": open the order in the dashboard, *Record a refund*, and put
in the amount and PayU's refund id (or the bank's UTR). A full refund sets the
order's payment status to `refunded`; a partial one leaves it paid and shows what
is still out. The same refund keyed in twice is refused rather than counted twice.

Migration `0012` adds the `refunds` table, so run `alembic upgrade head` before
the code that uses it, as for any schema change. Reading an order tolerates the
table being missing (it shows no refunds rather than failing), so a deploy that
gets ahead of its migration degrades instead of breaking every order; recording
one does not.

Checks:

- `http://65.0.217.115/health` → `{"status":"ok"}`
- `http://65.0.217.115/api/v1/plants` → the 66 plants, each photo on the S3 bucket

## Database (RDS)

PostgreSQL on `db.t4g.micro`, one instance, 20 GiB gp3, database name `stomatalworld`,
user `stomatal`. Port 5432 is open to the Lightsail instance. The password is only in
the API's `DATABASE_URL`.

Schema changes run against that URL before the code that needs them:

```bash
cd backend
ENV_FILE=.env.production alembic upgrade head
```

A locked-out dashboard login is a row in `login_attempts`. Deleting that row clears
the wait.

## Photos (S3)

Uploads are resized to WebP and stored at `images/<file>` in
`stomatalworld-general-bucket`. The plant row stores the public URL
`https://stomatalworld-general-bucket.s3.ap-south-1.amazonaws.com/images/<file>`.
The bucket allows public reads. A copy of the current files is on this machine at
`backend/backups/plant-images`.

## After a save

Adding, editing or deleting a plant, or saving the contact details, writes to RDS
immediately and then POSTs to `REBUILD_HOOK_URL` (`app/services/rebuild.py`). That
webhook starts an Amplify build, which bakes the new catalogue. With the hook unset
the save still succeeds and the shop stays on the previous build.

Create the webhook in Amplify under Hosting → the app → Incoming webhooks, and put
the URL in the Lightsail environment.
