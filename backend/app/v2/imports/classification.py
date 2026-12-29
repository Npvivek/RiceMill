"""Deterministic operating vs. non-operating cash-flow classification."""

from __future__ import annotations

import re
from typing import Literal

CashFlowScope = Literal["all", "operating", "non_operating"]
RowCashFlowScope = Literal["operating", "non_operating"]

# Objective capital/financing/transfer terms only; never mutates stored descriptions.
NON_OPERATING_PATTERN = re.compile(
    r"\b(?:bg|bank\s+guarantee|loan|gold\s+loan|emi|transfer(?:red)?|bank\s+transfer|"
    r"fixed\s+deposit|deposit|fd|rd|chitti|chit|axis\s+bank|sbi|hdfc|icici)\b",
    re.IGNORECASE,
)


def classify_cash_flow_scope(description: str) -> RowCashFlowScope:
    """Tag BG, loan, EMI, deposit, chit, and bank-transfer rows as non-operating."""
    return "non_operating" if NON_OPERATING_PATTERN.search(description or "") else "operating"


def matches_cash_flow_scope(description: str, scope: CashFlowScope) -> bool:
    if scope == "all":
        return True
    return classify_cash_flow_scope(description) == scope
