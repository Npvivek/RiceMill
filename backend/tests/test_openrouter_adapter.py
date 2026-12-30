import httpx
import pytest

from app.v2.ai.openrouter import (
    OpenRouterClient, ProviderRejected, ProviderUnavailable, clear_rate_limit_cooldowns,
)


@pytest.fixture(autouse=True)
def _reset_cooldowns() -> None:
    clear_rate_limit_cooldowns()


@pytest.mark.parametrize("status", [429, 500, 503])
def test_rate_limit_and_server_failure_use_fallback(status: int) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(status))
    with httpx.Client(transport=transport) as client, OpenRouterClient("test-only", client) as model:
        with pytest.raises(ProviderUnavailable):
            model.complete([{"role": "user", "content": "hi"}], [], "auto")


def test_malformed_provider_reply_is_rejected() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"choices": []}))
    with httpx.Client(transport=transport) as client, OpenRouterClient("test-only", client) as model:
        with pytest.raises(ProviderRejected):
            model.complete([], [], "auto")


def test_tool_calls_are_structured_and_bounded() -> None:
    reply = {"choices": [{"message": {"content": "", "tool_calls": [{"id": "a", "type": "function",
        "function": {"name": "get_data_quality", "arguments": "{}"}}]}}]}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json=reply))
    with httpx.Client(transport=transport) as client, OpenRouterClient("test-only", client) as model:
        assert model.complete([], [], "required").tool_calls[0].name == "get_data_quality"


def test_tool_unsupported_404_uses_fallback_and_401_gives_safe_message() -> None:
    no_tools = httpx.MockTransport(
        lambda _: httpx.Response(404, json={"error": {"message": "No endpoints found that support tool use"}})
    )
    with httpx.Client(transport=no_tools) as client, OpenRouterClient("test-only", client) as model:
        with pytest.raises(ProviderUnavailable):
            model.complete([], [], "auto")

    bad_key = httpx.MockTransport(lambda _: httpx.Response(401, json={"error": {"message": "Invalid key"}}))
    with httpx.Client(transport=bad_key) as client, OpenRouterClient("test-only", client) as model:
        with pytest.raises(ProviderRejected, match="API key"):
            model.complete([], [], "auto")


def test_400_tool_choice_retries_once_with_auto() -> None:
    import json

    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body["tool_choice"] == "required":
            return httpx.Response(400, text="tool_choice required is not supported")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok", "tool_calls": []}}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
            OpenRouterClient("test-only", client, model="custom/free:model", fallback_models=()) as model:
        assert model.complete([], [], "required").content == "ok"
    assert len(seen) == 2
    assert seen[0]["model"] == "custom/free:model"
    assert seen[0]["max_tokens"] == 2000
    assert "parallel_tool_calls" not in seen[0]
    assert seen[1]["tool_choice"] == "auto"


def test_fallback_chain_recovers_from_rate_limit_and_empty_reasoning_reply() -> None:
    import json

    models_tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        model_id = json.loads(request.content)["model"]
        models_tried.append(model_id)
        if len(models_tried) == 1:
            return httpx.Response(429)
        if len(models_tried) == 2:
            return httpx.Response(200, json={"choices": [{"message": {"content": "", "tool_calls": []}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "verified", "tool_calls": []}}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
            OpenRouterClient("test-only", client) as model:
        assert model.complete([], [], "auto").content == "verified"
    assert models_tried == [
        "prime-intellect/intellect-4:free",
        "particle-ai/particle-1:free",
        "z-ai/glm-5.3:free",
    ]


def test_rate_limited_model_skipped_on_subsequent_calls_in_same_turn() -> None:
    import json

    models_tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        model_id = json.loads(request.content)["model"]
        models_tried.append(model_id)
        if model_id == "prime-intellect/intellect-4:free":
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok", "tool_calls": []}}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
            OpenRouterClient("test-only", client) as model:
        assert model.complete([], [], "auto").content == "ok"
        assert model.complete([], [], "auto").content == "ok"
    assert models_tried == [
        "prime-intellect/intellect-4:free",
        "particle-ai/particle-1:free",
        "particle-ai/particle-1:free",
    ]


def test_rate_limit_cooldown_shared_across_new_client_instances() -> None:
    import json

    models_tried: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        model_id = json.loads(request.content)["model"]
        models_tried.append(model_id)
        if model_id == "prime-intellect/intellect-4:free":
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok", "tool_calls": []}}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with OpenRouterClient("test-only", client) as first:
            assert first.complete([], [], "auto").content == "ok"
        with OpenRouterClient("test-only", client) as second:
            assert second.complete([], [], "auto").content == "ok"
    assert models_tried == [
        "prime-intellect/intellect-4:free",
        "particle-ai/particle-1:free",
        "particle-ai/particle-1:free",
    ]


def test_400_tool_choice_none_retries_without_tools_or_tool_choice() -> None:
    import json

    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        if body.get("tool_choice") == "none":
            return httpx.Response(400, text="tool_choice none is unsupported for this endpoint")
        return httpx.Response(200, json={"choices": [{"message": {"content": "synthesized", "tool_calls": []}}]})

    tools = [{"type": "function", "function": {"name": "get_data_quality", "parameters": {}}}]
    with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
            OpenRouterClient("test-only", client, model="custom/free:model", fallback_models=()) as model:
        reply = model.complete([{"role": "user", "content": "hi"}], tools, "none")

    assert reply.content == "synthesized"
    assert len(seen) == 2
    assert seen[0]["tool_choice"] == "none"
    assert seen[0]["tools"] == tools
    assert "tool_choice" not in seen[1]
    assert "tools" not in seen[1]
