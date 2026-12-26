import lab_reader


def test_formats_and_prompt_are_installed():
    assert lab_reader.load_schema()["type"] == "object"
    assert lab_reader.load_schema(lab_reader.REVIEW_SCHEMA)["type"] == "object"
    assert lab_reader.review_prompt().strip()
