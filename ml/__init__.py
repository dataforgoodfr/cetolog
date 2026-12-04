"""Serving package for the Cetolog embedder (Clever app ``cetolog-ml``)."""

__all__ = [
    "EMBEDDING_DIM",
    "IMAGE_COLUMN",
    "MODEL_NAME",
    "CetaceaNetEmbedderModel",
    "model_signature",
]


def __getattr__(name: str) -> object:
    if name in __all__:
        from ml import pyfunc

        return getattr(pyfunc, name)
    raise AttributeError(f"module 'ml' has no attribute {name!r}")
