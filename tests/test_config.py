import pytest

pytest.importorskip("pydantic_settings")
from backend.config import Settings


def test_the_key_is_required_unless_stated_otherwise(monkeypatch):
    # Une clé vide ne doit pas ouvrir l'API
    monkeypatch.setenv("API_KEY", "")
    with pytest.raises(RuntimeError, match="API_KEY"):
        Settings().expected_key()
    monkeypatch.setenv("API_SANS_CLE", "1")
    assert Settings().expected_key() is None
    # Une clé présente est toujours demandée
    monkeypatch.setenv("API_KEY", "secret")
    assert Settings().expected_key() == "secret"


def test_errors_and_logs_do_not_show_secrets(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://moi:tres-secret@base/x")
    assert "tres-secret" not in repr(Settings())

    monkeypatch.setenv("CELLAR_ADDON_KEY_SECRET", "tres-secret")
    monkeypatch.setenv("PHOTOS_BUCKET", "photos")  # il manque l'adresse de Cellar
    with pytest.raises(ValueError, match="CELLAR_ADDON_HOST") as error:
        Settings()
    assert "tres-secret" not in str(error.value)
