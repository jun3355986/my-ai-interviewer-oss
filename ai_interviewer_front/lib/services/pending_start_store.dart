import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

class PendingInterviewStart {
  const PendingInterviewStart({
    required this.turnId,
    required this.resumeId,
    required this.jobId,
    this.isMock = false,
  });

  final String turnId;
  final int? resumeId;
  final int? jobId;

  /// 是否为模拟面试（AI 代答）启动；旧持久化数据缺省视为真实面试。
  final bool isMock;

  bool matches(int? candidateResumeId, int? candidateJobId, bool candidateIsMock) {
    return resumeId == candidateResumeId &&
        jobId == candidateJobId &&
        isMock == candidateIsMock;
  }

  @override
  bool operator ==(Object other) {
    return other is PendingInterviewStart &&
        other.turnId == turnId &&
        other.resumeId == resumeId &&
        other.jobId == jobId &&
        other.isMock == isMock;
  }

  @override
  int get hashCode => Object.hash(turnId, resumeId, jobId, isMock);
}

abstract interface class PendingStartStore {
  Future<PendingInterviewStart?> load();

  Future<void> save(PendingInterviewStart pending);

  Future<void> clear(PendingInterviewStart expected);
}

class SharedPreferencesPendingStartStore implements PendingStartStore {
  const SharedPreferencesPendingStartStore();

  static const storageKey = 'interview.pending_start.v1';

  @override
  Future<PendingInterviewStart?> load() async {
    final preferences = await SharedPreferences.getInstance();
    final encoded = preferences.getString(storageKey);
    if (encoded == null) return null;
    try {
      final decoded = jsonDecode(encoded);
      if (decoded is! Map) return null;
      final turnId = decoded['turnId'];
      final resumeId = decoded['resumeId'];
      final jobId = decoded['jobId'];
      final isMock = decoded['isMock'];
      if (turnId is! String || turnId.isEmpty) return null;
      if (resumeId != null && resumeId is! int) return null;
      if (jobId != null && jobId is! int) return null;
      return PendingInterviewStart(
        turnId: turnId,
        resumeId: resumeId as int?,
        jobId: jobId as int?,
        isMock: isMock == true,
      );
    } catch (_) {
      return null;
    }
  }

  @override
  Future<void> save(PendingInterviewStart pending) async {
    final preferences = await SharedPreferences.getInstance();
    final saved = await preferences.setString(
      storageKey,
      jsonEncode({
        'turnId': pending.turnId,
        'resumeId': pending.resumeId,
        'jobId': pending.jobId,
        'isMock': pending.isMock,
      }),
    );
    if (!saved) throw StateError('无法保存面试启动请求，请重试');
  }

  @override
  Future<void> clear(PendingInterviewStart expected) async {
    final preferences = await SharedPreferences.getInstance();
    final current = await load();
    if (current == expected) {
      final removed = await preferences.remove(storageKey);
      if (!removed) throw StateError('无法清除已完成的面试启动请求');
    }
  }

  Future<void> clearAll() async {
    final preferences = await SharedPreferences.getInstance();
    if (!preferences.containsKey(storageKey)) return;
    final removed = await preferences.remove(storageKey);
    if (!removed) {
      throw StateError('无法清除当前账号的面试启动请求');
    }
  }
}
