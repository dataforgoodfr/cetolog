"""Live HTTP smoke against Clever ``cetolog-ml`` (``/ping``, ``/invocations``).

Requires the public serve URL::

    CETOLOG_ML_URL=https://app-….cleverapps.io
    uv run --group ml python -m ml.smoke_live

By default, if local Miraceti data is present, the smoke uses a real
curated photo plus the matching row in ``cetaceanet.npy`` for parity.
Otherwise it falls back to the synthetic ``ml/fixtures/smoke.jpg``.

Real photo + local embedding parity (recommended)::

    uv run --group ml python -m ml.smoke_live \\
      --local-delivery data/derived/embeddings/best_of/2026-11-06_bestof_20230307_sete

Optional basic auth (if ``CC_HTTP_BASIC_AUTH`` is set on the app)::

    CETOLOG_ML_USER=login
    CETOLOG_ML_PASSWORD=password

Optional parity by re-running ``Embedder("cetaceanet")`` (needs HF weights)::

    uv run --group ml python -m ml.smoke_live --parity-embedder
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

# Quiet MLflow CLI agent hint noise on import.
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import numpy as np

from ml.pyfunc import EMBEDDING_DIM, IMAGE_COLUMN
from pipeline.storage import load_env

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "smoke.jpg"
DEFAULT_LOCAL_DELIVERY = (
    REPO_ROOT
    / "data"
    / "derived"
    / "embeddings"
    / "best_of"
    / "2026-11-06_bestof_20230307_sete"
)
NORM_TOL = 1e-3
PARITY_COSINE_MIN = 0.999


def auth_header(user: str | None, password: str | None) -> dict[str, str]:
    """Build an optional Basic Auth header.

    Parameters
    ----------
    user : str or None
        HTTP basic username.
    password : str or None
        HTTP basic password.

    Returns
    -------
    dict of str
        Empty dict, or ``Authorization`` header for basic auth.
    """
    if not user:
        return {}
    token = base64.b64encode(f"{user}:{password or ''}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def request_json(
    url: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 120.0,
) -> tuple[int, object]:
    """Send an HTTP request and parse a JSON body when present.

    Parameters
    ----------
    url : str
        Absolute request URL.
    method : str, optional
        HTTP method.
    body : dict, optional
        JSON payload for POST.
    headers : dict, optional
        Extra request headers.
    timeout : float, optional
        Socket timeout in seconds.

    Returns
    -------
    tuple of (int, object)
        Status code and decoded JSON (or raw text if not JSON).

    Raises
    ------
    urllib.error.URLError
        On transport failures.
    """
    data = None
    req_headers = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        req_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.getcode()
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read()
    if not raw:
        return status, None
    text = raw.decode()
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:
        return status, text


def embeddings_from_response(payload: object) -> np.ndarray:
    """Extract the embedding matrix from an ``/invocations`` JSON body.

    Parameters
    ----------
    payload : object
        Decoded JSON response from MLflow serving.

    Returns
    -------
    numpy.ndarray
        Float array of shape ``(n, EMBEDDING_DIM)``.

    Raises
    ------
    ValueError
        If the payload shape is not recognized.
    """
    if isinstance(payload, list):
        return np.asarray(payload, dtype=np.float32)
    if isinstance(payload, dict):
        if "predictions" in payload:
            return np.asarray(payload["predictions"], dtype=np.float32)
        if "embeddings" in payload:
            return np.asarray(payload["embeddings"], dtype=np.float32)
    raise ValueError(f"Unrecognized /invocations payload: {type(payload)!r}")


def resolve_local_sample(
    delivery: Path,
    *,
    kind: str,
    index: int,
    data_root: Path,
) -> tuple[Path, np.ndarray]:
    """Pick a curated photo and its precomputed CetaceaNet embedding.

    Parameters
    ----------
    delivery : pathlib.Path
        Folder with ``photos.csv`` and ``cetaceanet.npy``.
    kind : str
        Curated kind under ``data/curated/<kind>/photos``.
    index : int
        Row index in ``photos.csv`` / ``cetaceanet.npy``.
    data_root : pathlib.Path
        Project ``data/`` root (usually ``REPO_ROOT / "data"``).

    Returns
    -------
    tuple of (pathlib.Path, numpy.ndarray)
        Absolute photo path and expected unit-norm embedding of shape
        ``(688,)``.

    Raises
    ------
    SystemExit
        If files are missing or the index is out of range.
    """
    photos_csv = delivery / "photos.csv"
    embeddings_npy = delivery / "cetaceanet.npy"
    if not photos_csv.is_file() or not embeddings_npy.is_file():
        raise SystemExit(
            f"Local delivery needs photos.csv and cetaceanet.npy under {delivery}"
        )
    with photos_csv.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    embeddings = np.load(embeddings_npy)
    if index < 0 or index >= len(rows):
        raise SystemExit(
            f"Index {index} out of range for {len(rows)} photos in {photos_csv}"
        )
    if embeddings.shape != (len(rows), EMBEDDING_DIM):
        raise SystemExit(
            f"Embedding matrix shape {embeddings.shape} does not match "
            f"{len(rows)} rows x {EMBEDDING_DIM}"
        )
    row = rows[index]
    photo = (
        data_root
        / "curated"
        / kind
        / "photos"
        / delivery.name
        / row["individu"]
        / row["fichier_origine"]
    )
    if not photo.is_file():
        raise SystemExit(f"Curated photo not found: {photo}")
    return photo.resolve(), np.asarray(embeddings[index], dtype=np.float32)


def assert_ping(base_url: str, headers: dict[str, str]) -> None:
    """Assert ``GET /ping`` returns HTTP 200.

    Parameters
    ----------
    base_url : str
        Clever app origin without trailing slash.
    headers : dict of str
        Auth and other request headers.
    """
    status, _ = request_json(f"{base_url}/ping", headers=headers, timeout=30.0)
    if status != 200:
        raise SystemExit(f"GET /ping failed: HTTP {status}")
    print("ping ok HTTP 200", flush=True)


def assert_invocations(
    base_url: str,
    headers: dict[str, str],
    fixture: Path,
) -> np.ndarray:
    """POST the fixture image and assert shape + L2 norm.

    Parameters
    ----------
    base_url : str
        Clever app origin without trailing slash.
    headers : dict of str
        Auth and other request headers.
    fixture : pathlib.Path
        Path to a JPEG/PNG used as the smoke image.

    Returns
    -------
    numpy.ndarray
        Remote embedding row of length ``EMBEDDING_DIM``.
    """
    image_b64 = base64.b64encode(fixture.read_bytes()).decode()
    body = {"dataframe_records": [{IMAGE_COLUMN: image_b64}]}
    status, payload = request_json(
        f"{base_url}/invocations",
        method="POST",
        body=body,
        headers=headers,
        timeout=300.0,
    )
    if status != 200:
        raise SystemExit(f"POST /invocations failed: HTTP {status} body={payload!r}")
    embeddings = embeddings_from_response(payload)
    if embeddings.ndim == 1:
        embeddings = embeddings.reshape(1, -1)
    if embeddings.shape != (1, EMBEDDING_DIM):
        raise SystemExit(
            f"Unexpected embedding shape {embeddings.shape}, "
            f"expected (1, {EMBEDDING_DIM})"
        )
    norm = float(np.linalg.norm(embeddings[0]))
    if abs(norm - 1.0) > NORM_TOL:
        raise SystemExit(f"L2 norm {norm:.6f} not ≈ 1.0 (tol={NORM_TOL})")
    print(f"invocations ok shape={embeddings.shape} l2={norm:.6f}", flush=True)
    return embeddings


def assert_cosine(label: str, expected: np.ndarray, remote: np.ndarray) -> None:
    """Assert cosine similarity between expected and remote vectors.

    Parameters
    ----------
    label : str
        Short name for the log line (e.g. ``npy`` or ``embedder``).
    expected : numpy.ndarray
        Reference unit-norm vector of shape ``(688,)``.
    remote : numpy.ndarray
        Live serve embedding, shape ``(1, 688)`` or ``(688,)``.
    """
    remote_vec = remote.reshape(-1)
    expected_vec = expected.reshape(-1)
    cosine = float(np.dot(expected_vec, remote_vec))
    if cosine < PARITY_COSINE_MIN:
        raise SystemExit(f"{label} parity cosine {cosine:.6f} < {PARITY_COSINE_MIN}")
    print(f"parity ok ({label}) cosine={cosine:.6f}", flush=True)


def assert_parity_embedder(fixture: Path, remote: np.ndarray) -> None:
    """Compare remote vector to a local ``Embedder("cetaceanet")`` run.

    Parameters
    ----------
    fixture : pathlib.Path
        Same image sent to ``/invocations``.
    remote : numpy.ndarray
        Embedding returned by the live serve, shape ``(1, 688)``.
    """
    from dorsalmatch.embedder import Embedder

    local = Embedder("cetaceanet").embed([fixture])
    assert_cosine("embedder", local[0], remote)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the live smoke.

    Parameters
    ----------
    argv : list of str, optional
        Argument vector; defaults to ``sys.argv[1:]``.

    Returns
    -------
    argparse.Namespace
        Parsed options.
    """
    parser = argparse.ArgumentParser(
        description="Smoke-test live cetolog-ml /ping and /invocations."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("CETOLOG_ML_URL"),
        help="Serve base URL (default: CETOLOG_ML_URL)",
    )
    parser.add_argument(
        "--fixture",
        type=Path,
        default=None,
        help=(
            "JPEG/PNG to POST (overrides --local-delivery). "
            f"Default without local data: {DEFAULT_FIXTURE}"
        ),
    )
    parser.add_argument(
        "--local-delivery",
        type=Path,
        default=None,
        help=(
            "derived/embeddings/<kind>/<livraison> with photos.csv + "
            "cetaceanet.npy (default: best_of set if present)"
        ),
    )
    parser.add_argument(
        "--kind",
        default="best_of",
        choices=("best_of", "catalogue", "historique"),
        help="Curated kind for --local-delivery (default: best_of)",
    )
    parser.add_argument(
        "--index",
        type=int,
        default=0,
        help="Row index in photos.csv / cetaceanet.npy (default: 0)",
    )
    parser.add_argument(
        "--user",
        default=os.environ.get("CETOLOG_ML_USER"),
        help="Basic auth user (default: CETOLOG_ML_USER)",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("CETOLOG_ML_PASSWORD"),
        help="Basic auth password (default: CETOLOG_ML_PASSWORD)",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="Optional .env path for CETOLOG_ML_* vars",
    )
    parser.add_argument(
        "--parity-embedder",
        action="store_true",
        help='Also compare against a fresh Embedder("cetaceanet") run',
    )
    return parser.parse_args(argv)


def choose_inputs(
    args: argparse.Namespace,
) -> tuple[Path, np.ndarray | None]:
    """Resolve the photo to POST and an optional expected embedding.

    Parameters
    ----------
    args : argparse.Namespace
        Parsed CLI options.

    Returns
    -------
    tuple of (pathlib.Path, numpy.ndarray or None)
        Fixture path and optional expected vector from ``cetaceanet.npy``.
    """
    if args.fixture is not None:
        fixture = args.fixture
        if not fixture.is_file():
            raise SystemExit(f"Fixture not found: {fixture}")
        return fixture.resolve(), None

    delivery = args.local_delivery
    if delivery is None and DEFAULT_LOCAL_DELIVERY.is_dir():
        delivery = DEFAULT_LOCAL_DELIVERY
    if delivery is not None:
        fixture, expected = resolve_local_sample(
            delivery,
            kind=args.kind,
            index=args.index,
            data_root=REPO_ROOT / "data",
        )
        print(
            f"using local photo index={args.index} path={fixture}",
            flush=True,
        )
        return fixture, expected

    if DEFAULT_FIXTURE.is_file():
        print(f"using synthetic fixture {DEFAULT_FIXTURE}", flush=True)
        return DEFAULT_FIXTURE.resolve(), None
    raise SystemExit(
        "No --fixture, no --local-delivery, and no synthetic "
        f"fixture at {DEFAULT_FIXTURE}"
    )


def main(argv: list[str] | None = None) -> None:
    """Run ping + invocations (and optional local parity).

    Parameters
    ----------
    argv : list of str, optional
        Argument vector; defaults to ``sys.argv[1:]``.
    """
    args = parse_args(argv)
    load_env(args.env_file)

    base_url = (args.url or os.environ.get("CETOLOG_ML_URL") or "").rstrip("/")
    if not base_url:
        raise SystemExit(
            "Set CETOLOG_ML_URL or pass --url (https://app-….cleverapps.io)."
        )

    fixture, expected = choose_inputs(args)
    user = args.user or os.environ.get("CETOLOG_ML_USER")
    password = args.password or os.environ.get("CETOLOG_ML_PASSWORD")
    headers = auth_header(user, password)

    assert_ping(base_url, headers)
    remote = assert_invocations(base_url, headers, fixture)
    if expected is not None:
        assert_cosine("npy", expected, remote)
    if args.parity_embedder:
        assert_parity_embedder(fixture, remote)
    print("smoke_live passed", flush=True)


# CETOLOG_ML_URL=… uv run --group ml python -m ml.smoke_live
if __name__ == "__main__":
    main()
