import json
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from api.mock_router import router as mock_router
from schemas.mock import MockCandidateHistoryItem
from services.mock_candidate import (
    MockCandidate,
    build_candidate_context,
    candidate_system_prompt,
)


@dataclass
class FakeAiMessage:
    content: str
    usage_metadata: dict
    response_metadata: dict


class FakeLlm:
    """记录调用并返回固定回答的假 LLM。"""

    def __init__(self, response="这是一个候选人回答。"):
        self.response = response
        self.prompt_texts = []

    def invoke(self, prompt_value):
        self.prompt_texts.append(prompt_value.to_string())
        return FakeAiMessage(
            content=self.response,
            usage_metadata={"input_tokens": 1, "output_tokens": 1},
            response_metadata={},
        )


class StreamingFakeLlm(FakeLlm):
    """支持 stream() 的假 LLM：按固定切片流式产出回答。"""

    def __init__(self, response="这是一个候选人回答。", chunk_size=4):
        super().__init__(response)
        self.chunk_size = chunk_size

    def stream(self, prompt_value):
        self.prompt_texts.append(prompt_value.to_string())
        for index in range(0, len(self.response), self.chunk_size):
            yield FakeAiMessage(
                content=self.response[index : index + self.chunk_size],
                usage_metadata={"input_tokens": 1, "output_tokens": 1},
                response_metadata={},
            )


def test_build_candidate_context_contains_resume_and_job():
    context = build_candidate_context("五年 Java 经验简历", "Java 高级开发", None)
    assert "五年 Java 经验简历" in context
    assert "Java 高级开发" in context


def test_build_candidate_context_keeps_recent_history_only():
    history = [
        MockCandidateHistoryItem(question=f"问题{i}", answer=f"回答{i}")
        for i in range(5)
    ]
    context = build_candidate_context("简历", None, history)
    # 只保留最近 3 条问答，避免 prompt 无限膨胀。
    assert "问题4" in context and "回答4" in context
    assert "问题2" in context and "回答2" in context
    assert "问题0" not in context and "问题1" not in context


def test_system_prompt_per_question_type():
    intro = candidate_system_prompt("self_introduction")
    project = candidate_system_prompt("project")
    technical = candidate_system_prompt("technical")
    assert "自我介绍" in intro
    assert "项目经验" in project
    assert "技术面试" in technical


def test_generate_answer_passes_question_and_context_to_llm():
    llm = FakeLlm(response="候选人回答内容")
    candidate = MockCandidate(llm=llm)
    answer = candidate.generate_answer(
        question="请介绍一个你解决过的线上问题",
        question_type="project",
        resume_content="电商订单系统经验",
        job_requirements="熟悉消息队列",
        recent_history=[
            MockCandidateHistoryItem(question="自我介绍一下", answer="我是张三")
        ],
    )
    assert answer == "候选人回答内容"
    assert len(llm.prompt_texts) == 1
    prompt_text = llm.prompt_texts[0]
    assert "请介绍一个你解决过的线上问题" in prompt_text
    assert "电商订单系统经验" in prompt_text
    assert "熟悉消息队列" in prompt_text
    assert "我是张三" in prompt_text
    assert "项目经验" in prompt_text  # project 类型的 system prompt


def test_generate_answer_allows_literal_braces_in_json_resume():
    """JSON 简历（parsed_content）含 `{"age": ...}` 时不能被当成模板变量。"""
    llm = FakeLlm(response="候选人回答内容")
    candidate = MockCandidate(llm=llm)
    answer = candidate.generate_answer(
        question='介绍一下 {"age"} 相关经验 {name}',
        question_type="project",
        resume_content='{"name": "张三", "age": 28, "projects": [{"repo": "x"}]}',
    )
    assert answer == "候选人回答内容"
    prompt_text = llm.prompt_texts[0]
    assert '{"name": "张三", "age": 28' in prompt_text
    assert '介绍一下 {"age"} 相关经验 {name}' in prompt_text


def test_generate_answer_stream_calls_on_delta_and_returns_full_text():
    llm = StreamingFakeLlm(response="流式候选人回答内容", chunk_size=2)
    candidate = MockCandidate(llm=llm)
    deltas: list[str] = []
    answer = candidate.generate_answer(
        question="请介绍一个项目难点",
        question_type="project",
        resume_content="电商订单系统经验",
        on_delta=deltas.append,
    )
    assert answer == "流式候选人回答内容"
    assert "".join(deltas) == "流式候选人回答内容"
    assert len(deltas) > 1  # 确实逐块回调而非一次性
    assert "项目难点" in llm.prompt_texts[0]


def test_mock_candidate_answer_stream_endpoint_emits_chunks_then_result():
    """SSE 流式端点：chunk 事件逐块推送，result 事件携带完整回答。"""
    import api.mock_router as mock_router_module
    from fastapi import FastAPI

    streaming_llm = StreamingFakeLlm(response="分块生成的候选人回答", chunk_size=3)
    mock_router_module._candidate = MockCandidate(llm=streaming_llm)
    app = FastAPI()
    app.include_router(mock_router)
    try:
        client = TestClient(app)
        with client.stream(
            "POST",
            "/interview/mock/candidate-answer/stream",
            json={
                "question": "请介绍项目难点",
                "question_type": "project",
                "resume_content": "简历内容",
            },
        ) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            events: list[tuple[str, dict]] = []
            event_name = None
            for line in response.iter_lines():
                if line.startswith("event:"):
                    event_name = line[len("event:") :].strip()
                elif line.startswith("data:") and event_name:
                    events.append(
                        (event_name, json.loads(line[len("data:") :].strip()))
                    )
                    event_name = None

        kinds = [name for name, _ in events]
        assert "result" in kinds and "done" in kinds
        deltas = [data["content"] for name, data in events if name == "chunk"]
        assert len(deltas) > 1
        assert "".join(deltas) == "分块生成的候选人回答"
        result_event = next(data for name, data in events if name == "result")
        assert result_event["answer"] == "分块生成的候选人回答"
    finally:
        mock_router_module._candidate = None
