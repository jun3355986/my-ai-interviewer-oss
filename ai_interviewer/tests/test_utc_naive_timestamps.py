"""会话时间统一 naive UTC 的回归测试。

背景：interview_records / turn_ledger 曾用本地时区 naive datetime.now()，
服务跑在容器（TZ=UTC）与本机（+8）时语义漂移 8 小时，无法与
t_ai_llm_call.started_at（UTC）对齐（评测计划阶段 0 发现）。
"""
import os
from datetime import datetime, timezone

os.environ.setdefault("AZURE_OPENAI_API_KEY", "unit-test-valid-looking-key")

from services.database import InterviewDatabase, InterviewRecord, TurnLedgerRecord
from services.interview_session import (
    InterviewSession,
    InterviewStage,
    QuestionAnswer,
    utc_now,
)


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _assert_naive_utc(value):
    """列里是 naive UTC datetime；JSON 列里是 ISO 字符串（同样必须是 UTC）。"""
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        assert parsed.tzinfo is None
        assert abs((_utc_now_naive() - parsed).total_seconds()) < 5
        return
    assert value.tzinfo is None
    assert abs((_utc_now_naive() - value).total_seconds()) < 5


def test_session_and_qa_defaults_are_naive_utc():
    qa = QuestionAnswer(question="问题", answer="回答")
    _assert_naive_utc(qa.timestamp)

    session = InterviewSession(session_id="utc-check")
    _assert_naive_utc(session.created_at)
    _assert_naive_utc(session.updated_at)

    session.add_message("human", "回答")
    _assert_naive_utc(session.updated_at)


def test_database_roundtrip_keeps_naive_utc(tmp_path):
    database = InterviewDatabase(tmp_path / "interviews.db")
    session = InterviewSession(
        session_id="utc-roundtrip",
        resume_content="简历",
        stage=InterviewStage.PROJECT_QNA,
    )
    session.add_project_qa(QuestionAnswer(question="问题", answer="回答", score=80))

    database.save_session(session)
    row = database.session()
    try:
        record = row.get(InterviewRecord, "utc-roundtrip")
        _assert_naive_utc(record.created_at)
        _assert_naive_utc(record.updated_at)
        _assert_naive_utc(record.project_qa_list[0]["timestamp"])
    finally:
        row.close()
        database.close()


def test_turn_ledger_defaults_are_naive_utc(tmp_path):
    database = InterviewDatabase(tmp_path / "ledger.db")
    db_session = database.session()
    try:
        record = TurnLedgerRecord(
            turn_id="turn-utc",
            input_hash="hash",
            status="COMPLETED",
        )
        db_session.add(record)
        db_session.commit()
        _assert_naive_utc(record.created_at)
        _assert_naive_utc(record.updated_at)
    finally:
        db_session.close()
        database.close()
