import os
import queue
import tempfile
import threading
import uuid

from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import StreamingResponse

from api.interviewer import Interviewer
from schemas.chat import (
    ChatRequest,
    ChatResponse,
    UnifiedChatRequest,
    ResumeStreamRequest,
    StartInterviewRequest,
    StartInterviewResponse,
    AnswerRequest,
    AnswerResponse,
    StartTechnicalInterviewRequest,
    ConcludeInterviewResponse,
    SessionInfoResponse,
    ImportQuestionsRequest,
    ImportQuestionsResponse,
    SearchQuestionsRequest,
    SearchQuestionsResponse,
)
from api.sse import (
    EVENT_STATUS,
    EVENT_CHUNK,
    EVENT_QUESTION,
    EVENT_SCORE,
    EVENT_RESULT,
    EVENT_DONE,
    EVENT_ERROR,
    format_sse,
    stream_text_chunks,
)
from services.interview_service import interview_service
from services.interview_session import InterviewStage, session_manager
from services.branch_reconstruction import SnapshotContractError
from services.database import get_default_database
from services.durable_turn import (
    DurableTurnProcessingError,
    DurableTurnProcessor,
    TurnIdempotencyConflict,
    TurnProcessingInProgress,
)
from services.agent_runtime.manual_recorder import ManualFlowRecorder
from services.observability.context import observability_trace
from services.question_bank import QuestionBank
from services.resume_parser import ResumeParser


router = APIRouter(prefix="/interview", tags=["interview"])
interviewer = Interviewer()
question_bank = QuestionBank()
resume_parser = ResumeParser()
_durable_turn_processor = None


def _get_durable_turn_processor() -> DurableTurnProcessor:
    global _durable_turn_processor
    if _durable_turn_processor is None:
        database = get_default_database()
        _durable_turn_processor = DurableTurnProcessor(
            database=database,
            session_manager=session_manager,
            interviewer=interview_service.interviewer,
        )
    return _durable_turn_processor


# 保留原有的简单对话接口（向后兼容）
@router.post("/ask", response_model=ChatResponse)
def ask(req: ChatRequest) -> ChatResponse:
    history_dicts = (
        [m.model_dump() for m in req.history] if req.history is not None else None
    )
    answer = interviewer.ask(req.question, history=history_dicts)
    return ChatResponse(answer=answer)


# ============ 面试流程接口 ============


def _streaming_headers() -> dict[str, str]:
    return {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }


def _last_ai_message(session) -> dict | None:
    for msg in reversed(session.history):
        if msg.get("role") == "ai":
            return msg
    return None


def _structured_question_payload(value) -> dict | None:
    return value if isinstance(value, dict) else None


def _question_text_from_payload(value: dict | None) -> str | None:
    if not value:
        return None
    text = value.get("text")
    return text if isinstance(text, str) and text else None


def _request_payload(model) -> dict[str, object]:
    dump = getattr(model, "model_dump", None)
    if callable(dump):
        return dump()
    return dict(getattr(model, "__dict__", {}))


def _record_sse(recorder: ManualFlowRecorder | None, chunk: str) -> str:
    if recorder is not None:
        recorder.observe_sse_chunk(chunk)
    return chunk


@router.post("/chat")
def chat_stream(req: UnifiedChatRequest):
    """统一流式对话接口（SSE）"""

    def event_generator():
        recorder = ManualFlowRecorder.for_request(
            entrypoint=req.entrypoint or "interview_chat",
            request_payload=_request_payload(req),
        )
        prepared_session = None
        prepared_error = None
        generated_session_id = None
        is_durable_turn = (
            req.entrypoint == "turn_attempt"
            or req.turn_id is not None
            or req.branch_snapshot is not None
        )

        if not is_durable_turn and req.session_id is None:
            generated_session_id = str(uuid.uuid4())
            try:
                prepared_session = session_manager.create_session(
                    session_id=generated_session_id,
                    resume_content=req.resume_content,
                    job_requirements=req.job_requirements,
                )
                prepared_session.candidate_name = req.candidate_name
                prepared_session.stage = InterviewStage.OPENING
                interview_service._save_session(prepared_session)
            except Exception as exc:
                prepared_error = exc

        trace_python_session_id = (
            (
                req.branch_snapshot.get("branch_id")
                if isinstance(req.branch_snapshot, dict)
                else None
            )
            or req.session_id
            or (prepared_session.session_id if prepared_session else generated_session_id)
        )
        with observability_trace(
            request_id=req.request_id,
            agent_run_id=req.agent_run_id,
            user_id=req.user_id,
            username=req.username,
            session_id=req.java_session_id or trace_python_session_id,
            python_session_id=trace_python_session_id,
            business_type=req.business_type or "interview",
            entrypoint=req.entrypoint or "interview_chat",
            metadata={"has_existing_session": req.session_id is not None},
        ) as trace:
            try:
                if prepared_error is not None:
                    raise prepared_error

                if is_durable_turn:
                    if not req.turn_id or not isinstance(req.branch_snapshot, dict):
                        raise SnapshotContractError(
                            "INVALID_BRANCH_SNAPSHOT",
                            "Durable turn requires turn_id and branch_snapshot",
                        )
                    # 追问等可见文本边生成边推（真流式）：处理在工作线程执行，
                    # LLM delta 经队列回到本生成器；结果事件仍一次性携带权威数据。
                    delta_queue: queue.Queue = queue.Queue()

                    def _run_durable_turn():
                        try:
                            outcome = _get_durable_turn_processor().process(
                                turn_id=req.turn_id,
                                snapshot_payload=req.branch_snapshot,
                                candidate_answer=req.message,
                                on_delta=lambda piece: delta_queue.put(("chunk", piece)),
                            )
                            delta_queue.put(("result", outcome))
                        except BaseException as exc:  # noqa: BLE001 - 原样回传给 SSE 层
                            delta_queue.put(("error", exc))

                    threading.Thread(
                        target=_run_durable_turn,
                        name=f"durable-turn-{req.turn_id}",
                        daemon=True,
                    ).start()

                    delta_seen = False
                    while True:
                        kind, payload = delta_queue.get()
                        if kind == "chunk":
                            delta_seen = True
                            yield _record_sse(
                                recorder,
                                format_sse(
                                    EVENT_CHUNK,
                                    {"content": payload, "turn_id": req.turn_id},
                                ),
                            )
                            continue
                        if kind == "result":
                            durable_result = payload
                            break
                        raise payload

                    turn_metadata = {"turn_id": req.turn_id}
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_STATUS,
                            {
                                "session_id": durable_result.python_session_id,
                                "stage": durable_result.next_stage,
                                **turn_metadata,
                            },
                        ),
                    )
                    if durable_result.score is not None:
                        yield _record_sse(
                            recorder,
                            format_sse(
                                EVENT_SCORE,
                                {
                                    "score": durable_result.score,
                                    "feedback": durable_result.feedback or "",
                                    "is_followup": durable_result.is_followup,
                                    **turn_metadata,
                                },
                            ),
                        )
                    if durable_result.question:
                        yield _record_sse(
                            recorder,
                            format_sse(
                                EVENT_QUESTION,
                                {
                                    "question": durable_result.question,
                                    "next_stage": durable_result.next_stage,
                                    **turn_metadata,
                                },
                            ),
                        )
                    if durable_result.final_message:
                        # 真 chunk 已在处理中实时推送；此处只补发
                        # 未产生任何 delta 的场景（题池/技术题等非 LLM 文本），
                        # 保证旧协议消费方仍能收齐全文。
                        if not delta_seen:
                            for piece in stream_text_chunks(durable_result.final_message):
                                yield _record_sse(
                                    recorder,
                                    format_sse(
                                        EVENT_CHUNK,
                                        {"content": piece, **turn_metadata},
                                    ),
                                )
                    result_payload = {
                        "next_stage": durable_result.next_stage,
                        "post_turn_state": durable_result.post_turn_state.model_dump(mode="json"),
                        **turn_metadata,
                    }
                    if durable_result.next_question:
                        result_payload["next_question"] = durable_result.next_question
                    if durable_result.question:
                        result_payload["question"] = durable_result.question
                    yield _record_sse(
                        recorder,
                        format_sse(EVENT_RESULT, result_payload),
                    )
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_DONE,
                            {
                                "stage": durable_result.next_stage,
                                "is_interview_complete": durable_result.interview_complete,
                                **turn_metadata,
                            },
                        ),
                    )
                    return

                if req.session_id:
                    session = interview_service.get_session(req.session_id)
                    if not session:
                        trace.mark_error("SESSION_NOT_FOUND", f"会话不存在: {req.session_id}")
                        yield _record_sse(
                            recorder,
                            format_sse(
                                EVENT_ERROR,
                                {"code": "SESSION_NOT_FOUND", "message": f"会话不存在: {req.session_id}"},
                            ),
                        )
                        return
                else:
                    session = prepared_session

                current_stage = session.stage
                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_STATUS,
                        {"session_id": session.session_id, "stage": current_stage.value},
                    ),
                )

                score = None
                feedback = None
                is_followup = False
                next_question = None
                question_payload = None
                next_stage = current_stage.value
                final_message = None

                if req.session_id is None:
                    try:
                        opening = interview_service.interviewer.generate_opening(
                            session.resume_content or "",
                            session.job_requirements,
                        )
                    except Exception:
                        opening = "您好，欢迎参加本次面试。接下来我们将按流程进行，请先放松并准备开始。"

                    session.add_message("system", opening)
                    interview_service._save_session(session)
                    final_message = opening

                elif current_stage == InterviewStage.OPENING:
                    result = interview_service.handle_opening_response(session.session_id)
                    next_question = result.get("question")
                    question_payload = _structured_question_payload(result.get("question"))
                    next_stage = result.get("stage", current_stage.value)
                    final_message = _question_text_from_payload(question_payload) or next_question

                elif current_stage == InterviewStage.SELF_INTRO:
                    result = interview_service.handle_self_introduction(session.session_id, req.message)
                    next_question = result.get("question")
                    question_payload = _structured_question_payload(result.get("question"))
                    next_stage = result.get("stage", current_stage.value)
                    final_message = _question_text_from_payload(question_payload) or next_question

                elif current_stage == InterviewStage.PROJECT_QNA:
                    result = interview_service.handle_project_answer(session.session_id, req.message)
                    score = result.get("score")
                    feedback = result.get("feedback")
                    is_followup = bool(result.get("qa_record", {}).get("is_followup", False))
                    next_question = result.get("next_question")
                    question_payload = _structured_question_payload(result.get("question"))
                    next_stage = result.get("stage", current_stage.value)
                    final_message = (
                        _question_text_from_payload(question_payload)
                        or next_question
                        or result.get("message", "")
                    )
                    if result.get("message") and final_message == next_question:
                        final_message = f"{result['message']}\n\n{next_question}"

                elif current_stage == InterviewStage.TECHNICAL_QNA:
                    result = interview_service.handle_technical_answer(session.session_id, req.message)
                    score = result.get("score")
                    feedback = result.get("feedback")
                    is_followup = bool(result.get("qa_record", {}).get("is_followup", False))
                    next_question = result.get("next_question")
                    question_payload = _structured_question_payload(result.get("question"))
                    next_stage = result.get("stage", current_stage.value)
                    final_message = _question_text_from_payload(question_payload) or next_question or result.get("message", "")

                else:
                    next_stage = InterviewStage.CONCLUDED.value
                    final_message = "当前面试已结束。"

                if score is not None:
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_SCORE,
                            {
                                "score": int(score),
                                "feedback": feedback or "",
                                "is_followup": is_followup,
                            },
                        ),
                    )

                if question_payload:
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_QUESTION,
                            {
                                "question": question_payload,
                                "next_stage": str(next_stage),
                            },
                        ),
                    )

                if final_message:
                    for piece in stream_text_chunks(str(final_message)):
                        yield _record_sse(
                            recorder,
                            format_sse(EVENT_CHUNK, {"content": piece}),
                        )

                result_payload: dict[str, object] = {"next_stage": str(next_stage)}
                if question_payload:
                    result_payload["question"] = question_payload
                if final_message:
                    result_payload["next_question"] = str(final_message)
                yield _record_sse(recorder, format_sse(EVENT_RESULT, result_payload))

                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_DONE,
                        {
                            "stage": next_stage,
                            "is_interview_complete": next_stage == InterviewStage.CONCLUDED.value,
                        },
                    ),
                )
            except SnapshotContractError as exc:
                trace.mark_error(exc.code, "Durable branch snapshot was rejected")
                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_ERROR,
                        {"code": exc.code, "message": "分支快照无效或版本不受支持"},
                    ),
                )
            except TurnIdempotencyConflict:
                trace.mark_error("TURN_IDEMPOTENCY_CONFLICT", "Durable turn payload conflict")
                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_ERROR,
                        {"code": "TURN_IDEMPOTENCY_CONFLICT", "message": "Turn ID 已用于不同请求"},
                    ),
                )
            except TurnProcessingInProgress:
                trace.mark_error("TURN_PROCESSING_IN_PROGRESS", "Durable turn is already processing")
                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_ERROR,
                        {"code": "TURN_PROCESSING_IN_PROGRESS", "message": "Turn 正在处理中"},
                    ),
                )
            except DurableTurnProcessingError:
                trace.mark_error("TURN_PROCESSING_FAILED", "Durable turn processing failed")
                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_ERROR,
                        {"code": "TURN_PROCESSING_FAILED", "message": "Turn 处理失败，可安全重试"},
                    ),
                )
            except ValueError as exc:
                if is_durable_turn:
                    trace.mark_error("TURN_PROCESSING_FAILED", "Durable turn processing failed")
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_ERROR,
                            {"code": "TURN_PROCESSING_FAILED", "message": "Turn 处理失败，可安全重试"},
                        ),
                    )
                    return
                trace.mark_error("BAD_REQUEST", str(exc))
                yield _record_sse(
                    recorder,
                    format_sse(EVENT_ERROR, {"code": "BAD_REQUEST", "message": str(exc)}),
                )
            except Exception as exc:
                if is_durable_turn:
                    trace.mark_error("TURN_PROCESSING_FAILED", "Durable turn processing failed")
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_ERROR,
                            {"code": "TURN_PROCESSING_FAILED", "message": "Turn 处理失败，可安全重试"},
                        ),
                    )
                    return
                trace.mark_error("INTERNAL_ERROR", str(exc))
                yield _record_sse(
                    recorder,
                    format_sse(EVENT_ERROR, {"code": "INTERNAL_ERROR", "message": str(exc)}),
                )
            finally:
                if recorder is not None:
                    recorder.finish()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=_streaming_headers(),
    )


@router.post("/resume")
def resume_stream(req: ResumeStreamRequest):
    """恢复会话状态（SSE）"""

    def event_generator():
        recorder = ManualFlowRecorder.for_request(
            entrypoint=req.entrypoint or "interview_resume",
            request_payload=_request_payload(req),
        )
        with observability_trace(
            request_id=req.request_id,
            agent_run_id=req.agent_run_id,
            user_id=req.user_id,
            username=req.username,
            session_id=req.java_session_id or req.session_id,
            python_session_id=req.session_id,
            business_type=req.business_type or "interview",
            entrypoint=req.entrypoint or "interview_resume",
            metadata={"resume": True},
        ) as trace:
            try:
                session = interview_service.get_session(req.session_id)
                if not session:
                    trace.mark_error("SESSION_NOT_FOUND", f"会话不存在: {req.session_id}")
                    yield _record_sse(
                        recorder,
                        format_sse(
                            EVENT_ERROR,
                            {"code": "SESSION_NOT_FOUND", "message": f"会话不存在: {req.session_id}"},
                        ),
                    )
                    return

                stage = session.stage.value
                yield _record_sse(
                    recorder,
                    format_sse(EVENT_STATUS, {"session_id": session.session_id, "stage": stage}),
                )

                last_message = _last_ai_message(session)
                if last_message:
                    question_payload = _structured_question_payload(last_message.get("question"))
                    last_question = last_message.get("content") or _question_text_from_payload(question_payload)
                    if question_payload:
                        yield _record_sse(
                            recorder,
                            format_sse(
                                EVENT_QUESTION,
                                {
                                    "question": question_payload,
                                    "next_stage": stage,
                                },
                            ),
                        )
                    if last_question:
                        for piece in stream_text_chunks(str(last_question)):
                            yield _record_sse(
                                recorder,
                                format_sse(EVENT_CHUNK, {"content": piece}),
                            )
                    result_payload: dict[str, object] = {"next_stage": stage}
                    if last_question:
                        result_payload["next_question"] = str(last_question)
                    if question_payload:
                        result_payload["question"] = question_payload
                    yield _record_sse(recorder, format_sse(EVENT_RESULT, result_payload))
                else:
                    yield _record_sse(recorder, format_sse(EVENT_RESULT, {"next_stage": stage}))

                yield _record_sse(
                    recorder,
                    format_sse(
                        EVENT_DONE,
                        {
                            "stage": stage,
                            "is_interview_complete": stage == InterviewStage.CONCLUDED.value,
                        },
                    ),
                )
            except Exception as exc:
                trace.mark_error("RESUME_ERROR", str(exc))
                yield _record_sse(
                    recorder,
                    format_sse(EVENT_ERROR, {"code": "RESUME_ERROR", "message": str(exc)}),
                )
            finally:
                if recorder is not None:
                    recorder.finish()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=_streaming_headers(),
    )

@router.post("/start", response_model=StartInterviewResponse)
def start_interview(req: StartInterviewRequest) -> StartInterviewResponse:
    """开始新的面试"""
    session = interview_service.start_interview(
        resume_content=req.resume_content,
        job_requirements=req.job_requirements,
        candidate_name=req.candidate_name,
    )
    
    # 获取开场白（最后一个system消息）
    opening = ""
    for msg in reversed(session.history):
        if msg.get("role") == "system":
            opening = msg.get("content", "")
            break
    
    return StartInterviewResponse(
        session_id=session.session_id,
        opening=opening,
        stage=session.stage.value,
    )


@router.post("/upload-resume")
async def upload_resume(file: UploadFile = File(...)) -> dict[str, object]:
    """上传简历文件（PDF或文本）"""
    try:
        # 读取文件内容
        content = await file.read()
        filename = file.filename or ""
        file_extension = os.path.splitext(filename)[1]
        
        # 解析简历
        resume_text = resume_parser.parse_content(content, file_extension)
        
        return {
            "success": True,
            "resume_content": resume_text,
            "filename": file.filename,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"解析简历失败: {str(e)}")


@router.post("/{session_id}/opening-response", response_model=AnswerResponse)
def handle_opening_response(session_id: str) -> AnswerResponse:
    """处理开场后的响应，进入自我介绍环节"""
    try:
        result = interview_service.handle_opening_response(session_id)
        return AnswerResponse(
            question=result["question"],
            stage=result["stage"],
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{session_id}/self-introduction", response_model=AnswerResponse)
def handle_self_introduction(session_id: str, req: AnswerRequest) -> AnswerResponse:
    """处理自我介绍，进入项目提问环节"""
    try:
        result = interview_service.handle_self_introduction(
            session_id,
            req.answer,
        )
        return AnswerResponse(
            question=result["question"],
            stage=result["stage"],
            message=f"目标问题数: {result.get('target_questions', 5)}",
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{session_id}/project-answer", response_model=AnswerResponse)
def handle_project_answer(session_id: str, req: AnswerRequest) -> AnswerResponse:
    """处理项目问题回答"""
    try:
        result = interview_service.handle_project_answer(
            session_id,
            req.answer,
        )
        return AnswerResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{session_id}/start-technical", response_model=AnswerResponse)
def start_technical_interview(
    session_id: str,
    req: StartTechnicalInterviewRequest,
) -> AnswerResponse:
    """开始技术面试环节"""
    try:
        result = interview_service.start_technical_interview(
            session_id,
            req.question_types,
            req.counts,
        )
        return AnswerResponse(
            question=result["question"],
            stage=result["stage"],
            remaining_questions=result.get("remaining_questions", 0),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{session_id}/technical-answer", response_model=AnswerResponse)
def handle_technical_answer(session_id: str, req: AnswerRequest) -> AnswerResponse:
    """处理技术问题回答"""
    try:
        result = interview_service.handle_technical_answer(
            session_id,
            req.answer,
        )
        return AnswerResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{session_id}/conclude", response_model=ConcludeInterviewResponse)
def conclude_interview(session_id: str) -> ConcludeInterviewResponse:
    """总结面试"""
    try:
        result = interview_service.conclude_interview(session_id)
        return ConcludeInterviewResponse(**result)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/{session_id}/info", response_model=SessionInfoResponse)
def get_session_info(session_id: str) -> SessionInfoResponse:
    """获取会话信息"""
    session = interview_service.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    last_question = None 
    for msg in reversed(session.history):
        if msg.get("role") == "ai":
            last_question = msg.get("content")
            break
    
    return SessionInfoResponse(
        session_id=session.session_id,
        candidate_name=session.candidate_name,
        stage=session.stage.value,
        project_questions_count=session.project_questions_count,
        target_project_questions=session.target_project_questions,
        technical_questions_count=len(session.technical_qa_list),
        final_score=session.final_score,
        created_at=session.created_at,
        updated_at=session.updated_at,
        last_question=last_question,
        project_questions_pool=session.project_questions_pool,
    )


# ============ 问题库管理接口 ============

@router.post("/questions/import", response_model=ImportQuestionsResponse)
async def import_questions(file: UploadFile = File(...)) -> ImportQuestionsResponse:
    """导入面试题文件（PDF或文本）"""
    try:
        # 保存临时文件
        filename = file.filename or ""
        with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(filename)[1]) as tmp_file:
            content = await file.read()
            tmp_file.write(content)
            tmp_path = tmp_file.name
        
        try:
            # 导入问题
            count = question_bank.import_question_file(tmp_path)
            return ImportQuestionsResponse(
                success=True,
                count=count,
                message=f"成功导入 {count} 个问题片段",
            )
        finally:
            # 清理临时文件
            os.unlink(tmp_path)
            
    except Exception as e:
        return ImportQuestionsResponse(
            success=False,
            count=0,
            message=f"导入失败: {str(e)}",
        )


@router.get("/questions/count")
def get_question_count() -> dict[str, int]:
    """获取问题库中的问题总数"""
    count = question_bank.get_question_count()
    return {"count": count}


@router.post("/questions/search", response_model=SearchQuestionsResponse)
def search_questions(req: SearchQuestionsRequest) -> SearchQuestionsResponse:
    """搜索问题"""
    results = question_bank.search_questions(
        query=req.query,
        job_requirements=req.job_requirements,
        question_types=req.question_types,
        k=req.k,
    )
    return SearchQuestionsResponse(
        count=len(results),
        questions=[{"content": doc.page_content, "metadata": doc.metadata} for doc in results],
    )
