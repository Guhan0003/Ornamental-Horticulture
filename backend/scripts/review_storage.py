"""
Set up the private S3 bucket customers' review photos and videos are kept in.

    python scripts/review_storage.py            look, and say what is missing
    python scripts/review_storage.py --apply    make it so

The bucket is REVIEW_S3_BUCKET, in AWS_REGION, reached with the AWS_* keys the
API uses for plant photos. It must not be S3_BUCKET: every file in that one can be
read by anyone, and a review's files are private until the shop publishes it.

What it sets, each the same however many times it is run:

- the bucket itself, if there isn't one;
- all public access blocked, so a file opens only with a link this API signed;
- CORS for the shop's own addresses, so a customer's browser may upload a video
  straight to it (POST) and nothing more;
- a rule that clears away uploads that were never finished.

The keys need s3:CreateBucket, s3:PutBucketPublicAccessBlock, s3:PutBucketCORS and
s3:PutLifecycleConfiguration to run this. The API itself needs only s3:PutObject,
s3:GetObject and s3:DeleteObject on the bucket's files, and s3:ListBucket on the
bucket (without it S3 answers "forbidden" instead of "not there").
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import boto3  # noqa: E402
from botocore.exceptions import BotoCoreError, ClientError  # noqa: E402

from app.core.config import settings  # noqa: E402

PRIVATE = {
    "BlockPublicAcls": True,
    "IgnorePublicAcls": True,
    "BlockPublicPolicy": True,
    "RestrictPublicBuckets": True,
}
SHOP = ["https://www.stomatalworld.app", "https://stomatalworld.app"]
CORS = [
    {
        "AllowedOrigins": SHOP,
        "AllowedMethods": ["POST"],
        "AllowedHeaders": ["*"],
        "MaxAgeSeconds": 3600,
    }
]
LIFECYCLE = [
    {
        "ID": "abandoned-uploads",
        "Status": "Enabled",
        "Filter": {"Prefix": ""},
        "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": 1},
    }
]


def _read(call, missing: tuple[str, ...]):
    """What is set now, or None when it was never set."""
    try:
        return call()
    except ClientError as exc:
        if exc.response["Error"]["Code"] in missing:
            return None
        raise


def steps(client, bucket: str, region: str) -> list[tuple[str, bool, callable]]:
    """Each thing to set: what it is, whether it already is, and how to set it."""
    exists = _read(lambda: client.head_bucket(Bucket=bucket), ("404", "NoSuchBucket")) is not None

    def create():
        extra = {} if region == "us-east-1" else {
            "CreateBucketConfiguration": {"LocationConstraint": region}
        }
        client.create_bucket(Bucket=bucket, **extra)

    access = exists and _read(
        lambda: client.get_public_access_block(Bucket=bucket)["PublicAccessBlockConfiguration"],
        ("NoSuchPublicAccessBlockConfiguration",),
    )
    cors = exists and _read(
        lambda: client.get_bucket_cors(Bucket=bucket)["CORSRules"], ("NoSuchCORSConfiguration",)
    )
    rules = exists and _read(
        lambda: client.get_bucket_lifecycle_configuration(Bucket=bucket)["Rules"],
        ("NoSuchLifecycleConfiguration",),
    )
    return [
        ("the bucket exists", exists, create),
        (
            "nobody can read it without a signed link",
            access == PRIVATE,
            lambda: client.put_public_access_block(
                Bucket=bucket, PublicAccessBlockConfiguration=PRIVATE
            ),
        ),
        (
            "the shop's pages may upload a video to it",
            cors == CORS,
            lambda: client.put_bucket_cors(Bucket=bucket, CORSConfiguration={"CORSRules": CORS}),
        ),
        (
            "unfinished uploads are cleared away",
            bool(rules) and any(rule.get("ID") == "abandoned-uploads" for rule in rules),
            lambda: client.put_bucket_lifecycle_configuration(
                Bucket=bucket, LifecycleConfiguration={"Rules": LIFECYCLE}
            ),
        ),
    ]


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(description="Set up the private bucket for review photos and videos.")
    parser.add_argument("--apply", action="store_true", help="make the changes, not only list them")
    options = parser.parse_args(argv)

    bucket, region = settings.REVIEW_S3_BUCKET, settings.AWS_REGION
    if not bucket:
        print("REVIEW_S3_BUCKET is not set. Choose a name, e.g. stomatalworld-reviews.")
        return 1
    if bucket == settings.S3_BUCKET:
        print(f"REVIEW_S3_BUCKET is S3_BUCKET ({bucket}), whose files anyone can read. Use another.")
        return 1

    if client is None:
        keys = {}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            keys = {
                "aws_access_key_id": settings.AWS_ACCESS_KEY_ID,
                "aws_secret_access_key": settings.AWS_SECRET_ACCESS_KEY,
            }
        client = boto3.client("s3", region_name=region, **keys)

    print(f"{bucket} ({region})")
    missing = 0
    try:
        for what, done, fix in steps(client, bucket, region):
            if done:
                print(f"  ok       {what}")
            elif options.apply:
                fix()
                print(f"  set      {what}")
            else:
                missing += 1
                print(f"  missing  {what}")
    except (BotoCoreError, ClientError) as exc:
        print(f"  stopped: {exc}")
        return 1
    if missing:
        print("Nothing was changed. Run again with --apply to set these.")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
