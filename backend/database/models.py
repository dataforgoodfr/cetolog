from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Individual(Base):
    __tablename__ = "individuals"

    id = Column(Integer, primary_key=True)
    code = Column(Text, unique=True)  # TUTR0025


class MatchingSession(Base):
    """Une sortie en mer (best-of), dont on veut reconnaître les dauphins."""

    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("date", "number"),)

    id = Column(Integer, primary_key=True)
    name = Column(Text, unique=True, nullable=False)  # best_of_20230307_1_Sete
    date = Column(Date, nullable=False)
    number = Column(Integer, nullable=False)  # n° de la sortie ce jour-là
    site = Column(Text, nullable=False)
    created_by = Column(Text)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class Photo(Base):
    """Un fichier du bucket : photo du catalogue ou photo d'une sortie."""

    __tablename__ = "photos"
    __table_args__ = (Index("ix_photos_session", "session_id", "local_number"),)

    id = Column(Integer, primary_key=True)
    storage_key = Column(Text, unique=True)  # le chemin exact dans le bucket
    # Vrai : la recherche compare à cette photo (le catalogue)
    is_reference = Column(Boolean, nullable=False, server_default=false())
    session_id = Column(Integer, ForeignKey("sessions.id"))  # vide : catalogue
    local_number = Column(Integer)  # n° du dauphin dans la sortie
    delivery = Column(Text)  # livraison : catalogue_20261029_miraceti
    original_filename = Column(Text)  # fichier_origine
    # individu ; vide : pas encore annotée
    individual_id = Column(Integer, ForeignKey("individuals.id"))
    side = Column(Text)  # cote : D ou G
    date = Column(Date)  # date nom_fichier OU date exif
    site = Column(Text)
    sha256 = Column(Text)


class Embedding(Base):
    """L'empreinte d'une photo par un modèle (pgvector), pour le matching."""

    __tablename__ = "embeddings"
    __table_args__ = (UniqueConstraint("photo_id", "model"),)

    id = Column(Integer, primary_key=True)
    photo_id = Column(
        Integer, ForeignKey("photos.id", ondelete="CASCADE"), nullable=False
    )
    model = Column(Text, nullable=False)  # cetaceanet/v0
    vector = Column(Vector(688), nullable=False)  # norme 1 : cosinus = produit scalaire


class Match(Base):
    """Ce que le modèle propose pour un dauphin d'une sortie, et le choix humain.

    La ligne la plus récente d'un dauphin compte : relancer le modèle ou corriger
    un choix ajoute une ligne, l'historique reste.
    """

    __tablename__ = "matches"
    __table_args__ = (
        Index("ix_matches_dauphin", "session_id", "local_number", "id"),
        CheckConstraint(
            "decision IN ('match', 'new', 'doubt')", name="ck_matches_decision"
        ),
        CheckConstraint(
            "decision IS NULL OR (decision = 'doubt') = (individual_id IS NULL)",
            name="ck_matches_individual",
        ),
    )

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("sessions.id"), nullable=False)
    local_number = Column(Integer, nullable=False)
    candidates = Column(JSONB, nullable=False)  # [{individual, score, photo_id, side}]
    model = Column(Text, nullable=False)  # celui des empreintes : cetaceanet/v0
    recipe_version = Column(Text, nullable=False)  # dorsalmatch/recipe.yaml : v1.0
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    decision = Column(Text)  # match, new, doubt ; vide : à valider
    individual_id = Column(Integer, ForeignKey("individuals.id"))  # le choix
    decided_by = Column(Text)
    decided_at = Column(DateTime(timezone=True))
