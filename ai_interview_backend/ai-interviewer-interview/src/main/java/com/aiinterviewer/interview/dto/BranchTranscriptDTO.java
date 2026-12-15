package com.aiinterviewer.interview.dto;

import lombok.Data;

import java.io.Serializable;
import java.util.List;

@Data
public class BranchTranscriptDTO implements Serializable {

    private static final long serialVersionUID = 1L;

    private String lineageId;
    private String branchId;
    private String branchLabel;
    private String parentBranchId;
    private Long forkPointMessageId;
    private String stage;
    private Integer status;
    private Long branchVersion;
    private List<BranchMessageDTO> messages;

    /**
     * 分支绑定的简历/职位，供客户端在恢复面试（如继续模拟面试代答）时使用。
     */
    private Long resumeId;
    private Long jobId;

    /**
     * 谱系级模拟面试（AI 候选人代答）标记，继承自 t_interview_lineage.is_mock。
     */
    private Boolean mock;
}
