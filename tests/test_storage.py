import io

import pytest

pytest.importorskip("botocore")
from botocore.exceptions import ClientError, EndpointConnectionError

from backend.api.errors import Conflict, Unavailable
from backend.api.storage import (
    Bucket,
    LocalFolder,
    Storage,
    open_storage,
)
from backend.config import Settings


class FakeS3:
    """Ne sait que lire : toute écriture lèverait AttributeError."""

    def __init__(self, files=None, error=None):
        self.files = files or {}
        self.error = error
        self.calls = []

    def get_object(self, Bucket, Key):
        self.calls.append((Bucket, Key))
        if self.error:
            raise self.error
        if Key not in self.files:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.files[Key])}


def test_reads_the_bucket_then_nothing():
    s3 = FakeS3({"catalogue/a.jpg": b"a"})
    storage = Storage(None, Bucket("photos", s3))
    assert storage.read("catalogue/a.jpg") == b"a"
    assert storage.read("catalogue/b.jpg") is None
    assert s3.calls[0] == ("photos", "catalogue/a.jpg")


def test_an_upload_stays_local(tmp_path):
    s3 = FakeS3()
    storage = Storage(LocalFolder(tmp_path), Bucket("photos", s3))
    storage.write("best_of/x/a.jpg", b"envoi")
    assert (tmp_path / "best_of/x/a.jpg").read_bytes() == b"envoi"
    assert storage.read("best_of/x/a.jpg") == b"envoi"
    assert s3.calls == []  # le bucket n'a pas été appelé
    with pytest.raises(Conflict):
        storage.write("best_of/x/a.jpg", b"autre")


@pytest.mark.parametrize(
    "error",
    [
        ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject"),
        EndpointConnectionError(endpoint_url="https://exemple"),
    ],
)
def test_an_outage_is_not_a_missing_photo(error):
    with pytest.raises(Unavailable):
        Bucket("photos", FakeS3(error=error)).read("catalogue/a.jpg")


def test_open_storage_from_the_settings(tmp_path):
    assert open_storage(Settings()) is None

    storage = open_storage(
        Settings(
            photos_dir=tmp_path,
            photos_bucket="photos",
            cellar_addon_host="https://cellar.exemple",  # ou sans https, comme Clever
            cellar_addon_key_id="id",
            cellar_addon_key_secret="secret",
        )
    )
    assert (storage.uploads.root, storage.bucket.name) == (tmp_path, "photos")
    assert storage.bucket.client.meta.endpoint_url == "https://cellar.exemple"
