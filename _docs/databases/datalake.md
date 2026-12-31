# Les photos dans S3

*Mis à jour le 31/12/2026*

Les photos de Miraceti sont dans un bucket S3 privé sur Clever Cloud : `miraceti-cetolog-data`. C'est la référence : la base se reconstruit à partir de lui.

## Ce qu'il y a dedans

```
miraceti-cetolog-data/
├── catalogue/
│   └── catalogue_20261029_miraceti/        ← le catalogue
├── best_of/
│   ├── historique_20261029_miraceti/       ← les données initiales reçu pour l'applicatif
│   ├── best_of_20210910_1_PortSaintLouis/  ← une sortie en mer, annotée
│   ├── …                                   ← un dossier par sortie, toutes annotées
│   └── best_of_20230307_1_Sete/            ← la seule sortie pas annotée
└── pg_dumps/
    └── cetolog_AAAA-MM-JJ.dump             ← une copie datée de la base, pour les devs (sauvegarde de sécurité)
```

| Dossier | Contenu | Photos |
|---|---|---|
| `catalogue/` | Les dauphins déjà connus : les photos de référence | 2 457 |
| `best_of/historique_…` | Une livraison de photos **annotées** | 376 |
| `best_of/best_of_…` | 51 sorties en mer **annotées** | 991 |
| `best_of/best_of_20230307_1_Sete` | La seule sortie **pas annotée** : elle sert à tester l'appli | 227 |

Chiffres relevés le 31 décembre 2026.

## Lire un nom de fichier

| Dossier | Format | Exemple |
|---|---|---|
| `catalogue/` et `historique_…` | `<Côté>_<Dauphin>_<AAAAMMJJ>_<Lieu>_<libre>` | `DD_TUTR0019_20111016_sosgb_dsc01964.jpg` |
| `best_of_…` | `<Côté>_<N° du dauphin>_<AAAAMMJJ>_<N° de sortie>_<Lieu>_<libre>` | `DD_10_20230307_1_Sete_….jpg` |

- **Côté** : `DD` pour le côté droit, `DG` pour le gauche.
- **N° du dauphin** : il ne vaut que dans cette sortie. Le 10 d'une sortie n'est pas le 10 d'une autre.
- La date et le lieu manquent dans certains noms du catalogue.

## Se connecter au bucket

Le stockage de Clever Cloud s'appelle Cellar. Il parle le même langage que S3 : on utilise donc la CLI d'AWS, sans compte AWS.

**1. Installer la CLI AWS.** Sur Mac :

```bash
brew install awscli
```

Sur Linux ou Windows : [le guide d'installation d'AWS](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html).

**2. Remplir le `.env`**, à la racine du dépôt. `-n` évite d'écraser un `.env` qui existe déjà :

```bash
cp -n .env.example .env
```

Y mettre les deux clés, à demander à mandresyandri. Git ignore ce fichier.

```ini
CELLAR_ADDON_HOST=https://cellar-c2.services.clever-cloud.com
CELLAR_ADDON_KEY_ID=…
CELLAR_ADDON_KEY_SECRET=…
```

**3. Configurer la CLI à partir du `.env`**, une seule fois. Tout coller d'un coup, depuis la racine du dépôt :

```bash
source .env
aws configure set aws_access_key_id "$CELLAR_ADDON_KEY_ID" --profile cetolog
aws configure set aws_secret_access_key "$CELLAR_ADDON_KEY_SECRET" --profile cetolog
aws configure set endpoint_url "$CELLAR_ADDON_HOST" --profile cetolog
aws configure set region us-east-1 --profile cetolog
aws configure set request_checksum_calculation when_required --profile cetolog
aws configure set response_checksum_validation when_required --profile cetolog
```

Cela crée le profil `cetolog` dans `~/.aws/`. Cellar ignore la région, mais la CLI en demande une. Les deux dernières lignes coupent des contrôles récents d'AWS que Cellar refuse. Si les clés changent, relancer ce bloc.

**4. Vérifier.** La commande doit afficher `best_of/` et `catalogue/` :

```bash
aws s3 ls s3://miraceti-cetolog-data/ --profile cetolog
```

Source : la documentation de Clever Cloud, [configurer un client S3](https://www.clever.cloud/developers/doc/deploy/storage/cellar#configure-an-s3-client) et [envoyer et synchroniser des fichiers](https://www.clever.cloud/developers/doc/deploy/storage/cellar#upload-and-synchronize-files). Attention : ses exemples de `sync` **envoient** des fichiers, et `--delete` en supprime. Ici, on ne fait que télécharger.

## Récupérer les photos

Les commandes se lancent **depuis la racine du dépôt**. Les photos vont dans `data/`, que Git ignore.

**Le catalogue** :

```bash
aws s3 sync s3://miraceti-cetolog-data/catalogue data/catalogue --profile cetolog
```

**L'historique et les sorties** :

```bash
aws s3 sync s3://miraceti-cetolog-data/best_of data/best_of --profile cetolog
```

Relancer une commande ne télécharge que les photos nouvelles ou modifiées. Pour voir ce qu'elle ferait sans rien télécharger, ajouter `--dryrun`.

## Les règles

- **Ne jamais déplacer, renommer ni écraser un fichier du bucket.** La base retrouve chaque photo par son chemin.
- **Toujours du bucket vers `data/`**, jamais l'inverse, et jamais de `--delete`.
- **Aucune photo dans Git** : le dépôt est public.

La suite : [comment ces photos sont rangées en base](database.md), et [d'où viennent les dumps](database.md#base-locale-et-base-de-prod).
