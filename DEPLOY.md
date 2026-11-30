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

`TRUST_PROXY_HEADERS` stays off. Clients connect to this instance directly, and a
forged `X-Forwarded-For` would reset the login lockout.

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
