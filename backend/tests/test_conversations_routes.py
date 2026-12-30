from contextlib import contextmanager
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from app.main import app
from app.v2.ai.chat_graph import TurnResult
from app.v2.ai.citations import CitationSegment
from app.v2.ai.conversations import ANOMALY_PROMPT, ConversationFailure, ConversationService
from app.v2.ai.service import AnalysisFailure
from app.v2.api.routes.conversations import get_conversation_service
from app.v2.auth import AuthenticatedUser, get_current_user

USER = uuid4()
OTHER = uuid4()
VERSION = uuid4()
THREAD = uuid4()


class FakeService:
    def __init__(self, ai_configured: bool = True) -> None:
        self.calls: list[tuple] = []
        self.ai_configured = ai_configured

    def _record(self, user_id: UUID, thread_id: UUID) -> dict:
        if user_id != USER or thread_id != THREAD:
            raise ConversationFailure("thread_not_found", "Conversation not found.", 404)
        return {"id": THREAD, "dataset_version_id": VERSION, "mode": "chat",
                "created_at": datetime.now(UTC), "messages": [{"id": uuid4(),
                "author_type": "assistant", "content": "Verified.", "segments": [{"text": "Verified."}],
                "response_kind": "normal", "created_at": datetime.now(UTC)}]}

    def list_for_version(self, user_id: UUID, version_id: UUID) -> list[dict]:
        self.calls.append(("list", user_id, version_id))
        if user_id != USER or version_id != VERSION:
            raise ConversationFailure("version_not_found", "Dataset not found.", 404)
        return [self._record(user_id, THREAD)]

    def create(self, user_id: UUID, version_id: UUID, mode: str) -> dict:
        self.calls.append(("create", user_id, version_id, mode))
        if user_id != USER or version_id != VERSION:
            raise ConversationFailure("version_not_found", "Dataset not found.", 404)
        return self._record(user_id, THREAD)

    def post(self, user_id: UUID, thread_id: UUID, content: str) -> dict:
        self.calls.append(("post", user_id, thread_id, content))
        return self._record(user_id, thread_id)

    def get(self, user_id: UUID, thread_id: UUID) -> dict:
        self.calls.append(("get", user_id, thread_id))
        return self._record(user_id, thread_id)

    def static_findings(self, user_id: UUID, version_id: UUID) -> list:
        self.calls.append(("static_findings", user_id, version_id))
        return [{"title": "Check", "explanation": "Review rows."}]


def test_list_conversations_memoizes_static_findings_across_fallback_threads() -> None:
    now = datetime.now(UTC)
    fallback_threads = [
        {"id": uuid4(), "dataset_version_id": VERSION, "mode": "chat", "created_at": now,
         "messages": [{"id": uuid4(), "author_type": "assistant", "content": "Fallback",
                       "segments": [{"text": "Fallback"}], "response_kind": "fallback",
                       "created_at": now}]}
        for _ in range(3)
    ]

    class FallbackService(FakeService):
        def list_for_version(self, user_id: UUID, version_id: UUID) -> list[dict]:
            return fallback_threads

    service = FallbackService()
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(str(USER), None)
    app.dependency_overrides[get_conversation_service] = lambda: service
    try:
        res = TestClient(app).get(f"/v2/conversations?dataset_version_id={VERSION}")
        assert res.status_code == 200
        items = res.json()["items"]
        assert len(items) == 3
        assert all(item["fallback_findings"] == [{"title": "Check", "explanation": "Review rows."}] for item in items)
        assert service.calls.count(("static_findings", USER, VERSION)) == 1
    finally:
        app.dependency_overrides.clear()


def test_create_send_and_read_use_only_verified_subject() -> None:
    service = FakeService()
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(str(USER), None)
    app.dependency_overrides[get_conversation_service] = lambda: service
    try:
        client = TestClient(app)
        created = client.post("/v2/conversations", json={"dataset_version_id": str(VERSION), "mode": "chat"})
        assert created.status_code == 201
        sent = client.post(f"/v2/conversations/{THREAD}/messages", json={"content": "  Why?  "})
        assert sent.status_code == 200
        assert ("post", USER, THREAD, "Why?") in service.calls
        assert client.get(f"/v2/conversations?dataset_version_id={VERSION}").json()["ai_configured"] is True
        assert client.get(f"/v2/conversations/{THREAD}").status_code == 200
        assert client.get(f"/v2/conversations/{uuid4()}").status_code == 404
        assert client.post(f"/v2/conversations/{THREAD}/messages", json={"content": " "}).status_code == 422
        assert client.post("/v2/conversations", json={"dataset_version_id": str(VERSION),
            "mode": "chat", "user_id": str(OTHER)}).status_code == 422
        assert client.post("/v2/conversations", json={"dataset_version_id": str(VERSION),
            "mode": "chat", "workspace_id": str(uuid4())}).status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_foreign_subject_cannot_read_or_write_thread() -> None:
    service = FakeService()
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(str(OTHER), None)
    app.dependency_overrides[get_conversation_service] = lambda: service
    try:
        client = TestClient(app)
        assert client.get(f"/v2/conversations/{THREAD}").status_code == 404
        assert client.post(f"/v2/conversations/{THREAD}/messages", json={"content": "Question"}).status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_missing_token_is_rejected_before_service() -> None:
    app.dependency_overrides[get_conversation_service] = lambda: FakeService()
    try:
        assert TestClient(app).get(f"/v2/conversations/{THREAD}").status_code == 401
    finally:
        app.dependency_overrides.clear()


class _Mappings:
    def __init__(self, rows):
        self._rows = list(rows)

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def __iter__(self):
        return iter(self._rows)


class _Result:
    def __init__(self, rows=None, scalar=None):
        self._rows = list(rows or [])
        self._scalar = scalar

    def mappings(self):
        return _Mappings(self._rows)

    def scalar_one_or_none(self):
        return self._scalar


class _Session:
    def __init__(self, handler):
        self._handler = handler
        self.calls: list[tuple[str, dict]] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        bound = dict(params or {})
        self.calls.append((sql, bound))
        return self._handler(sql, bound)


def _conversation_service(handler, api_key: str = "test-key") -> tuple[ConversationService, list[_Session]]:
    service = ConversationService.__new__(ConversationService)
    service.api_key = api_key
    service.runtime_url = "postgresql+psycopg://mill_runtime@localhost/postgres"
    service.model = "test/model:free"
    sessions: list[_Session] = []

    class _Repo:
        @contextmanager
        def _session(self, _user_id):
            sess = _Session(handler)
            sessions.append(sess)
            yield sess

        def _workspace(self, _session, _user_id):
            return type("WS", (), {"id": uuid4()})()

        def _version(self, _session, _workspace_id, _version_id):
            return {"id": VERSION, "import_id": uuid4()}

    service.repository = _Repo()  # type: ignore[assignment]
    return service, sessions


def test_conversation_service_list_for_version_and_dataset_meta() -> None:
    now = datetime.now(UTC)
    thread_1 = uuid4()

    def handler(sql: str, params: dict):
        if "from public.conversations" in sql and "order by created_at desc" in sql:
            return _Result([{"id": thread_1, "dataset_version_id": VERSION, "mode": "chat", "created_at": now}])
        if "from public.conversation_messages" in sql and "partition by conversation_id" in sql:
            assert params["ids"] == [str(thread_1)]
            return _Result([
                {"id": uuid4(), "conversation_id": thread_1, "author_type": "user", "content": "Why?",
                 "segments": None, "response_kind": None, "created_at": now},
                {"id": uuid4(), "conversation_id": thread_1, "author_type": "assistant", "content": "Hi",
                 "segments": [], "response_kind": "normal", "created_at": now},
            ])
        if "min(transaction_date)" in sql:
            return _Result([{"earliest_date": date(2026, 1, 1), "latest_date": date(2026, 9, 30),
                            "transaction_count": 42}])
        raise AssertionError(f"Unexpected SQL: {sql}")

    service, _ = _conversation_service(handler)
    threads = service.list_for_version(USER, VERSION)
    assert len(threads) == 1
    assert threads[0]["id"] == thread_1
    assert [m["author_type"] for m in threads[0]["messages"]] == ["user", "assistant"]

    meta = service._dataset_meta(USER, VERSION)
    assert meta == {"earliest_date": "2026-01-01", "latest_date": "2026-09-30", "transaction_count": 42}

    empty_service, _ = _conversation_service(lambda _sql, _p: _Result([{"earliest_date": None,
                                                                        "latest_date": None,
                                                                        "transaction_count": 0}]))
    assert empty_service._dataset_meta(USER, VERSION) is None


def test_conversation_service_create_chat_vs_anomalies(monkeypatch) -> None:
    now = datetime.now(UTC)
    stored_threads: dict[UUID, dict] = {}
    stored_messages: dict[UUID, list[dict]] = {}

    def handler(sql: str, params: dict):
        if "insert into public.conversations" in sql:
            tid = params["thread"]
            stored_threads[tid] = {
                "id": tid,
                "dataset_version_id": params["version"],
                "mode": params["mode"],
                "created_at": now,
            }
            stored_messages[tid] = []
            return _Result([])
        if "insert into public.conversation_messages" in sql:
            tid = params["thread"]
            stored_messages[tid].append({
                "id": uuid4(),
                "author_type": "assistant" if "segments" in params else "user",
                "content": params["content"],
                "segments": params.get("segments"),
                "response_kind": params.get("kind"),
                "created_at": now,
            })
            return _Result([])
        if "from public.conversations" in sql and "where id = :thread" in sql:
            row = stored_threads.get(params["thread"])
            return _Result([row] if row else [])
        if "from public.conversation_messages" in sql:
            return _Result(list(reversed(stored_messages.get(params["thread"], []))))
        raise AssertionError(f"Unexpected SQL: {sql}")

    service, _ = _conversation_service(handler)
    generated_calls: list[tuple] = []

    def fake_generate(user_id, thread_id, version_id, history, mode):
        generated_calls.append((user_id, thread_id, version_id, history, mode))
        return TurnResult(
            'Found <cite ref="T1.total">1</cite> item.',
            "normal",
            [CitationSegment("Found "), CitationSegment("1", "T1.total"), CitationSegment(" item.")],
        )

    monkeypatch.setattr(service, "_generate", fake_generate)

    chat_thread = service.create(USER, VERSION, "chat")
    assert chat_thread["mode"] == "chat"
    assert chat_thread["messages"] == []
    assert generated_calls == []

    anomaly_thread = service.create(USER, VERSION, "anomalies")
    assert anomaly_thread["mode"] == "anomalies"
    assert len(generated_calls) == 1
    assert generated_calls[0][4] == "anomalies"
    assert generated_calls[0][3] == [{"role": "user", "content": ANOMALY_PROMPT}]
    assert [m["author_type"] for m in anomaly_thread["messages"]] == ["user", "assistant"]
    assert anomaly_thread["messages"][1]["response_kind"] == "normal"

    unconfigured, _ = _conversation_service(handler, api_key="")
    with pytest.raises(ConversationFailure) as exc:
        unconfigured.create(USER, VERSION, "chat")
    assert exc.value.status_code == 503


def test_conversation_service_static_findings() -> None:
    run_id = uuid4()

    empty_service, _ = _conversation_service(lambda sql, _p: _Result(scalar=None))
    assert empty_service.static_findings(USER, VERSION) == []

    def handler(sql: str, params: dict):
        if "from public.analysis_runs" in sql:
            assert params["version"] == VERSION
            return _Result(scalar=run_id)
        if "from public.findings" in sql:
            assert params["run"] == run_id
            return _Result([{"title": "Cash flow", "explanation": "Net positive."}])
        raise AssertionError(f"Unexpected heavy query in static_findings: {sql}")

    service, _ = _conversation_service(handler)
    assert service.static_findings(USER, VERSION) == [{"title": "Cash flow", "explanation": "Net positive."}]

    def failing_workspace(_session, _user_id):
        raise AnalysisFailure("workspace_denied", "Denied", 403)

    service.repository._workspace = failing_workspace  # type: ignore[method-assign]
    assert service.static_findings(USER, VERSION) == []
