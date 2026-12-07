"""Register CetaceaNet on an MLflow tracking server (proxied artifacts).

Requires ``MLFLOW_TRACKING_URI`` pointing at a server started with
``--serve-artifacts`` (see ``ml/tracking/start.sh``). The client does
not need Cellar credentials; artifacts are uploaded through the
tracking app. Weights stay on Hugging Face and load at serve time via
``Embedder("cetaceanet")``.

Dependencies for the logged model come from the repo ``uv.lock``
(``ml`` group), not a hand-maintained pip list.

Environment (see ``.env.example``)::

    MLFLOW_TRACKING_URI=https://app-….cleverapps.io

Register::

    uv run --group ml python -m ml.register_cetaceanet

Promote the new version to ``@production`` (for ``cetolog-ml``)::

    uv run --group ml python -m ml.register_cetaceanet --promote
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import mlflow
from mlflow import MlflowClient
from mlflow.pyfunc import log_model

from ml.pyfunc import CetaceaNetEmbedderModel, model_signature
from pipeline.storage import load_env

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTERED_MODEL_NAME = "cetolog-embedder"
PRODUCTION_ALIAS = "production"
ARTIFACT_NAME = "embedder"


def code_paths() -> list[str]:
    """Return package dirs to bake into the logged model artifact.

    Returns
    -------
    list of str
        Absolute paths to ``ml`` and ``dorsalmatch``.
    """
    return [str(REPO_ROOT / "ml"), str(REPO_ROOT / "dorsalmatch")]


def configure_tracking(tracking_uri: str) -> None:
    """Point MLflow at the tracking server.

    Parameters
    ----------
    tracking_uri : str
        HTTP(S) URI of the MLflow tracking server.
    """
    if not tracking_uri:
        raise RuntimeError(
            "MLFLOW_TRACKING_URI is required (MLflow tracking server URL)."
        )
    if tracking_uri.startswith("file:"):
        raise RuntimeError("Refusing file:// tracking URI; use a tracking server.")
    mlflow.set_tracking_uri(tracking_uri)


def register_new_version() -> str:
    """Log the pyfunc, register it, and return the new version string.

    Uses the server default experiment; does not create a named one.
    Pins serve deps from ``uv.lock`` via the ``ml`` dependency group.

    Returns
    -------
    str
        Registered model version created by this run.
    """
    with mlflow.start_run(run_name="register-cetaceanet"):
        model_info = log_model(
            name=ARTIFACT_NAME,
            python_model=CetaceaNetEmbedderModel(),
            signature=model_signature(),
            code_paths=code_paths(),
            uv_project_path=str(REPO_ROOT),
            uv_groups=["ml"],
            registered_model_name=REGISTERED_MODEL_NAME,
            metadata={
                "backbone": "cetaceanet",
                "embedding_dim": 688,
                "preprocess": "imagenet@768+mirror_tta",
                "artifact_store": "tracking-proxy",
            },
        )
    version = model_info.registered_model_version
    if version is None:
        raise RuntimeError(
            f"Model logged but not registered as {REGISTERED_MODEL_NAME!r}."
        )
    return str(version)


def promote_version(version: str) -> None:
    """Point the ``production`` alias at a registered model version.

    Parameters
    ----------
    version : str
        Registered model version to serve via
        ``models:/cetolog-embedder@production``.
    """
    MlflowClient().set_registered_model_alias(
        name=REGISTERED_MODEL_NAME,
        alias=PRODUCTION_ALIAS,
        version=version,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for model registration.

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
        description=(
            "Register cetolog-embedder on a tracking server (proxied artifacts)."
        )
    )
    parser.add_argument(
        "--tracking-uri",
        default=os.environ.get("MLFLOW_TRACKING_URI"),
        help="MLflow tracking server URI (default: MLFLOW_TRACKING_URI)",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="Path to .env with MLFLOW_TRACKING_URI",
    )
    parser.add_argument(
        "--promote",
        action="store_true",
        help=(
            f"Set alias @{PRODUCTION_ALIAS} on the new version "
            f"(models:/{REGISTERED_MODEL_NAME}@{PRODUCTION_ALIAS})"
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    """Register the model and optionally promote it to production.

    Parameters
    ----------
    argv : list of str, optional
        Argument vector; defaults to ``sys.argv[1:]``.
    """
    args = parse_args(argv)
    load_env(args.env_file)

    tracking_uri = args.tracking_uri or os.environ.get("MLFLOW_TRACKING_URI")
    if not tracking_uri:
        raise SystemExit(
            "Set MLFLOW_TRACKING_URI or pass --tracking-uri "
            "(MLflow tracking server URL)."
        )

    configure_tracking(tracking_uri)
    version = register_new_version()
    uri = f"models:/{REGISTERED_MODEL_NAME}/{version}"
    print(f"registered {REGISTERED_MODEL_NAME} version {version} as {uri}")
    if args.promote:
        promote_version(version)
        alias_uri = f"models:/{REGISTERED_MODEL_NAME}@{PRODUCTION_ALIAS}"
        print(f"promoted {REGISTERED_MODEL_NAME} version {version} to {alias_uri}")
    print(f"tracking_uri={tracking_uri}")


# uv run --group ml python -m ml.register_cetaceanet
if __name__ == "__main__":
    main()
