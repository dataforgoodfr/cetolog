"""Le parcours d'une sortie, de l'API à un vrai Postgres (voir `conftest.py`)."""

import hashlib
import io

import pytest

pytest.importorskip("fastapi")
from helpers import photo
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api import main
from backend.database.models import Match, Photo


def create(client, **body):
    body = {"date": "2023-03-07", "site": "Sète", "created_by": "Test"} | body
    return client.post("/sessions", json=body)


def upload(client, session_id, name, red=255, **fields):
    return client.post(
        f"/sessions/{session_id}/photos",
        files={"file": (name, photo(red), "image/jpeg")},
        data=fields,
    )


def run_match(client, session_id, **body):
    response = client.post(f"/sessions/{session_id}/match", json=body)
    assert response.status_code == 200, response.text
    return {d["local_number"]: d for d in response.json()["individuals"]}


def choose(client, match_id, decision, individual=None):
    return client.post(
        f"/matches/{match_id}/decision",
        json={"decision": decision, "individual": individual, "decided_by": "Test"},
    )


def stored_photos(client):
    with Session(main.app.state.catalogue.engine) as db:
        return list(
            db.scalars(
                select(Photo).where(Photo.session_id.is_not(None)).order_by(Photo.id)
            )
        )


def test_create_names_and_numbers_the_session(client):
    assert create(client).json()["name"] == "best_of_20230307_1_Sete"
    assert create(client, site="Cap d'Agde").json()["name"] == (
        "best_of_20230307_2_CapdAgde"
    )
    assert create(client, number=1).status_code == 409
    assert create(client, site="…").status_code == 422


def test_photo_is_stored_like_in_the_bucket(client, tmp_path):
    sid = create(client).json()["id"]
    received = upload(client, sid, "DG_10_a.jpg").json()
    assert (received["local_number"], received["side"]) == (10, "G")
    assert received["storage_key"] == "best_of/best_of_20230307_1_Sete/DG_10_a.jpg"

    file = tmp_path / received["storage_key"]
    (stored,) = stored_photos(client)
    assert hashlib.sha256(file.read_bytes()).hexdigest() == stored.sha256
    read_back = client.get(f"/photos/{received['photo_id']}/file")
    assert read_back.content == file.read_bytes()

    # Même contenu, ou même nom : refusé, et rien n'est écrasé
    assert upload(client, sid, "autre.jpg").status_code == 409
    assert upload(client, sid, "DG_10_a.jpg", 9).status_code == 409
    # Nom libre : la photo ouvre un nouveau dauphin
    assert upload(client, sid, "IMG_1.jpg", 1).json()["local_number"] == 11
    assert len(stored_photos(client)) == 2


def test_a_name_cannot_leave_the_folder(client, tmp_path):
    sid = create(client).json()["id"]
    key = upload(client, sid, "../../../pirate.jpg").json()["storage_key"]
    assert key == "best_of/best_of_20230307_1_Sete/pirate.jpg"
    assert (tmp_path / key).is_file()


def test_nothing_is_stored_if_the_file_is_not_written(client, tmp_path):
    sid = create(client).json()["id"]
    orphan = tmp_path / "best_of/best_of_20230307_1_Sete/DD_1_a.jpg"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"deja la")
    assert upload(client, sid, "DD_1_a.jpg").status_code == 409
    assert orphan.read_bytes() == b"deja la"
    assert stored_photos(client) == []


def test_session_photos_are_not_in_the_catalogue(client):
    before = client.get("/catalogue").json()["total"]
    sid = create(client).json()["id"]
    photo_id = upload(client, sid, "DD_1_a.jpg").json()["photo_id"]
    assert client.get("/catalogue").json()["total"] == before
    assert client.get(f"/catalogue/{photo_id}").status_code == 404
    assert client.delete(f"/catalogue/{photo_id}").status_code == 404
    assert len(stored_photos(client)) == 1


def test_one_ranking_per_dolphin(client):
    """Droite et gauche : le meilleur score de chaque individu, trié, sans doublon."""
    cat = main.app.state.catalogue
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg", 255)
    upload(client, sid, "DG_1_b.jpg", 0)
    upload(client, sid, "DD_2_c.jpg", 200)
    dolphins = run_match(client, sid)
    assert set(dolphins) == {1, 2}
    assert dolphins[1]["status"] == "to_review"

    images = [Image.open(io.BytesIO(photo(c))) for c in (255, 0)]
    embeddings = main.app.state.model.embed(images)
    expected = cat.load_references().closest(embeddings, top=50)
    candidates = dolphins[1]["match"]["candidates"]
    assert [c["individual"] for c in candidates] == [e.individual for e in expected]
    assert candidates[0]["score"] == pytest.approx(expected[0].score, abs=1e-4)


def test_each_match_keeps_the_recipe_that_made_it(client):
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg")
    first = run_match(client, sid)[1]["match"]
    assert first["recipe_version"] == "v1.0"
    choose(client, first["id"], "match", "TUTR0001")

    # Une nouvelle recette arrive en prod
    main.app.state.matches.recipe_version = "v2.0"
    # Corriger un choix : la proposition vient toujours de l'ancienne
    corrected = choose(client, first["id"], "doubt").json()
    assert corrected["id"] != first["id"]
    assert corrected["recipe_version"] == "v1.0"
    # Relancer : la proposition vient de la nouvelle
    again = run_match(client, sid, local_numbers=[1])[1]["match"]
    assert again["recipe_version"] == "v2.0"


def test_a_decision_labels_the_photos(client):
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg")
    upload(client, sid, "DG_1_b.jpg", 250)
    match = run_match(client, sid)[1]["match"]
    third = match["candidates"][2]["individual"]

    decisions = choose(client, match["id"], "match", third).json()
    assert (decisions["individual"], decisions["rank"]) == (third, 3)
    photos = stored_photos(client)
    assert len({p.individual_id for p in photos}) == 1
    assert photos[0].individual_id is not None
    # Annotées, mais ni au catalogue ni dans la recherche
    assert not any(p.is_reference for p in photos)
    searched = main.app.state.catalogue.load_references().photos
    assert not {p.id for p in photos} & {p.id for p in searched}
    (session,) = client.get("/sessions").json()["sessions"]
    assert (session["photos"], session["individuals"], session["decided"]) == (2, 1, 1)


def test_a_correction_keeps_the_history(client):
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg")
    match = run_match(client, sid)[1]["match"]
    first = choose(client, match["id"], "match", "TUTR0001").json()
    second = choose(client, first["id"], "doubt").json()
    assert second["id"] != first["id"]
    # L'ancien ne peut plus être modifié
    assert choose(client, first["id"], "doubt").status_code == 409

    with Session(main.app.state.catalogue.engine) as db:
        decisions = db.scalars(select(Match.decision).order_by(Match.id)).all()
    assert decisions == ["match", "doubt"]
    assert stored_photos(client)[0].individual_id is None


def test_a_new_dolphin_joins_the_catalogue(client):
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg", 255)
    upload(client, sid, "DD_2_b.jpg", 200)
    match = run_match(client, sid)[1]["match"]
    assert choose(client, match["id"], "new", "TUTR0003").status_code == 409
    new = choose(client, match["id"], "new").json()
    assert new["individual"] == "TUTR0013"  # le suivant de TUTR0012
    assert stored_photos(client)[0].is_reference

    rerun = run_match(client, sid, local_numbers=[1, 2])
    codes = {
        n: [c["individual"] for c in d["match"]["candidates"]] for n, d in rerun.items()
    }
    assert "TUTR0013" in codes[2]  # proposé aux autres
    assert "TUTR0013" not in codes[1]  # mais pas à lui-même

    # Corrigé en doute : il ressort du catalogue, et son code peut resservir
    last = rerun[1]["match"]["id"]
    doubt = choose(client, last, "doubt").json()
    assert not stored_photos(client)[0].is_reference
    assert choose(client, doubt["id"], "new", "TUTR0013").status_code == 200


def test_deleting_the_photos_of_a_new_dolphin(client):
    """Son match reste en base, mais la sortie se lit toujours."""
    sid = create(client).json()["id"]
    photo_id = upload(client, sid, "DD_1_a.jpg").json()["photo_id"]
    match = run_match(client, sid)[1]["match"]
    assert choose(client, match["id"], "new").status_code == 200
    assert client.delete(f"/catalogue/{photo_id}").status_code == 200

    assert client.get(f"/sessions/{sid}").json()["individuals"] == []


def test_rerun_only_touches_unmatched_dolphins(client):
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg")
    first = run_match(client, sid)[1]["match"]["id"]
    upload(client, sid, "DD_2_b.jpg", 9)
    after = run_match(client, sid)
    assert after[1]["match"]["id"] == first
    assert after[2]["match"] is not None


def test_refusals(client):
    sid = create(client).json()["id"]
    upload(client, sid, "DD_1_a.jpg")
    match = run_match(client, sid)[1]["match"]["id"]
    assert client.get("/sessions/999").status_code == 404
    assert client.get("/photos/999/file").status_code == 404
    assert upload(client, 999, "DD_1_z.jpg").status_code == 404
    assert choose(client, 999, "doubt").status_code == 404
    assert choose(client, match, "match", "TUTR9999").status_code == 404
    assert choose(client, match, "match").status_code == 422
    assert choose(client, match, "doubt", "TUTR0001").status_code == 422
    assert (
        client.post(f"/sessions/{sid}/match", json={"local_numbers": [7]}).status_code
        == 404
    )
