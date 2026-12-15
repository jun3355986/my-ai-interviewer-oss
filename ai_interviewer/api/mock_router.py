"""模拟面试（AI 代答）接口。

真实面试流程仍由 Java durable-turn 管线驱动；这里只提供无状态的
候选人回答生成，供 Flutter MockAutoDriver 在轮到候选人时调用。
"""

import logging
import queue
import threading
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from api.sse import EVENT_CHUNK, EVENT_DONE, EVENT_ERROR, EVENT_RESULT, format_sse
from schemas.mock import MockCandidateAnswerRequest, MockCandidateAnswerResponse
from services.mock_candidate import MockCandidate
from services.observability.context import observability_trace

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/interview/mock", tags=["mock-interview"])

_candidate: Optional[MockCandidate] = None


def _get_candidate() -> MockCandidate:
    global _candidate
    if _candidate is None:
        _candidate = MockCandidate()
    return _candidate


@router.post("/candidate-answer", response_model=MockCandidateAnswerResponse)
def candidate_answer(req: MockCandidateAnswerRequest) -> MockCandidateAnswerResponse:
    """为模拟面试生成候选人回答（无状态，不创建会话）。"""
    with observability_trace(
        request_id=req.request_id,
        session_id=req.java_session_id,
        python_session_id=req.java_session_id,
        business_type="mock_interview",
        entrypoint="mock_candidate_answer",
        metadata={"question_type": req.question_type},
    ):
        answer = _get_candidate().generate_answer(
            question=req.question,
            question_type=req.question_type,
            resume_content=req.resume_content,
            job_requirements=req.job_requirements,
            candidate_name=req.candidate_name,
            recent_history=req.recent_history,
        )
    return MockCandidateAnswerResponse(answer=answer)


@router.post(
    "/candidate-answer/stream",
    response_class=StreamingResponse,
)
def candidate_answer_stream(req: MockCandidateAnswerRequest):
    """候选人回答流式版（media_type=text/event-stream）：
    LLM 边生成边以 SSE `chunk` 推送，完整回答仍以 `result` 事件为准
    （answer 字段与旧 JSON 端点一致），错误以 `error` 事件收尾。"""

    def event_generator():
        delta_queue: "queue.Queue[tuple[str, str]]" = queue.Queue()
        result_holder: dict[str, object] = {}

        def run():
            try:
                answer = _get_candidate().generate_answer(
                    question=req.question,
                    question_type=req.question_type,
                    resume_content=req.resume_content,
                    job_requirements=req.job_requirements,
                    candidate_name=req.candidate_name,
                    recent_history=req.recent_history,
                    on_delta=lambda piece: delta_queue.put(("delta", piece)),
                )
                result_holder["answer"] = answer
                delta_queue.put(("done", ""))
            except Exception as exc:  # noqa: BLE001 - 错误经 SSE error 事件回传
                delta_queue.put(("error", str(exc)))

        with observability_trace(
            request_id=req.request_id,
            session_id=req.java_session_id,
            python_session_id=req.java_session_id,
            business_type="mock_interview",
            entrypoint="mock_candidate_answer_stream",
            metadata={"question_type": req.question_type},
        ):
            threading.Thread(target=run, daemon=True).start()
            while True:
                kind, payload = delta_queue.get()
                if kind == "delta":
                    yield format_sse(EVENT_CHUNK, {"content": payload})
                    continue
                if kind == "done":
                    yield format_sse(EVENT_RESULT, {"answer": result_holder["answer"]})
                    yield format_sse(EVENT_DONE, {})
                    return
                yield format_sse(
                    EVENT_ERROR,
                    {"code": "MOCK_CANDIDATE_FAILED", "message": payload},
                )
                return

    return StreamingResponse(event_generator(), media_type="text/event-stream")
