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

## Rate limiting

Until this was added, nothing limited how fast one caller could use the API. A single
unauthenticated client sustained 664 requests a second against
`POST /api/v1/plants/{slug}/view` and every one was answered `204`; each is a
database write, and the whole shop is one Lightsail instance and one
`db.t4g.micro`, so that is the cheapest way there is to take it offline. The shop's
pages are static files on CloudFront and never call the API, so real traffic is
small: QR scans reporting themselves, cart and checkout, sign-in. The limits sit
well above that and far below the flood. Each is per client address, in Caddy,
before the request reaches uvicorn:

| What | Limit | Why |
|---|---|---|
| Analytics beacons (`/plants/{slug}/view`, `/tap`, `/plants/taps`) | 30 a minute | One per plant scanned, so a busy customer makes about ten. A lost beacon is one uncounted scan, so this is the tight one |
| Admin login, and `/account/auth/` | 10 a minute each | A person signs in once and mistypes a couple of times. A second line behind the app's own lockout, and these endpoints can send email |
| Everything else | 300 a minute | A backstop so an endpoint nobody named is still not open to the flood |

The reasoning for each number is in `deploy/Caddyfile`, where it can be argued with.
That file is a reference, not a copy of what is running: the live Caddyfile is on the
instance and has not been compared with it. Diff the two before adopting.

**This needs a custom Caddy build.** `rate_limit` is a community module
(`mholt/caddy-ratelimit`), not part of Caddy, and the stock binary from the package
refuses a Caddyfile that uses it. Build one with xcaddy, on a machine with Go:

```bash
go install github.com/caddyserver/xcaddy/cmd/xcaddy@latest
xcaddy build --with github.com/mholt/caddy-ratelimit
```

Install it on the instance, keeping the stock binary, and check the config before
starting:

```bash
sudo systemctl stop caddy
sudo cp /usr/bin/caddy /usr/bin/caddy.stock
sudo cp ./caddy /usr/bin/caddy
sudo apt-mark hold caddy
sudo mkdir -p /var/log/caddy && sudo chown caddy:caddy /var/log/caddy
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl start caddy
```

The hold matters: an ordinary `apt upgrade` would put the stock Caddy back, and the
next restart would fail on the unknown directive. Before copying the file over,
confirm the port in `reverse_proxy` matches the one uvicorn really listens on
(`systemctl cat stomatal-api`). To go back, copy `caddy.stock` over `caddy` and
restore the old Caddyfile. Counters are in memory, so a restart of Caddy gives every
client a fresh allowance; a reload does not.

Anyone unwilling to rebuild Caddy can use the fail2ban fallback at the bottom of
`deploy/Caddyfile`. It works from Caddy's access log with the stock binary, but it
bans an address a moment into a burst rather than answering `429` throughout.

To check that a flood is refused, run this from a machine that is not the server
(your own address is the one that will be limited, and it lifts within a minute):

```bash
for i in $(seq 1 60); do
  curl -s -o /dev/null -w "%{http_code}\n" -X POST \
    https://api.stomatalworld.app/api/v1/plants/taps?p=none
done | sort | uniq -c
```

The first 30 or so should show `204` (or whatever the endpoint answers for that
input) and the rest `429`. A `429` carries a `Retry-After` header. If all 60 succeed,
the limit is not loaded: check `caddy list-modules | grep rate_limit` on the
instance.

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
