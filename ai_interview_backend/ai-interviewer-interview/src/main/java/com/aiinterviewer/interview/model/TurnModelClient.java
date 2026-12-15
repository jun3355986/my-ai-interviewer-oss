package com.aiinterviewer.interview.model;

import java.util.function.Consumer;

public interface TurnModelClient {

    TurnModelResult process(TurnModelCommand command) throws Exception;

    /**
     * 流式版本：Python 侧 LLM 可见文本（追问等）每生成一块即回调 onDelta，
     * 供事件通道实时转发给前端；最终结果仍以返回值为准（durable 语义不变）。
     */
    default TurnModelResult process(TurnModelCommand command, Consumer<String> onDelta)
            throws Exception {
        return process(command);
    }
}
