from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, Date, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Individual(Base):
    __tablename__ = "individuals"

    id = Column(Integer, primary_key=True)
    code = Column(Text, unique=True)  # TUTR0025


class Photo(Base):
    __tablename__ = "photos"

    id = Column(Integer, primary_key=True)
    delivery = Column(Text)  # livraison : catalogue_20261029_miraceti
    original_filename = Column(Text)  # fichier_origine
    individual_id = Column(Integer, ForeignKey("individuals.id"))  # individu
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
