from uuid import uuid4

from pydantic import ValidationError
from langgraph.checkpoint.memory import MemorySaver
import pytest

from app.v2.ai.chat_graph import ToolDispatcher, TransactionsArgs, run_turn
from app.v2.ai.conversations import scoped_chat_checkpointer
from app.v2.ai.openrouter import ModelReply, ModelToolCall, ProviderUnavailable
from app.v2.ai.tools import MAX_ROWS


class Reader:
    def load(self, user_id, version_id):
        from app.v2.ai.tools import DatasetSnapshot, LedgerRow
        from datetime import date
        from decimal import Decimal
        row = LedgerRow(uuid4(), uuid4(), date(2026, 9, 20), "pd 4 trck rpr", "expense",
                        Decimal("120.00"), "other", "Cash", 4)
        return DatasetSnapshot(version_id, uuid4(), (row,), 0, 0)


class ScriptedModel:
    def __init__(self, replies):
        self.replies = iter(replies)

    def complete(self, messages, tools, tool_choice):
        result = next(self.replies)
        if isinstance(result, Exception):
            raise result
        return result


def dispatcher():
    from app.v2.ai.tools import AnalysisTools
    user_id, version_id = uuid4(), uuid4()
    return ToolDispatcher(AnalysisTools(Reader(), user_id), version_id)


def test_anomaly_mode_forces_raw_row_read_then_validates_description() -> None:
    model = ScriptedModel([ModelReply('Review <cite ref="T1.items.0.description">pd 4 trck rpr</cite>.', ())])
    result = run_turn(mode="anomalies", history=[{"role": "user", "content": "Inspect descriptions"}],
                      dispatcher=dispatcher(), model=model)
    assert result.kind == "normal"
    assert result.segments[1].source_ref is not None


def test_anomaly_mode_seeds_quality_unusual_and_duplicates() -> None:
    seen_tools: list[str] = []

    class CapturingModel:
        def complete(self, messages, tools, tool_choice):
            import json
            for msg in messages:
                if msg.get("role") == "tool":
                    seen_tools.append(msg["tool_call_id"])
            payload = json.loads(next(m["content"] for m in messages if m.get("tool_call_id") == "seed-quality"))
            count = str(payload["result"]["transaction_count"])
            return ModelReply(f'Count: <cite ref="T2.transaction_count">{count}</cite>.', ())

    result = run_turn(mode="anomalies", history=[{"role": "user", "content": "Inspect"}],
                      dispatcher=dispatcher(), model=CapturingModel())
    assert result.kind == "normal"
    assert seen_tools == ["seed-transactions", "seed-quality", "seed-unusual", "seed-duplicates"]


def test_uncited_math_abstains_without_persisting_draft() -> None:
    model = ScriptedModel([
        ModelReply("", (ModelToolCall("a", "get_data_quality", {}),)),
        ModelReply("There are 999 rows.", ()),
        ModelReply("Still 999 rows.", ()),
    ])
    result = run_turn(mode="anomalies", history=[{"role": "user", "content": "Inspect"}],
                      dispatcher=dispatcher(), model=model)
    assert result.kind == "abstained"
    assert "999" not in result.content


def test_validation_retries_once_and_accepts_fixed_citation() -> None:
    model = ScriptedModel([
        ModelReply("", (ModelToolCall("a", "get_data_quality", {}),)),
        ModelReply("There is one row.", ()),
        ModelReply('Rows: <cite ref="T1.transaction_count">1</cite>.', ()),
    ])
    result = run_turn(mode="chat", history=[{"role": "user", "content": "How many?"}],
                      dispatcher=dispatcher(), model=model, checkpointer=MemorySaver(), thread_id=uuid4())
    assert result.kind == "normal"
    assert [part.text for part in result.segments if part.ref] == ["1"]


def test_provider_rate_limit_returns_explicit_fallback() -> None:
    result = run_turn(mode="anomalies", history=[{"role": "user", "content": "Inspect"}],
                      dispatcher=dispatcher(), model=ScriptedModel([ProviderUnavailable()]))
    assert result.kind == "fallback"
    assert "deterministic insights" in result.content


def test_chat_checkpoint_contains_only_bounded_history_and_phase() -> None:
    saver = MemorySaver()
    thread = uuid4()
    model = ScriptedModel([
        ModelReply("", (ModelToolCall("a", "get_data_quality", {}),)),
        ModelReply('Rows: <cite ref="T1.transaction_count">1</cite>.', ()),
    ])
    result = run_turn(mode="chat", history=[{"role": "user", "content": "How many rows?"}],
                      dispatcher=dispatcher(), model=model, checkpointer=saver, thread_id=thread)
    assert result.kind == "normal"
    checkpoint = saver.get({"configurable": {"thread_id": str(thread)}})
    assert checkpoint is not None
    persisted = checkpoint["channel_values"]
    assert set(persisted) <= {"history", "phase"}
    assert "evidence" not in str(persisted)


def test_checkpointer_rejects_privileged_database_role() -> None:
    with pytest.raises(ValueError):
        with scoped_chat_checkpointer("postgresql+psycopg://postgres@localhost/postgres", uuid4()):
            pytest.fail("Privileged role must not open a checkpoint connection")


def test_bounded_result_truncates_without_mutating_dict_during_iteration() -> None:
    from app.v2.ai.chat_graph import _bounded_result

    payload = {
        "candidates": [{"description": "x" * 200, "amount": "10.00"} for _ in range(40)],
        "limitation": "bounded",
    }
    bounded = _bounded_result(payload)
    assert bounded["prompt_truncated"] is True
    assert len(bounded["candidates"]) < 40


def test_cash_flow_totals_require_start_and_end_citations_and_inject_dataset_meta() -> None:
    prompts: list[str] = []

    class MatchingPeriodModel:
        def __init__(self) -> None:
            self.step = 0

        def complete(self, messages, tools, tool_choice):
            prompts.append(messages[0]["content"])
            self.step += 1
            if self.step == 1:
                return ModelReply("", (ModelToolCall("cf", "summarize_cash_flow",
                                                     {"start": "2026-09-01", "end": "2026-09-30"}),))
            if self.step == 2:
                return ModelReply('Expense ₹<cite ref="T1.expense">120.00</cite>.', ())
            return ModelReply(
                'Expense from <cite ref="T1.start">2026-09-01</cite> to '
                '<cite ref="T1.end">2026-09-30</cite> is ₹<cite ref="T1.expense">120.00</cite>.',
                (),
            )

    result = run_turn(
        mode="chat",
        history=[{"role": "user", "content": "Total?"}],
        dispatcher=dispatcher(),
        model=MatchingPeriodModel(),
        checkpointer=MemorySaver(),
        thread_id=uuid4(),
        dataset_meta={"earliest_date": "2026-09-20", "latest_date": "2026-09-20", "transaction_count": 1},
    )
    assert "2026-09-20 to 2026-09-20" in prompts[0]
    assert result.kind == "normal"
    assert [seg.ref for seg in result.segments if seg.ref] == ["T1.start", "T1.end", "T1.expense"]


def test_keyword_count_retries_after_quoted_keyword_and_cites_totals() -> None:
    class BranReader:
        def load(self, user_id, version_id):
            from app.v2.ai.tools import DatasetSnapshot, LedgerRow
            from datetime import date
            from decimal import Decimal
            rows = (
                LedgerRow(uuid4(), uuid4(), date(2025, 1, 10), "Rice bran sale", "income",
                          Decimal("200.00"), "Rice bran", "Revenue", 2),
                LedgerRow(uuid4(), uuid4(), date(2025, 1, 11), "Bran loading", "expense",
                          Decimal("50.00"), "Labour", "Summary", 3),
                LedgerRow(uuid4(), uuid4(), date(2025, 1, 12), "Diesel", "expense",
                          Decimal("80.00"), "Fuel", "Summary", 4),
            )
            return DatasetSnapshot(version_id, uuid4(), rows, 0, 0)

    from app.v2.ai.tools import AnalysisTools
    bran_dispatcher = ToolDispatcher(AnalysisTools(BranReader(), uuid4()), uuid4())
    prompts_seen: list[str] = []

    class BranModel:
        def __init__(self) -> None:
            self.step = 0

        def complete(self, messages, tools, tool_choice):
            self.step += 1
            prompts_seen.append(str(messages[-1]["content"]))
            if self.step == 1:
                return ModelReply("", (ModelToolCall("q1", "get_transactions",
                                                     {"filters": {"query": "bran"}, "limit": 20}),))
            if self.step == 2:
                return ModelReply('Found <cite ref="T1.total">2</cite> entries for "bran".', ())
            return ModelReply(
                'Found <cite ref="T1.total">2</cite> matching bran entries '
                '(income ₹<cite ref="T1.matching_income">200.00</cite>, '
                'expense ₹<cite ref="T1.matching_expense">50.00</cite>, '
                'net ₹<cite ref="T1.matching_net">150.00</cite>).',
                (),
            )

    result = run_turn(
        mode="chat",
        history=[{"role": "user", "content": "How many bran entries are there?"}],
        dispatcher=bran_dispatcher,
        model=BranModel(),
        checkpointer=MemorySaver(),
        thread_id=uuid4(),
    )
    assert "quote_outside_cite" in prompts_seen[2]
    assert result.kind == "normal"
    assert [seg.text for seg in result.segments if seg.ref] == ["2", "200.00", "50.00", "150.00"]


def test_summarize_by_period_tool_dispatches_in_chat_turn() -> None:
    model = ScriptedModel([
        ModelReply("", (ModelToolCall("p1", "summarize_by_period",
                                      {"granularity": "year", "scope": "operating"}),)),
        ModelReply(
            'Year <cite ref="T1.periods.0.period">2026</cite> operating expense '
            'was ₹<cite ref="T1.periods.0.expense">120.00</cite>.',
            (),
        ),
    ])
    result = run_turn(
        mode="chat",
        history=[{"role": "user", "content": "Show operating expenses by year"}],
        dispatcher=dispatcher(),
        model=model,
        checkpointer=MemorySaver(),
        thread_id=uuid4(),
    )
    assert result.kind == "normal"
    assert [seg.text for seg in result.segments if seg.ref] == ["2026", "120.00"]


def test_validation_retry_forces_tool_choice_none_and_logs_limit_abstention(caplog) -> None:
    choices: list[str] = []

    class RetryCheckingModel:
        def __init__(self) -> None:
            self.step = 0

        def complete(self, messages, tools, tool_choice):
            choices.append(tool_choice)
            self.step += 1
            if self.step == 1:
                return ModelReply("", (ModelToolCall("q1", "get_transactions",
                                                     {"filters": {"query": "bran"}, "limit": 20}),))
            if self.step == 2:
                return ModelReply("There are 2 entries.", ())
            return ModelReply('Found <cite ref="T1.total">0</cite> entries.', ())

    result = run_turn(
        mode="chat",
        history=[{"role": "user", "content": "How many bran entries?"}],
        dispatcher=dispatcher(),
        model=RetryCheckingModel(),
        checkpointer=MemorySaver(),
        thread_id=uuid4(),
    )
    assert result.kind == "normal"
    assert choices == ["required", "auto", "none"]

    looping = ScriptedModel([
        ModelReply("", (ModelToolCall(f"t{i}", "get_data_quality", {}),))
        for i in range(6)
    ])
    with caplog.at_level("WARNING"):
        abstained = run_turn(
            mode="chat",
            history=[{"role": "user", "content": "Loop"}],
            dispatcher=dispatcher(),
            model=looping,
            checkpointer=MemorySaver(),
            thread_id=uuid4(),
        )
    assert abstained.kind == "abstained"
    assert "reason=unexpected_tool_calls" in caplog.text

    invalid_looping = ScriptedModel([
        ModelReply("", (ModelToolCall(f"bad{i}", "unknown_tool", {}),))
        for i in range(6)
    ])
    caplog.clear()
    with caplog.at_level("WARNING"):
        limit_abstained = run_turn(
            mode="chat",
            history=[{"role": "user", "content": "Loop invalid"}],
            dispatcher=dispatcher(),
            model=invalid_looping,
            checkpointer=MemorySaver(),
            thread_id=uuid4(),
        )
    assert limit_abstained.kind == "abstained"
    assert "reason=model_call_limit" in caplog.text


def test_turn_forces_final_synthesis_before_exhausting_model_budget() -> None:
    choices: list[str] = []

    class ToolHeavyModel:
        def complete(self, messages, tools, tool_choice):
            choices.append(tool_choice)
            if tool_choice == "none":
                return ModelReply('Found <cite ref="T1.transaction_count">1</cite> row.', ())
            return ModelReply("", (ModelToolCall(f"t{len(choices)}", "get_data_quality", {}),))

    result = run_turn(
        mode="chat",
        history=[{"role": "user", "content": "How many rows?"}],
        dispatcher=dispatcher(),
        model=ToolHeavyModel(),
        checkpointer=MemorySaver(),
        thread_id=uuid4(),
    )
    assert result.kind == "normal"
    assert choices == ["required", "auto", "auto", "none"]


def test_anomalies_tool_limit_overflow_synthesizes_instead_of_abstaining() -> None:
    choices: list[str] = []

    class OverflowModel:
        def complete(self, messages, tools, tool_choice):
            choices.append(tool_choice)
            if tool_choice == "none":
                return ModelReply('Count is <cite ref="T2.transaction_count">1</cite>.', ())
            return ModelReply(
                "",
                tuple(ModelToolCall(f"extra-{i}", "get_data_quality", {}) for i in range(5)),
            )

    result = run_turn(
        mode="anomalies",
        history=[{"role": "user", "content": "Inspect"}],
        dispatcher=dispatcher(),
        model=OverflowModel(),
    )
    assert result.kind == "normal"
    assert choices == ["auto", "none"]
    assert [seg.text for seg in result.segments if seg.ref] == ["1"]


def test_tool_limit_overflow_abstains_if_synthesis_still_requests_tools_or_falls_back() -> None:
    still_tools = ScriptedModel([
        ModelReply("", tuple(ModelToolCall(f"e-{i}", "get_data_quality", {}) for i in range(5))),
        ModelReply("", (ModelToolCall("bad", "get_data_quality", {}),)),
    ])
    abstained = run_turn(
        mode="anomalies",
        history=[{"role": "user", "content": "Inspect"}],
        dispatcher=dispatcher(),
        model=still_tools,
    )
    assert abstained.kind == "abstained"

    unavailable = ScriptedModel([
        ModelReply("", tuple(ModelToolCall(f"e-{i}", "get_data_quality", {}) for i in range(5))),
        ProviderUnavailable(),
    ])
    fallback = run_turn(
        mode="anomalies",
        history=[{"role": "user", "content": "Inspect"}],
        dispatcher=dispatcher(),
        model=unavailable,
    )
    assert fallback.kind == "fallback"


def test_must_synthesize_returning_tool_calls_abstains_cleanly() -> None:
    model = ScriptedModel([
        ModelReply("", (ModelToolCall("q1", "get_data_quality", {}),)),
        ModelReply("Uncited 999.", ()),
        ModelReply("", (ModelToolCall("q2", "get_data_quality", {}),)),
    ])
    result = run_turn(
        mode="chat",
        history=[{"role": "user", "content": "How many?"}],
        dispatcher=dispatcher(),
        model=model,
        checkpointer=MemorySaver(),
        thread_id=uuid4(),
    )
    assert result.kind == "abstained"


def test_transactions_args_cursor_aligns_with_max_rows() -> None:
    args = TransactionsArgs(cursor=MAX_ROWS)
    assert args.cursor == 25_000
    with pytest.raises(ValidationError):
        TransactionsArgs(cursor=MAX_ROWS + 1)
