# Ajouter un modèle : un fichier ici, puis une ligne dans MODELS
from dorsalmatch.lab.models import cetaceanet, megadescriptor, miewid

MODELS = {  # nom : (réseau, prétraitement attendu par ses poids)
    "cetaceanet": (cetaceanet.CetaceaNet, cetaceanet.PREPROCESSING),
    "miewid": (miewid.MiewID, miewid.PREPROCESSING),
    "megadescriptor": (megadescriptor.MegaDescriptor, megadescriptor.PREPROCESSING),
}
