"""Read the results printed in a native PDF laboratory report, and say which rows need a check."""

from .contract import OUTPUT_SCHEMA, REVIEW_SCHEMA, load_schema, review_prompt
from .geo import READER_ID, READER_VERSION, GeoDocument, GeoLine, GeoWord, read_pdf
from .hybrid.pipeline import run_document

VERSION = "0.2.0"

__all__ = ["OUTPUT_SCHEMA", "READER_ID", "READER_VERSION", "REVIEW_SCHEMA", "VERSION", "GeoDocument", "GeoLine",
           "GeoWord", "load_schema", "read_pdf", "review_prompt", "run_document"]
