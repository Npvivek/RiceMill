import httpx
import pytest

from app.v2.ai.openrouter import OpenRouterClient, ProviderRejected, ProviderUnavailable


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


def test_400_parallel_tool_calls_retries_once_without_flag() -> None:
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json
        body = json.loads(request.content)
        seen.append(body)
        if "parallel_tool_calls" in body:
            return httpx.Response(400, text="parallel_tool_calls is not supported")
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok", "tool_calls": []}}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client, \
            OpenRouterClient("test-only", client, model="custom/free:model") as model:
        assert model.complete([], [], "required").content == "ok"
    assert len(seen) == 2
    assert seen[0]["model"] == "custom/free:model"
    assert "parallel_tool_calls" not in seen[1]
    assert seen[1]["tool_choice"] == "auto"
