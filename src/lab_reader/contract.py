"""Formats shared by the reader, its reviewer model and the programs that use them."""

from __future__ import annotations

import json
from importlib import resources

import jsonschema

OUTPUT_SCHEMA = "extraction-1"
REVIEW_SCHEMA = "d-delta-1"
REVIEW_PROMPT = "refine-v2"


def load_schema(name: str = OUTPUT_SCHEMA) -> dict:
    return json.loads(resources.files("lab_reader").joinpath(f"{name}.schema.json").read_text(encoding="utf-8"))


def schema_errors(output: object, schema: dict) -> list[str]:
    validator = jsonschema.Draft202012Validator(schema)
    return [error.message for error in validator.iter_errors(output)][:20]


def review_prompt() -> str:
    return resources.files("lab_reader").joinpath(f"{REVIEW_PROMPT}.md").read_text(encoding="utf-8")
