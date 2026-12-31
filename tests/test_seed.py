from datetime import date
from types import SimpleNamespace

import pytest

pytest.importorskip("pgvector")
from helpers import FakeModel
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.services.sessions import Sessions
from backend.database.models import Photo
from backend.database.seed import (
    ANNOTATIONS,
    add_embeddings,
    add_photos,
    add_sessions,
    read_annotated,
    read_catalogue,
    summary,
    validate_sessions,
)

HEADER = "destination,individu,cote,n_sortie,numero_local,date,site"


def add_photo(data, key, taken_at=None):
    exif = Image.Exif()
    if taken_at:
        exif.get_ifd(0x8769)[36867] = taken_at
    path = data / key
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 4)).save(path, exif=exif)


def add_reference(data, name, taken_at=None):
    add_photo(data, f"catalogue/livraison/{name}", taken_at)


def add_annotations(data, *rows):
    (data / ANNOTATIONS).parent.mkdir()
    (data / ANNOTATIONS).write_text("\n".join([HEADER, *rows]), encoding="utf-8")


def test_the_name_gives_side_dolphin_date_and_site(tmp_path):
    add_reference(tmp_path, "DG_TUTR0025_20220428_Piemanson_IMG_1.jpg")

    (photo,) = read_catalogue(tmp_path)

    assert (photo.side, photo.code) == ("G", "TUTR0025")
    assert (photo.date, photo.site) == (date(2022, 4, 28), "Piemanson")


def test_without_a_date_in_the_name_the_camera_gives_it(tmp_path):
    add_reference(tmp_path, "DD_TUTR0001_img_8940.jpg", taken_at="2009:04:21 10:30:00")
    add_reference(tmp_path, "DD_TUTR0002_img_8941.jpg")

    dated, undated = read_catalogue(tmp_path)

    assert dated.date == date(2009, 4, 21)
    assert undated.date is None


def test_a_short_date_is_not_read_as_the_year_1406(tmp_path):
    name = "DD_TUTR0035_140617_img.jpg"
    add_reference(tmp_path, name, taken_at="2014:06:17 09:00:00")

    (photo,) = read_catalogue(tmp_path)

    assert photo.date == date(2014, 6, 17)


def test_unreadable_names_are_loaded_and_reported(tmp_path):
    add_reference(tmp_path, "DD_TTGC2050_20200101_Sete.jpg")
    add_reference(tmp_path, "photo.jpg")
    (tmp_path / "catalogue/livraison/.DS_Store").write_bytes(b"")

    photos = read_catalogue(tmp_path)

    assert [photo.code for photo in photos] == [None, None]
    assert "DD_TTGC2050_20200101_Sete.jpg" in summary(photos)


def test_an_annotated_photo_gets_its_dolphin_from_the_csv(tmp_path):
    known = "best_of/sortie/DD_1_20210910_1_Agde_a.jpg"
    add_photo(tmp_path, known)
    add_annotations(
        tmp_path,
        f"{known},TUTR1762,D,3,1,2021-09-10,Agde",
        "best_of/autre/DG_2_20230307_1_Sete_b.jpg,,G,1,2,2023-03-07,Sete",
    )

    (photo,) = read_annotated(tmp_path)  # celle sans dauphin est laissée de côté

    assert (photo.storage_key, photo.code) == (known, "TUTR1762")
    assert (photo.side, photo.session_number, photo.local_number) == ("D", 3, 1)
    assert (photo.date, photo.site) == (date(2021, 9, 10), "Agde")


def test_annotated_sessions_are_loaded_once_as_already_validated(catalogue, tmp_path):
    outing = "best_of/best_of_20210910_1_Agde/DD_7_20210910_1_Agde_a.jpg"
    history = "best_of/historique/DD_TUTR0001_20190101_Sete.jpg"
    add_reference(tmp_path, "DD_TUTR0001_20200101_Sete.jpg")
    add_photo(tmp_path, outing)
    add_photo(tmp_path, history)
    add_annotations(
        tmp_path,
        f"{outing},TUTR0001,D,1,7,2021-09-10,Agde",
        f"{history},TUTR0001,D,,,2019-01-01,Sete",
    )
    model = FakeModel()
    model.recipe = SimpleNamespace(model=catalogue.model, version="v1.0")
    photos = read_catalogue(tmp_path) + read_annotated(tmp_path)
    engine = catalogue.engine

    def seed():
        return (
            add_photos(engine, photos),
            add_embeddings(engine, tmp_path, photos, model),
            add_sessions(engine, photos),
            validate_sessions(engine, photos, model.recipe),
        )

    assert seed() == (3, 3, 1, 1)
    assert seed() == (0, 0, 0, 0)

    sessions = Sessions(engine, catalogue.model)
    (session,) = sessions.list_all()
    assert (session.name, session.photos) == ("best_of_20210910_1_Agde", 1)
    (dolphin,) = sessions.get(session.id).individuals
    assert (dolphin.local_number, dolphin.status) == (7, "decided")
    assert (dolphin.match.individual, dolphin.match.rank) == ("TUTR0001", 1)

    # Seul le catalogue sert de référence
    assert catalogue.size() == 1
    with Session(engine) as db:
        references = db.scalars(select(Photo.storage_key).where(Photo.is_reference))
        assert list(references) == ["catalogue/livraison/DD_TUTR0001_20200101_Sete.jpg"]
