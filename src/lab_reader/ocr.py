"""The OCR used for scanned pages: RapidOCR with the PP-OCRv6 small models, on the processor.

Optional: install ``lab-reader[scan]``. The models are inside the RapidOCR package, so nothing is downloaded.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
from typing import TYPE_CHECKING

from .geo.scan import Ocr, OcrPiece, OcrWord

if TYPE_CHECKING:
    from PIL import Image


def ocr_available() -> bool:
    return importlib.util.find_spec("rapidocr") is not None and importlib.util.find_spec("onnxruntime") is not None


def ocr_name() -> str:
    return f"rapidocr {importlib.metadata.version('rapidocr')}, PP-OCRv6 small"


def create_ocr(threads: int = -1) -> Ocr:
    """Load the models once and return the function to pass as ``ocr``."""
    import numpy as np
    from rapidocr import RapidOCR

    engine = RapidOCR(params={
        "Global.log_level": "error",
        "Global.use_cls": False,             # it turned short cells upside down: "g/dL" became "7p/6"
        "EngineConfig.onnxruntime.intra_op_num_threads": threads,
    })

    def quad(points) -> list[tuple[float, float]]:
        return [(float(x), float(y)) for x, y in points]

    def read(image: Image.Image) -> list[OcrPiece]:
        result = engine(np.asarray(image.convert("RGB"))[:, :, ::-1], return_word_box=True)
        if result.txts is None:
            return []
        return [OcrPiece(float(score), quad(box),
                         [OcrWord(text, float(s), quad(points)) for text, s, points in words if points is not None])
                for score, box, words in zip(result.scores, result.boxes, result.word_results, strict=True)]

    return read
