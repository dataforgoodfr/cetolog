"""Charge le catalogue en base : dauphins, photos et empreintes.

Une livraison est un dossier de photos, rangé comme dans le bucket. Depuis la racine
du dépôt :

    uv run --group api python -m backend.database.seed <dossier>

Relancer ne crée pas de doublon : seules les photos et les empreintes qui manquent
sont ajoutées. Arrêté en cours de route, il reprend où il en était. Avec `--check`,
il lit les photos et affiche le résumé, sans toucher à la base.

La base est `DATABASE_URL`, déjà migrée (`cd backend/database && alembic upgrade head`).
"""

from __future__ import annotations

import argparse
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image
from sqlalchemy import Engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

import dorsalmatch
from backend.config import Settings
from backend.database.connection import connect
from backend.database.models import Embedding, Individual, Photo

SIDES = {"DD": "D", "DG": "G"}
BATCH = 50  # empreintes enregistrées à la fois : ce qu'on perd au plus en cas d'arrêt


@dataclass(frozen=True)
class CataloguePhoto:
    """Une photo de la livraison. None : absent du nom, ou illisible."""

    filename: str
    code: str | None
    side: str | None
    date: Date | None
    site: str | None
    sha256: str


# Lire les photos


def read_folder(folder: Path) -> list[CataloguePhoto]:
    paths = (path for path in folder.iterdir() if not path.name.startswith("."))
    return [read_photo(path) for path in sorted(paths) if path.is_file()]


def read_photo(path: Path) -> CataloguePhoto:
    """Le nom suit <Côté>_<Dauphin>_<AAAAMMJJ>_<Site>_<libre>.jpg"""
    side, code, day, site, *_ = [*path.stem.split("_"), None, None, None, None]
    return CataloguePhoto(
        filename=path.name,
        code=code if re.fullmatch(r"TUTR\d{4}", code or "") else None,
        side=SIDES.get(side),
        date=name_date(day) or exif_date(path),
        site=site,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def name_date(text: str | None) -> Date | None:
    """20220428 -> 28 avril 2022. Il faut 8 chiffres : 140617 est ambigu."""
    if not re.fullmatch(r"\d{8}", text or ""):
        return None
    return parse_date(text, "%Y%m%d")


def exif_date(path: Path) -> Date | None:
    """La date de prise de vue écrite par l'appareil photo."""
    with Image.open(path) as image:
        taken_at = image.getexif().get_ifd(0x8769).get(36867)  # DateTimeOriginal
    return parse_date(taken_at, "%Y:%m:%d %H:%M:%S")


def parse_date(text: str | None, format_: str) -> Date | None:
    try:
        return datetime.strptime(text or "", format_).date()
    except ValueError:
        return None


# Écrire en base


def add_photos(engine: Engine, delivery: str, photos: list[CataloguePhoto]) -> int:
    """Ajoute les dauphins et les photos qui manquent. Rend le nombre de photos."""
    with Session(engine) as db, db.begin():
        known = set(
            db.scalars(select(Photo.storage_key).where(Photo.delivery == delivery))
        )
        new = [p for p in photos if storage_key(delivery, p.filename) not in known]

        codes = sorted({photo.code for photo in new if photo.code})
        if codes:
            db.execute(
                insert(Individual)
                .values([{"code": code} for code in codes])
                .on_conflict_do_nothing()
            )
        ids = dict(db.execute(select(Individual.code, Individual.id)).all())
        db.add_all(
            Photo(
                storage_key=storage_key(delivery, photo.filename),
                is_reference=True,
                delivery=delivery,
                original_filename=photo.filename,
                individual_id=ids.get(photo.code),
                side=photo.side,
                date=photo.date,
                site=photo.site,
                sha256=photo.sha256,
            )
            for photo in new
        )
        return len(new)


def add_embeddings(engine: Engine, folder: Path, model: dorsalmatch.Model) -> int:
    """Calcule les empreintes qui manquent. Rend leur nombre."""
    done = select(Embedding.photo_id).where(Embedding.model == model.recipe.model)
    with Session(engine) as db:
        missing = db.execute(
            select(Photo.id, Photo.storage_key)
            .where(Photo.delivery == folder.name, Photo.id.not_in(done))
            .order_by(Photo.id)
        ).all()

    for start in range(0, len(missing), BATCH):
        with Session(engine) as db, db.begin():
            for photo_id, key in missing[start : start + BATCH]:
                with Image.open(folder / Path(key).name) as image:
                    (vector,) = model.embed([image])
                db.add(
                    Embedding(
                        photo_id=photo_id, model=model.recipe.model, vector=vector
                    )
                )
        print(f"empreintes : {min(start + BATCH, len(missing))} / {len(missing)}")
    return len(missing)


def storage_key(delivery: str, filename: str) -> str:
    """Le chemin de la photo dans le bucket."""
    return f"catalogue/{delivery}/{filename}"


# La commande


def summary(photos: Iterable[CataloguePhoto]) -> str:
    """Ce qui a été lu, et les photos dont le nom est à vérifier."""
    photos = list(photos)
    dolphins = {photo.code for photo in photos if photo.code}
    unreadable = [p.filename for p in photos if not (p.code and p.side)]
    lines = [
        f"{len(photos)} photos, {len(dolphins)} dauphins",
        f"{sum(photo.date is None for photo in photos)} photos sans date",
        f"{len(unreadable)} photos sans dauphin ou sans côté lisible",
    ]
    return "\n".join(lines + [f"  {filename}" for filename in unreadable])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path, help="le dossier de la livraison")
    parser.add_argument("--check", action="store_true", help="lire sans rien écrire")
    args = parser.parse_args()
    folder = args.folder.resolve()
    load_dotenv()
    url = Settings().database_url
    if not url and not args.check:
        raise SystemExit("DATABASE_URL manquante")

    photos = read_folder(folder)
    print(summary(photos))
    if args.check:
        return

    engine = connect(url.get_secret_value())
    print(f"photos ajoutées : {add_photos(engine, folder.name, photos)}")
    added = add_embeddings(engine, folder, dorsalmatch.load())
    print(f"empreintes ajoutées : {added}")


if __name__ == "__main__":
    main()
