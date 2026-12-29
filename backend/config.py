"""Les réglages du backend, lus dans les variables d'environnement.

Un réglage invalide arrête le démarrage, avec le nom de la variable. Les valeurs
secrètes s'affichent `**********` : elles ne finissent pas dans un log.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, NonNegativeInt, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Chaque champ porte le nom de sa variable, en minuscules, sauf les `alias`."""

    model_config = SettingsConfigDict(
        env_ignore_empty=True,  # `API_KEY=` : comme si elle n'était pas là
        hide_input_in_errors=True,  # une erreur ne montre pas les valeurs
        frozen=True,
    )

    # Qui peut appeler l'API
    api_key: SecretStr | None = None
    no_key: bool = Field(False, alias="API_SANS_CLE")  # en local seulement
    cors_origins: str = ""  # les adresses du front, séparées par des virgules

    database_url: SecretStr | None = None  # sans elle, seule /health répond

    onnx_threads: NonNegativeInt = 0  # threads de calcul ; 0 : au choix d'ONNX

    # Les photos : les envois vont dans le dossier local `photos_dir`, lu en premier.
    # Le reste est lu dans le bucket, jamais écrit.
    photos_dir: Path | None = None
    photos_bucket: str | None = None
    cellar_addon_host: str | None = None
    cellar_addon_key_id: SecretStr | None = None
    cellar_addon_key_secret: SecretStr | None = None

    @model_validator(mode="after")
    def check_bucket_access(self) -> Settings:
        access = (
            self.cellar_addon_host,
            self.cellar_addon_key_id,
            self.cellar_addon_key_secret,
        )
        if self.photos_bucket and None in access:
            raise ValueError(
                "PHOTOS_BUCKET demande aussi CELLAR_ADDON_HOST, CELLAR_ADDON_KEY_ID "
                "et CELLAR_ADDON_KEY_SECRET"
            )
        return self

    def expected_key(self) -> str | None:
        """La clé attendue. None avec `API_SANS_CLE=1`."""
        if self.api_key is not None:
            return self.api_key.get_secret_value()
        if not self.no_key:
            raise RuntimeError(
                "API_KEY manquante. En local seulement : API_SANS_CLE=1 pour s'en "
                "passer."
            )
        return None
