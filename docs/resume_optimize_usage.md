# 简历优化 Agent 使用说明

> 简历优化 Agent 全部为新增模块（`backend/agents/resume_optimize/`、`backend/services/resume_optimize/`、`backend/api/v1/resume_optimize.py`），
> 复用了原有简历审查 Agent（`backend/agents/resume/`），除在 `backend/api/router.py` 注册新路由外未修改原有基础设施。
> 完整流程图见：`docs/resume_optimize_flowchart.html` 与 `docs/resume_optimize_flowchart.png`。

## 一、完整接口流程

所有接口均在 `/api/v1/resume-optimize` 下，需要携带原有登录接口返回的 `Authorization: Bearer <token>`。

| 步骤 | 方法与路径 | 说明 |
| --- | --- | --- |
| 1 | `POST /tasks` | 上传简历 PDF（`file`）、目标岗位 `target_position`（可选，默认 `AI大模型应用工程师`）、简历素材 `materials`（可选，JSON 数组或换行文本，如 `["简历要标准化","增加一个 RAG 项目思路"]`）。后台启动「简历审查 -> 简历优化」LangGraph 图，返回 `optimize_id`。 |
| 2 | `GET /tasks/{optimize_id}` | 轮询任务状态。优化完成并进入 HITL 后 `status = waiting_template`，返回审查结果、优化分数/迭代记录、`template.preview_url` 与 8 套模板列表 `template.templates`。 |
| 3 | `GET /tasks/{optimize_id}/preview` | 查看默认模板 `classic_single` 生成的预览 PDF。 |
| 4 | `POST /tasks/{optimize_id}/select-template` | 请求体 `{"template_id": "modern_sidebar"}`。保存选择并在后台恢复图（`Command(resume=template_id)`），生成所选模板 PDF、口语化逐字稿、20 个常见面试题、最终 zip。 |
| 5 | `GET /tasks/{optimize_id}` | 轮询直到 `status = done`，响应中 `download_url` 即为下载链接。 |
| 6 | `GET /tasks/{optimize_id}/download` | 以二进制流下载最终 zip 压缩包。 |
| - | `GET /templates` | 获取 8 套可用模板列表与默认模板 id。 |
| - | `GET /tasks` | 获取当前用户的简历优化任务列表。 |

### 任务状态机

`reviewing`（审查/优化运行中） -> `waiting_template`（HITL 等待用户选择模板）
-> `generating`（生成 PDF / 逐字稿 / 20 问 / 打包） -> `done`（可下载）；任意阶段异常 -> `failed`（`error_msg` 记录原因）。

### 返回的下载链接示例

```json
{
  "optimize_id": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx",
  "status": "done",
  "download_url": "/api/v1/resume-optimize/tasks/xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx/download",
  "download_filename": "resume_optimize_xxxxxxxx.zip"
}
```

### 压缩包内容（固定 3 个文件）

1. `优化后的简历.pdf`：用户所选模板渲染的最终 PDF
2. `面试逐字稿与20个高频问题.md`：自我介绍 / 项目介绍 / 工作经历介绍 / 项目难点亮点与解决方案 + 7-10 个项目追问 + 20 个常见面试题及口语化答案
3. `简历审查问题与修复建议.md`：综合得分、六维度评分问题与建议、逐条问题定位与修复细节、多轮优化过程记录

## 二、核心流程与模型策略

1. **简历审查**：复用原有 `build_resume_graph()`，产出六维度评分、逐条问题诊断与整体评价。
2. **优化 + 打分循环**（条件边控制）：
   - 第 1 轮：主模型（DeepSeek）优化 -> 备份模型（GLM）打分；
   - 未达 85 分则回到优化节点，模型角色逐轮交替（第 2 轮备份优化 + 主模型打分，第 3 轮主模型优化 + 备份打分……）；
   - 六维度加权由代码计算（项目深度 30% + 技术匹配 25% + 表达 15% + 结构 15% + 量化 10% + 真实性 5%）；
   - 连续 5 轮仍未达 85 分，自动进入模板预览节点。
3. **HITL 模板选择**：默认模板渲染预览后 `interrupt` 挂起，前端展示预览与模板列表；用户选择后通过 `Command(resume=template_id)` 续接（状态持久化在 Postgres 自定义 checkpoint 表，支持跨 HTTP 请求恢复）。
4. **逐字稿**：口语化生成，校验项目追问数量必须为 7-10 个；逐字稿与项目问题入库。
5. **20 个常见面试题**：A 模型（主模型）提问 -> B 模型（备份模型）口语化作答 -> A 模型逐题打分 0-10，每题必须严格 > 7 分，最多循环 3 轮（后续轮次只重答失败题并带上轮评分评语），取最优一轮入库。
6. **打包下载**：汇总最终 PDF、逐字稿与 20 问 Markdown、审查问题与修复 Markdown 为 zip，接口以 `StreamingResponse` 二进制流返回。

## 三、数据库表

服务首次使用时自动幂等建表（不修改原有迁移文件）：

- `resume_optimize_tasks`：任务主表（状态、审查结果、优化结果、模板与产物路径）
- `resume_optimize_iterations`：每轮优化与打分明细（模型角色、分数、反馈）
- `resume_optimize_transcripts`：逐字稿结构化数据与 Markdown
- `resume_optimize_interview_questions`：面试问题与口语化回答（`category=project/common`，含分数、轮次、是否通过）
- `resume_optimize_checkpoints` / `resume_optimize_checkpoint_blobs` / `resume_optimize_checkpoint_writes`：自定义 LangGraph Checkpointer 表

## 四、测试

```bash
# 运行简历优化 Agent 全部测试（每个节点均有对应测试脚本 + 端到端图/服务测试）
python -m pytest -q tests/resume_optimize
```

测试覆盖：状态模型、双模型交替规则、审查桥接节点、优化节点、打分节点与条件边、8 套模板 PDF 渲染、HITL 预览/中断/恢复、逐字稿节点、20 问循环、ZIP 打包节点、自定义 Postgres Checkpointer、完整图端到端流程、服务层与 FastAPI 路由注册。
