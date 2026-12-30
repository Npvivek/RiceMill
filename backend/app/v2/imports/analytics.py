"""Pure Decimal summary rollups for committed import versions."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, cast

from app.v2.imports.classification import classify_cash_flow_scope
from app.v2.imports.models import CategorySummaryItem, Direction, PeriodTrendItem, ScopeTotals


@dataclass
class _TrendAcc:
    income: Decimal = Decimal("0.00")
    expense: Decimal = Decimal("0.00")
    count: int = 0
    op_income: Decimal = Decimal("0.00")
    op_expense: Decimal = Decimal("0.00")


@dataclass
class _CategoryAcc:
    total: Decimal = Decimal("0.00")
    count: int = 0
    op_total: Decimal = Decimal("0.00")
    op_count: int = 0


@dataclass(frozen=True)
class SummaryRollup:
    operating_totals: ScopeTotals
    non_operating_totals: ScopeTotals
    yearly_trends: tuple[PeriodTrendItem, ...]
    monthly_trends: tuple[PeriodTrendItem, ...]
    category_breakdown: tuple[CategorySummaryItem, ...]
    date_outlier_years: tuple[int, ...]
    date_outlier_count: int


def compute_summary_rollup(rows: Sequence[Mapping[Any, Any]]) -> SummaryRollup:
    """Aggregate scope totals, yearly/monthly trends, category breakdown, and year outliers in exact Decimal."""
    op_inc = op_exp = non_inc = non_exp = Decimal("0.00")
    op_cnt = non_cnt = 0
    year_acc: dict[str, _TrendAcc] = {}
    month_acc: dict[str, _TrendAcc] = {}
    cat_acc: dict[tuple[Direction, str], _CategoryAcc] = {}
    years: list[int] = []
    for mrow in rows:
        amt = Decimal(mrow["amount"])
        row_scope = classify_cash_flow_scope(mrow["description"])
        row_dir = cast(Direction, mrow["direction"])
        is_inc = row_dir == "income"
        yr = int(mrow["transaction_date"].year)
        years.append(yr)
        yk = f"{yr:04d}"
        mk = f"{yr:04d}-{mrow['transaction_date'].month:02d}"
        yb = year_acc.setdefault(yk, _TrendAcc())
        mb = month_acc.setdefault(mk, _TrendAcc())
        yb.count += 1
        mb.count += 1
        ckey = (row_dir, str(mrow["category"]))
        cb = cat_acc.setdefault(ckey, _CategoryAcc())
        cb.total += amt
        cb.count += 1
        if is_inc:
            yb.income += amt
            mb.income += amt
        else:
            yb.expense += amt
            mb.expense += amt
        if row_scope == "operating":
            op_cnt += 1
            cb.op_total += amt
            cb.op_count += 1
            if is_inc:
                op_inc += amt
                yb.op_income += amt
                mb.op_income += amt
            else:
                op_exp += amt
                yb.op_expense += amt
                mb.op_expense += amt
        else:
            non_cnt += 1
            if is_inc:
                non_inc += amt
            else:
                non_exp += amt

    date_outlier_years: tuple[int, ...] = ()
    date_outlier_count = 0
    if len(years) >= 5:
        sorted_years = sorted(years)
        median_year = sorted_years[len(sorted_years) // 2]
        outliers = [y for y in years if abs(y - median_year) >= 5]
        date_outlier_years = tuple(sorted(set(outliers)))
        date_outlier_count = len(outliers)

    yearly_trends = tuple(
        PeriodTrendItem(
            period=k, income=v.income, expense=v.expense, net=v.income - v.expense,
            transaction_count=v.count, operating_income=v.op_income,
            operating_expense=v.op_expense, operating_net=v.op_income - v.op_expense,
        )
        for k, v in sorted(year_acc.items())
    )
    monthly_trends = tuple(
        PeriodTrendItem(
            period=k, income=v.income, expense=v.expense, net=v.income - v.expense,
            transaction_count=v.count, operating_income=v.op_income,
            operating_expense=v.op_expense, operating_net=v.op_income - v.op_expense,
        )
        for k, v in sorted(month_acc.items())[-36:]
    )
    income_cats = sorted(
        ((k[1], cast(Direction, "income"), v) for k, v in cat_acc.items() if k[0] == "income"),
        key=lambda item: (-item[2].total, item[0]),
    )[:50]
    expense_cats = sorted(
        ((k[1], cast(Direction, "expense"), v) for k, v in cat_acc.items() if k[0] == "expense"),
        key=lambda item: (-item[2].total, item[0]),
    )[:50]
    category_breakdown = tuple(
        CategorySummaryItem(
            category=name, direction=dir_key, total=acc.total,
            transaction_count=acc.count, operating_total=acc.op_total,
            operating_count=acc.op_count,
        )
        for name, dir_key, acc in (*income_cats, *expense_cats)
    )
    return SummaryRollup(
        operating_totals=ScopeTotals(op_inc, op_exp, op_inc - op_exp, op_cnt),
        non_operating_totals=ScopeTotals(non_inc, non_exp, non_inc - non_exp, non_cnt),
        yearly_trends=yearly_trends,
        monthly_trends=monthly_trends,
        category_breakdown=category_breakdown,
        date_outlier_years=date_outlier_years,
        date_outlier_count=date_outlier_count,
    )
