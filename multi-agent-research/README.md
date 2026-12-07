# multi-agent-research

> 本地资料库驱动的多 Agent 调研报告系统：Planner 拆解 → 人工确认大纲 → 检索 / 分析 / 写作 / 核查 → 带引用 Markdown 报告，全过程 SSE 实时推送。

## 核心能力

- **五个固定角色**：Planner 动态拆解 1–8 个子问题，Researcher / Analyst / Writer / Reviewer 顺序执行，每步落库可审计
- **唯一人工暂停点**：`awaiting_outline` 可改子问题（增删改、上下移）后再恢复，其余状态全自动
- **可恢复状态机**：自研 `pending → planning → awaiting_outline → researching → analyzing → writing → reviewing → done`；重启把非终态置 `failed`（`interrupted`）
- **离线可测的检索**：中文 2-gram + BM25（k1=1.5, b=0.75），Top-5，同分按 chunk id 稳定排序
- **可溯源报告**：run 内证据全局编号 1..M，Writer 只允许 `[n]` 引用，Reviewer 检出越界引用与无据断言
- **实时轨迹**：SSE 推 `snapshot` / `run` / `step` / `error` / `done`，15s 心跳，非执行态仅发快照

## 目录结构

```
multi-agent-research/
├── backend/     # FastAPI + SQLAlchemy async + SQLite + BM25 + DeepSeek
│   ├── app/
│   │   ├── agents/        # planner / researcher / analyst / writer / reviewer
│   │   ├── api/           # documents / runs / events(SSE)
│   │   ├── orchestrator/  # 状态机、事件总线、Runner
│   │   ├── retrieval/     # chunker / tokenizer / bm25 / ingest
│   │   └── services/      # LLMClient / DeepSeekClient / FakeLLM
│   └── tests/             # pytest，全程离线
└── frontend/    # Vue 3 + TS + Vite + Element Plus + Pinia（三列工作台）
```

## 启动

后端：

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # 填入 DEEPSEEK_API_KEY
.\venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

前端（另一个终端）：

```powershell
cd frontend
npm install
npm run dev   # http://localhost:5174，/api 代理到 127.0.0.1:8000
```

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 空 | 未配置时创建 run 返回 500 `llm_not_configured` |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com` | OpenAI 兼容端点 |
| `DEEPSEEK_MODEL` | `deepseek-chat` | 模型名 |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 800 / 100 | 滑窗切分口径 |
| `RESEARCH_TOP_K` | 5 | 每个子问题检索条数 |
| `MAX_UPLOAD_MB` | 20 | 上传上限 |
| `LLM_TIMEOUT` | 120 | 单次调用超时（秒） |
| `DATABASE_URL` | `sqlite+aiosqlite:///data/app.db` | 数据库地址 |

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/documents` | 上传 PDF / TXT / MD |
| GET / DELETE | `/api/documents`、`/api/documents/{id}` | 列表 / 删除 |
| POST / GET | `/api/runs` | 新建 / 列表 |
| GET / DELETE | `/api/runs/{id}` | 详情 / 删除（非执行态） |
| PUT | `/api/runs/{id}/outline` | 仅 `awaiting_outline` |
| POST | `/api/runs/{id}/resume` | 仅 `awaiting_outline`，202 |
| POST | `/api/runs/{id}/cancel` | 执行态与 `awaiting_outline` |
| GET | `/api/runs/{id}/report.md` | 仅 `done`，下载 Markdown |
| GET | `/api/runs/{id}/events` | SSE 轨迹 |

错误统一返回 `{"detail": {"code": "...", "message": "..."}}`。

## 测试

```powershell
cd backend
.\venv\Scripts\python -m pytest -q   # 全部离线，FakeLLM 按角色返回固定输出
```

## 已知限制

- 全局单执行位，同一时刻只能跑一个调研
- 检索为纯关键词（BM25），无向量 / 语义改写
- 前端不做移动端适配（≥1280px 三列固定布局）
- `failed` / `cancelled` 为终态，只能同主题新建 run
