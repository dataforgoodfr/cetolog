"""La librairie ML de Cétolog : reconnaître un dauphin à son aileron.

    model = dorsalmatch.load()
    embeddings = model.embed(images)
    dorsalmatch.rank(embeddings, catalogue, dolphins, top=model.recipe.top)

Tout ce qui est utilisé en prod est dans ce dossier. `lab/` contient la R&D, avec
PyTorch : la prod ne l'importe jamais.
"""

from importlib import import_module

from dorsalmatch.embed import Model
from dorsalmatch.match import rank
from dorsalmatch.recipe import Recipe, load_recipe

__all__ = ["Model", "Recipe", "load", "load_recipe", "rank"]


def load() -> Model:
    """Le modèle de la recette en prod."""
    return Model(load_recipe())


# Raccourcis pour les notebooks : dorsalmatch.Embedder au lieu de
# dorsalmatch.lab.embedder.Embedder. Importés seulement quand on s'en sert, pour que
# la prod n'ait pas besoin de PyTorch.
LAB_SHORTCUTS = {
    "Embedder": "dorsalmatch.lab.embedder",
    "Segmenter": "dorsalmatch.lab.segmenter",
    "MODELS": "dorsalmatch.lab.models",
    "evaluate": "dorsalmatch.lab.evaluate",
    "neighbors": "dorsalmatch.lab.evaluate",
    "pairs": "dorsalmatch.lab.evaluate",
    "search": "dorsalmatch.lab.evaluate",
}


def __getattr__(name: str):
    if name in LAB_SHORTCUTS:
        return getattr(import_module(LAB_SHORTCUTS[name]), name)
    raise AttributeError(f"module 'dorsalmatch' has no attribute {name!r}")
