from datetime import date

import pytest

pytest.importorskip("pgvector")
from PIL import Image

from backend.database.seed import read_folder, summary


def add_photo(folder, name, taken_at=None):
    exif = Image.Exif()
    if taken_at:
        exif.get_ifd(0x8769)[36867] = taken_at
    Image.new("RGB", (4, 4)).save(folder / name, exif=exif)


def test_the_name_gives_side_dolphin_date_and_site(tmp_path):
    add_photo(tmp_path, "DG_TUTR0025_20220428_Piemanson_IMG_1.jpg")

    (photo,) = read_folder(tmp_path)

    assert (photo.side, photo.code) == ("G", "TUTR0025")
    assert (photo.date, photo.site) == (date(2022, 4, 28), "Piemanson")


def test_without_a_date_in_the_name_the_camera_gives_it(tmp_path):
    add_photo(tmp_path, "DD_TUTR0001_img_8940.jpg", taken_at="2009:04:21 10:30:00")
    add_photo(tmp_path, "DD_TUTR0002_img_8941.jpg")

    dated, undated = read_folder(tmp_path)

    assert dated.date == date(2009, 4, 21)
    assert undated.date is None


def test_a_short_date_is_not_read_as_the_year_1406(tmp_path):
    add_photo(tmp_path, "DD_TUTR0035_140617_img.jpg", taken_at="2014:06:17 09:00:00")

    (photo,) = read_folder(tmp_path)

    assert photo.date == date(2014, 6, 17)


def test_unreadable_names_are_loaded_and_reported(tmp_path):
    add_photo(tmp_path, "DD_TTGC2050_20200101_Sete.jpg")
    add_photo(tmp_path, "photo.jpg")
    (tmp_path / ".DS_Store").write_bytes(b"")

    photos = read_folder(tmp_path)

    assert [photo.code for photo in photos] == [None, None]
    assert "DD_TTGC2050_20200101_Sete.jpg" in summary(photos)
