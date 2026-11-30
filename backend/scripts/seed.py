"""
Load the plants in seed/ into the database.

    python scripts/seed.py

Each seed/<slug>.json is one plant, with `image.file` naming a photo beside it,
and, optionally, `gallery` entries that each name a further photo the same way.
Every photo goes through the same optimisation and storage as an admin upload,
so it lands in Supabase Storage when that is configured and on local disk
otherwise. Plants whose address is already taken, or retired, are skipped, so
running this twice is harmless.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.db.session import SessionLocal  # noqa: E402
from app.models.plant import Plant, RetiredSlug  # noqa: E402
from app.schemas.plant import PlantCreate  # noqa: E402
from app.services.images import optimize  # noqa: E402
from app.services.storage import get_storage  # noqa: E402
from app.services.variants import sync_default_from_plant  # noqa: E402

SEED_DIR = ROOT / "seed"


def store(entry: dict) -> None:
    """Replace an entry's `file` with the stored photo's url, preview and backdrop colour."""
    image = optimize((SEED_DIR / entry.pop("file")).read_bytes())
    url = get_storage().save(image.data, image.extension, image.content_type)
    entry.update(url=url, placeholder=image.placeholder, background=image.background)


def main() -> int:
    db = SessionLocal()
    try:
        for path in sorted(SEED_DIR.glob("*.json")):
            raw = json.loads(path.read_text())
            slug = raw["slug"]

            if db.query(Plant).filter_by(slug=slug).first() or db.get(RetiredSlug, slug):
                print(f"skip   {slug} (address already used)")
                continue

            store(raw["image"])
            for extra in raw.get("gallery", []):
                store(extra)

            # Same validation as the admin dashboard.
            plant = PlantCreate.model_validate(raw)
            created = Plant(**plant.model_dump())
            db.add(created)
            # Its one size, as the admin dashboard would make it.
            sync_default_from_plant(db, created)
            db.commit()
            print(f"added  {slug} -> {plant.image.url}")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
