import cv2
import numpy as np
import torch
from lightglue import ALIKED, LightGlue
from lightglue.utils import numpy_image_to_torch
from PIL import Image

# Nombre minimal de correspondances requis par la méthode RANSAC
MIN_POINTS = {"none": 0, "homography": 4, "affine": 3, "fundamental": 8}


# Matching local entre deux images : keypoints ALIKED + appariement LightGlue
class LocalMatcher:
    def __init__(self, max_keypoints=2048, max_side=1024, device=None):
        # CUDA préférable
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.max_side = max_side
        self.extractor = ALIKED(max_num_keypoints=max_keypoints).eval().to(self.device)
        self.matcher = LightGlue(features="aliked").eval().to(self.device)
        self._features = {}
        self._pairs = {}

    def features(self, path):
        """Extrait les keypoints/descripteurs d'une image"""
        path = str(path)
        if path not in self._features:
            image = Image.open(path).convert("RGB")
            image.thumbnail((self.max_side, self.max_side))
            tensor = numpy_image_to_torch(np.asarray(image)).to(self.device)
            with torch.no_grad():
                self._features[path] = self.extractor.extract(tensor)
        return self._features[path]

    def match(self, path_a, path_b):
        """Apparie deux images avec LightGlue et retourne les coordonnées des points appariés dans chaque image."""  # noqa: E501
        key = (str(path_a), str(path_b))
        if key not in self._pairs:
            feats_a, feats_b = self.features(path_a), self.features(path_b)
            with torch.no_grad():
                out = self.matcher({"image0": feats_a, "image1": feats_b})
            matches = out["matches"][0].cpu().numpy()
            points_a = feats_a["keypoints"][0].cpu().numpy()[matches[:, 0]]
            points_b = feats_b["keypoints"][0].cpu().numpy()[matches[:, 1]]
            self._pairs[key] = (points_a, points_b)
        return self._pairs[key]

    def score(self, path_a, path_b, method="none", threshold=5.0):
        """Score de similarité locale = nombre d'inliers."""
        points_a, points_b = self.match(path_a, path_b)
        return inliers(points_a, points_b, method, threshold)


# Inliers (correspondances géométriquement cohérentes)
def inliers(points_a, points_b, method="none", threshold=5.0):
    if method == "none":  # nb brut de match
        return len(points_a)
    if len(points_a) < MIN_POINTS[method]:  # si trop peu de points
        return 0

    a = np.float32(points_a)
    b = np.float32(points_b)

    try:
        if method == "homography":
            _, mask = cv2.findHomography(a, b, cv2.RANSAC, threshold)
        elif method == "affine":
            _, mask = cv2.estimateAffinePartial2D(a, b, ransacReprojThreshold=threshold) # cv2.estimateAffinePartial2D` contraint une similitude, pas une affine complète
        else:
            _, mask = cv2.findFundamentalMat(
                a, b, cv2.FM_RANSAC, threshold, 0.999, 10000
            )
    except cv2.error:
        return 0

    return 0 if mask is None else int(mask.sum())


# Meilleur score local entre la requête et les photos d'un individu (même côté)
def local_score(matcher, query_path, side, individual, catalogue, catalogue_path, **kw):
    return max(
        (
            matcher.score(query_path, catalogue_path(p), **kw)
            for p in catalogue
            if p["individu"] == individual and p["cote"] == side
        ),
        default=0,
    )

# ---------------------------------------------------------
# Fonctions de re-ranking

def _rank_result(result, top, scores, extra=None):
    order = np.argsort(-np.asarray(scores), kind="stable")
    ranked = []
    for i in order:
        candidate = {**top[i], **(extra[i] if extra else {})}
        candidate["fusion_score"] = float(scores[i])
        ranked.append(candidate)
    labels = [candidate["individu"] for candidate in ranked]
    rank = labels.index(result["individu"]) + 1 if result["individu"] in labels else None
    return {**result, "candidats": ranked, "rang": rank, "rang_avant": result["rang"]}


# Rerank les k-meilleurs candidats d'une requête selon le score local
def rerank(result, matcher, history, catalogue, query_path, catalogue_path, k=10, **kw):
    query = history[result["lines"][0]]
    path = query_path(query)
    top = result["candidats"][:k]
    scores = [
        local_score(matcher, path, query["cote"], candidate["individu"],
                    catalogue, catalogue_path, **kw)
        for candidate in top
    ]
    return _rank_result(result, top, scores, [{"matches": score} for score in scores])


# ---------------------------------------------------------
# Fonctions de re-ranking pour la fusion

# Combine des scores déjà comparables avec le poids global w
def fuse(global_scores, local_scores, w=0.5):
    if not 0 <= w <= 1:
        raise ValueError("w doit être compris entre 0 et 1")
    return w * np.asarray(global_scores) + (1 - w) * np.asarray(local_scores)
    # return np.asarray(global_scores) + w * np.asarray(local_scores) # score NON calibré


# Rerank les k-meilleurs candidats d'une requête selon le score local+global
def rerank_fused(
    result, matcher, history, catalogue, query_path, catalogue_path,
    calib_global, calib_local, w=0.5, k=10, **kw
):
    """Calibre les scores global/local, les fusionne et reclasse les top-k."""
    query = history[result["lines"][0]]
    path = query_path(query)
    top = result["candidats"][:k]
    global_scores = np.asarray([candidate["score"] for candidate in top], dtype=float)
    local_scores = np.asarray([
        local_score(matcher, path, query["cote"], candidate["individu"],
                    catalogue, catalogue_path, **kw)
        for candidate in top
    ], dtype=float)
    calibrated_global = np.asarray(calib_global(global_scores), dtype=float)
    calibrated_local = np.asarray(calib_local(local_scores), dtype=float)
    scores = fuse(calibrated_global, calibrated_local, w)
    extra = [
        {
            "matches": float(local_scores[i]),
            "score_global_calibrated": float(calibrated_global[i]),
            "score_local_calibrated": float(calibrated_local[i]),
        }
        for i in range(len(top))
    ]
    return _rank_result(result, top, scores, extra)


# ---------------------------------------------------------
# Comparaison/resultats

# Applique rerank() à une liste de résultats
def rerank_all(
    results, matcher, history, catalogue, query_path, catalogue_path, k=10, **kw
):
    return [
        rerank(r, matcher, history, catalogue, query_path, catalogue_path, k, **kw)
        for r in results
    ]


# Affiche les résultats du reranking
def rank_changes(reranked):
    pairs = [
        (r["rang"], r["rang_avant"]) for r in reranked if r["rang"] and r["rang_avant"]
    ]
    new, old = np.array(pairs).T
    return {
        "mieux": int(np.sum(new < old)),
        "egal": int(np.sum(new == old)),
        "moins_bien": int(np.sum(new > old))
    }
