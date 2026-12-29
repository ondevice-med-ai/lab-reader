"""Read the results printed in a PDF laboratory report, and say which rows need a check."""

from .contract import OUTPUT_SCHEMA, REVIEW_SCHEMA, load_schema, review_prompt
from .geo import READER_ID, READER_VERSION, GeoDocument, GeoLine, GeoWord, read_pdf
from .geo.scan import Ocr, OcrPiece, OcrWord
from .hybrid.pipeline import run_document
from .ocr import create_ocr, ocr_available, ocr_name

VERSION = "0.4.0"

__all__ = ["OUTPUT_SCHEMA", "READER_ID", "READER_VERSION", "REVIEW_SCHEMA", "VERSION", "GeoDocument", "GeoLine",
           "GeoWord", "Ocr", "OcrPiece", "OcrWord", "create_ocr", "load_schema", "ocr_available", "ocr_name", "read_pdf", "review_prompt", "run_document"]
