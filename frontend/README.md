# EduAgent Frontend

基于参考项目 `https://gitee.com/shuiruohanyu/agent_front` 的技术栈与目录结构实现，对接 `edu_agent_learn` 当前后端已实现的接口。

## 技术栈

- Vue 3 + TypeScript + Vite 5
- Vue Router 4 + Pinia
- Element Plus + @element-plus/icons-vue
- axios（统一 `/api/v1` 前缀、JWT 注入、错误处理）
- markdown-it / highlight.js（依赖保留，与参考项目一致）

## 目录结构

```
frontend/
├── index.html
├── package.json
├── vite.config.ts              # 端口 3000，/api 代理到 http://localhost:8888
├── tsconfig.json / tsconfig.node.json
├── .env.example
└── src/
    ├── api/
    │   ├── client.ts           # axios 实例 + JWT + 统一错误处理
    │   ├── auth.ts             # /auth/login、/auth/me
    │   ├── resume.ts           # /resume/upload、/resume/reviews...
    │   └── resumeOpt.ts        # /resume-optimize/tasks...（与新增优化 Agent 后端接口一致）
    ├── components/
    │   ├── layout/             # AppLayout、Sidebar
    │   ├── resume/             # 六维度卡片、分析仪表盘、图表、可展开报告
    │   └── resumeOpt/          # ResumeHtmlPreview（8 套模板 HTML 近似预览）
    ├── router/index.ts         # 登录守卫 + 路由懒加载
    ├── stores/auth.ts          # JWT 与用户信息
    ├── utils/
    │   ├── resumeOptStatus.ts  # 优化任务状态元信息、进度、下载工具
    │   └── resumeTemplateThemes.ts # 8 套模板主题配色/布局配置
    └── views/
        ├── LoginView.vue
        ├── DashboardView.vue
        ├── resume/
        │   ├── ResumeUploadView.vue   # 上传简历 + 历史审查记录
        │   └── ResumeReportView.vue   # 审查报告分析 / 详细记录
        └── resumeOpt/
            ├── ResumeOptUploadView.vue # 上传简历 + 目标岗位 + 优化素材 + 历史任务
            └── ResumeOptTaskView.vue   # 任务进度 / HITL 选模板 / 逐字稿 / 20 问 / 下载
```

> 说明：参考项目中 QA、试卷批改、模拟面试、教师端等模块在当前后端（`edu_agent_learn/backend/api/v1`）尚无对应接口，
> 因此前端只实现当前实际可用的「认证 + 简历审查 + 简历优化」模块，侧边栏与首页也只保留对应入口。

## 本地运行

1. 启动后端（当前 `.env.local` 配置 `APP_PORT=8888`）：

```bash
# 在项目根目录 edu_agent_learn 下
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8888
# 首次使用可灌入演示账号（student01 / teacher01 / admin，密码 123456）
PYTHONPATH=. python scripts/seed_data.py
```

2. 启动前端：

```bash
cd frontend
npm install
npm run dev
```

访问 `http://localhost:3000`，使用演示账号登录（如 `student01 / 123456`）。

## 与后端接口的对应关系

| 前端调用 | 后端接口 | 页面 |
| --- | --- | --- |
| `authApi.login / me` | `POST /api/v1/auth/login`、`GET /api/v1/auth/me` | 登录页、布局用户信息 |
| `resumeApi.upload / listReviews / getReview / deleteReview` | `/api/v1/resume/upload`、`/api/v1/resume/reviews...` | 简历审查上传页、报告页 |
| `resumeOptApi.upload` | `POST /api/v1/resume-optimize/tasks`（FormData：`file`、`target_position`、`materials` JSON 数组） | 简历优化上传页 |
| `resumeOptApi.list / getDetail` | `GET /api/v1/resume-optimize/tasks`、`GET /api/v1/resume-optimize/tasks/{id}` | 优化历史列表、任务详情页（自动轮询） |
| `resumeOptApi.templates` | `GET /api/v1/resume-optimize/templates` | 模板列表 |
| `resumeOptApi.preview` | `GET /api/v1/resume-optimize/tasks/{id}/preview`（axios blob，带 JWT） | HITL 默认模板 PDF 预览 |
| `resumeOptApi.selectTemplate` | `POST /api/v1/resume-optimize/tasks/{id}/select-template`（`{template_id}`） | HITL 选择模板后恢复 LangGraph |
| `resumeOptApi.download` | `GET /api/v1/resume-optimize/tasks/{id}/download`（axios blob 二进制流） | 下载 zip 压缩包 |

## 简历优化页面流程

1. 上传 PDF，填写目标岗位与可选素材（标准化 / 高大上 / 项目思路 / 其他要求），提交后跳转任务详情页。
2. 任务详情页轮询状态：`reviewing → optimizing → waiting_template → generating → done`。
   - 运行中实时展示审查结果、优化打分轮次表（主/备份模型交替）。
3. 状态为 `waiting_template`（LangGraph HITL interrupt）时：
   - 左侧展示 8 套模板卡片，默认选中 `classic_single`；
   - 右侧可切换「模板样式预览」（前端 HTML 近似展示所选模板配色与布局）与「默认模板 PDF 预览」（后端渲染的 PDF）；
   - 点击确认后调用选模板接口，后端通过 `Command(resume=template_id)` 续接图。
4. 状态为 `done` 时：
   - 展示优化结果（HTML 样式预览 + 最终六维度评分）；
   - 「优化过程」Tab 展示审查六维度/问题清单与每轮优化打分记录；
   - 「面试逐字稿」Tab 展示口语化逐字稿与 7-10 个项目追问；
   - 「20 个面试问答」Tab 展示 20 题问答、分数与通过情况；
   - 点击「下载优化结果（zip）」获取压缩包（优化简历 PDF + 逐字稿与 20 问 MD + 审查问题与修复 MD）。

## 构建

```bash
npm run build
```
