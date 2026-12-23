"""Text recognition with RapidOCR, which runs on the CPU and needs no system program."""

import logging
import threading
from typing import Any

from PIL import Image

from legalmind.errors import DocumentError

logger = logging.getLogger(__name__)


class OcrEngine:
    """Loads its models on first use, so the app starts and works without OCR."""

    def __init__(self) -> None:
        self._engine: Any = None
        self._lock = threading.Lock()

    def __call__(self, image: Image.Image) -> str:
        import numpy as np

        with self._lock:
            if self._engine is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR
                except ImportError as error:
                    raise DocumentError(
                        "Scanned documents and images need text recognition, which is not installed."
                    ) from error
                self._engine = RapidOCR()
            result, _ = self._engine(np.asarray(image))
        return "\n".join(line[1] for line in result or [])
