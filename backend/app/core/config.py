import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Obvious placeholder, and long enough not to trip HS256 key-length warnings
# in development. Refused outright when ENVIRONMENT=production.
DEV_SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"
MIN_SECRET_KEY_LENGTH = 32
# Held to the same length as SECRET_KEY: anyone holding the OTP key can test
# every six-digit code against a stored hash in well under a second.
MIN_OTP_HASH_KEY_LENGTH = 32

# The keys each provider cannot work without. A provider chosen without them
# would fail on the first customer who asked for a code, not at startup.
EMAIL_PROVIDER_KEYS = {
    "console": (),
    "resend": ("RESEND_API_KEY",),
    "ses": ("AWS_REGION", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
}
PHONE_OTP_PROVIDER_KEYS = {
    "console": (),
    "whatsapp": ("WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_OTP_TEMPLATE"),
    "msg91": ("MSG91_AUTH_KEY", "MSG91_OTP_TEMPLATE_ID"),
}
# Chosen one at a time. PayU does not need Razorpay's secrets, or the reverse:
# the validator below only asks for the keys of the provider that was named.
PAYU_KEYS = ("PAYU_MERCHANT_KEY", "PAYU_SALT")
RAZORPAY_KEYS = ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    PROJECT_NAME: str = "StomatalWorld API"
    API_V1_PREFIX: str = "/api/v1"
    ENVIRONMENT: str = "development"

    # SQLite for local development; point this at Postgres in production.
    DATABASE_URL: str = "sqlite:///./ornamental.db"

    SECRET_KEY: str = DEV_SECRET_KEY
    # The dashboard's own sign-in. Short, because an admin token opens every
    # order, address and payment the shop has, and until admin_sessions existed
    # a leaked one could not be taken back. The browser renews it quietly from
    # the refresh session, the way a customer's does.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=1)
    # How long the dashboard stays signed in between renewals. Revocable: the
    # row is deleted and the next renewal fails.
    ADMIN_SESSION_DAYS: int = Field(default=7, ge=1)

    # Failed-login lockout. One password guards the whole dashboard, so a
    # client that keeps guessing is made to wait instead of being allowed to
    # work through a wordlist. The same span is both the lockout and the
    # window a failure is remembered for.
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    # Whether to believe X-Forwarded-For when deciding who a failed attempt
    # belongs to. Only true behind a proxy that sets it — Vercel does; a
    # server reached directly does not, and there the header is a forgery
    # waiting to hand a guesser a fresh allowance per request.
    TRUST_PROXY_HEADERS: bool = bool(os.environ.get("VERCEL"))

    # The single admin login. There is no users table and no signup.
    ADMIN_EMAIL: str = "admin@stomatalworld.local"
    # Plaintext fallback for convenience. Prefer ADMIN_PASSWORD_HASH: set that
    # and the plaintext one is ignored, so no readable password sits in the
    # hosting dashboard. Generate with scripts/hash_password.py
    ADMIN_PASSWORD: str = "changeme123"
    ADMIN_PASSWORD_HASH: str = ""

    # Photo files. S3 is the production store. Supabase is the old store, still
    # accepted so a deployment can keep serving until its files are moved.
    # Leave both unset to store uploads on local disk (dev only).
    S3_BUCKET: str = ""
    # Folder inside the bucket. Uploads land at images/<file>.
    S3_PREFIX: str = "images"
    # No trailing slash, and no folder. The folder comes from S3_PREFIX.
    # https://stomatalworld-general-bucket.s3.ap-south-1.amazonaws.com
    S3_PUBLIC_BASE_URL: str = ""
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_KEY: str = ""
    SUPABASE_BUCKET: str = "plant-images"

    # Uploaded photos are resized and re-encoded before storage; a 4MB phone
    # photo is unusable on store Wi-Fi.
    IMAGE_MAX_DIMENSION: int = 1600
    IMAGE_QUALITY: int = 80

    # The shop bakes its plants in at build time rather than fetching them, so a
    # save here has to ask it to rebuild. REBUILD_HOOK_URL is that address:
    # an Amplify incoming webhook, or the older Vercel deploy hook. Unset
    # locally, where there is nothing to rebuild. See app/services/rebuild.py.
    REBUILD_HOOK_URL: str = ""
    VERCEL_DEPLOY_HOOK_URL: str = ""

    # Origins allowed to call this API (the shop, plus local dev).
    # Override with a JSON list to add another domain without a code change.
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        # The same dev server opened as an address. A browser treats this as a
        # different site from localhost, and refuses the call otherwise.
        "http://127.0.0.1:5173",
        # `npm run preview` — a production build, checked locally.
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        # The shop's own domain. `www` is where it answers; the apex redirects
        # there, but a browser sends the origin it started on, so both are listed.
        "https://www.stomatalworld.app",
        "https://stomatalworld.app",
    ]
    # Was a pattern for Vercel preview deployments. The shop is on Amplify now,
    # and the two *.vercel.app projects answer 404, which means those names are
    # free for anyone to register. An origin on this list is told it may send
    # credentials (main.py allows them), so leaving dead names here would hand
    # whoever claimed one a credentialed foothold. Empty disables the pattern.
    CORS_ORIGIN_REGEX: str = ""

    # Local-disk uploads, used only when Supabase Storage isn't configured.
    MEDIA_ROOT: str = "./media"
    MEDIA_URL: str = "/media"

    # --- Customer accounts, cart and orders (ACCOUNTS_AND_ORDERS.md) ---------
    # Customer accounts are always on; there is no switch. Ordering on the site
    # is CHECKOUT_ENABLED's to say, and what an order does about money is
    # PAYMENT_PROVIDER's, both below.

    # Where the shop itself answers, for links in emails and OAuth origins.
    PUBLIC_SITE_URL: str = "http://localhost:5173"
    # Where this API itself answers on the internet, e.g. https://api.stomatalworld.app.
    # PayU posts the customer's browser back to it. Empty means the address the
    # request came in on, which is right locally and behind a proxy that passes
    # X-Forwarded-Proto; set it in production so it never depends on that.
    PUBLIC_API_URL: str = ""

    # A short access token, renewed from a long refresh session that is stored
    # hashed in the database, so a lost phone can be signed out from elsewhere.
    CUSTOMER_ACCESS_TOKEN_MINUTES: int = Field(default=15, ge=1)
    CUSTOMER_SESSION_DAYS: int = Field(default=30, ge=1)

    # Continue with Google. Only the client ID is needed: the browser gets a
    # signed ID token, and this server checks Google's signature and our
    # audience on it. Required in production; in development it may be left
    # empty, and then the shop hides the button and /account/auth/google
    # answers 503.
    GOOGLE_CLIENT_ID: str = ""

    # One-time codes. Fewer than four digits is guessable inside the attempt
    # limit; more than eight is miserable to copy off a lock screen.
    OTP_LENGTH: int = Field(default=6, ge=4, le=8)
    OTP_TTL_MINUTES: int = Field(default=10, ge=1)
    OTP_MAX_ATTEMPTS: int = Field(default=5, ge=1)
    OTP_RESEND_SECONDS: int = Field(default=60, ge=0)
    # Codes are stored as an HMAC with this key, never as the code itself.
    OTP_HASH_KEY: str = ""
    # A ceiling on codes sent by everybody, in any one hour. The per-destination
    # and per-IP limits stop one phone or one client flooding; neither stops a
    # thousand clients each asking for twenty, and every code sent by WhatsApp or
    # SMS costs the shop real money. Past this, codes are refused until the hour
    # rolls on and the shop is told (app/services/accounts/otp.py). Generous
    # enough that an ordinary day never reaches it.
    OTP_MAX_PER_HOUR: int = Field(default=300, ge=1)

    # "console" prints the message in the backend terminal: free, and for
    # local testing only. See app/services/providers/.
    EMAIL_PROVIDER: Literal["console", "resend", "ses"] = "console"
    EMAIL_FROM: str = "StomatalWorld <hello@stomatalworld.app>"
    RESEND_API_KEY: str = ""
    AWS_REGION: str = "ap-south-1"
    AWS_ACCESS_KEY_ID: str = ""
    AWS_SECRET_ACCESS_KEY: str = ""

    PHONE_OTP_PROVIDER: Literal["console", "whatsapp", "msg91"] = "console"
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_OTP_TEMPLATE: str = ""
    # The code beside the template in WhatsApp Manager. English is "en";
    # English (US) is "en_US". A mismatch is refused by Meta.
    WHATSAPP_OTP_LANGUAGE: str = "en"
    MSG91_AUTH_KEY: str = ""
    MSG91_OTP_TEMPLATE_ID: str = ""

    # Ordering on the site. Off (the default) means the cart only sends orders
    # on WhatsApp: the checkout, order and payment routes are not registered at
    # all, and the shop hides "Order here". On, a signed-in customer with a
    # verified mobile can place an order, paid as PAYMENT_PROVIDER says.
    CHECKOUT_ENABLED: bool = False

    # How an order is paid for. Naming one is the whole switch; the other
    # providers' secrets are not required, and are not read.
    #   none       no online payment: an order is placed with its payment "due",
    #              and the shop confirms it and collects the money, as it does on
    #              WhatsApp today (decision D4). Never marked paid by itself.
    #   simulated  a pretend payment step with "Pay (test)" and "Fail (test)", so
    #              the whole flow can be tried without a gateway. No money moves.
    #              Development and staging only: refused in production.
    #   payu       PayU's hosted page. The one the shop uses.
    #   razorpay   Razorpay Standard Checkout. Built, kept beside PayU, unused.
    PAYMENT_PROVIDER: Literal["none", "simulated", "payu", "razorpay"] = "none"
    PAYU_MERCHANT_KEY: str = ""
    PAYU_SALT: str = ""
    # test talks to https://test.payu.in and moves no live money. live talks
    # to https://secure.payu.in. The default is test so a copied example
    # cannot point at the live gateway by accident; production refuses that
    # combination below.
    PAYU_MODE: Literal["test", "live"] = "test"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # Printed on every invoice when set, and left off when empty: the shop's
    # postal address (lines separated by \n) and its GST number. Never made up.
    INVOICE_ADDRESS: str = ""
    INVOICE_GSTIN: str = ""

    # Where the shop is told that money needs a person: an after-payment task
    # that gave up, or a refund that is owed (app/services/orders/alerts.py,
    # swept by scripts/tick.py). Empty falls back to ADMIN_EMAIL, so the alerts
    # reach the dashboard login by default rather than nobody.
    ALERT_EMAIL: str = ""

    # --- Reviews (REVIEWS.md) ------------------------------------------------
    # The photos and videos customers add to their reviews. They are private until
    # the shop publishes a review, so they have a bucket of their own that nobody
    # can read without a signed link: never S3_BUCKET, whose every file is public.
    # Empty in production means reviews are stars and words only.
    REVIEW_S3_BUCKET: str = ""
    # Where they go on this machine instead, in development. Not MEDIA_ROOT, which
    # is served to anyone who asks.
    PRIVATE_MEDIA_ROOT: str = "./media-private"
    REVIEW_MAX_PHOTOS: int = Field(default=5, ge=0, le=12)
    REVIEW_MAX_VIDEO_MB: int = Field(default=50, ge=1, le=500)
    REVIEW_MAX_VIDEO_SECONDS: int = Field(default=30, ge=5, le=300)
    # How long after an order is marked Delivered the customer is emailed to ask
    # for a review, if they haven't left one. 0 turns the email off.
    REVIEW_ASK_AFTER_HOURS: int = Field(default=8, ge=0, le=72)
    # And only between these hours in India, so nobody's phone buzzes at night.
    REVIEW_ASK_FROM_HOUR: int = Field(default=9, ge=0, le=23)
    REVIEW_ASK_UNTIL_HOUR: int = Field(default=20, ge=1, le=24)

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @model_validator(mode="after")
    def _reject_weak_secret_in_production(self) -> "Settings":
        """
        Fail loudly at startup rather than quietly signing tokens with a key
        anyone can read in the source.
        """
        if not self.is_production:
            return self

        if self.SECRET_KEY == DEV_SECRET_KEY:
            raise ValueError(
                "SECRET_KEY is still the development default. Set a real one:\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )

        if len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(
                f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters "
                f"in production (got {len(self.SECRET_KEY)})."
            )

        if not self.ADMIN_PASSWORD_HASH and self.ADMIN_PASSWORD == "changeme123":
            raise ValueError(
                "Set ADMIN_PASSWORD (or better, ADMIN_PASSWORD_HASH) before "
                "running in production."
            )

        if not (self.uses_s3_storage or self.uses_supabase_storage):
            # Local disk is wiped on redeploy, and read-only on Vercel.
            raise ValueError(
                "Set S3_BUCKET and S3_PUBLIC_BASE_URL in production; "
                "photos can't be stored on the server's own disk."
            )

        if self.DATABASE_URL.startswith("sqlite"):
            raise ValueError(
                "Set DATABASE_URL to the Supabase Postgres connection string in production."
            )

        return self

    @model_validator(mode="after")
    def _require_real_sign_in_in_production(self) -> "Settings":
        """
        Customer accounts are always on, and customers sign in with Google, so
        production needs GOOGLE_CLIENT_ID, and OTP_HASH_KEY at least
        MIN_OTP_HASH_KEY_LENGTH long for the codes that will prove a mobile
        number at order time.

        A real email or phone sender is not needed to start. While either is
        still `console`, its codes are refused in production with a 503 rather
        than printed into the logs (otp.require_a_real_sender). A real provider
        that is chosen must have its keys.

        In development Google is optional: without a client ID the shop hides
        the button and the route answers 503.
        """
        if not self.is_production:
            return self

        if not self.GOOGLE_CLIENT_ID:
            raise ValueError(
                "Set GOOGLE_CLIENT_ID in production; customers sign in with Google, "
                "and without it nobody can."
            )

        if len(self.OTP_HASH_KEY) < MIN_OTP_HASH_KEY_LENGTH:
            raise ValueError(
                f"Set OTP_HASH_KEY to at least {MIN_OTP_HASH_KEY_LENGTH} characters "
                "in production; it is what stops a copy of the database from "
                "giving away the codes:\n"
                '  python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )

        self._require_keys("EMAIL_PROVIDER", EMAIL_PROVIDER_KEYS[self.EMAIL_PROVIDER])
        self._require_keys(
            "PHONE_OTP_PROVIDER", PHONE_OTP_PROVIDER_KEYS[self.PHONE_OTP_PROVIDER]
        )
        return self

    @model_validator(mode="after")
    def _require_payment_provider(self) -> "Settings":
        """
        The provider that was named has to be able to take a payment, and to
        check that a reply really came from it. Checked wherever it is chosen,
        development included, so the first customer is not the one who finds
        out a key is missing.

        The gateway has to match the machine. A production shop must not
        silently charge PayU's test gateway, and a dev machine must not move
        live money. The same split applies to Razorpay's key prefix. The
        provider that was not chosen is not looked at, so its secrets can
        stay empty.
        """
        # "simulated" needs no keys; its own validator keeps it out of production.
        if self.PAYMENT_PROVIDER in ("none", "simulated"):
            return self

        if self.PAYMENT_PROVIDER == "payu":
            self._require_keys("PAYMENT_PROVIDER", PAYU_KEYS)
            if self.is_production and self.PAYU_MODE == "test":
                raise ValueError(
                    "PAYMENT_PROVIDER is 'payu' with PAYU_MODE=test, but ENVIRONMENT "
                    "is production. A live shop must not send customers to PayU's test "
                    "gateway. Set PAYU_MODE=live, or stay on PAYMENT_PROVIDER=none."
                )
            if self.ENVIRONMENT.lower() == "development" and self.PAYU_MODE == "live":
                raise ValueError(
                    "PAYMENT_PROVIDER is 'payu' with PAYU_MODE=live, but ENVIRONMENT "
                    "is development. Live money must not move from a dev machine. "
                    "Set PAYU_MODE=test, or stay on PAYMENT_PROVIDER=none."
                )
            if self.is_production and not self.PUBLIC_API_URL.startswith("https://"):
                raise ValueError(
                    "PAYMENT_PROVIDER is 'payu' in production, but PUBLIC_API_URL is not "
                    "an https:// address. PayU posts the customer back to it; without it "
                    "the address is guessed from the request, which behind a proxy can be "
                    "wrong. Set PUBLIC_API_URL=https://api.stomatalworld.app."
                )
            return self

        self._require_keys("PAYMENT_PROVIDER", RAZORPAY_KEYS)
        key_id = self.RAZORPAY_KEY_ID
        if self.ENVIRONMENT.lower() == "development" and not key_id.startswith("rzp_test_"):
            raise ValueError(
                "RAZORPAY_KEY_ID in development must start with rzp_test_. "
                "A live key (rzp_live_) is refused here so a dev machine cannot "
                "take live money."
            )
        if self.is_production and not key_id.startswith("rzp_live_"):
            raise ValueError(
                "RAZORPAY_KEY_ID in production must start with rzp_live_. "
                "A test key (rzp_test_) is refused so the live shop does not "
                "silently use Razorpay's test gateway."
            )
        return self

    @model_validator(mode="after")
    def _refuse_simulated_payments_in_production(self) -> "Settings":
        """
        A simulated payment marks an order paid when nobody has paid. Harmless on a
        test shop; in production it would hand plants away, so it never starts there.
        """
        if self.is_production and self.PAYMENT_PROVIDER == "simulated":
            raise ValueError(
                "PAYMENT_PROVIDER is 'simulated', which marks orders paid without any "
                "money moving. It is for development and staging only; use 'none' "
                "(pay on confirmation) or 'razorpay' in production."
            )
        return self

    def _require_keys(self, choice: str, keys: tuple[str, ...]) -> None:
        missing = [key for key in keys if not getattr(self, key)]
        if missing:
            raise ValueError(
                f"{choice} is '{getattr(self, choice)}', which needs "
                f"{', '.join(missing)} set; without them it would fail on the first "
                "customer to reach it rather than here at startup."
            )

    @property
    def uses_s3_storage(self) -> bool:
        return bool(self.S3_BUCKET and self.S3_PUBLIC_BASE_URL)

    @property
    def uses_supabase_storage(self) -> bool:
        return bool(self.SUPABASE_URL and self.SUPABASE_SERVICE_KEY)


def load_settings() -> Settings:
    # ENV_FILE picks a different file for one-off commands, e.g. running the
    # migrations against Supabase with `ENV_FILE=.env.production alembic upgrade head`,
    # so production keys never have to be typed into the shell.
    return Settings(_env_file=os.environ.get("ENV_FILE", ".env"))


@lru_cache
def get_settings() -> Settings:
    return load_settings()


settings = get_settings()
