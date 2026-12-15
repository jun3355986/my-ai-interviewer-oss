import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:ai_interviewer_front/api/api_client.dart';
import 'package:ai_interviewer_front/api/interview_api.dart';
import 'package:ai_interviewer_front/models/interview_history.dart';
import 'package:ai_interviewer_front/services/interview_service.dart';
import 'package:ai_interviewer_front/services/pending_start_store.dart';

StartAttempt _startAttempt(String turnId) {
  return StartAttempt(
    lineageId: 'lineage-1',
    branchId: 'root-1',
    attempt: TurnAttempt(
      turnId: turnId,
      lineageId: 'lineage-1',
      branchId: 'root-1',
      expectedBranchVersion: 1,
      expectedTailMessageId: null,
      candidateAnswer: '我准备好了',
      status: 'PROCESSING',
    ),
  );
}

class _CapturingApi extends InterviewApi {
  _CapturingApi() : super(ApiClient());

  bool? lastMockPayload;
  int? lastResumeId;
  String? lastTurnId;

  @override
  Future<StartAttempt> startAttempt({
    required String turnId,
    int? resumeId,
    int? jobId,
    bool isMock = false,
  }) async {
    lastTurnId = turnId;
    lastResumeId = resumeId;
    lastMockPayload = isMock;
    return _startAttempt(turnId);
  }

  @override
  Future<TurnAttempt> getTurnAttempt(String turnId) async {
    return _startAttempt(turnId).attempt;
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('BranchTranscript 解析后端 resumeId/jobId/mock 标记', () {
    final transcript = BranchTranscript.fromJson({
      'lineageId': 'L1',
      'branchId': 'b1',
      'stage': 'project_qna',
      'status': 1,
      'branchVersion': 3,
      'resumeId': 7,
      'jobId': 9,
      'mock': true,
      'messages': [],
    });

    expect(transcript.resumeId, 7);
    expect(transcript.jobId, 9);
    expect(transcript.mock, isTrue);
  });

  test('BranchTranscript 缺省（旧后端/真实面试）时 mock 为 false', () {
    final transcript = BranchTranscript.fromJson({
      'lineageId': 'L1',
      'branchId': 'b1',
      'stage': 'project_qna',
      'status': 2,
      'branchVersion': 3,
      'messages': [],
    });

    expect(transcript.resumeId, isNull);
    expect(transcript.mock, isFalse);
  });

  test('PendingInterviewStart 持久化保留 isMock，旧数据缺省为 false', () async {
    SharedPreferences.setMockInitialValues(const {});
    const store = SharedPreferencesPendingStartStore();

    const mockPending = PendingInterviewStart(
      turnId: 't-1',
      resumeId: 7,
      jobId: 9,
      isMock: true,
    );
    await store.save(mockPending);
    expect(await store.load(), mockPending);

    SharedPreferences.setMockInitialValues({
      SharedPreferencesPendingStartStore.storageKey:
          '{"turnId":"t-2","resumeId":3,"jobId":null}',
    });
    final legacy = await store.load();
    expect(legacy?.isMock, isFalse);
    expect(legacy?.matches(3, null, false), isTrue);
    expect(legacy?.matches(3, null, true), isFalse);
  });

  test('startNewInterview(isMock: true) 把 mock 标记透传到启动请求', () async {
    SharedPreferences.setMockInitialValues(const {});
    final api = _CapturingApi();
    final service = InterviewService(api);

    await service.startNewInterview(resumeId: 7, jobId: 9, isMock: true);

    expect(api.lastMockPayload, isTrue);
    expect(api.lastResumeId, 7);
    expect(api.lastTurnId, isNotEmpty);

    await service.startNewInterview(resumeId: 8, jobId: null, isMock: false);
    expect(api.lastMockPayload, isFalse);
  });
}
