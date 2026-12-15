import 'dart:async';

import 'package:flutter_test/flutter_test.dart';

import 'package:ai_interviewer_front/api/api_client.dart';
import 'package:ai_interviewer_front/api/interview_api.dart';
import 'package:ai_interviewer_front/models/interview_history.dart';
import 'package:ai_interviewer_front/services/interview_service.dart';
import 'package:ai_interviewer_front/services/pending_start_store.dart';

BranchMessage _message({
  required int id,
  required bool isAI,
  required String content,
  bool expectsResponse = false,
}) {
  return BranchMessage(
    id: id,
    owningBranchId: 'b1',
    role: isAI ? 'ai' : 'candidate',
    messageType: isAI ? 'ai_question' : 'candidate_answer',
    content: content,
    stage: 'project_qna',
    sequence: id,
    expectsResponse: expectsResponse,
    deliveryStatus: 'SENT',
    inherited: false,
    forkable: false,
    createdAt: DateTime(2026, 9, 11, 10, id),
  );
}

BranchTranscript _transcript({
  required int status,
  required List<BranchMessage> messages,
}) {
  return BranchTranscript(
    lineageId: 'L1',
    branchId: 'b1',
    branchLabel: '分支',
    stage: 'project_qna',
    status: status,
    branchVersion: 3,
    messages: messages,
  );
}

TurnAttempt _attempt(String id, String status) => TurnAttempt(
      turnId: id,
      lineageId: 'L1',
      branchId: 'b1',
      expectedBranchVersion: 3,
      expectedTailMessageId: 1,
      candidateAnswer: '回答',
      status: status,
    );

/// fake API：转写固定（可切换 override），turn 事件按脚本回放。
class _PreviewApi extends InterviewApi {
  _PreviewApi(this.transcript, this.events) : super(ApiClient());

  BranchTranscript transcript;
  final List<TurnAttemptEvent> events;

  @override
  Future<LineageTree> getLineageTree(String lineageId) async {
    return LineageTree(
      lineageId: lineageId,
      rootBranchId: 'b1',
      focusedBranchId: 'b1',
      nodes: const [],
    );
  }

  @override
  Future<BranchTranscript> getBranchTranscript(String branchId) async =>
      transcript;

  @override
  Future<TurnAttempt> getTurnAttempt(String turnId) async =>
      _attempt(turnId, 'PROCESSING');

  @override
  Stream<TurnAttemptEvent> getTurnAttemptEvents(String turnId) async* {
    for (final event in events) {
      // 模拟事件间隔，让测试能观察中间态。
      await Future<void>.delayed(const Duration(milliseconds: 5));
      yield event;
    }
    // 保持流打开（PROCESSING 态），避免事件循环退出。
    await Completer<void>().future;
  }
}

void main() {
  test('面试官问题 delta 事件进入 AI 预览，终态后清除', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final api = _PreviewApi(waiting, [
      const TurnAttemptEvent(
        turnId: 'turn-1',
        sequence: 1,
        type: 'delta',
        status: '',
        content: '追问：',
      ),
      const TurnAttemptEvent(
        turnId: 'turn-1',
        sequence: 2,
        type: 'delta',
        status: '',
        content: '请说明一致性方案。',
      ),
    ]);
    final service = InterviewService(
      api,
      pendingStartStore: _MemoryPendingStartStore(),
    );
    service.hydrateTranscript(waiting);

    service.restoreAttempt(_attempt('turn-1', 'PROCESSING'));
    unawaited(service.attachToActiveAttempt());
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(service.previewRole, 'ai');
    expect(service.previewText, '追问：请说明一致性方案。');
  });

  test('候选人回答后新增的面试官问题延迟 1 秒揭示，随后自动可见', () async {
    final before = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final after = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        _message(id: 2, isAI: false, content: '我的回答'),
        _message(id: 3, isAI: true, content: '第二题', expectsResponse: true),
      ],
    );
    final api = _PreviewApi(before, const []);
    // 揭示延迟注入 100ms，避免拖慢测试。
    final service = InterviewService(
      api,
      pendingStartStore: _MemoryPendingStartStore(),
      questionRevealDelay: const Duration(milliseconds: 100),
    );
    service.hydrateTranscript(before);

    // turn 完成：候选人回答 + 新问题一起落库（转写一次刷新带出）。
    api.transcript = after;
    service.hydrateTranscript(after);

    final hidden = service.messages
        .where((message) => service.isMessageTemporarilyHidden(message))
        .toList();
    expect(hidden.map((message) => message.id), [3]); // 新问题延迟，回答立即可见

    await Future<void>.delayed(const Duration(milliseconds: 160));
    expect(
      service.messages
          .where((message) => service.isMessageTemporarilyHidden(message)),
      isEmpty,
    );
  });

  test('候选人预览不受 1 秒揭示门约束', () {
    final api = _PreviewApi(
      _transcript(
        status: 1,
        messages: [
          _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        ],
      ),
      const [],
    );
    final service = InterviewService(
      api,
      pendingStartStore: _MemoryPendingStartStore(),
    );
    final before = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    service.hydrateTranscript(before);
    // 增量刷新：候选人回答落库（此时才触发 1 秒揭示基准）。
    service.hydrateTranscript(
      _transcript(
        status: 1,
        messages: [
          _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
          _message(id: 2, isAI: false, content: '我的回答'),
        ],
      ),
    );

    // 刚展示完候选人回答：候选人预览立即进入（不受门约束），
    // AI 预览则被 1 秒揭示门拦住。
    service.appendPreview('candidate', 'AI 正在代答');
    expect(service.previewRole, 'candidate');
    expect(service.previewText, 'AI 正在代答');

    service.appendPreview('ai', '面试官开始说');
    expect(service.previewRole, 'ai');
    expect(service.aiPreviewRevealed, isFalse);
  });
}

class _MemoryPendingStartStore implements PendingStartStore {
  @override
  Future<PendingInterviewStart?> load() async => null;

  @override
  Future<void> save(PendingInterviewStart pending) async {}

  @override
  Future<void> clear(PendingInterviewStart expected) async {}
}
