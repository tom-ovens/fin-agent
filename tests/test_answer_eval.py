from datetime import date

import pandas as pd

from finagent.answer_eval import (
    StatementVerdict,
    check_answer,
    chunk_ids_by_evidence_text,
    estimate_answer_run,
    numbers_in,
    question_as_of,
    run_answer_evaluation,
    summarize_answer_checks,
    unsupported_numbers,
)
from finagent.assistant import AssistantResponse, Evidence, Statement, TokenUsage

GOLD_TEXT = "Q1 2026 revenue reached 7,123.4 million euros, up 10.8%."
CHUNKS = pd.DataFrame(
    {
        "chunk_id": ["chunk:gold", "chunk:other"],
        "parent_chunk_ids": ['["F1#p1#c0"]', '["F1#p2#c0"]'],
        "text": [GOLD_TEXT, "Board composition changed."],
    }
)


def _evidence() -> list[Evidence]:
    return [
        Evidence(id="S1", kind="filing", ticker="EL.PA", title="Q1 release", text=GOLD_TEXT),
        Evidence(
            id="S2", kind="filing", ticker="EL.PA", title="AGM", text="Board composition changed."
        ),
    ]


def _generated(statements: list[Statement]) -> AssistantResponse:
    return AssistantResponse(
        status="generated",
        statements=statements,
        evidence=_evidence(),
        warnings=[],
        model="fixture",
        usage=TokenUsage(input_tokens=100, output_tokens=20),
    )


def test_numbers_are_normalised_across_separators():
    assert numbers_in("7 123,4 M€ et 10,8 %") == {"7123.4", "10.8"}
    assert numbers_in("7,123.4 million and 10.8%") == {"7123.4", "10.8"}
    assert numbers_in("1,250 shares in 2026") == {"1250", "2026"}


def test_unsupported_numbers_only_counts_cited_sources():
    evidence = {item.id: item for item in _evidence()}
    statement = Statement(
        text="Revenue was 7,123.4 million, up 10.8%, with 12 stores.", source_ids=["S1"]
    )

    missing, checked = unsupported_numbers(statement, evidence, "What was Q1 2026 revenue?")

    assert missing == ["12"]
    assert checked == 3


def test_check_answer_tracks_gold_evidence_and_citation():
    question = {"id": "q1", "question": "Q1 2026 revenue?", "gold_chunk_ids": ["F1#p1#c0"]}
    index = chunk_ids_by_evidence_text(CHUNKS)

    cited_gold = check_answer(
        question,
        _generated([Statement(text="Revenue was 7,123.4 million.", source_ids=["S1"])]),
        index,
    )
    cited_other = check_answer(
        question, _generated([Statement(text="The board changed.", source_ids=["S2"])]), index
    )

    assert cited_gold.behaviour_correct and cited_gold.gold_in_evidence and cited_gold.gold_cited
    assert cited_gold.unsupported_numbers == []
    assert cited_other.gold_in_evidence is True
    assert cited_other.gold_cited is False


def test_abstention_question_expects_insufficient_evidence():
    question = {"id": "q2", "question": "Q4 2030 revenue?", "gold_chunk_ids": []}
    refused = AssistantResponse(status="insufficient_evidence", evidence=_evidence(), warnings=[])

    check = check_answer(question, refused, chunk_ids_by_evidence_text(CHUNKS))

    assert check.expected == "abstain"
    assert check.behaviour_correct is True
    assert check.gold_in_evidence is None


def test_run_records_errors_and_judge_verdicts_then_summarizes():
    questions = [
        {
            "id": "q1",
            "question": "Q1 revenue?",
            "ticker": "EL.PA",
            "gold_chunk_ids": ["chunk:gold"],
            "frozen_at": "2026-12-18",
        },
        {
            "id": "q2",
            "question": "Broken?",
            "ticker": "EL.PA",
            "gold_chunk_ids": ["chunk:gold"],
            "frozen_at": "2026-12-18",
        },
    ]

    def answer(request, evidence, warnings):
        if request.question == "Broken?":
            raise RuntimeError("invalid citations")
        return _generated([Statement(text="Revenue was 7,123.4 million.", source_ids=["S1"])])

    class Judge:
        def judge(self, question, statements, evidence):
            return [
                StatementVerdict(index=0, verdict="supported", rationale="stated")
            ], "judge-fixture"

    checks = run_answer_evaluation(
        questions,
        lambda request: (_evidence(), []),
        answer,
        chunk_ids_by_evidence_text(CHUNKS),
        default_as_of=None,
        judge=Judge(),
    )
    summary = summarize_answer_checks(checks)

    assert [check.status for check in checks] == ["generated", "error"]
    assert checks[0].judge_model == "judge-fixture"
    assert summary["answer_rate"] == 0.5
    assert summary["gold_cited"] == 0.5
    assert summary["supported"] == 1.0
    assert summary["errors"] == 1


def test_estimate_makes_no_model_call_and_skips_questions_without_evidence():
    questions = [
        {"id": "q1", "question": "Q1?", "ticker": "EL.PA", "as_of_date": "2026-06-30"},
        {"id": "q2", "question": "Q2?", "ticker": "EL.PA", "as_of_date": "2026-06-30"},
    ]

    estimate = estimate_answer_run(
        questions,
        lambda request: (_evidence() if request.question == "Q1?" else [], []),
        default_as_of=None,
        system_prompt_chars=400,
        max_output_tokens=1600,
        judge=True,
    )

    assert estimate.generation_calls == 1
    assert estimate.judge_calls_max == 1
    assert estimate.output_tokens_max == 2800
    assert estimate.input_tokens_estimate > 0


def test_question_as_of_prefers_question_then_default_then_freeze_date():
    assert question_as_of({"as_of_date": "2026-03-01"}, date(2026, 1, 1)) == date(2026, 3, 1)
    assert question_as_of({"frozen_at": "2026-12-18"}, date(2026, 1, 1)) == date(2026, 1, 1)
    assert question_as_of({"frozen_at": "2026-12-18"}, None) == date(2026, 12, 18)


def test_evaluate_answers_cli_without_confirmation_only_estimates(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from finagent import assistant, cli
    from finagent.api import service

    gold = tmp_path / "gold.jsonl"
    gold.write_text(
        '{"id": "q1", "question": "Q1?", "ticker": "EL.PA", "gold_chunk_ids": ["chunk:gold"],'
        ' "frozen_at": "2026-12-18"}\n',
        encoding="utf-8",
    )

    class FakeRetrieval:
        def __init__(self, root):
            self.chunks = CHUNKS

    calls: list[str] = []
    monkeypatch.setattr(service, "RetrievalService", FakeRetrieval)
    monkeypatch.setattr(
        assistant, "question_evidence", lambda retrieval, request: (_evidence(), [])
    )
    monkeypatch.setattr(
        "finagent.generation.OpenAIAnswerProvider.generate",
        lambda *args, **kwargs: calls.append("generate"),
    )

    result = CliRunner().invoke(cli.app, ["evaluate-answers", "--gold-file", str(gold)])

    assert result.exit_code == 0, result.output
    assert "1 generation call(s)" in result.output
    assert "No model was called" in result.output
    assert calls == []
