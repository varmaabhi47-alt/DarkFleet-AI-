from darkfleet.sanctions.australia_xlsx import normalize_rows


HEADERS = [
    "Reference", "Type", "Name of Individual or Entity", "IMO Number",
    "Maritime Restriction", "Listing Information", "Committees",
    "Control Date", "Instrument of Designation", "Targeted Financial Sanction",
]


def row(reference, kind, name, imo, maritime):
    return [reference, kind, name, imo, maritime, "Listed under framework",
            "UNSC", "2026-11-27", "Instrument 2026", "TRUE"]


def test_only_explicit_maritime_vessel_designations_are_emitted():
    rows = [
        HEADERS,
        row("1000", "Vessel", "EXAMPLE SHIP", "1234567", "TRUE"),
        row("1001", "Vessel", "NOT DESIGNATED", "1234568", "FALSE"),
        row("1002", "Entity", "COMPANY", "", "TRUE"),
        row("1003", "Person", "PERSON", "", "TRUE"),
    ]
    records = normalize_rows(rows, retrieved_at="2026-12-15T00:00:00+00:00")
    assert len(records) == 1
    record = records[0]
    assert record["jurisdiction"] == "AU"
    assert record["subject"]["name"] == "EXAMPLE SHIP"
    assert record["subject"]["authority_subject_type"] == "Vessel"
    assert record["subject"]["imo"] == "1234567"
    assert record["designation"]["maritime_restriction"] == "TRUE"
    assert record["designation"]["instrument_of_designation"] == "Instrument 2026"
    assert record["raw_source_record"]["Reference"] == "1000"


def test_invalid_imo_is_not_used_as_identity():
    records = normalize_rows([HEADERS, row("1000", "Vessel", "SHIP", "123", "TRUE")])
    assert records[0]["subject"]["imo"] is None


def test_unrecognized_workbook_schema_fails_closed():
    try:
        normalize_rows([["Name", "Type"], ["Ship", "Vessel"]])
    except ValueError as exc:
        assert "schema" in str(exc)
    else:
        raise AssertionError("Unknown workbook schema must not be accepted")
