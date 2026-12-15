package com.aiinterviewer.interview.dto;

import java.time.LocalDateTime;

/**
 * Turn Attempt 事件。`content` 仅在流式 delta 事件（type=delta）中非空，
 * 携带面试官可见文本的增量片段；其余事件为 null。
 */
public record TurnAttemptEventDTO(
        String turnId,
        long sequence,
        String type,
        String status,
        String content,
        LocalDateTime occurredAt) {
}
