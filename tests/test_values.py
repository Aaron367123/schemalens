import pytest

from schemalens import values as V


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, None),
        (42, V.INT),
        ("42", V.INT),
        ("-7", V.INT),
        ("01581", V.TEXT),  # zero-padded code, not a number
        ("3.14", V.FLOAT),
        ("1e5", V.FLOAT),
        (2.5, V.FLOAT),
        ("true", V.BOOL),
        ("N", V.BOOL),
        ("2024-02-29", V.DATE),
        ("2023-02-29", V.TEXT),  # not a real date
        ("2009-01-01 00:00:00", V.DATETIME),
        ("2024-05-01T10:30:00Z", V.DATETIME),
        ("03/15/2024", V.DATE),
        ("15/03/2024", V.DATE),
        ("05-Mar-2021", V.DATE),
        ("550e8400-e29b-41d4-a716-446655440000", V.UUID),
        ("someone@example.com", V.EMAIL),
        ("stanisław.wójcik@wp.pl", V.EMAIL),
        ("hello world", V.TEXT),
        (b"\x00\x01", V.BLOB),
    ],
)
def test_classify(raw, expected):
    assert V.classify(raw) == expected


def test_date_format_labels_and_validation():
    assert V.date_format("2024-01-31") == "YYYY-MM-DD"
    assert V.date_format("01/31/2024") == "MM/DD/YYYY"
    assert V.date_format("31/01/2024") == "DD/MM/YYYY"
    assert V.date_format("13/13/2024") is None
    assert V.date_format("Mar 5, 2021") == "Mon DD, YYYY"
    assert V.date_format("hello") is None


def test_resolve_type_rules():
    assert V.resolve_type({V.INT: 10}) == (V.INT, 1.0)
    assert V.resolve_type({V.INT: 5, V.FLOAT: 5})[0] == V.FLOAT
    assert V.resolve_type({V.DATE: 3, V.DATETIME: 7})[0] == V.DATETIME
    t, share = V.resolve_type({V.INT: 95, V.TEXT: 5})
    assert t == V.INT and share == pytest.approx(0.95)
    assert V.resolve_type({V.INT: 60, V.TEXT: 40})[0] == V.TEXT
    assert V.resolve_type({})[0] == V.EMPTY


def test_canonical_makes_sqlite_and_csv_values_comparable():
    assert V.canonical(5, V.INT) == V.canonical("5", V.INT) == V.canonical(5.0, V.INT) == 5
    assert V.canonical("01581", V.TEXT) == "01581"
    assert V.canonical(None, V.INT) is None
    assert V.canonical(2.5, V.FLOAT) == 2.5


def test_shape_compresses_runs():
    assert V.shape("T2N 1N4") == "A9A 9A9"
    assert V.shape("2009-01-01") == "9{4}-99-99"
    assert V.shape("x" * 100) == "<long text>"
