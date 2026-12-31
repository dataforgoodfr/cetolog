"""Ce qui entre dans l'API et ce qui en sort : le contrat avec le front.

FastAPI vérifie ces formes à chaque appel et les affiche dans `/docs`.
"""

from __future__ import annotations

from datetime import date as Date
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

Side = Literal["D", "G"]
Choice = Literal["match", "new", "doubt"]
Code = Annotated[  # d'un dauphin du catalogue
    str, Field(pattern=r"^[A-Z]+\d+$", max_length=64, examples=["TUTR0025"])
]


# L'état de l'API


class Health(BaseModel):
    status: Literal["ok"]
    model: str
    dimension: int
    loaded: bool
    database: Literal["ok", "absente", "erreur"]
    catalogue: int | None = Field(description="Photos au catalogue")


# Les dauphins proposés


class Candidate(BaseModel):
    """Un dauphin du catalogue, et sa photo la plus ressemblante."""

    individual: str = Field(examples=["TUTR0025"])
    score: float = Field(description="Cosinus : 1 pour deux photos identiques")
    photo_id: int
    side: Side | None


class CandidateWithFile(Candidate):
    original_filename: str | None


class IdentifiedPhoto(BaseModel):
    filename: str
    matches: list[CandidateWithFile] = Field(description="Du plus au moins ressemblant")


class Identification(BaseModel):
    model: str
    results: list[IdentifiedPhoto]


# Le catalogue


class CataloguePhoto(BaseModel):
    photo_id: int
    individual: str | None
    side: Side | None
    original_filename: str | None
    delivery: str | None
    sha256: str | None


class CataloguePage(BaseModel):
    total: int
    photos: list[CataloguePhoto]


class DeletedPhoto(BaseModel):
    deleted: int = Field(description="L'id de la photo supprimée")


# Une sortie : ce que le front envoie


class NewSession(BaseModel):
    date: Date = Field(examples=["2023-03-07"])
    site: str = Field(min_length=1, max_length=100, examples=["Sete"])
    number: int | None = Field(
        None, ge=1, description="Vide : le suivant du jour", examples=[None]
    )
    created_by: str | None = Field(None, max_length=100, examples=["Miraceti"])


class MatchingRequest(BaseModel):
    local_numbers: list[int] | None = Field(
        None, description="Vide : les dauphins sans proposition", examples=[None]
    )


class Decision(BaseModel):
    decision: Choice
    individual: Code | None = Field(None, examples=["TUTR0025"])
    decided_by: str | None = Field(None, max_length=100, examples=["Miraceti"])

    @model_validator(mode="after")
    def check_consistency(self) -> Decision:
        if self.decision == "match" and self.individual is None:
            raise ValueError("match : préciser le dauphin (individual)")
        if self.decision == "doubt" and self.individual is not None:
            raise ValueError("doubt : pas de dauphin (individual)")
        return self


# Une sortie : ce que le front reçoit


class SessionPhoto(BaseModel):
    photo_id: int
    side: Side | None
    original_filename: str | None


class AddedPhoto(BaseModel):
    photo_id: int
    local_number: int
    side: Side | None
    storage_key: str


class MatchResult(BaseModel):
    """Les propositions du modèle pour un dauphin, et le choix humain."""

    id: int
    model: str
    recipe_version: str = Field(
        description="La recette qui a proposé", examples=["v1.0"]
    )
    candidates: list[Candidate]
    decision: Choice | None = Field(description="Vide : à valider")
    individual: str | None = Field(description="Le dauphin choisi")
    rank: int | None = Field(description="Son rang ; vide s'il n'était pas proposé")
    decided_by: str | None
    decided_at: datetime | None


class SessionDolphin(BaseModel):
    local_number: int = Field(description="Son numéro dans la sortie")
    status: Literal["to_match", "to_review", "decided"]
    photos: list[SessionPhoto]
    match: MatchResult | None


class SessionInfo(BaseModel):
    id: int
    name: str = Field(examples=["best_of_20230307_1_Sete"])
    date: Date
    number: int
    site: str
    created_by: str | None
    created_at: datetime


class SessionSummary(SessionInfo):
    """Une ligne de la liste des sorties, avec l'avancement."""

    photos: int
    individuals: int
    decided: int


class SessionDetail(SessionInfo):
    individuals: list[SessionDolphin]


class SessionList(BaseModel):
    sessions: list[SessionSummary]
