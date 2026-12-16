import json
from datetime import date

import httpx
import pytest

from finagent.assistant import (
    AssistantResponse,
    Evidence,
    GeneratedAnswer,
    ProviderExchange,
    Statement,
    TokenUsage,
)
from finagent.generation import (
    OpenAIAnswerProvider,
    response_language_instruction,
    summarize_daily_news,
)


def test_response_language_instruction_requests_french():
    instruction = response_language_instruction("fr")

    assert "natural" in instruction
    assert "French" in instruction


def test_daily_news_retries_only_missing_articles_and_keeps_usage_and_exchanges():
    class IncompleteProvider:
        def __init__(self):
            self.calls = []

        def generate(self, question, evidence):
            self.calls.append([item.id for item in evidence])
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[Statement(text="One story.", source_ids=[evidence[0].id])],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                ProviderExchange(request_body=str(self.calls[-1]), response_body="fixture"),
            )

    evidence = [
        Evidence(id=f"S{index}", kind="news", ticker="", title="News", text="Summary")
        for index in (45, 46)
    ]
    result = AssistantResponse(
        status="generated", model="fixture", usage=TokenUsage(input_tokens=10, output_tokens=5)
    )
    provider = IncompleteProvider()
    summarize_daily_news(result, evidence, date(2026, 12, 14), provider=provider)
    assert provider.calls == [["S45", "S46"], ["S46"]]
    assert [statement.source_ids for statement in result.news_statements] == [["S45"], ["S46"]]
    assert result.news_unsummarized_ids == []
    assert result.usage == TokenUsage(input_tokens=30, output_tokens=15)
    assert [exchange.request_body for exchange in result.news_provider_exchanges] == [
        "['S45', 'S46']",
        "['S46']",
    ]


@pytest.mark.parametrize("initially_partial", [False, True])
def test_daily_news_reports_items_still_unsummarized_after_retry(initially_partial):
    class InsufficientProvider:
        def __init__(self):
            self.calls = 0

        def generate(self, question, evidence):
            self.calls += 1
            partial = initially_partial and self.calls == 1
            return (
                GeneratedAnswer(
                    insufficient_evidence=not partial,
                    statements=[Statement(text="One story.", source_ids=[evidence[0].id])]
                    if partial
                    else [],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    evidence = [
        Evidence(id=f"S{index}", kind="news", ticker="", title="News", text="Summary")
        for index in (45, 46)
    ]
    result = AssistantResponse(
        status="generated", model="fixture", usage=TokenUsage(input_tokens=10, output_tokens=5)
    )
    provider = InsufficientProvider()
    summarize_daily_news(result, evidence, date(2026, 12, 14), provider=provider)
    assert provider.calls == 2
    assert [statement.source_ids for statement in result.news_statements] == (
        [["S45"]] if initially_partial else []
    )
    assert result.news_unsummarized_ids == (["S46"] if initially_partial else ["S45", "S46"])
    assert "after one retry" in result.warnings[0]
    assert "Data and coverage notes" in result.warnings[0]
    assert result.usage == TokenUsage(input_tokens=30, output_tokens=15)


def test_daily_news_preserves_each_actual_exchange_and_total_usage(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    monkeypatch.delenv("FINAGENT_OPENAI_MODEL", raising=False)
    requests = []
    responses = []

    def handler(request):
        requests.append(request)
        context = json.loads(json.loads(request.content)["messages"][1]["content"])
        answer = {
            "insufficient_evidence": False,
            "statements": [
                {"text": "Fixture news.", "source_ids": [item["id"]]}
                for item in context["evidence"]
            ],
        }
        response = httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )
        responses.append(response)
        return response

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs)
    )
    news = [
        Evidence(id=f"S{index}", kind="news", ticker="", title="News", text="Summary")
        for index in range(9)
    ]
    result = AssistantResponse(
        status="generated", model="gpt-6-luna", usage=TokenUsage(input_tokens=20, output_tokens=7)
    )
    summarize_daily_news(result, news, date(2026, 12, 14), provider=OpenAIAnswerProvider())
    assert len(result.news_statements) == 9
    assert result.usage == TokenUsage(input_tokens=40, output_tokens=17)
    assert len(result.news_provider_exchanges) == 2
    for exchange, request, response in zip(
        result.news_provider_exchanges, requests, responses, strict=True
    ):
        assert exchange.request_body.encode("utf-8") == request.content
        assert exchange.response_body == response.text


def test_openai_provider_sends_bounded_evidence_and_reads_usage(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    monkeypatch.delenv("FINAGENT_OPENAI_MODEL", raising=False)
    requests = []
    responses = []

    def handler(request):
        requests.append(request)
        response = httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": '{"insufficient_evidence":false,'
                            '"statements":[{"text":"Example","source_ids":["S1"]}]}'
                        },
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )
        responses.append(response)
        return response

    client = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs)
    )
    evidence = [
        Evidence(
            id="S1",
            kind="filing",
            ticker="MC.PA",
            company_name="LVMH",
            title="Fixture",
            text="Public example.",
            source_link="https://example.test/not-sent",
        )
    ]
    answer, model, usage, exchange = OpenAIAnswerProvider().generate("Fixture question", evidence)
    assert answer.statements[0].source_ids == ["S1"]
    assert model == "gpt-6-luna"
    assert usage.input_tokens == 10 and usage.output_tokens == 5
    assert len(requests) == 1
    assert b'"max_completion_tokens":1600' in requests[0].content
    assert b'"reasoning_effort":"none"' in requests[0].content
    payload = json.loads(requests[0].content)
    assert exchange is not None
    assert exchange.request_body.encode("utf-8") == requests[0].content
    assert exchange.response_body == responses[0].text
    assert "fixture-key" not in exchange.request_body
    assert "fixture-key" not in exchange.response_body
    assert payload["response_format"] == {
        "type": "json_schema",
        "json_schema": {
            "name": "financial_research_answer",
            "strict": True,
            "schema": GeneratedAnswer.model_json_schema(),
        },
    }
    content = json.loads(payload["messages"][1]["content"])
    assert content["evidence"][0]["company_name"] == "LVMH"
    assert b"example.test/not-sent" not in requests[0].content


def test_openai_provider_rejects_incomplete_response_and_hides_provider_body(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    client = httpx.Client
    status = 200

    def handler(request):
        if status == 200:
            return httpx.Response(
                200,
                json={"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]},
            )
        return httpx.Response(401, text="sensitive provider response")

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs)
    )
    with pytest.raises(RuntimeError, match="invalid or incomplete"):
        OpenAIAnswerProvider().generate("question", [])
    status = 401
    with pytest.raises(RuntimeError, match="HTTP 401") as error:
        OpenAIAnswerProvider().generate("question", [])
    assert "sensitive provider response" not in str(error.value)


def test_openai_provider_retries_rate_limit_only_once(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    client = httpx.Client
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(429)

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs)
    )
    monkeypatch.setattr("finagent.generation.time.sleep", lambda seconds: None)
    with pytest.raises(RuntimeError, match="HTTP 429"):
        OpenAIAnswerProvider().generate("question", [])
    assert len(calls) == 2


def test_openai_provider_can_complete_a_longer_brief_in_one_request(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    client = httpx.Client
    requests = []

    def handler(request):
        requests.append(request)
        limit = json.loads(request.content)["max_completion_tokens"]
        if limit < 1000:
            return httpx.Response(
                200,
                json={"choices": [{"finish_reason": "length", "message": {"content": "{"}}]},
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": '{"insufficient_evidence":false,'
                            '"statements":[{"text":"Market summary.","source_ids":["S1"]}]}'
                        },
                    }
                ],
                "usage": {"prompt_tokens": 1000, "completion_tokens": 900},
            },
        )

    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs)
    )
    answer, _, usage, _ = OpenAIAnswerProvider().generate("Daily brief", [])
    assert answer.statements[0].text == "Market summary."
    assert usage.output_tokens == 900
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        (
            {"choices": [{"finish_reason": "length", "message": {"content": "private text"}}]},
            "1600-token completion limit",
        ),
        (
            {"choices": [{"finish_reason": "content_filter", "message": {"content": None}}]},
            "answer was refused",
        ),
        (
            {"choices": [{"finish_reason": "stop", "message": {"refusal": "private text"}}]},
            "answer was refused",
        ),
        (
            {"choices": [{"finish_reason": "stop", "message": {"content": "private text"}}]},
            "required JSON schema",
        ),
        (
            {"choices": [{"finish_reason": "stop", "message": None}]},
            "malformed response envelope",
        ),
        (
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": '{"insufficient_evidence":true,"statements":[]}'},
                    }
                ]
            },
            "invalid token usage metadata",
        ),
    ],
)
def test_openai_provider_reports_failure_reason_without_response_content(monkeypatch, body, reason):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)), **kwargs
        ),
    )
    with pytest.raises(RuntimeError, match=reason) as error:
        OpenAIAnswerProvider().generate("question", [])
    assert "private text" not in str(error.value)


def test_openai_provider_reports_schema_error_type_without_generated_text(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    client = httpx.Client
    body = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "content": json.dumps(
                        {
                            "insufficient_evidence": False,
                            "statements": [
                                {"text": "private text", "source_ids": ["S1"], "extra": 1}
                            ],
                        }
                    )
                },
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)), **kwargs
        ),
    )
    with pytest.raises(RuntimeError, match="extra_forbidden") as error:
        OpenAIAnswerProvider().generate("question", [])
    assert "private text" not in str(error.value)
