# backend/services/resume_optimize/resume_optimize_constants.py
# 简历优化 Agent 的业务表 DDL 与 SQL 常量
#
# 表设计目标（需求 15）：支撑 LangGraph 图运行、多轮优化打分、HITL 中断恢复、逐字稿/面试题持久化与压缩包下载
#   1. resume_optimize_tasks               任务主表（业务状态、审查结果、优化结果、模板与产物路径）
#   2. resume_optimize_iterations          每轮「优化-打分」明细（含模型角色、分数、反馈）
#   3. resume_optimize_transcripts         面试逐字稿（结构化 + Markdown）
#   4. resume_optimize_interview_questions 面试问题与口语化回答（category=project/common）
#   5. resume_optimize_checkpoints         LangGraph 自定义 Checkpointer：checkpoint 主表
#   6. resume_optimize_checkpoint_blobs    LangGraph 自定义 Checkpointer：channel 版本数据
#   7. resume_optimize_checkpoint_writes   LangGraph 自定义 Checkpointer：节点中间写入（支撑 interrupt 恢复）
#
# 说明：这些表均通过本模块的 ensure_sql_list 在服务首次使用时幂等创建，
#       不修改原有 backend/db/migrations.py 与 resume_reviews 等基础设施。

# ── 建表语句（全部使用 IF NOT EXISTS，可重复执行）──
CREATE_TABLES_SQL: list[tuple[str, str]] = [
    (
        "创建简历优化任务主表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_tasks (
            id UUID PRIMARY KEY,
            review_id UUID,
            student_id UUID NOT NULL,
            tenant_id VARCHAR(64) NOT NULL,
            status VARCHAR(32) NOT NULL DEFAULT 'pending',
            target_position VARCHAR(128) NOT NULL DEFAULT '',
            materials JSONB NOT NULL DEFAULT '[]'::jsonb,
            pdf_local_path TEXT NOT NULL DEFAULT '',
            review_structured JSONB,
            review_dimension_scores JSONB,
            review_weighted_score DOUBLE PRECISION,
            review_issues JSONB,
            review_summary JSONB,
            review_abstract TEXT NOT NULL DEFAULT '',
            optimized_resume JSONB,
            optimize_score DOUBLE PRECISION,
            optimize_score_detail JSONB,
            optimize_attempts INTEGER NOT NULL DEFAULT 0,
            optimize_iterations JSONB NOT NULL DEFAULT '[]'::jsonb,
            preview_pdf_path TEXT NOT NULL DEFAULT '',
            optimized_pdf_path TEXT NOT NULL DEFAULT '',
            selected_template VARCHAR(64) NOT NULL DEFAULT '',
            transcript JSONB,
            qa_rounds JSONB,
            qa_items JSONB,
            zip_path TEXT NOT NULL DEFAULT '',
            download_filename VARCHAR(255) NOT NULL DEFAULT '',
            error_msg TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
    ),
    (
        "创建简历优化任务学生索引",
        "CREATE INDEX IF NOT EXISTS idx_resume_optimize_tasks_student ON resume_optimize_tasks (student_id, tenant_id)",
    ),
    (
        "创建简历优化迭代明细表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_iterations (
            id BIGSERIAL PRIMARY KEY,
            task_id UUID NOT NULL REFERENCES resume_optimize_tasks(id) ON DELETE CASCADE,
            attempt_no INTEGER NOT NULL,
            optimizer_provider VARCHAR(32) NOT NULL,
            scorer_provider VARCHAR(32) NOT NULL,
            score DOUBLE PRECISION NOT NULL DEFAULT 0,
            dimension_scores JSONB NOT NULL DEFAULT '[]'::jsonb,
            feedback JSONB NOT NULL DEFAULT '{}'::jsonb,
            optimized_resume JSONB NOT NULL DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE (task_id, attempt_no)
        )
        """,
    ),
    (
        "创建面试逐字稿表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_transcripts (
            id BIGSERIAL PRIMARY KEY,
            task_id UUID NOT NULL REFERENCES resume_optimize_tasks(id) ON DELETE CASCADE,
            structured JSONB NOT NULL,
            markdown TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
    ),
    (
        "创建面试问题与口语化回答表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_interview_questions (
            id BIGSERIAL PRIMARY KEY,
            task_id UUID NOT NULL REFERENCES resume_optimize_tasks(id) ON DELETE CASCADE,
            category VARCHAR(16) NOT NULL,
            question_no INTEGER NOT NULL,
            question TEXT NOT NULL,
            answer TEXT NOT NULL DEFAULT '',
            score DOUBLE PRECISION,
            round_no INTEGER NOT NULL DEFAULT 1,
            passed BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """,
    ),
    (
        "创建面试问题表任务索引",
        "CREATE INDEX IF NOT EXISTS idx_resume_optimize_questions_task ON resume_optimize_interview_questions (task_id, category)",
    ),
    (
        "创建LangGraph自定义checkpoint主表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_checkpoints (
            thread_id TEXT NOT NULL,
            checkpoint_ns TEXT NOT NULL DEFAULT '',
            checkpoint_id TEXT NOT NULL,
            parent_checkpoint_id TEXT,
            checkpoint_type TEXT NOT NULL,
            checkpoint_blob BYTEA NOT NULL,
            metadata_type TEXT NOT NULL,
            metadata_blob BYTEA NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
        )
        """,
    ),
    (
        "创建LangGraph自定义checkpoint数据表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_checkpoint_blobs (
            thread_id TEXT NOT NULL,
            checkpoint_ns TEXT NOT NULL DEFAULT '',
            channel TEXT NOT NULL,
            version TEXT NOT NULL,
            type TEXT NOT NULL,
            blob BYTEA NOT NULL,
            PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
        )
        """,
    ),
    (
        "创建LangGraph自定义checkpoint写入表",
        """
        CREATE TABLE IF NOT EXISTS resume_optimize_checkpoint_writes (
            thread_id TEXT NOT NULL,
            checkpoint_ns TEXT NOT NULL DEFAULT '',
            checkpoint_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            idx INTEGER NOT NULL,
            channel TEXT NOT NULL,
            type TEXT NOT NULL,
            blob BYTEA NOT NULL,
            task_path TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        )
        """,
    ),
]

# ── 简历审查表插入（优化 Agent 内部会先跑一次审查 Agent，需要先建 resume_reviews 记录）──
INSERT_REVIEW_SQL = """
INSERT INTO resume_reviews (id, student_id, tenant_id, status, pdf_minio_path)
VALUES (:id, :student_id, :tenant_id, 'processing', '')
"""

# ── 任务主表写入 ──
INSERT_TASK_SQL = """
INSERT INTO resume_optimize_tasks (
    id, review_id, student_id, tenant_id, status, target_position, materials, pdf_local_path
) VALUES (
    :id, :review_id, :student_id, :tenant_id, :status, :target_position, :materials, :pdf_local_path
)
"""

SELECT_TASK_SQL = """
SELECT * FROM resume_optimize_tasks WHERE id = :id
"""

SELECT_TASK_LIST_SQL = """
SELECT id, status, target_position, optimize_score, optimize_attempts, selected_template,
       zip_path, download_filename, error_msg, created_at, updated_at
FROM resume_optimize_tasks
WHERE student_id = :student_id AND tenant_id = :tenant_id
ORDER BY created_at DESC
"""

# ── 迭代明细写入（同一任务同一轮次可重跑覆盖）──
INSERT_ITERATION_SQL = """
INSERT INTO resume_optimize_iterations (
    task_id, attempt_no, optimizer_provider, scorer_provider, score,
    dimension_scores, feedback, optimized_resume
) VALUES (
    :task_id, :attempt_no, :optimizer_provider, :scorer_provider, :score,
    :dimension_scores, :feedback, :optimized_resume
)
ON CONFLICT (task_id, attempt_no) DO UPDATE SET
    optimizer_provider = EXCLUDED.optimizer_provider,
    scorer_provider = EXCLUDED.scorer_provider,
    score = EXCLUDED.score,
    dimension_scores = EXCLUDED.dimension_scores,
    feedback = EXCLUDED.feedback,
    optimized_resume = EXCLUDED.optimized_resume
"""

# ── 逐字稿入库：重新生成时先删旧记录，保证每个任务一份最新逐字稿 ──
DELETE_TRANSCRIPT_SQL = """
DELETE FROM resume_optimize_transcripts WHERE task_id = :task_id
"""

INSERT_TRANSCRIPT_SQL = """
INSERT INTO resume_optimize_transcripts (task_id, structured, markdown)
VALUES (:task_id, :structured, :markdown)
"""

# ── 面试问题入库：按 category 先删后插，方便反复重跑同一个节点 ──
DELETE_QUESTIONS_BY_CATEGORY_SQL = """
DELETE FROM resume_optimize_interview_questions
WHERE task_id = :task_id AND category = :category
"""

INSERT_QUESTION_SQL = """
INSERT INTO resume_optimize_interview_questions (
    task_id, category, question_no, question, answer, score, round_no, passed
) VALUES (
    :task_id, :category, :question_no, :question, :answer, :score, :round_no, :passed
)
"""
