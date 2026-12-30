"""Bounded, deterministic .xlsx-to-ledger parser. No I/O outside supplied bytes."""

from __future__ import annotations

import ast
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook  # type: ignore[import-untyped]
from openpyxl.utils import get_column_letter  # type: ignore[import-untyped]
from openpyxl.utils.exceptions import InvalidFileException  # type: ignore[import-untyped]

from app.v2.imports.models import (
    Direction, ExcludedRow, ParseError, ParsedRow, ParsedWorkbook, RawCell, ValueSource,
)

MAX_COMPRESSED_BYTES = 10_485_760
MAX_EXPANDED_BYTES = 104_857_600
MAX_SHEETS = 50
MAX_POPULATED_ROWS = 100_000
MAX_SCANNED_ROWS = 200_000
MONEY_UNIT = Decimal("0.01")

HEADER_WORDS = (
    "date", "description", "descn", "particulars", "details", "narration", "amount", "amt",
    "value", "rate", "qty", "quantity", "weight", "bags", "party", "supplier", "customer",
    "advance", "paid", "balance", "debit", "credit", "revenue", "expense", "remarks",
)
DESCRIPTION_HEADERS = (
    "description", "descn", "particulars", "details", "narration", "item", "product",
    "purpose", "party", "supplier", "customer", "name",
)
DESCRIPTION_TIERS: tuple[tuple[str, ...], ...] = (
    ("description", "descn", "particulars", "details", "narration"),
    ("item", "product", "purpose"),
    ("party", "supplier", "customer", "name"),
)
AMOUNT_HEADERS = ("amount", "amt", "total amount", "value", "revenue", "expense", "total paid", "paid", "advance")
AMOUNT_TIERS: tuple[tuple[str, ...], ...] = (
    ("amount", "amt", "total amount", "value", "revenue", "expense"),
    ("total paid", "paid", "advance"),
)
REFERENCE_SHEET_PATTERN = re.compile(r"\b(?:pending|debts?|dues?|balance|stock)\b")
BREAKDOWN_SHEET_PATTERN = re.compile(r"\b(?:breakup|mixed|reconciliation)\b")
MAX_FORMULA_LEN = 200
MAX_FORMULA_NODES = 40
CACHE_FLOAT_EPSILON = Decimal("0.000001")
TOTAL_LABELS = {"total", "subtotal", "sub total", "grand total", "closing balance", "opening balance"}
MONEY_PATTERN = re.compile(r"^-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$")


def _normalize(value: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _empty(value: object) -> bool:
    return value is None or isinstance(value, str) and not value.strip()


def _raw_cells(values: tuple[object, ...]) -> dict[str, RawCell]:
    raw: dict[str, RawCell] = {}
    for index, value in enumerate(values, start=1):
        if _empty(value):
            continue
        if isinstance(value, (date, datetime)):
            safe_value: RawCell = value.isoformat()
        elif isinstance(value, float):
            safe_value = str(value)
        elif isinstance(value, (str, int, bool)):
            safe_value = value
        else:
            safe_value = str(value)
        raw[get_column_letter(index)] = safe_value
    return raw


def _check_archive(content: bytes) -> None:
    if not content or len(content) > MAX_COMPRESSED_BYTES:
        raise ParseError("file_size", "The workbook must be between 1 byte and 10 MB.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "xl/workbook.xml" not in names:
                raise ParseError("unsupported_file", "Upload a valid .xlsx workbook.")
            if any(name.lower().endswith("vbaproject.bin") for name in names):
                raise ParseError("unsupported_file", "Macro-enabled workbooks are not supported.")
            expanded_size = 0
            for member in archive.infolist():
                if member.flag_bits & 1:
                    raise ParseError("encrypted_file", "Encrypted workbooks are not supported.")
                expanded_size += member.file_size
                if expanded_size > MAX_EXPANDED_BYTES:
                    raise ParseError("expanded_size", "The workbook expands beyond the 100 MB safety limit.")
    except BadZipFile as error:
        raise ParseError("unsupported_file", "Upload a valid .xlsx workbook.") from error


def _header_index(rows: list[tuple[int, tuple[object, ...]]]) -> int | None:
    best_index = None
    best_score = 0
    for index, (_number, row) in enumerate(rows[:30]):
        values = [value for value in row if not _empty(value)]
        if len(values) < 2:
            continue
        matches = sum(any(word == _normalize(value) or word in _normalize(value) for word in HEADER_WORDS)
                      for value in values)
        score = matches * 10 + min(len(values), 8)
        if matches >= 2 and score > best_score:
            best_index = index
            best_score = score
    return best_index


def _eval_ast(node: ast.AST, counter: list[int]) -> Decimal:
    counter[0] += 1
    if counter[0] > MAX_FORMULA_NODES:
        raise ValueError("Formula too complex")
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, counter)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        value = Decimal(str(node.value))
        if not value.is_finite():
            raise ValueError("Non-finite literal")
        return value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = _eval_ast(node.operand, counter)
        return operand if isinstance(node.op, ast.UAdd) else -operand
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        left = _eval_ast(node.left, counter)
        right = _eval_ast(node.right, counter)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if right == 0:
            raise ValueError("Division by zero")
        return left / right
    raise ValueError("Unsupported formula syntax")


def safe_eval_arithmetic(formula: object) -> Decimal | None:
    """Safely evaluate literal arithmetic formulas like '=50*16' in exact Decimal."""
    if not isinstance(formula, str):
        return None
    text = formula.strip()
    if not text.startswith("=") or len(text) > MAX_FORMULA_LEN:
        return None
    body = text[1:].strip()
    if not body or not re.fullmatch(r"[\d\s+\-*/().]+", body):
        return None
    try:
        tree = ast.parse(body, mode="eval")
        value = _eval_ast(tree, [0])
        if not value.is_finite():
            return None
        rounded = value.quantize(MONEY_UNIT)
        return rounded if value == rounded else None
    except (SyntaxError, ValueError, InvalidOperation, ZeroDivisionError, OverflowError):
        return None


def classify_transaction_formula(raw_cells: dict[str, RawCell], amount: Decimal) -> ValueSource:
    """Derive formula provenance from preserved raw_cells without mutating stored JSON."""
    has_formula = False
    for value in raw_cells.values():
        if isinstance(value, str) and value.strip().startswith("="):
            has_formula = True
            evaluated = safe_eval_arithmetic(value)
            if evaluated is not None and abs(evaluated) == amount:
                return "formula_evaluated"
    return "formula_cached" if has_formula else "literal"


def _cached_formula_amount(cached_value: object) -> Decimal | None:
    """Accept only finite numeric cached values within binary-float epsilon of 2 decimals."""
    if cached_value is None or isinstance(cached_value, bool) or not isinstance(cached_value, (int, float, Decimal)):
        return None
    try:
        amount = Decimal(str(cached_value))
        if not amount.is_finite():
            return None
        rounded = amount.quantize(MONEY_UNIT)
    except (InvalidOperation, ValueError):
        return None
    if isinstance(cached_value, float):
        return rounded if abs(amount - rounded) <= CACHE_FLOAT_EPSILON else None
    return rounded if amount == rounded else None


def _is_reconciliation_sheet(headers: tuple[object, ...]) -> bool:
    normalized = [_normalize(value) for value in headers if not _empty(value)]
    has_balance = any("balance" in header for header in normalized)
    has_total_paid = any("total paid" in header for header in normalized)
    return has_balance and has_total_paid


def _column(headers: tuple[object, ...], candidates: tuple[str, ...] | tuple[tuple[str, ...], ...],
            sheet: str) -> int | None:
    normalized = [_normalize(value) for value in headers]
    tiers: tuple[tuple[str, ...], ...] = (
        candidates if candidates and isinstance(candidates[0], tuple)
        else (candidates,)  # type: ignore[assignment]
    )
    label = ", ".join(tiers[0][:2])
    for tier in tiers:
        exact = [index for index, value in enumerate(normalized) if value and value in tier]
        matches = exact or [index for index, value in enumerate(normalized)
                            if value and any(candidate in value for candidate in tier)]
        if len(matches) > 1:
            raise ParseError("ambiguous_columns", f"{sheet}: multiple columns match {label}.")
        if len(matches) == 1:
            return matches[0]
    return None


def _date(value: object) -> date | None:
    parsed: date | None = None
    if isinstance(value, datetime):
        parsed = value.date()
    elif isinstance(value, date):
        parsed = value
    elif isinstance(value, str):
        text = value.strip()
        match = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", text)
        if match:
            year = int(match[3])
            if year < 100:
                year += 2000
            try:
                parsed = date(year, int(match[2]), int(match[1]))
            except ValueError:
                return None
        else:
            match = re.fullmatch(r"(\d{1,2})\.(\d{2})(\d{4})", text)
            if match:
                try:
                    parsed = date(int(match[3]), int(match[2]), int(match[1]))
                except ValueError:
                    return None
            else:
                match = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
                if match:
                    try:
                        parsed = date(int(match[1]), int(match[2]), int(match[3]))
                    except ValueError:
                        return None
    return parsed if parsed and 2000 <= parsed.year <= 2100 else None


def _amount(value: object, location: str) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        text = value.strip().replace("₹", "").replace("$", "").strip()
        if text.startswith("(") and text.endswith(")"):
            text = f"-{text[1:-1]}"
        if not MONEY_PATTERN.fullmatch(text):
            return None
        text = text.replace(",", "")
    elif isinstance(value, (int, float, Decimal)):
        text = str(value)
    else:
        return None
    try:
        amount = Decimal(text)
        rounded = amount.quantize(MONEY_UNIT)
    except (InvalidOperation, ValueError) as error:
        raise ParseError("invalid_amount", f"{location}: amount is not a finite currency value.") from error
    if not amount.is_finite() or amount != rounded:
        raise ParseError("amount_precision", f"{location}: amount needs at most two decimal places.")
    return rounded


def _sheet_kind(name: str, descriptions: list[str]) -> Direction | None:
    sheet = _normalize(name)
    if REFERENCE_SHEET_PATTERN.search(sheet) or BREAKDOWN_SHEET_PATTERN.search(sheet):
        return None
    if re.search(r"revenue|income|sales|receipts?", sheet):
        return "income"
    if re.search(r"expense|cost|purchase|advance|payment|paddy|transport", sheet):
        return "expense"
    sample = _normalize(" ".join(descriptions[:120]))
    expense_words = ("repair", "charges", "petrol", "diesel", "labour", "wages", "salary",
                     "advance", "purchase", "paid", "cost", "emi", "food", "tea", "transport",
                     "lorry", "auto", "bill", "rent", "oil", "grease", "motor", "bearing",
                     "electric", "current", "gunny", "loan", "interest", "maintenance", "freight")
    income_words = ("revenue", "sale", "sales", "receipt", "received", "weighbridge")
    expense_score = sum(word in sample for word in expense_words)
    income_score = sum(word in sample for word in income_words)
    if expense_score >= 2 and expense_score > income_score:
        return "expense"
    if income_score >= 2 and income_score > expense_score:
        return "income"
    return None


def _category(description: str, direction: Direction) -> str:
    text = _normalize(description)
    if direction == "income":
        for pattern, category in ((r"bran", "Rice bran"), (r"husk|vuka", "Rice husk"),
                                  (r"broken|nuka", "Broken rice"), (r"weigh", "Weighbridge"),
                                  (r"paddy", "Paddy sales")):
            if re.search(pattern, text):
                return category
        return "Other income"
    for pattern, category in ((r"paddy|farmer|supplier", "Paddy procurement"),
                              (r"transport|vehicle|driver|diesel|petrol|freight", "Transport & fuel"),
                              (r"labour|labor|wage|salary|worker", "Labour & wages"),
                              (r"repair|bearing|motor|maintenance|machine", "Repairs & maintenance"),
                              (r"officer|licen[cs]e|registration|gst|commission|bank|\bbg\b", "Compliance & bank"),
                              (r"electric|power|tea|food|bag|wire|gunny|office", "Mill operations"),
                              (r"advance|payment|paid", "Advances & payments")):
        if re.search(pattern, text):
            return category
    return "Other expenses"


def _row_value(row: tuple[object, ...], index: int | None) -> object:
    return row[index] if index is not None and index < len(row) else None


def _resolve_formula_amount(
    raw_formula: object, cached_value: object,
) -> tuple[Decimal | None, ValueSource | None]:
    evaluated = safe_eval_arithmetic(raw_formula)
    if evaluated is not None:
        return evaluated, "formula_evaluated"
    cached = _cached_formula_amount(cached_value)
    if cached is not None:
        return cached, "formula_cached"
    return None, None


def _parse_sheet(name: str, rows: list[tuple[int, tuple[object, ...], frozenset[int]]],
                 cached_values: dict[tuple[int, int], object] | None = None
                 ) -> tuple[list[ParsedRow], list[ExcludedRow]]:
    included: list[ParsedRow] = []
    excluded: list[ExcludedRow] = []
    normalized_name = _normalize(name)
    if BREAKDOWN_SHEET_PATTERN.search(normalized_name):
        return [], [ExcludedRow(name, number, _raw_cells(values), "breakdown_reference_sheet")
                    for number, values, _formulas in rows]
    if REFERENCE_SHEET_PATTERN.search(normalized_name):
        return [], [ExcludedRow(name, number, _raw_cells(values), "reference_or_summary_sheet")
                    for number, values, _formulas in rows]
    values_only = [(number, values) for number, values, _formulas in rows]
    header_index = _header_index(values_only)
    if header_index is None:
        if "summary" in normalized_name:
            return [], [ExcludedRow(name, number, _raw_cells(values), "reference_or_summary_sheet")
                        for number, values, _formulas in rows]
        raise ParseError("missing_header", f"{name}: no transaction header was detected.")

    headers = rows[header_index][1]
    if _is_reconciliation_sheet(headers):
        return [], [ExcludedRow(name, number, _raw_cells(values), "reconciliation_sheet")
                    for number, values, _formulas in rows]
    date_column = _column(headers, ("date", "transaction date", "entry date"), name)
    description_column = _column(headers, DESCRIPTION_TIERS, name)
    amount_column = _column(headers, AMOUNT_TIERS, name)
    debit_column = _column(headers, ("debit",), name)
    credit_column = _column(headers, ("credit",), name)
    if date_column is None or description_column is None:
        raise ParseError("missing_column", f"{name}: date and description columns are required.")
    if amount_column is not None and (debit_column is not None or credit_column is not None):
        raise ParseError("ambiguous_columns", f"{name}: amount and debit/credit columns conflict.")
    split_amounts = debit_column is not None and credit_column is not None
    if not split_amounts and amount_column is None:
        raise ParseError("missing_column", f"{name}: an amount or debit/credit pair is required.")
    if not split_amounts and (debit_column is not None or credit_column is not None):
        raise ParseError("ambiguous_columns", f"{name}: both debit and credit columns are required.")

    descriptions = [str(_row_value(values, description_column)) for _number, values, _formulas in rows[header_index + 1:]
                    if not _empty(_row_value(values, description_column))]
    sheet_direction = None if split_amounts else _sheet_kind(name, descriptions)
    if not split_amounts and sheet_direction is None:
        if "summary" in normalized_name:
            return [], [ExcludedRow(name, number, _raw_cells(values), "reference_or_summary_sheet")
                        for number, values, _formulas in rows]
        raise ParseError("ambiguous_direction", f"{name}: income or expense direction is unclear.")

    cache = cached_values or {}
    for number, values, formulas in rows:
        raw = _raw_cells(values)
        if number <= rows[header_index][0]:
            excluded.append(ExcludedRow(name, number, raw, "header_or_prelude"))
            continue
        location = f"{name} row {number}"
        description_value = _row_value(values, description_column)
        description = str(description_value) if description_value is not None else ""
        if any(_normalize(value) in TOTAL_LABELS for value in values[:20] if isinstance(value, str)):
            excluded.append(ExcludedRow(name, number, raw, "total_or_balance"))
            continue
        if date_column in formulas or description_column in formulas:
            excluded.append(ExcludedRow(name, number, raw, "formula_value"))
            continue

        date_value = _row_value(values, date_column)
        parsed_date = _date(date_value)
        value_source: ValueSource = "literal"
        direction: Direction = "income"
        try:
            if split_amounts:
                debit_value = _row_value(values, debit_column)
                credit_value = _row_value(values, credit_column)
                if debit_column in formulas:
                    debit, debit_source = _resolve_formula_amount(debit_value, cache.get((number, debit_column)))
                    if debit is None:
                        excluded.append(ExcludedRow(name, number, raw, "formula_value"))
                        continue
                else:
                    debit, debit_source = _amount(debit_value, location), "literal"
                if credit_column in formulas:
                    credit, credit_source = _resolve_formula_amount(credit_value, cache.get((number, credit_column)))
                    if credit is None:
                        excluded.append(ExcludedRow(name, number, raw, "formula_value"))
                        continue
                else:
                    credit, credit_source = _amount(credit_value, location), "literal"
                if debit is not None and credit is not None and debit != 0 and credit != 0:
                    excluded.append(ExcludedRow(name, number, raw, "ambiguous_direction"))
                    continue
                if debit is not None and debit != 0:
                    signed_amount, direction, value_source = debit, "expense", debit_source or "literal"
                elif credit is not None and credit != 0:
                    signed_amount, direction, value_source = credit, "income", credit_source or "literal"
                elif debit is not None:
                    signed_amount, direction, value_source = Decimal("0.00"), "expense", debit_source or "literal"
                elif credit is not None:
                    signed_amount, direction, value_source = Decimal("0.00"), "income", credit_source or "literal"
                else:
                    signed_amount, direction = None, "income"
            else:
                assert amount_column is not None
                amount_value = _row_value(values, amount_column)
                if amount_column in formulas:
                    resolved, resolved_source = _resolve_formula_amount(
                        amount_value, cache.get((number, amount_column)))
                    if resolved is None:
                        excluded.append(ExcludedRow(name, number, raw, "formula_value"))
                        continue
                    signed_amount, value_source = resolved, resolved_source or "literal"
                else:
                    signed_amount = _amount(amount_value, location)
                direction = sheet_direction or "expense"
        except ParseError as error:
            excluded.append(ExcludedRow(name, number, raw, error.code))
            continue

        if signed_amount is None and parsed_date is None:
            financial_values = (debit_value, credit_value) if split_amounts else (amount_value,)
            if not _empty(date_value) or any(not _empty(value) for value in financial_values):
                excluded.append(ExcludedRow(name, number, raw, "invalid_transaction"))
                continue
            excluded.append(ExcludedRow(name, number, raw, "non_transaction"))
            continue
        if signed_amount is None:
            excluded.append(ExcludedRow(name, number, raw, "missing_amount"))
            continue
        if parsed_date is None:
            excluded.append(ExcludedRow(name, number, raw, "invalid_date"))
            continue
        if not description.strip():
            excluded.append(ExcludedRow(name, number, raw, "missing_description"))
            continue
        if len(description) > 2000:
            excluded.append(ExcludedRow(name, number, raw, "description_length"))
            continue
        if signed_amount == 0:
            excluded.append(ExcludedRow(name, number, raw, "zero_amount"))
            continue
        if signed_amount < 0:
            direction = "income" if direction == "expense" else "expense"
        amount = abs(signed_amount)
        included.append(ParsedRow(name, number, raw, parsed_date, description,
                                  direction, amount, _category(description, direction), value_source))
    return included, excluded


def _load_cached_cells(content: bytes, targets: dict[str, set[tuple[int, int]]]
                       ) -> dict[str, dict[tuple[int, int], object]]:
    """Read Excel cached values only for sheets/coordinates containing formula cells."""
    if not targets:
        return {}
    cached_by_sheet: dict[str, dict[tuple[int, int], object]] = {}
    cached_wb = load_workbook(BytesIO(content), read_only=True, data_only=True, keep_links=False)
    try:
        for sheet_name, coords in targets.items():
            if sheet_name not in cached_wb.sheetnames or not coords:
                continue
            by_row: dict[int, set[int]] = {}
            for row_num, col_idx in coords:
                by_row.setdefault(row_num, set()).add(col_idx)
            sheet = cached_wb[sheet_name]
            found: dict[tuple[int, int], object] = {}
            max_needed = max(by_row)
            for row_num, values in enumerate(sheet.iter_rows(max_row=max_needed, values_only=True), start=1):
                cols = by_row.get(row_num)
                if not cols:
                    continue
                for col_idx in cols:
                    if col_idx < len(values):
                        found[(row_num, col_idx)] = values[col_idx]
            cached_by_sheet[sheet_name] = found
    finally:
        cached_wb.close()
    return cached_by_sheet


def parse_workbook(content: bytes) -> ParsedWorkbook:
    """Parse one .xlsx, retaining invalid rows for audit and rejecting unsafe workbooks."""
    _check_archive(content)
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
    except (BadZipFile, InvalidFileException, ValueError, KeyError, OSError) as error:
        raise ParseError("invalid_workbook", "The workbook could not be read as .xlsx.") from error
    try:
        if len(workbook.worksheets) > MAX_SHEETS:
            raise ParseError("sheet_count", "The workbook has more than 50 sheets.")
        sheet_batches: list[tuple[str, list[tuple[int, tuple[object, ...], frozenset[int]]]]] = []
        formula_targets: dict[str, set[tuple[int, int]]] = {}
        populated = 0
        for sheet in workbook.worksheets:
            rows: list[tuple[int, tuple[object, ...], frozenset[int]]] = []
            for number, cells in enumerate(sheet.iter_rows(), start=1):
                if number > MAX_SCANNED_ROWS:
                    raise ParseError("row_span", f"{sheet.title}: row span exceeds the safety limit.")
                values = tuple(cell.value for cell in cells)
                if all(_empty(value) for value in values):
                    continue
                populated += 1
                if populated > MAX_POPULATED_ROWS:
                    raise ParseError("row_count", "The workbook has more than 100,000 populated rows.")
                formulas = frozenset(index for index, cell in enumerate(cells) if cell.data_type == "f")
                if formulas:
                    formula_targets.setdefault(sheet.title, set()).update(
                        (number, index) for index in formulas)
                rows.append((number, values, formulas))
            if rows:
                sheet_batches.append((sheet.title, rows))
        cached_by_sheet = _load_cached_cells(content, formula_targets)
        included: list[ParsedRow] = []
        excluded: list[ExcludedRow] = []
        for sheet_name, rows in sheet_batches:
            try:
                parsed, skipped = _parse_sheet(sheet_name, rows, cached_by_sheet.get(sheet_name))
            except ParseError as error:
                header_index = _header_index([(number, values) for number, values, _ in rows])
                number, values, _ = rows[header_index if header_index is not None else 0]
                excluded.append(ExcludedRow(sheet_name, number, _raw_cells(values),
                                            f"{error.code}: {error.message}"))
                continue
            included.extend(parsed)
            excluded.extend(skipped)
        if not included:
            raise ParseError("no_transactions", "No unambiguous transactions were found in the workbook.")
        return ParsedWorkbook(tuple(included), tuple(excluded), populated)
    except ParseError:
        raise
    except (ValueError, TypeError, OSError) as error:
        raise ParseError("invalid_workbook", "The workbook contains unreadable worksheet data.") from error
    finally:
        workbook.close()
