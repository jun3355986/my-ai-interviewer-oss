-- 模拟面试（AI 候选人代答）标记：谱系级，fork 分支共享同一标记。
-- 历史数据一律视为真实面试（FALSE）。
ALTER TABLE t_interview_lineage
    ADD COLUMN is_mock BOOLEAN NOT NULL DEFAULT FALSE;
