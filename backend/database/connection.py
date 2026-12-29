"""La connexion à la base, partagée par l'API et `seed.py`."""

from sqlalchemy import Engine, create_engine


def connect(url: str) -> Engine:
    # Certains hébergeurs donnent postgres:// ; SQLAlchemy veut postgresql://
    url = url.replace("postgres://", "postgresql://", 1)
    # pool_pre_ping : rouvre une connexion que la base a fermée entre-temps
    return create_engine(url, pool_pre_ping=True)
