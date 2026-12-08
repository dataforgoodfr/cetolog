"""MLflow PyFunc wrapper around the CetaceaNet ``Embedder``.

HTTP contract for ``POST /invocations`` (``dataframe_records``)::

    {"dataframe_records": [{"image": "<base64 JPEG or PNG>"}]}

Each row yields one unit-norm float32 vector of length ``EMBEDDING_DIM``
(688). Paths are not part of the serving contract: clients must send
base64 image bytes. Preprocess stays ImageNet @ 768 px with mirror TTA,
as in ``dorsalmatch.embedder.Embedder``.
"""

from __future__ import annotations

import base64
import io
from typing import Any

import numpy as np
import pandas as pd
from mlflow.models import ModelSignature
from mlflow.pyfunc import PythonModel, PythonModelContext
from mlflow.types.schema import ColSpec, Schema, TensorSpec
from PIL import Image

from dorsalmatch.embedder import Embedder

EMBEDDING_DIM = 688
IMAGE_COLUMN = "image"
MODEL_NAME = "cetaceanet"


def decode_image(value: str) -> Image.Image:
    """Decode a base64 image string into a PIL image.

    Parameters
    ----------
    value : str
        Base64-encoded image bytes (JPEG or PNG).

    Returns
    -------
    PIL.Image.Image
        Image opened by Pillow (caller may convert to RGB).
    """
    return Image.open(io.BytesIO(base64.b64decode(value)))


def images_from_model_input(model_input: pd.DataFrame) -> list[Image.Image]:
    """Decode the ``image`` column of an MLflow serving DataFrame.

    Parameters
    ----------
    model_input : pandas.DataFrame
        Payload from ``/invocations``, with a base64 string per row in
        column ``image``.

    Returns
    -------
    list of PIL.Image.Image
        Decoded images, one per input row.

    Raises
    ------
    ValueError
        If the ``image`` column is missing or empty.
    """
    if IMAGE_COLUMN not in model_input.columns:
        raise ValueError(f"Missing '{IMAGE_COLUMN}' column in model input.")
    values = model_input[IMAGE_COLUMN].tolist()
    if not values:
        raise ValueError("No images in model input.")
    return [decode_image(value) for value in values]


def model_signature() -> ModelSignature:
    """Return the MLflow signature used for ``/invocations`` validation.

    Returns
    -------
    mlflow.models.ModelSignature
        String ``image`` column in, float32 tensor ``(-1, 688)`` out.
    """
    return ModelSignature(
        inputs=Schema([ColSpec("string", IMAGE_COLUMN)]),
        outputs=Schema(
            [
                TensorSpec(
                    np.dtype(np.float32),
                    (-1, EMBEDDING_DIM),
                    name="embeddings",
                )
            ]
        ),
    )


class CetaceaNetEmbedderModel(PythonModel):
    """PyFunc that embeds dorsal-fin images with CetaceaNet.

    ``load_context`` builds ``Embedder("cetaceanet")`` once (Hugging Face
    ``last.ckpt`` via the existing loader). ``predict`` delegates to
    ``Embedder.embed``, preserving ImageNet preprocess @ 768 and mirror
    TTA.
    """

    embedder: Embedder

    def load_context(self, context: PythonModelContext) -> None:
        """Load CetaceaNet weights into an ``Embedder``.

        Parameters
        ----------
        context : mlflow.pyfunc.PythonModelContext
            MLflow load context (unused; weights come from Hugging Face
            through ``dorsalmatch``).
        """
        self.embedder = Embedder(MODEL_NAME)

    def predict(
        self,
        context: PythonModelContext,
        model_input: pd.DataFrame,
        params: dict[str, Any] | None = None,
    ) -> np.ndarray:
        """Embed a batch of base64 images.

        Parameters
        ----------
        context : mlflow.pyfunc.PythonModelContext
            MLflow predict context (unused after load).
        model_input : pandas.DataFrame
            Rows with base64 payloads in column ``image``.
        params : dict, optional
            Unused; accepted for MLflow compatibility.

        Returns
        -------
        numpy.ndarray
            Array of shape ``(n, 688)`` and dtype float32, L2-normalized
            rows.
        """
        images = images_from_model_input(model_input)
        embeddings = self.embedder.embed(images)
        return np.asarray(embeddings, dtype=np.float32)
