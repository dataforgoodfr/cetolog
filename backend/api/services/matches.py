"""Qui sont les dauphins d'une sortie ? Les propositions, puis le choix humain.

Tout se fait par dauphin de la sortie, pas par photo : ses photos droite et gauche
donnent un seul classement. Une ligne de `matches` n'est jamais effacée : relancer ou
corriger en ajoute une, et la plus récente compte.
"""

from __future__ import annotations

import numpy as np
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from backend.api.errors import Conflict, NotFound
from backend.api.schemas import Candidate, MatchResult
from backend.api.services.catalogue import Catalogue
from backend.api.services.sessions import describe_match, lock_session
from backend.database.models import Embedding, Individual, Match, Photo

# Le front en montre 10 ; les suivants servent à « voir tous les résultats »
CANDIDATES = 50


class Matches:
    """`recipe_version` : enregistrée avec chaque proposition, pour savoir quelle
    recette l'a faite."""

    def __init__(self, engine: Engine, catalogue: Catalogue, recipe_version: str):
        self.engine = engine
        self.catalogue = catalogue
        self.model = catalogue.model
        self.recipe_version = recipe_version

    # Les propositions

    def run(self, session_id: int, numbers: list[int] | None = None) -> None:
        """Propose des dauphins du catalogue pour chaque dauphin de la sortie.

        Sans numéros : ceux qui n'ont pas encore de proposition. Relancer un dauphin
        ne change pas l'identité de ses photos : seul un choix le fait.
        """
        references = self.catalogue.load_references()
        with Session(self.engine) as db, db.begin():
            lock_session(db, session_id)
            embeddings = self._embeddings_by_dolphin(db, session_id)
            if numbers is None:
                already_done = db.scalars(
                    select(Match.local_number).where(Match.session_id == session_id)
                )
                numbers = embeddings.keys() - set(already_done)
            if missing := set(numbers) - embeddings.keys():
                raise NotFound(f"dauphins absents de la sortie : {sorted(missing)}")

            for number in sorted(set(numbers)):
                # Toutes ses photos ensemble, droites et gauches
                candidates = references.closest(
                    np.array(embeddings[number], dtype=np.float32),
                    CANDIDATES,
                    exclude_dolphin=(session_id, number),
                )
                db.add(
                    Match(
                        session_id=session_id,
                        local_number=number,
                        candidates=[to_json(candidate) for candidate in candidates],
                        model=self.model,
                        recipe_version=self.recipe_version,
                    )
                )

    def _embeddings_by_dolphin(
        self, db: Session, session_id: int
    ) -> dict[int, list[np.ndarray]]:
        rows = db.execute(
            select(Photo.local_number, Embedding.vector)
            .join(Embedding, Embedding.photo_id == Photo.id)
            .where(Photo.session_id == session_id, Embedding.model == self.model)
        )
        embeddings: dict[int, list[np.ndarray]] = {}
        for number, embedding in rows:
            embeddings.setdefault(number, []).append(embedding)
        return embeddings

    # Le choix humain

    def decide(
        self,
        match_id: int,
        decision: str,
        code: str | None = None,
        decided_by: str | None = None,
    ) -> MatchResult:
        """Enregistre le choix pour un dauphin, et l'applique à ses photos.

        - `match` : c'est `code`, un dauphin connu (proposé ou non) ;
        - `new` : un nouveau dauphin, `code` ou le prochain TUTR libre ; ses
          photos entrent au catalogue ;
        - `doubt` : pas sûr, ses photos restent sans identité.
        """
        with Session(self.engine) as db, db.begin():
            match = self._latest_match(db, match_id)
            individual = None
            if decision == "match":
                individual = find_individual(db, code)
                if individual is None:
                    raise NotFound(f"{code} n'est pas au catalogue")
            elif decision == "new":
                individual = create_individual(db, code, match)

            if match.decision is not None:  # correction : l'ancien choix reste
                match = Match(
                    session_id=match.session_id,
                    local_number=match.local_number,
                    candidates=match.candidates,
                    model=match.model,
                    recipe_version=match.recipe_version,
                )
                db.add(match)
            match.decision = decision
            match.individual_id = individual.id if individual else None
            match.decided_by = decided_by
            match.decided_at = func.now()

            db.execute(
                update(Photo)
                .where(
                    Photo.session_id == match.session_id,
                    Photo.local_number == match.local_number,
                )
                .values(
                    individual_id=match.individual_id,
                    is_reference=decision == "new",
                )
            )
            db.flush()
            db.refresh(match)  # relit l'id et la date donnés par la base
            return describe_match(db, match)

    def _latest_match(self, db: Session, match_id: int) -> Match:
        """Le match, avec sa sortie réservée. Refusé s'il en existe un plus récent."""
        match = db.get(Match, match_id)
        if match is None:
            raise NotFound("match introuvable")
        lock_session(db, match.session_id)
        last = db.scalar(
            select(func.max(Match.id)).where(
                Match.session_id == match.session_id,
                Match.local_number == match.local_number,
            )
        )
        if last != match_id:
            raise Conflict("un match plus récent existe pour ce dauphin")
        db.refresh(match)  # il a pu changer avant que la sortie soit réservée
        return match


def to_json(candidate: Candidate) -> dict:
    """Ce qu'on garde d'une proposition dans `matches.candidates`."""
    fields = candidate.model_dump(include=set(Candidate.model_fields))
    return fields | {"score": round(candidate.score, 4)}


def find_individual(db: Session, code: str) -> Individual | None:
    return db.scalar(select(Individual).where(Individual.code == code))


def create_individual(db: Session, code: str | None, match: Match) -> Individual:
    """Le nouveau dauphin de ce match. Sans code : le prochain TUTR libre."""
    # Un seul nouveau dauphin à la fois : pas de code en double
    db.execute(select(func.pg_advisory_xact_lock(2)))
    code = code or next_code(db)
    individual = find_individual(db, code)
    if individual is None:
        individual = Individual(code=code)
        db.add(individual)
        db.flush()  # donne l'id
        return individual

    # Un code créé ici puis corrigé peut resservir, mais pas celui d'un autre dauphin
    other_photo = db.scalar(
        select(Photo.id)
        .where(
            Photo.individual_id == individual.id,
            Photo.session_id.is_distinct_from(match.session_id)
            | Photo.local_number.is_distinct_from(match.local_number),
        )
        .limit(1)
    )
    if other_photo is not None:
        raise Conflict(f"{code} existe déjà au catalogue")
    return individual


def next_code(db: Session) -> str:
    """TUTR1529 -> TUTR1530"""
    codes = db.scalars(
        select(Individual.code).where(Individual.code.regexp_match(r"^TUTR\d{4}$"))
    )
    last = max((int(code.removeprefix("TUTR")) for code in codes), default=0)
    return f"TUTR{last + 1:04d}"
