import 'dart:async';

import 'package:flutter_test/flutter_test.dart';

import 'package:ai_interviewer_front/api/api_client.dart';
import 'package:ai_interviewer_front/api/interview_api.dart';
import 'package:ai_interviewer_front/models/interview_history.dart';
import 'package:ai_interviewer_front/services/interview_service.dart';
import 'package:ai_interviewer_front/services/mock_auto_driver.dart';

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
    createdAt: DateTime(2026, 9, 2, 10, id),
  );
}

BranchTranscript _transcript({
  required int status,
  required List<BranchMessage> messages,
  int branchVersion = 3,
}) {
  return BranchTranscript(
    lineageId: 'L1',
    branchId: 'b1',
    branchLabel: '分支',
    stage: 'project_qna',
    status: status,
    branchVersion: branchVersion,
    messages: messages,
  );
}

class _RecordingMockApi extends InterviewApi {
  _RecordingMockApi(this.transcripts) : super(ApiClient());

  /// 按 getBranchTranscript 调用次数返回的转写序列。
  final List<BranchTranscript> transcripts;
  final List<String> answeredQuestions = [];
  final List<String> answeredTypes = [];
  final List<List<Map<String, String>>> answeredHistory = [];
  final List<String?> answeredBranchIds = [];
  final List<String> submittedAnswers = [];
  int transcriptCalls = 0;

  /// 候选人回答按块流式产出，模拟打字机增量。
  List<String> answerChunks = ['AI 生成的候选人回答'];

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
  Future<BranchTranscript> getBranchTranscript(String branchId) async {
    final index = transcriptCalls.clamp(0, transcripts.length - 1);
    transcriptCalls++;
    return transcripts[index];
  }

  @override
  Future<String> streamMockCandidateAnswer({
    required int resumeId,
    int? jobId,
    required String question,
    required String questionType,
    String? branchId,
    List<Map<String, String>> recentHistory = const [],
    void Function(String piece)? onDelta,
  }) async {
    answeredQuestions.add(question);
    answeredTypes.add(questionType);
    answeredHistory.add(recentHistory);
    answeredBranchIds.add(branchId);
    // 与流式版本等价的分块回调（带间隙），覆盖驱动器的预览路径。
    for (final chunk in answerChunks) {
      await Future<void>.delayed(const Duration(milliseconds: 5));
      onDelta?.call(chunk);
    }
    return answerChunks.join();
  }

  @override
  Future<TurnAttempt> createTurnAttempt({
    required String branchId,
    required String turnId,
    required String candidateAnswer,
    required int expectedBranchVersion,
    required int? expectedTailMessageId,
  }) async {
    submittedAnswers.add(candidateAnswer);
    return TurnAttempt(
      turnId: turnId,
      lineageId: 'L1',
      branchId: branchId,
      expectedBranchVersion: expectedBranchVersion,
      expectedTailMessageId: expectedTailMessageId,
      candidateAnswer: candidateAnswer,
      status: 'COMPLETED',
    );
  }
}

/// 在生成回答前等待 [answerGate] 放行，用于模拟长时间生成。
class _GatedMockApi extends _RecordingMockApi {
  _GatedMockApi(super.transcripts, {required this.answerGate});

  final Completer<void> answerGate;

  @override
  Future<String> streamMockCandidateAnswer({
    required int resumeId,
    int? jobId,
    required String question,
    required String questionType,
    String? branchId,
    List<Map<String, String>> recentHistory = const [],
    void Function(String piece)? onDelta,
  }) async {
    await answerGate.future;
    return super.streamMockCandidateAnswer(
      resumeId: resumeId,
      jobId: jobId,
      question: question,
      questionType: questionType,
      branchId: branchId,
      recentHistory: recentHistory,
      onDelta: onDelta,
    );
  }
}

void main() {
  test('驱动器对尾部问题自动生成回答并在面试完成后停止', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题：请介绍项目难点'),
        _message(id: 2, isAI: false, content: '我在电商项目中解决了分布式事务问题'),
        _message(id: 3, isAI: true, content: '第二题：追问一下缓存一致性', expectsResponse: true),
      ],
    );
    final completed = _transcript(
      status: 2,
      messages: [
        _message(id: 1, isAI: true, content: '第一题：请介绍项目难点'),
        _message(id: 2, isAI: false, content: '我在电商项目中解决了分布式事务问题'),
        _message(id: 3, isAI: true, content: '第二题：追问一下缓存一致性'),
        _message(id: 4, isAI: false, content: 'AI 生成的候选人回答'),
        _message(id: 5, isAI: true, content: '面试总结'),
      ],
    );
    final api = _RecordingMockApi([completed]);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      jobId: 9,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 120));
    driver.dispose();

    expect(api.answeredQuestions, ['第二题：追问一下缓存一致性']);
    expect(api.answeredTypes, ['project']);
    expect(api.answeredBranchIds, ['b1']);
    // 最近历史包含前一组问答，保证回答一致性。
    expect(api.answeredHistory.first, [
      {
        'question': '第一题：请介绍项目难点',
        'answer': '我在电商项目中解决了分布式事务问题',
      },
    ]);
    expect(api.submittedAnswers, ['AI 生成的候选人回答']);
    expect(driver.status, MockDriverStatus.completed);
  });

  test('预算耗尽时驱动器自动停止', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final api = _RecordingMockApi([waiting]);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: Duration.zero,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    driver.dispose();

    expect(driver.status, MockDriverStatus.stopped);
    expect(driver.statusDetail, contains('上限'));
    expect(driver.limitReached, isTrue);
    expect(driver.canResume, isTrue);
    expect(api.answeredQuestions, isEmpty);
  });

  test('不限时预算（null）不会触发上限停止', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final api = _RecordingMockApi([waiting]);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: null,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 80));
    driver.dispose();

    expect(driver.isUnlimited, isTrue);
    expect(driver.limitReached, isFalse);
    expect(driver.status, isNot(MockDriverStatus.stopped));
    expect(api.answeredQuestions, ['第一题']);
  });

  test('驱动器流式生成：候选人回答逐块进入预览，提交后清除并标记揭示', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final api = _RecordingMockApi([waiting])
      ..answerChunks = ['回答第一段。', '回答第二段。'];
    final service = InterviewService(api);
    service.hydrateTranscript(waiting);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: null,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 8));

    // 生成中：预览逐块累积（打字机）。
    expect(service.previewRole, 'candidate');
    expect(service.previewText, contains('回答第一段。'));
    await Future<void>.delayed(const Duration(milliseconds: 180));
    expect(api.submittedAnswers, ['回答第一段。回答第二段。']);
    // 提交后预览清除、揭示基准已记录（后续面试官问题受 1 秒节奏约束）。
    expect(service.previewText, isEmpty);
    expect(service.previewRole, isNull);
    driver.dispose();
  });

  test('手动暂停等待生成中的回答提交完成后再暂停', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final gate = Completer<void>();
    final api = _GatedMockApi([waiting], answerGate: gate);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: null,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(driver.status, MockDriverStatus.answering);

    // 生成中请求暂停：不丢弃本轮回答，等提交完成后才暂停。
    driver.pause();
    expect(driver.isRunning, isTrue);
    expect(api.submittedAnswers, isEmpty);

    gate.complete();
    await Future<void>.delayed(const Duration(milliseconds: 80));
    driver.dispose();

    expect(api.answeredQuestions, ['第一题']);
    expect(api.submittedAnswers, ['AI 生成的候选人回答']);
    expect(driver.status, MockDriverStatus.paused);
    expect(driver.canResume, isTrue);
  });

  test('暂停生效瞬间尾部已有新问题：保持暂停不多答，继续后恢复代答', () async {
    final waiting1 = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    // 刷新始终返回「第二题已在尾部等待」的转写：第一轮提交完成后，
    // 暂停生效的瞬间新题已在尾部（线上触发暂停穿透的场景）。
    final waiting2 = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        _message(id: 2, isAI: false, content: 'AI 生成的候选人回答'),
        _message(id: 3, isAI: true, content: '第二题', expectsResponse: true),
      ],
    );
    final gate = Completer<void>();
    final api = _GatedMockApi([waiting2], answerGate: gate);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting1);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: null,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(driver.status, MockDriverStatus.answering);

    // 生成中请求暂停；等本轮提交完成时新题已到达尾部。
    driver.pause();
    expect(driver.isRunning, isTrue);
    gate.complete();
    await Future<void>.delayed(const Duration(milliseconds: 120));

    // 暂停必须停在 paused，且不能穿透为对新题的自动作答。
    expect(driver.status, MockDriverStatus.paused);
    expect(driver.isRunning, isFalse);
    expect(api.answeredQuestions, ['第一题']);
    expect(api.submittedAnswers, ['AI 生成的候选人回答']);

    driver.resume();
    await Future<void>.delayed(const Duration(milliseconds: 80));
    expect(api.answeredQuestions, ['第一题', '第二题']);
    expect(driver.isRunning, isTrue);
    driver.dispose();
  });

  test('空闲时暂停立即生效，暂停期间不推进，继续后默认不限时', () async {
    final waiting1 = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    // 提交第一轮回答后，刷新返回带第二题的转写（模拟面试官追问到达）。
    final waiting2 = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
        _message(id: 2, isAI: false, content: 'AI 生成的候选人回答'),
        _message(id: 3, isAI: true, content: '第二题', expectsResponse: true),
      ],
    );
    final api = _RecordingMockApi([waiting1, waiting2]);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting1);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: const Duration(hours: 1),
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 60));
    expect(api.answeredQuestions, ['第一题']);
    expect(driver.isUnlimited, isFalse);

    driver.pause();
    expect(driver.status, MockDriverStatus.paused);

    // 暂停期间第二题已到达：驱动器不应自动作答。
    service.hydrateTranscript(waiting2);
    await Future<void>.delayed(const Duration(milliseconds: 40));
    expect(api.answeredQuestions, ['第一题']);

    driver.resume();
    expect(driver.isUnlimited, isTrue); // 继续本轮面试后默认不限时。
    await Future<void>.delayed(const Duration(milliseconds: 80));
    expect(api.answeredQuestions, ['第一题', '第二题']);
    expect(driver.isRunning, isTrue);
    driver.dispose();
  });

  test('触达上限停止后可不限时继续并恢复代答', () async {
    final waiting = _transcript(
      status: 1,
      messages: [
        _message(id: 1, isAI: true, content: '第一题', expectsResponse: true),
      ],
    );
    final api = _RecordingMockApi([waiting]);
    final service = InterviewService(api);
    service.hydrateTranscript(waiting);

    final driver = MockAutoDriver(
      interviewService: service,
      interviewApi: api,
      resumeId: 7,
      budget: Duration.zero,
      pollInterval: const Duration(milliseconds: 5),
    );
    driver.start();
    await Future<void>.delayed(const Duration(milliseconds: 30));
    expect(driver.status, MockDriverStatus.stopped);
    expect(driver.limitReached, isTrue);

    driver.resume();
    expect(driver.isUnlimited, isTrue);
    expect(driver.limitReached, isFalse);
    await Future<void>.delayed(const Duration(milliseconds: 80));
    expect(api.answeredQuestions, ['第一题']);
    expect(driver.status, MockDriverStatus.waiting);
    expect(driver.isRunning, isTrue);
    driver.dispose();
  });
}
