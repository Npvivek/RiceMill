"""Small synthetic workbooks exercise deterministic import boundaries."""

from io import BytesIO

import pytest
from openpyxl import Workbook

from app.v2.imports.models import ParseError
from app.v2.imports.parser import parse_workbook


def workbook_bytes(sheet_name: str, rows: list[list[object]]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.title = sheet_name
    for row in rows:
        sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def multi_sheet_workbook_bytes(sheets: list[tuple[str, list[list[object]]]]) -> bytes:
    workbook = Workbook()
    for index, (name, rows) in enumerate(sheets):
        sheet = workbook.active if index == 0 else workbook.create_sheet()
        assert sheet is not None
        sheet.title = name
        for row in rows:
            sheet.append(row)
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    return output.getvalue()


def test_refund_reverses_expense_direction_without_float_money() -> None:
    data = workbook_bytes("Expenses", [
        ["Date", "Description", "Amount"],
        ["01/09/2026", "Diesel", "1,200.50"],
        ["02/09/2026", "Diesel refund", "(200.25)"],
    ])
    parsed = parse_workbook(data)
    assert [(row.direction, str(row.amount)) for row in parsed.rows] == [
        ("expense", "1200.50"), ("income", "200.25"),
    ]
    assert str(parsed.expense_total) == "1200.50"
    assert str(parsed.income_total) == "200.25"


def test_literal_formula_is_evaluated_and_unsafe_or_missing_formula_excluded() -> None:
    data = workbook_bytes("Income", [
        ["Date", "Description", "Amount"],
        ["01/09/2026", "Rice sale", "=100+25"],
        ["02/09/2026", "Bran sale", "=A1*2"],
        ["03/09/2026", "Bad div", "=10/0"],
        ["04/09/2026", "Unsafe", '=HYPERLINK("https://example.com")'],
        ["05/09/2026", "Literal", "25.00"],
    ])
    parsed = parse_workbook(data)
    assert [(row.row_number, str(row.amount), row.value_source) for row in parsed.rows] == [
        (2, "125.00", "formula_evaluated"),
        (6, "25.00", "literal"),
    ]
    assert [(row.row_number, row.reason) for row in parsed.excluded_rows
            if row.reason == "formula_value"] == [
        (3, "formula_value"), (4, "formula_value"), (5, "formula_value"),
    ]


def test_summary_expense_ledger_parses_and_breakdown_and_reconciliation_stay_excluded() -> None:
    data = multi_sheet_workbook_bytes([
        ("Summary", [
            ["Sl.no", "date", "description", "rate", "NO. OF BAGS", "amount", "REMARKS"],
            [1, "01.12.2025", "diesel paid", None, None, 1200, None],
            [2, "02.12.2025", "repair charges", None, None, "=50*16", None],
        ]),
        ("breakup of paddy", [
            ["Date", "descn", "amount", "Party"],
            ["01.12.2025", "vuka", 1200, "ravi"],
        ]),
        ("raja paddy", [
            ["date", "paddy supplier", "amount", "advance", "total paid", "balance as on 10.03.2025"],
            ["01.12.2025", "supplier", 5000, 1000, 1000, 4000],
        ]),
        ("ack transport", [
            ["Date", "godwon name", "amount", "advance", "balance"],
            ["02.12.2025", "gudivada", 10150, None, None],
        ]),
    ])
    parsed = parse_workbook(data)
    assert [(row.sheet_name, row.direction, str(row.amount), row.value_source) for row in parsed.rows] == [
        ("Summary", "expense", "1200.00", "literal"),
        ("Summary", "expense", "800.00", "formula_evaluated"),
        ("ack transport", "expense", "10150.00", "literal"),
    ]
    assert [row.reason for row in parsed.excluded_rows if row.sheet_name == "breakup of paddy"] == [
        "breakdown_reference_sheet", "breakdown_reference_sheet",
    ]
    assert [row.reason for row in parsed.excluded_rows if row.sheet_name == "raja paddy"] == [
        "reconciliation_sheet", "reconciliation_sheet",
    ]


def test_telugu_and_english_descriptions_survive_unchanged() -> None:
    description = "రైతు Ramesh paddy కొనుగోలు"
    parsed = parse_workbook(workbook_bytes("Expenses", [
        ["Date", "Description", "Amount"],
        ["01/09/2026", description, "123.45"],
    ]))
    assert parsed.rows[0].description == description
    assert parsed.rows[0].raw_cells["B"] == description


def test_duplicate_total_rows_are_excluded_not_double_counted() -> None:
    parsed = parse_workbook(workbook_bytes("Income", [
        ["Date", "Description", "Amount"],
        ["01/09/2026", "Rice sale", "10.00"],
        [None, "Total", "10.00"],
        [None, "Grand Total", "10.00"],
    ]))
    assert len(parsed.rows) == 1
    assert str(parsed.income_total) == "10.00"
    assert [row.reason for row in parsed.excluded_rows].count("total_or_balance") == 2


def test_total_word_inside_a_real_description_is_not_silently_excluded() -> None:
    parsed = parse_workbook(workbook_bytes("Expenses", [
        ["Date", "Description", "Amount"],
        ["01/09/2026", "Total vehicle maintenance", "10.00"],
    ]))
    assert len(parsed.rows) == 1


def test_bad_transaction_rows_are_excluded_with_source_values_and_reasons() -> None:
    parsed = parse_workbook(workbook_bytes("Income", [
        ["Date", "Description", "Amount"],
        ["01/09/2026", "Good sale", "10.00"],
        ["31/02/2026", "Rice sale", "10.00"],
        ["02/09/2026", "Transport advance", None],
        [None, "Rice sale", "12.00"],
        ["03/09/2026", None, "13.00"],
        ["31/02/2026", "Rice sale", "1,2,3"],
        ["04/09/2026", "Rice sale", "1.234"],
        ["05/09/2026", "Rice sale", "14.00"],
    ]))
    assert [(row.row_number, str(row.amount)) for row in parsed.rows] == [(2, "10.00"), (9, "14.00")]
    assert [(row.row_number, row.reason) for row in parsed.excluded_rows] == [
        (1, "header_or_prelude"), (3, "invalid_date"), (4, "missing_amount"),
        (5, "invalid_date"), (6, "missing_description"), (7, "invalid_transaction"),
        (8, "amount_precision"),
    ]
    assert parsed.excluded_rows[2].raw_cells == {"A": "02/09/2026", "B": "Transport advance"}
    assert parsed.excluded_rows[5].raw_cells["C"] == "1,2,3"
    assert str(parsed.income_total) == "24.00"


def test_split_debit_credit_parses_per_row_and_excludes_both_filled() -> None:
    rows = [
        ["Date", "Description", "Debit", "Credit"],
        ["01/09/2026", "Paddy", "50.00", None],
        ["02/09/2026", "Rice sale", None, "75.00"],
    ]
    rows.append(["03/09/2026", "Unclear", "1.00", "2.00"])
    parsed = parse_workbook(workbook_bytes("Ledger", rows))
    assert [row.direction for row in parsed.rows] == ["expense", "income"]
    assert parsed.excluded_rows[-1].reason == "ambiguous_direction"
    assert parsed.excluded_rows[-1].raw_cells["D"] == "2.00"


def test_no_valid_transactions_still_rejects_workbook() -> None:
    with pytest.raises(ParseError) as error:
        parse_workbook(workbook_bytes("Income", [
            ["Date", "Description", "Amount"], ["31/02/2026", "Rice sale", "10.00"],
        ]))
    assert error.value.code == "no_transactions"


def test_overlapping_workbooks_are_independent_parser_inputs() -> None:
    first = workbook_bytes("Income", [
        ["Date", "Description", "Amount"], ["01/09/2026", "Rice sale", "10.00"],
    ])
    second = workbook_bytes("Income", [
        ["Date", "Description", "Amount"], ["01/09/2026", "Rice sale", "10.00"],
        ["02/09/2026", "Bran sale", "5.00"],
    ])
    assert len(parse_workbook(first).rows) == 1
    assert len(parse_workbook(second).rows) == 2


@pytest.mark.parametrize(("bad_rows", "expected_reason", "expected_number", "expected_column", "expected_cell"), [
    ([
        ["Paddy register"],
        ["Date", "Description", "Amount", "Amt"],
        ["01/09/2026", "Paddy", "10.00", "10.00"],
    ], "ambiguous_columns", 2, "C", "Amount"),
    ([
        ["Paddy register"],
        ["01/09/2026", "Paddy", "10.00"],
    ], "missing_header", 1, "A", "Paddy register"),
])
def test_malformed_sheet_is_excluded_once_and_valid_sheet_still_imports(
    bad_rows: list[list[object]], expected_reason: str, expected_number: int,
    expected_column: str, expected_cell: str,
) -> None:
    data = multi_sheet_workbook_bytes([
        ("raja paddy", bad_rows),
        ("Expenses", [
            ["Date", "Description", "Amount"],
            ["02/09/2026", "Diesel", "25.00"],
        ]),
    ])
    parsed = parse_workbook(data)
    assert [(row.sheet_name, row.row_number, str(row.amount)) for row in parsed.rows] == [
        ("Expenses", 2, "25.00"),
    ]
    skipped_sheet = [row for row in parsed.excluded_rows if row.sheet_name == "raja paddy"]
    assert len(skipped_sheet) == 1
    assert skipped_sheet[0].row_number == expected_number
    assert skipped_sheet[0].raw_cells[expected_column] == expected_cell
    assert skipped_sheet[0].reason.startswith(f"{expected_reason}: raja paddy:")


def test_only_ambiguous_sheet_rejects_empty_workbook() -> None:
    data = workbook_bytes("Income", [
        ["Date", "Description", "Amount", "Value"],
        ["01/09/2026", "Rice sale", "10.00", "10.00"],
    ])
    with pytest.raises(ParseError) as error:
        parse_workbook(data)
    assert error.value.code == "no_transactions"
