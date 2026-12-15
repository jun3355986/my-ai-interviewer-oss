package com.aiinterviewer.interview.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Data;

@Data
public class CreateStartAttemptRequest {

    @NotBlank
    @Size(max = 50)
    private String turnId;

    private Long resumeId;

    private Long jobId;

    @Schema(description = "是否为模拟面试（AI 候选人代答）；缺省按真实面试处理")
    private Boolean mock;
}
