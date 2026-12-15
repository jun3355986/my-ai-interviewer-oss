"""interview_records 会话缓存 7 天 TTL 的回归测试。

背景：该表只是可替换缓存（durable 链路每个 turn 由 Java 快照重建），
此前只写不删会永久累积；现约定 7 天有效，过期行按不存在处理并顺手清除。
"""
import os
from datetime import timedelta

os.environ.setdefault("AZURE_OPENAI_API_KEY", "unit-test-valid-looking-key")

from sqlalchemy import text

from services.database import InterviewDatabase, InterviewRecord, SESSION_CACHE_TTL
from services.interview_session import InterviewSession, InterviewStage, SessionManager, utc_now


def _save_session(database: InterviewDatabase, session_id: str, resume: str = "简历内容") -> None:
    database.save_session(
        InterviewSession(
            session_id=session_id,
            resume_content=resume,
            stage=InterviewStage.PROJECT_QNA,
        )
    )


def _backdate_updated_at(database: InterviewDatabase, session_id: str, age: timedelta) -> None:
    with database.engine.begin() as connection:
        connection.execute(
            text("UPDATE interview_records SET updated_at = :ts WHERE id = :id"),
            {"ts": utc_now() - age, "id": session_id},
        )


def test_ttl_constant_is_seven_days():
    assert SESSION_CACHE_TTL == timedelta(days=7)


def test_expired_cache_row_is_not_loaded_and_gets_deleted(tmp_path):
    database = InterviewDatabase(tmp_path / "interviews.db")
    try:
        _save_session(database, "expired-session")
        _backdate_updated_at(database, "expired-session", SESSION_CACHE_TTL + timedelta(minutes=1))

        manager = SessionManager(database=database)
        assert manager.get_session("expired-session") is None

        with database.session() as db:
            assert db.get(InterviewRecord, "expired-session") is None
    finally:
        database.close()


def test_fresh_cache_row_is_still_loaded(tmp_path):
    database = InterviewDatabase(tmp_path / "interviews.db")
    try:
        _save_session(database, "fresh-session", resume="新简历")
        _backdate_updated_at(database, "fresh-session", timedelta(days=6))

        manager = SessionManager(database=database)
        session = manager.get_session("fresh-session")

        assert session is not None
        assert session.resume_content == "新简历"
    finally:
        database.close()


def test_purge_keeps_fresh_and_removes_expired_rows(tmp_path):
    database = InterviewDatabase(tmp_path / "interviews.db")
    try:
        _save_session(database, "keep-me")
        _save_session(database, "drop-me")
        _backdate_updated_at(database, "drop-me", timedelta(days=8))

        removed = database.purge_expired_sessions()

        assert removed >= 1
        with database.session() as db:
            assert db.get(InterviewRecord, "keep-me") is not None
            assert db.get(InterviewRecord, "drop-me") is None
    finally:
        database.close()


def test_init_db_sweeps_expired_rows_on_startup(tmp_path):
    db_path = tmp_path / "interviews.db"
    database = InterviewDatabase(db_path)
    _save_session(database, "stale-session")
    _backdate_updated_at(database, "stale-session", timedelta(days=9))
    database.close()

    # 重新初始化（模拟服务重启）时清扫过期行。
    reopened = InterviewDatabase(db_path)
    try:
        with reopened.session() as db:
            assert db.get(InterviewRecord, "stale-session") is None
    finally:
        reopened.close()
