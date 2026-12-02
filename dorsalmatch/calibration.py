import numpy as np

# Calibration de scores de similarité en probabilités
class _Calibrator:
    def __init__(self, estimator, kind, constant=None):
        self.estimator = estimator
        self.kind = kind
        self.constant = constant

    def __call__(self, scores):
        values = np.asarray(scores, dtype=float)
        if self.constant is not None:
            result = np.full(values.shape, self.constant, dtype=float)
        elif self.kind == "isotonic":
            result = self.estimator.predict(values.ravel()).reshape(values.shape)
        else:
            probabilities = self.estimator.predict_proba(values.ravel().reshape(-1, 1))
            positive = int(np.flatnonzero(self.estimator.classes_ == 1)[0])
            result = probabilities[:, positive].reshape(values.shape)
        result = np.clip(result, 0.0, 1.0)
        return float(result) if result.ndim == 0 else result


# Ajuste une calibration isotone ou logistique/Platt
def fit_calibration(scores, labels, method="isotonic"):
    x = np.asarray(scores, dtype=float).ravel()
    y = np.asarray(labels, dtype=int).ravel()
    if (not len(x) or len(x) != len(y) or not np.isfinite(x).all()
            or not np.isin(y, [0, 1]).all()):
        raise ValueError("scores et labels doivent être finis et de même taille")
    if method not in ("isotonic", "platt"):
        raise ValueError("method requis")

    if len(np.unique(y)) == 1 or len(np.unique(x)) == 1:
        return _Calibrator(None, method, float(y.mean()))

    if method == "isotonic":
        from sklearn.isotonic import IsotonicRegression

        estimator = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1)
        estimator.fit(x, y)
        print("calibration non strictement croissante, ex aequo possibles") # rajouter l'interpolation PCHIP pour rester strictement croissant ?
    else:
        from sklearn.linear_model import LogisticRegression

        estimator = LogisticRegression().fit(x.reshape(-1, 1), y)
    return _Calibrator(estimator, method)
