"""Live HTTP checks against ``cetolog-ml`` (``/ping``, ``/invocations``).

Minimal smoke (one curated photo + npy parity)::

    CETOLOG_ML_URL=https://app-….cleverapps.io \\
      uv run --group ml python -m ml.stress_live --total 1 --batch-size 1

Chunked stress (Clever gateway ~60s; avoid one huge POST)::

    uv run --group ml python -m ml.stress_live --total 100 --batch-size 20

By default picks the smallest files from the best_of delivery. Use
``--order index`` for CSV order.
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import numpy as np

from ml.pyfunc import EMBEDDING_DIM, IMAGE_COLUMN
from pipeline.storage import load_env

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_LOCAL_DELIVERY = (
    REPO_ROOT
    / "data"
    / "derived"
    / "embeddings"
    / "best_of"
    / "2026-11-06_bestof_20230307_sete"
)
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


def assert_ping(base_url: str, headers: dict[str, str]) -> None:
    """Assert ``GET /ping`` returns HTTP 200.

    Parameters
    ----------
    base_url : str
        Clever app origin without trailing slash.
    headers : dict of str
        Auth and other request headers.
    """
    request = urllib.request.Request(
        f"{base_url}/ping",
        headers=headers,
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=30.0) as response:
            status = response.getcode()
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"GET /ping failed: HTTP {exc.code}") from exc
    if status != 200:
        raise SystemExit(f"GET /ping failed: HTTP {status}")
    print("ping ok HTTP 200", flush=True)


def load_batch(
    delivery: Path,
    *,
    kind: str,
    batch_size: int,
    order: str,
    data_root: Path,
) -> tuple[list[Path], np.ndarray]:
    """Load photo paths and expected embeddings for a batch.

    Parameters
    ----------
    delivery : pathlib.Path
        Folder with ``photos.csv`` and ``cetaceanet.npy``.
    kind : str
        Curated kind under ``data/curated/<kind>/photos``.
    batch_size : int
        Number of images to include.
    order : str
        ``smallest`` (by file size) or ``index`` (CSV order).
    data_root : pathlib.Path
        Project ``data/`` root.

    Returns
    -------
    tuple of (list of Path, numpy.ndarray)
        Absolute photo paths and expected matrix ``(n, 688)``.
    """
    photos_csv = delivery / "photos.csv"
    embeddings_npy = delivery / "cetaceanet.npy"
    with photos_csv.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    embeddings = np.load(embeddings_npy)
    if embeddings.shape != (len(rows), EMBEDDING_DIM):
        raise SystemExit(
            f"Embedding matrix shape {embeddings.shape} does not match "
            f"{len(rows)} rows x {EMBEDDING_DIM}"
        )

    candidates: list[tuple[int, Path, int]] = []
    for index, row in enumerate(rows):
        path = (
            data_root
            / "curated"
            / kind
            / "photos"
            / delivery.name
            / row["individu"]
            / row["fichier_origine"]
        )
        if path.is_file():
            candidates.append((index, path.resolve(), path.stat().st_size))
    if not candidates:
        raise SystemExit(f"No curated photos found for {delivery.name}")

    if order == "smallest":
        candidates.sort(key=lambda item: item[2])
    selected = candidates[:batch_size]
    if len(selected) < batch_size:
        raise SystemExit(f"Only {len(selected)} photos available, need {batch_size}")

    paths = [path for _, path, _ in selected]
    expected = np.asarray(
        [embeddings[index] for index, _, _ in selected],
        dtype=np.float32,
    )
    total_bytes = sum(size for _, _, size in selected)
    print(
        f"batch n={len(paths)} raw_mb={total_bytes / 1e6:.1f} "
        f"b64_est_mb={total_bytes * 4 / 3 / 1e6:.1f} order={order}",
        flush=True,
    )
    return paths, expected


def post_batch(
    base_url: str,
    headers: dict[str, str],
    paths: list[Path],
    timeout: float,
) -> tuple[np.ndarray, float, int]:
    """POST a batch of images and return embeddings, seconds, HTTP status.

    Parameters
    ----------
    base_url : str
        Clever app origin without trailing slash.
    headers : dict of str
        Auth and other request headers.
    paths : list of pathlib.Path
        Images to encode as base64 in ``dataframe_records``.
    timeout : float
        Socket timeout in seconds.

    Returns
    -------
    tuple of (numpy.ndarray, float, int)
        Remote embeddings ``(n, 688)``, wall seconds, HTTP status.
    """
    records = []
    for path in paths:
        records.append({IMAGE_COLUMN: base64.b64encode(path.read_bytes()).decode()})
    body = json.dumps({"dataframe_records": records}).encode()
    print(f"payload_mb={len(body) / 1e6:.1f}", flush=True)
    req_headers = dict(headers)
    req_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{base_url}/invocations",
        data=body,
        headers=req_headers,
        method="POST",
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.getcode()
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code
        raw = exc.read()
        elapsed = time.perf_counter() - started
        raise SystemExit(
            f"POST /invocations failed: HTTP {status} after "
            f"{elapsed:.1f}s body={raw[:500]!r}"
        ) from exc
    elapsed = time.perf_counter() - started
    payload = json.loads(raw.decode()) if raw else None
    embeddings = embeddings_from_response(payload)
    if embeddings.ndim == 1:
        embeddings = embeddings.reshape(1, -1)
    return np.asarray(embeddings, dtype=np.float32), elapsed, status


def assert_batch(
    remote: np.ndarray,
    expected: np.ndarray,
) -> None:
    """Check shape, L2 norms, and optional cosine vs local ``npy``.

    Parameters
    ----------
    remote : numpy.ndarray
        Serve output, shape ``(n, 688)``.
    expected : numpy.ndarray
        Local ``cetaceanet.npy`` rows, shape ``(n, 688)``.
    """
    n = expected.shape[0]
    if remote.shape != (n, EMBEDDING_DIM):
        raise SystemExit(
            f"Unexpected shape {remote.shape}, expected ({n}, {EMBEDDING_DIM})"
        )
    norms = np.linalg.norm(remote, axis=1)
    bad = np.where(np.abs(norms - 1.0) > 1e-3)[0]
    if bad.size:
        raise SystemExit(
            f"Non-unit L2 at rows {bad[:5].tolist()} (e.g. {float(norms[bad[0]]):.6f})"
        )
    cosines = np.sum(remote * expected, axis=1)
    worst = float(cosines.min())
    mean = float(cosines.mean())
    if worst < PARITY_COSINE_MIN:
        raise SystemExit(
            f"Worst cosine {worst:.6f} < {PARITY_COSINE_MIN} (mean={mean:.6f})"
        )
    print(
        f"parity ok worst_cosine={worst:.6f} mean_cosine={mean:.6f}",
        flush=True,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the live batch stress.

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
        description="Batch-stress live cetolog-ml /invocations."
    )
    parser.add_argument(
        "--url",
        default=os.environ.get("CETOLOG_ML_URL"),
        help="Serve base URL (default: CETOLOG_ML_URL)",
    )
    parser.add_argument(
        "--local-delivery",
        type=Path,
        default=DEFAULT_LOCAL_DELIVERY,
        help="derived/embeddings/<kind>/<livraison> folder",
    )
    parser.add_argument(
        "--kind",
        default="best_of",
        choices=("best_of", "catalogue", "historique"),
        help="Curated kind (default: best_of)",
    )
    parser.add_argument(
        "--total",
        type=int,
        default=100,
        help="Total images to send across all requests (default: 100)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=16,
        help=(
            "Images per /invocations call (default: 16; Clever gateway "
            "~60s, ~1.3 img/s on CPU)"
        ),
    )
    parser.add_argument(
        "--order",
        choices=("smallest", "index"),
        default="smallest",
        help="How to pick photos (default: smallest)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=70.0,
        help="Per-request HTTP timeout in seconds (default: 70)",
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
        "--skip-parity",
        action="store_true",
        help="Do not compare against local cetaceanet.npy",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Run chunked batch ``/invocations`` stress calls totaling ``--total``.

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
    if not args.local_delivery.is_dir():
        raise SystemExit(f"Local delivery not found: {args.local_delivery}")
    if args.batch_size < 1 or args.total < 1:
        raise SystemExit("--batch-size and --total must be >= 1")

    paths, expected = load_batch(
        args.local_delivery,
        kind=args.kind,
        batch_size=args.total,
        order=args.order,
        data_root=REPO_ROOT / "data",
    )
    headers = auth_header(
        args.user or os.environ.get("CETOLOG_ML_USER"),
        args.password or os.environ.get("CETOLOG_ML_PASSWORD"),
    )
    assert_ping(base_url, headers)

    remotes: list[np.ndarray] = []
    wall_started = time.perf_counter()
    request_s = 0.0
    n_requests = 0
    for start in range(0, len(paths), args.batch_size):
        chunk_paths = paths[start : start + args.batch_size]
        chunk_expected = expected[start : start + args.batch_size]
        n_requests += 1
        print(
            f"POST {base_url}/invocations chunk={n_requests} n={len(chunk_paths)} …",
            flush=True,
        )
        remote, elapsed, status = post_batch(
            base_url,
            headers,
            chunk_paths,
            timeout=args.timeout,
        )
        request_s += elapsed
        images_per_s = len(chunk_paths) / elapsed if elapsed > 0 else float("inf")
        print(
            f"chunk done HTTP {status} n={len(chunk_paths)} "
            f"elapsed_s={elapsed:.1f} images_per_s={images_per_s:.3f}",
            flush=True,
        )
        if not args.skip_parity:
            assert_batch(remote, chunk_expected)
        remotes.append(remote)

    wall_s = time.perf_counter() - wall_started
    total_n = sum(chunk.shape[0] for chunk in remotes)
    print(
        f"summary total_images={total_n} requests={n_requests} "
        f"batch_size={args.batch_size} request_s={request_s:.1f} "
        f"wall_s={wall_s:.1f} images_per_s={total_n / request_s:.3f}",
        flush=True,
    )
    print("stress_live passed", flush=True)


# CETOLOG_ML_URL=… uv run --group ml python -m ml.stress_live --total 100
if __name__ == "__main__":
    main()
