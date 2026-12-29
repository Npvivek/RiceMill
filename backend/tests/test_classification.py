"""Unit tests for deterministic operating vs. non-operating cash-flow rules."""

import pytest

from app.v2.imports.classification import classify_cash_flow_scope, matches_cash_flow_scope


@pytest.mark.parametrize("description", [
    "BG renewal charges",
    "Bank Guarantee margin",
    "Gold Loan interest",
    "Loan repayment",
    "Tractor EMI",
    "Fund transfer to account",
    "Transferred to mill ac",
    "Bank transfer",
    "Fixed Deposit opening",
    "FD interest",
    "RD installment",
    "Deposit cash",
    "Chitti payment",
    "Monthly chit",
    "SBI cash deposit",
    "Axis Bank charges",
    "HDFC payment",
    "ICICI transfer",
])
def test_non_operating_keywords_tagged(description: str) -> None:
    assert classify_cash_flow_scope(description) == "non_operating"
    assert matches_cash_flow_scope(description, "all") is True
    assert matches_cash_flow_scope(description, "non_operating") is True
    assert matches_cash_flow_scope(description, "operating") is False


@pytest.mark.parametrize("description", [
    "Rice bran sale",
    "Weighbridge charges",
    "Diesel for generator",
    "Hamali loading wages",
    "Paddy purchase",
    "Subgoal target bonus",
    "Ford spare parts",
    "Cardboard boxes",
    "Empty",
    "",
])
def test_operating_descriptions_and_word_boundaries_stay_operating(description: str) -> None:
    assert classify_cash_flow_scope(description) == "operating"
    assert matches_cash_flow_scope(description, "all") is True
    assert matches_cash_flow_scope(description, "operating") is True
    assert matches_cash_flow_scope(description, "non_operating") is False
