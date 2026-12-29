import json
import asyncio
from types import SimpleNamespace

from litellm import ModelResponse

from app import agent, debug


def test_compare_with_provider_failure(monkeypatch, tmp_path):
    lines = []
    monkeypatch.setattr(debug.logger, "info", lines.append)
    monkeypatch.setattr(debug, "ROOT", tmp_path)
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=fake-key-123\nOPENAI_API_KEY=fake-key-123\n")
    monkeypatch.setattr(agent, "ENV_FILE", env)
    monkeypatch.setattr(agent, "catalog_fields", lambda: ["Memory"])
    monkeypatch.setattr(agent, "get_product_specs", lambda **kwargs: [{"name": "Sample", "source_pdf": "sample.pdf", "source_page": 1, "specs": []}])

    async def complete(model, messages, **kwargs):
        if model == agent.MODELS["openai"]:
            raise RuntimeError("private provider details")
        if len(messages) == 2:
            message = {"role": "assistant", "content": "Unverified draft", "tool_calls": [{
                "id": "lookup", "type": "function",
                "function": {"name": "get_product_specs", "arguments": "{}"}
            }]}
        else:
            assert "content" not in messages[-2]
            assert messages[-2]["tool_calls"][0]["id"] == "lookup"
            assert messages[-1]["tool_call_id"] == "lookup"
            assert "Sample" in messages[-1]["content"]
            message = {"role": "assistant", "content": "Sample, page 1"}
        return ModelResponse(choices=[{"message": message}])

    monkeypatch.setattr(agent, "acompletion", complete)
    results = asyncio.run(agent.chat("List products fake-key-123", "both"))
    assert results["gemini"]["answer"] == "Sample, page 1"
    assert results["gemini"]["tool_calls"] == 1
    assert results["openai"]["error"] == "RuntimeError"
    assert "private" not in str(results)
    events = [json.loads(line) for line in lines]
    assert len({e["request_id"] for e in events}) == 1
    assert {e["call_id"] for e in events if e["event"] == "call"} == {
        e["call_id"] for e in events if e["event"] == "response"
    }
    assert any(e["function"] == "get_product_specs" and e.get("result") for e in events)
    assert all("fake-key-123" not in line and "private provider details" not in line for line in lines)


def test_unknown_tool():
    call = SimpleNamespace(function=SimpleNamespace(name="delete"))
    assert agent.run_tool(call) == {"error": "Unknown tool"}


def test_greeting_without_tool_call(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=test")
    monkeypatch.setattr(agent, "ENV_FILE", env)

    async def complete(**kwargs):
        assert kwargs["tool_choice"] == "auto"
        assert kwargs["tools"] == [agent.TOOL]
        return ModelResponse(choices=[{"message": {"role": "assistant", "content": "Hi!"}}])

    monkeypatch.setattr(agent, "acompletion", complete)
    result = asyncio.run(agent.answer("gemini", "hi", "[]", []))
    assert result == {"answer": "Hi!", "tool_calls": 0}


def test_stream_delivers_text_before_completion(monkeypatch, tmp_path):
    from litellm.types.utils import ModelResponseStream

    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=test")
    monkeypatch.setattr(agent, "ENV_FILE", env)
    events = []

    async def chunks():
        for text in ["Hello", " there"]:
            yield ModelResponseStream(model="gemini", choices=[
                {"index": 0, "delta": {"role": "assistant", "content": text}}
            ])
            assert events[-1]["text"] == text

    async def complete(**kwargs):
        assert kwargs["stream"]
        return chunks()

    monkeypatch.setattr(agent, "acompletion", complete)
    result = asyncio.run(agent.answer("gemini", "Hi", "[]", [], events.append))
    assert result["answer"] == "Hello there"


def test_query_parameter(monkeypatch):
    assert "query" in agent.TOOL["function"]["parameters"]["properties"]
    monkeypatch.setattr(agent, "get_product_specs", lambda **kwargs: kwargs)
    args = {"query": "Orin NX", "attributes": ["Memory"]}
    call = SimpleNamespace(function=SimpleNamespace(
        name="get_product_specs", arguments=json.dumps(args)))
    assert agent.run_tool(call) == args


def test_final_answer_after_four_lookups(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    choices = []
    monkeypatch.setattr(agent, "get_product_specs", lambda query: [{
        "name": query, "source_pdf": query + ".pdf", "source_page": 1, "specs": []
    }])

    async def complete(messages, tool_choice, **kwargs):
        choices.append(tool_choice)
        assert messages[1]["content"] == "Compare modules"
        n = len(choices)
        if n <= 4:
            message = {"role": "assistant", "tool_calls": [{
                "id": str(n), "type": "function", "function": {
                    "name": "get_product_specs", "arguments": json.dumps({"query": str(n)})}
            }]}
        else:
            assert messages[-1]["tool_call_id"] == "4"
            assert json.loads(messages[-1]["content"])[0]["citations"]["page 1"] == "[4]"
            message = {"role": "assistant", "content": "Fourth model [4]. First model [1]."}
        return ModelResponse(choices=[{"message": message}])

    monkeypatch.setattr(agent, "acompletion", complete)
    history = [SimpleNamespace(question="Compare modules", answer="Which ones?")]
    result = asyncio.run(agent.answer("gemini", "These four", "[]", history))
    assert choices == ["auto"] * 4 + ["none"]
    assert result["tool_calls"] == 4
    assert result["answer"] == "Fourth model [1]. First model [2]."
    assert [s["filename"] for s in result["sources"]] == ["4.pdf", "1.pdf"]
