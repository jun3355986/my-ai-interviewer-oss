import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:provider/provider.dart';

import 'package:ai_interviewer_front/api/api_client.dart';
import 'package:ai_interviewer_front/api/interview_api.dart';
import 'package:ai_interviewer_front/interview_chat_page.dart';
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

class _ChatUiApi extends InterviewApi {
  _ChatUiApi(this.transcript) : super(ApiClient());

  BranchTranscript transcript;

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
  Future<TurnAttempt> getTurnAttempt(String turnId) async => TurnAttempt(
        turnId: turnId,
        lineageId: 'L1',
        branchId: 'b1',
        expectedBranchVersion: 3,
        expectedTailMessageId: 1,
        candidateAnswer: '回答',
        status: 'PROCESSING',
      );

  @override
  Stream<TurnAttemptEvent> getTurnAttemptEvents(String turnId) async* {
    await Future<void>.delayed(const Duration(hours: 1));
  }
}

class _MemoryPendingStartStore implements PendingStartStore {
  @override
  Future<PendingInterviewStart?> load() async => null;

  @override
  Future<void> save(PendingInterviewStart pending) async {}

  @override
  Future<void> clear(PendingInterviewStart expected) async {}
}

Future<void> _pumpChat(WidgetTester tester, InterviewService service) async {
  await tester.pumpWidget(
    ChangeNotifierProvider.value(
      value: service,
      child: const MaterialApp(home: InterviewChatPage()),
    ),
  );
  await tester.pump(const Duration(milliseconds: 50));
}

void main() {
  testWidgets('候选人流式预览以打字机气泡渲染，含光标', (tester) async {
    final api = _ChatUiApi(
      _transcript(
        status: 1,
        messages: [
          _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        ],
      ),
    );
    final service = InterviewService(
      api,
      pendingStartStore: _MemoryPendingStartStore(),
    );
    service.hydrateTranscript(api.transcript);

    await _pumpChat(tester, service);
    expect(find.text('第一题'), findsOneWidget);
    expect(find.textContaining('正在生成'), findsNothing);

    // 流式生成中：候选人预览气泡出现（带光标）。
    service.appendPreview('candidate', '我正在流式作答');
    await tester.pump(const Duration(milliseconds: 30));
    expect(find.textContaining('我正在流式作答'), findsOneWidget);
    expect(find.textContaining('▍'), findsOneWidget);

    // 追加内容后气泡文本增长。
    service.appendPreview('candidate', '，第二段');
    await tester.pump(const Duration(milliseconds: 30));
    expect(find.textContaining('我正在流式作答，第二段'), findsOneWidget);

    // 提交后预览清除，由权威消息替换。
    service.clearPreview();
    await tester.pump(const Duration(milliseconds: 30));
    expect(find.textContaining('我正在流式作答'), findsNothing);
  });

  testWidgets('增量刷新后新面试官问题受 1 秒揭示门约束，随后出现', (tester) async {
    final api = _ChatUiApi(
      _transcript(
        status: 1,
        messages: [
          _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        ],
      ),
    );
    final service = InterviewService(
      api,
      pendingStartStore: _MemoryPendingStartStore(),
      questionRevealDelay: const Duration(milliseconds: 300),
    );
    service.hydrateTranscript(api.transcript);
    await _pumpChat(tester, service);

    // turn 完成：回答 + 新问题一起落库。
    api.transcript = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        _message(id: 2, isAI: false, content: '我的回答'),
        _message(id: 3, isAI: true, content: '第二题追问', expectsResponse: true),
      ],
    );
    service.hydrateTranscript(api.transcript);
    await tester.pump(const Duration(milliseconds: 30));

    expect(find.text('我的回答'), findsOneWidget); // 回答立即可见
    expect(find.text('第二题追问'), findsNothing); // 新问题在 1 秒揭示门内

    // 揭示门用真实时钟：runAsync 等过 300ms 延迟后，任意一次服务通知让
    // 页面重建，被门住的面试官问题随之出现（线上由 1 秒心跳触发）。
    await tester.runAsync(() async {
      await Future<void>.delayed(const Duration(milliseconds: 350));
    });
    service.markCandidateRevealed(); // 无条件 notifyListeners，驱动页面重建
    await tester.pump(const Duration(milliseconds: 30));
    expect(find.text('第二题追问'), findsOneWidget); // 到时自动出现
  });
}
