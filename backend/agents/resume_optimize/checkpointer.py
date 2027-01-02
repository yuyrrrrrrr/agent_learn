# backend/agents/resume_optimize/checkpointer.py
# 简历优化 Agent 专属的 LangGraph 异步 Checkpointer（基于项目现有 SQLAlchemy + asyncpg）
#
# 为什么自定义：
#   1. 项目已有依赖是 asyncpg，langgraph-checkpoint-postgres 的 AsyncPostgresSaver 走 psycopg，
#      在 Windows 默认 ProactorEventLoop 下无法工作；
#   2. 需求 15 要求定制数据库表支撑 LangGraph 图的运行，因此把 checkpoint 直接落到
#      resume_optimize_checkpoints / _blobs / _writes 三张业务表中；
#   3. 持久化后，HITL interrupt 之后的「用户选择模板 -> 续接运行」可以在任意请求中恢复。
import asyncio
import random
from typing import Any, AsyncIterator, Iterator, Optional, Sequence

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    WRITES_IDX_MAP,
    get_checkpoint_metadata,
)
from sqlalchemy import text

from backend.dependencies import AsyncSessionLocal
from backend.services.resume_optimize.resume_optimize_constants import (
    CREATE_TABLES_SQL,
)

# 三张 checkpoint 表的 SQL（用于本模块的读写）
_UPSERT_BLOB_SQL = """
INSERT INTO resume_optimize_checkpoint_blobs (thread_id, checkpoint_ns, channel, version, type, blob)
VALUES (:thread_id, :checkpoint_ns, :channel, :version, :type, :blob)
ON CONFLICT (thread_id, checkpoint_ns, channel, version)
DO UPDATE SET type = EXCLUDED.type, blob = EXCLUDED.blob
"""

_UPSERT_CHECKPOINT_SQL = """
INSERT INTO resume_optimize_checkpoints (
    thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
    checkpoint_type, checkpoint_blob, metadata_type, metadata_blob
) VALUES (
    :thread_id, :checkpoint_ns, :checkpoint_id, :parent_checkpoint_id,
    :checkpoint_type, :checkpoint_blob, :metadata_type, :metadata_blob
)
ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id)
DO UPDATE SET
    parent_checkpoint_id = EXCLUDED.parent_checkpoint_id,
    checkpoint_type = EXCLUDED.checkpoint_type,
    checkpoint_blob = EXCLUDED.checkpoint_blob,
    metadata_type = EXCLUDED.metadata_type,
    metadata_blob = EXCLUDED.metadata_blob
"""

_SELECT_CHECKPOINT_BY_ID_SQL = """
SELECT checkpoint_type, checkpoint_blob, metadata_type, metadata_blob, parent_checkpoint_id
FROM resume_optimize_checkpoints
WHERE thread_id = :thread_id AND checkpoint_ns = :checkpoint_ns AND checkpoint_id = :checkpoint_id
"""

_SELECT_LATEST_CHECKPOINT_SQL = """
SELECT checkpoint_id, checkpoint_type, checkpoint_blob, metadata_type, metadata_blob, parent_checkpoint_id
FROM resume_optimize_checkpoints
WHERE thread_id = :thread_id AND checkpoint_ns = :checkpoint_ns
ORDER BY checkpoint_id DESC
LIMIT 1
"""

_SELECT_BLOBS_SQL = """
SELECT channel, version, type, blob
FROM resume_optimize_checkpoint_blobs
WHERE thread_id = :thread_id AND checkpoint_ns = :checkpoint_ns
"""

_UPSERT_WRITE_SQL = """
INSERT INTO resume_optimize_checkpoint_writes (
    thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, type, blob, task_path
) VALUES (
    :thread_id, :checkpoint_ns, :checkpoint_id, :task_id, :idx, :channel, :type, :blob, :task_path
)
ON CONFLICT (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
DO UPDATE SET
    channel = EXCLUDED.channel,
    type = EXCLUDED.type,
    blob = EXCLUDED.blob,
    task_path = EXCLUDED.task_path
WHERE EXCLUDED.idx < 0
"""

_SELECT_WRITES_SQL = """
SELECT task_id, channel, type, blob
FROM resume_optimize_checkpoint_writes
WHERE thread_id = :thread_id AND checkpoint_ns = :checkpoint_ns AND checkpoint_id = :checkpoint_id
ORDER BY task_id, idx
"""

_SELECT_CHECKPOINT_LIST_SQL = """
SELECT thread_id, checkpoint_ns, checkpoint_id, checkpoint_type, checkpoint_blob,
       metadata_type, metadata_blob, parent_checkpoint_id
FROM resume_optimize_checkpoints
WHERE thread_id = :thread_id AND checkpoint_ns = :checkpoint_ns
ORDER BY checkpoint_id DESC
"""

_DELETE_CHECKPOINT_TABLES_SQL = [
    "DELETE FROM resume_optimize_checkpoint_writes WHERE thread_id = :thread_id",
    "DELETE FROM resume_optimize_checkpoint_blobs WHERE thread_id = :thread_id",
    "DELETE FROM resume_optimize_checkpoints WHERE thread_id = :thread_id",
]


class SQLAlchemyCheckpointSaver(BaseCheckpointSaver[str]):
    """使用 asyncpg 将 LangGraph checkpoint 持久化到 Postgres 的自定义 Saver。

    表结构见 resume_optimize_constants.CREATE_TABLES_SQL。
    每次读写使用独立的 AsyncSessionLocal 会话，不持有长连接，适配 FastAPI 并发场景。
    """

    def __init__(self):
        super().__init__()  # 初始化 JsonPlusSerializer（self.serde）
        self._tables_ready = False
        self._table_lock = asyncio.Lock()

    async def ensure_tables(self):
        """幂等建表（首次使用时执行一次）。"""
        if self._tables_ready:
            return
        async with self._table_lock:
            if self._tables_ready:
                return
            async with AsyncSessionLocal() as session:
                try:
                    for _, sql in CREATE_TABLES_SQL:
                        await session.execute(text(sql))
                    await session.commit()
                    self._tables_ready = True
                except Exception:
                    await session.rollback()
                    raise

    def get_next_version(self, current: str | None, channel: None) -> str:
        """生成单调递增的 channel 版本号（与 LangGraph 内存版保持一致的字符串格式）。"""
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        next_v = current_v + 1
        next_h = random.random()
        return f"{next_v:032}.{next_h:016}"

    async def aget_tuple(self, config: RunnableConfig) -> Optional[CheckpointTuple]:
        """读取指定 thread 的最新（或指定 checkpoint_id 的）checkpoint 及写入。"""
        await self.ensure_tables()
        configurable = config["configurable"]
        thread_id: str = configurable["thread_id"]
        checkpoint_ns: str = configurable.get("checkpoint_ns", "")
        checkpoint_id: Optional[str] = configurable.get("checkpoint_id")

        async with AsyncSessionLocal() as session:
            if checkpoint_id:
                row = (await session.execute(text(_SELECT_CHECKPOINT_BY_ID_SQL), {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                })).mappings().fetchone()
                if row is None:
                    return None
            else:
                row = (await session.execute(text(_SELECT_LATEST_CHECKPOINT_SQL), {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                })).mappings().fetchone()
                if row is None:
                    return None
                checkpoint_id = row["checkpoint_id"]

            # 1) 反序列化 checkpoint 主体
            checkpoint = self.serde.loads_typed((row["checkpoint_type"], bytes(row["checkpoint_blob"])))
            metadata = self.serde.loads_typed((row["metadata_type"], bytes(row["metadata_blob"])))

            # 2) 加载 channel_versions 对应的 channel_values
            versions: dict[str, Any] = checkpoint.get("channel_versions", {}) or {}
            blob_rows = (await session.execute(text(_SELECT_BLOBS_SQL), {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
            })).mappings().fetchall()
            blob_map: dict[tuple[str, str], tuple[str, bytes]] = {
                (b["channel"], str(b["version"])): (b["type"], bytes(b["blob"]))
                for b in blob_rows
            }
            channel_values: dict[str, Any] = {}
            for channel, version in versions.items():
                typed = blob_map.get((channel, str(version)))
                if typed and typed[0] != "empty":
                    channel_values[channel] = self.serde.loads_typed(typed)
            checkpoint = {**checkpoint, "channel_values": channel_values}

            # 3) 加载该 checkpoint 的中间写入（interrupt 恢复依赖这些写入）
            write_rows = (await session.execute(text(_SELECT_WRITES_SQL), {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            })).mappings().fetchall()
            pending_writes = [
                (
                    w["task_id"],
                    w["channel"],
                    self.serde.loads_typed((w["type"], bytes(w["blob"]))),
                )
                for w in write_rows
            ]

            parent_checkpoint_id = row["parent_checkpoint_id"]
            parent_config = (
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": parent_checkpoint_id,
                    }
                }
                if parent_checkpoint_id
                else None
            )
            return CheckpointTuple(
                config={
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": checkpoint_id,
                    }
                },
                checkpoint=checkpoint,
                metadata=metadata,
                parent_config=parent_config,
                pending_writes=pending_writes,
            )

    async def aput(
            self,
            config: RunnableConfig,
            checkpoint: Checkpoint,
            metadata: CheckpointMetadata,
            new_versions: ChannelVersions,
    ) -> RunnableConfig:
        """写入 checkpoint。channel_values 按版本拆到 blobs 表，主体存 checkpoints 表。"""
        await self.ensure_tables()
        configurable = config["configurable"]
        thread_id: str = configurable["thread_id"]
        checkpoint_ns: str = configurable.get("checkpoint_ns", "")
        parent_checkpoint_id = configurable.get("checkpoint_id")
        checkpoint_id: str = checkpoint["id"]

        # 复制一份并剥离 channel_values（与官方 InMemorySaver 的处理方式一致）
        checkpoint_body = checkpoint.copy()
        values: dict[str, Any] = checkpoint_body.pop("channel_values")  # type: ignore[assignment]

        typed_checkpoint = self.serde.dumps_typed(checkpoint_body)
        typed_metadata = self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))

        async with AsyncSessionLocal() as session:
            try:
                # 1) 写入每个新版本的 channel 数据；如果该 channel 本次没有值，写空标记
                for channel, version in new_versions.items():
                    if channel in values:
                        value_type, value_blob = self.serde.dumps_typed(values[channel])
                    else:
                        value_type, value_blob = "empty", b""
                    await session.execute(text(_UPSERT_BLOB_SQL), {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "channel": channel,
                        "version": str(version),
                        "type": value_type,
                        "blob": value_blob,
                    })
                # 2) 写入 checkpoint 主体
                await session.execute(text(_UPSERT_CHECKPOINT_SQL), {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                    "parent_checkpoint_id": parent_checkpoint_id,
                    "checkpoint_type": typed_checkpoint[0],
                    "checkpoint_blob": typed_checkpoint[1],
                    "metadata_type": typed_metadata[0],
                    "metadata_blob": typed_metadata[1],
                })
                await session.commit()
            except Exception:
                await session.rollback()
                raise

        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }

    async def aput_writes(
            self,
            config: RunnableConfig,
            writes: Sequence[tuple[str, Any]],
            task_id: str,
            task_path: str = "",
    ) -> None:
        """写入节点执行过程中的中间结果（interrupt 的恢复值就保存在这里）。"""
        await self.ensure_tables()
        configurable = config["configurable"]
        thread_id: str = configurable["thread_id"]
        checkpoint_ns: str = configurable.get("checkpoint_ns", "")
        checkpoint_id: str = configurable["checkpoint_id"]

        async with AsyncSessionLocal() as session:
            try:
                for idx, (channel, value) in enumerate(writes):
                    # WRITES_IDX_MAP 里的特殊 channel 使用负数下标，允许覆盖；普通写入不覆盖
                    write_idx = WRITES_IDX_MAP.get(channel, idx)
                    value_type, value_blob = self.serde.dumps_typed(value)
                    await session.execute(text(_UPSERT_WRITE_SQL), {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": checkpoint_id,
                        "task_id": task_id,
                        "idx": write_idx,
                        "channel": channel,
                        "type": value_type,
                        "blob": value_blob,
                        "task_path": task_path,
                    })
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def alist(
            self,
            config: Optional[RunnableConfig],
            *,
            filter: Optional[dict[str, Any]] = None,
            before: Optional[RunnableConfig] = None,
            limit: Optional[int] = None,
    ) -> AsyncIterator[CheckpointTuple]:
        """按时间倒序列出某个 thread 的 checkpoint 历史（HITL 调试 / 状态回溯用）。"""
        await self.ensure_tables()
        if config is None:
            return
        thread_id: str = config["configurable"]["thread_id"]
        checkpoint_ns: str = config["configurable"].get("checkpoint_ns", "")
        before_id = None
        if before:
            before_id = before["configurable"].get("checkpoint_id")

        async with AsyncSessionLocal() as session:
            rows = (await session.execute(text(_SELECT_CHECKPOINT_LIST_SQL), {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
            })).mappings().fetchall()
        count = 0
        for row in rows:
            cid = row["checkpoint_id"]
            if before_id and cid >= before_id:
                continue
            metadata = self.serde.loads_typed((row["metadata_type"], bytes(row["metadata_blob"])))
            if filter and not all(metadata.get(k) == v for k, v in filter.items()):
                continue
            if limit is not None:
                if count >= limit:
                    break
            # 复用 aget_tuple 加载完整 channel_values 与 pending_writes
            result = await self.aget_tuple({
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": cid,
                }
            })
            if result is None:
                continue
            yield result
            count += 1

    async def adelete_thread(self, thread_id: str) -> None:
        """删除某个 thread 的全部 checkpoint 数据（任务删除时清理用）。"""
        await self.ensure_tables()
        async with AsyncSessionLocal() as session:
            try:
                for sql in _DELETE_CHECKPOINT_TABLES_SQL:
                    await session.execute(text(sql), {"thread_id": thread_id})
                await session.commit()
            except Exception:
                await session.rollback()
                raise
