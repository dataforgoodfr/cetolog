"""Remplit la base depuis `data/` : photos, empreintes et sorties déjà validées.

`data/` est rangé comme le bucket (voir `_docs/databases/datalake.md`) :

- `catalogue/<livraison>/` : les photos de référence, décrites par leur nom ;
- `best_of/<sortie>/` : les photos annotées, décrites par `evaluation/` ;
- `evaluation/correspondance_best_of.csv` : le dauphin de chaque photo de `best_of/`.

Depuis la racine du dépôt :

    uv run --group api python -m backend.database.seed

Une sortie annotée entre comme si elle était passée par l'appli : le modèle propose,
et la réponse de Miraceti est le choix enregistré.

Relancer ne crée pas de doublon : seul ce qui manque est ajouté. Arrêté en cours de
route, il reprend où il en était. Avec `--check`, il lit les photos et affiche le
résumé, sans toucher à la base.

La base est `DATABASE_URL`, déjà migrée (`cd backend/database && alembic upgrade head`).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date as Date
from datetime import datetime
from pathlib import Path, PurePosixPath

from dotenv import load_dotenv
from PIL import Image
from sqlalchemy import Engine, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

import dorsalmatch
from backend.api.services.catalogue import Catalogue
from backend.api.services.matches import Matches
from backend.config import Settings
from backend.database.connection import connect
from backend.database.models import Embedding, Individual, Match, MatchingSession, Photo

ANNOTATIONS = Path("evaluation/correspondance_best_of.csv")
SIDES = {"DD": "D", "DG": "G"}
BATCH = 50  # empreintes enregistrées à la fois : ce qu'on perd au plus en cas d'arrêt


@dataclass(frozen=True)
class PhotoFile:
    """Une photo de `data/`. None : on ne sait pas."""

    storage_key: str  # le chemin dans `data/`, le même que dans le bucket
    is_reference: bool
    code: str | None
    side: str | None
    date: Date | None
    site: str | None
    sha256: str
    session_number: int | None = None  # n° de la sortie ce jour-là
    local_number: int | None = None  # n° du dauphin dans la sortie

    @property
    def filename(self) -> str:
        return PurePosixPath(self.storage_key).name

    @property
    def delivery(self) -> str:
        return PurePosixPath(self.storage_key).parent.name


# Lire le catalogue : tout est dans le nom des fichiers


def read_catalogue(data: Path) -> list[PhotoFile]:
    paths = sorted((data / "catalogue").glob("*/*"))
    return [
        read_catalogue_photo(data, path)
        for path in paths
        if path.is_file() and not path.name.startswith(".")
    ]


def read_catalogue_photo(data: Path, path: Path) -> PhotoFile:
    """Le nom suit <Côté>_<Dauphin>_<AAAAMMJJ>_<Site>_<libre>.jpg"""
    side, code, day, site, *_ = [*path.stem.split("_"), None, None, None, None]
    return PhotoFile(
        storage_key=path.relative_to(data).as_posix(),
        is_reference=True,
        code=code if re.fullmatch(r"TUTR\d{4}", code or "") else None,
        side=SIDES.get(side),
        date=name_date(day) or exif_date(path),
        site=site,
        sha256=file_sha256(path),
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


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# Lire les photos annotées : le nom ne dit pas le dauphin, le CSV si


def read_annotated(data: Path) -> list[PhotoFile]:
    """Les photos de `best_of/` dont Miraceti a donné le dauphin.

    Jamais des références : elles servent à mesurer le score du modèle.
    """
    with (data / ANNOTATIONS).open(encoding="utf-8", newline="") as file:
        return [
            PhotoFile(
                storage_key=row["destination"],
                is_reference=False,
                code=row["individu"],
                side=row["cote"] or None,
                date=parse_date(row["date"], "%Y-%m-%d"),
                site=row["site"] or None,
                sha256=file_sha256(data / row["destination"]),
                # Vides pour l'historique : une livraison, pas une sortie
                session_number=int(row["n_sortie"]) if row["n_sortie"] else None,
                local_number=int(row["numero_local"]) if row["numero_local"] else None,
            )
            for row in csv.DictReader(file)
            if row["individu"]  # vide : une sortie à reconnaître dans l'appli
        ]


# Écrire en base


def add_photos(engine: Engine, photos: list[PhotoFile]) -> int:
    """Ajoute les dauphins et les photos qui manquent. Rend le nombre de photos."""
    with Session(engine) as db, db.begin():
        known = set(db.scalars(select(Photo.storage_key)))
        new = [photo for photo in photos if photo.storage_key not in known]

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
                storage_key=photo.storage_key,
                is_reference=photo.is_reference,
                local_number=photo.local_number,
                delivery=photo.delivery,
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


def add_embeddings(
    engine: Engine, data: Path, photos: list[PhotoFile], model: dorsalmatch.Model
) -> int:
    """Calcule les empreintes qui manquent. Rend leur nombre."""
    done = select(Embedding.photo_id).where(Embedding.model == model.recipe.model)
    with Session(engine) as db:
        missing = db.execute(
            select(Photo.id, Photo.storage_key)
            .where(
                Photo.storage_key.in_([photo.storage_key for photo in photos]),
                Photo.id.not_in(done),
            )
            .order_by(Photo.id)
        ).all()

    for start in range(0, len(missing), BATCH):
        with Session(engine) as db, db.begin():
            for photo_id, key in missing[start : start + BATCH]:
                with Image.open(data / key) as image:
                    (vector,) = model.embed([image])
                db.add(
                    Embedding(
                        photo_id=photo_id, model=model.recipe.model, vector=vector
                    )
                )
        done_count = min(start + BATCH, len(missing))
        print(f"empreintes : {done_count} / {len(missing)}", flush=True)
    return len(missing)


def add_sessions(engine: Engine, photos: list[PhotoFile]) -> int:
    """Crée les sorties qui manquent et y relie leurs photos. Rend leur nombre."""
    outings = {p.delivery: p for p in photos if p.session_number is not None}
    with Session(engine) as db, db.begin():
        known = set(db.scalars(select(MatchingSession.name)))
        new = [photo for name, photo in outings.items() if name not in known]
        for photo in new:
            session = MatchingSession(
                name=photo.delivery,
                date=photo.date,
                number=photo.session_number,
                site=photo.site,
            )
            db.add(session)
            db.flush()  # donne l'id
            db.execute(
                update(Photo)
                .where(Photo.delivery == photo.delivery)
                .values(session_id=session.id)
            )
        return len(new)


def validate_sessions(
    engine: Engine, photos: list[PhotoFile], recipe: dorsalmatch.Recipe
) -> int:
    """Lance le match des sorties annotées et enregistre la réponse de Miraceti.

    Un dauphin qui a déjà un choix n'est pas touché. Rend le nombre de choix ajoutés.
    """
    names = {photo.delivery for photo in photos if photo.session_number is not None}
    matches = Matches(engine, Catalogue(engine, recipe.model), recipe.version)
    with Session(engine) as db:
        session_ids = db.scalars(
            select(MatchingSession.id).where(MatchingSession.name.in_(names))
        ).all()
    for session_id in session_ids:
        matches.run(session_id)

    with Session(engine) as db:
        answers = db.execute(
            select(Match.id, Individual.code)
            .join(
                Photo,
                (Photo.session_id == Match.session_id)
                & (Photo.local_number == Match.local_number),
            )
            .join(Individual, Individual.id == Photo.individual_id)
            .where(Match.session_id.in_(session_ids), Match.decision.is_(None))
            .distinct()
        ).all()
    for match_id, code in answers:
        matches.decide(match_id, "match", code, decided_by="Miraceti")
    return len(answers)


# La commande


def summary(photos: Iterable[PhotoFile]) -> str:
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
    parser.add_argument(
        "data", type=Path, nargs="?", default=Path("data"), help="par défaut : data/"
    )
    parser.add_argument("--check", action="store_true", help="lire sans rien écrire")
    args = parser.parse_args()
    load_dotenv()
    url = Settings().database_url
    if not url and not args.check:
        raise SystemExit("DATABASE_URL manquante")

    catalogue = read_catalogue(args.data)
    print(f"Catalogue : {summary(catalogue)}")
    annotated = []
    if (args.data / ANNOTATIONS).is_file():
        annotated = read_annotated(args.data)
        print(f"Annotées : {summary(annotated)}")
    else:
        print(f"Annotées : aucune, {args.data / ANNOTATIONS} est absent")
    if args.check:
        return

    photos = catalogue + annotated
    engine = connect(url.get_secret_value())
    print(f"photos ajoutées : {add_photos(engine, photos)}")
    model = dorsalmatch.load()
    added = add_embeddings(engine, args.data, photos, model)
    print(f"empreintes ajoutées : {added}")
    print(f"sorties ajoutées : {add_sessions(engine, photos)}")
    decided = validate_sessions(engine, photos, model.recipe)
    print(f"dauphins validés : {decided}")


if __name__ == "__main__":
    main()
