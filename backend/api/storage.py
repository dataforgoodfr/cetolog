"""Les fichiers des photos, rangés comme dans le bucket.

`photos.storage_key` donne le chemin : `catalogue/<livraison>/<fichier>` ou
`best_of/<sortie>/<fichier>`. Une photo se lit d'abord dans le dossier local, où
vont les envois, puis dans le bucket. Rien ici n'écrit dans le bucket.
"""

from __future__ import annotations

from pathlib import Path

from backend.api.errors import Conflict, Unavailable
from backend.config import Settings


class LocalFolder:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def read(self, key: str) -> bytes | None:
        """Le contenu du fichier, ou None s'il manque."""
        path = self.root / key
        return path.read_bytes() if path.is_file() else None

    def write(self, key: str, content: bytes) -> None:
        """Écrit un nouveau fichier ; `Conflict` plutôt que d'écraser."""
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as file:
                file.write(content)
        except FileExistsError as error:
            raise Conflict(f"{key} : ce fichier existe déjà") from error


class Bucket:
    """Le bucket S3 des photos, en lecture seule : pas de méthode pour écrire."""

    def __init__(self, name: str, client):
        self.name = name
        self.client = client

    @classmethod
    def from_settings(cls, settings: Settings) -> Bucket:
        import boto3
        from botocore.config import Config

        # Clever donne l'hôte seul ; certains .env ont l'adresse complète
        host = settings.cellar_addon_host.removeprefix("https://")
        client = boto3.client(
            "s3",
            endpoint_url=f"https://{host}",
            region_name="us-east-1",
            aws_access_key_id=settings.cellar_addon_key_id.get_secret_value(),
            aws_secret_access_key=settings.cellar_addon_key_secret.get_secret_value(),
            config=Config(
                connect_timeout=5,
                read_timeout=20,
                max_pool_connections=40,  # autant que les threads de FastAPI
                # Cellar ne connaît pas les sommes de contrôle récentes d'AWS
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        return cls(settings.photos_bucket, client)

    def read(self, key: str) -> bytes | None:
        """Le contenu du fichier, ou None s'il manque."""
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return self.client.get_object(Bucket=self.name, Key=key)["Body"].read()
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchKey":
                return None
            raise Unavailable(str(error)) from error
        except BotoCoreError as error:
            raise Unavailable(str(error)) from error


class Storage:
    """Les envois dans `uploads` (local), le reste lu dans `bucket`."""

    def __init__(self, uploads: LocalFolder | None, bucket: Bucket | None):
        self.uploads = uploads
        self.bucket = bucket

    def read(self, key: str) -> bytes | None:
        for source in (self.uploads, self.bucket):
            content = source.read(key) if source else None
            if content is not None:
                return content
        return None

    def write(self, key: str, content: bytes) -> None:
        if self.uploads is None:
            raise Unavailable("pas de dossier pour les envois : PHOTOS_DIR")
        self.uploads.write(key, content)


def open_storage(settings: Settings) -> Storage | None:
    """Selon `PHOTOS_DIR` et `PHOTOS_BUCKET` ; None sans aucun des deux."""
    if not settings.photos_dir and not settings.photos_bucket:
        return None
    return Storage(
        LocalFolder(settings.photos_dir) if settings.photos_dir else None,
        Bucket.from_settings(settings) if settings.photos_bucket else None,
    )
