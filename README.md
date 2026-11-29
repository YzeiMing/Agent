# 通用 RAG 知识库问答系统

基于 RAG 的文档问答后端。上传 PDF 后可以用自然语言提问，返回答案的同时给出引用编号、文件名、页码、章节和向量距离；检索结果没有达到设定的距离要求时直接拒答，不调用模型。问答记录和用户反馈都写进数据库，可以按时间范围统计问答量、拒答率、点赞率，点踩的问答会单独归档。

项目没有绑定具体行业。换一个领域只需要调整 `.env` 中的助手身份和场景规则配置，代码不用动。当前实现聚焦文档入库、检索问答、租户隔离和反馈统计，不包含前端页面或多 Agent 流程。

## 效果展示

以下是用 `samples/doc/` 里那篇 4 页中文论文实测出来的数据，原始返回在 `samples/api/` 下，可以直接打开看。

**分块**：4 页切成 22 块，页码分布 7 / 5 / 6 / 4，平均块长 348 字，其中 14 块带章节名。

**命中**（问"KAPS-5D一体化知识图谱体系包含哪四类图谱"）：

```
答案：KAPS-5D一体化知识图谱体系包含知识图谱、能力图谱、问题图谱和思政图谱四类图谱[1]。
     1. 知识图谱（Knowledge Graph，K）[1]
     2. 能力图谱（Ability Graph，A）[1]
     3. 问题图谱（Problem Graph，P）[1]
     4. 思政图谱（Socialist Core Values Graph，S）[1]

来源：融合AI与知识图谱的智慧教学模式构建与实践_刘胜男.pdf，第 2 页，2"谱智双驱"智慧教学模式构建
      距离 0.7533，相似度 0.6233，耗时 4318ms，召回 4 条
```

**拒答**（问"今天广州天气怎么样"）：255ms 返回固定拒答文案，`hit_count=0`，没有调用模型。

**运营统计**（一次 5 问会话）：3 个命中、2 个拒答，拒答率 0.4，反馈 2 赞 1 踩，平均延迟 3135ms。

## 能做什么

- 上传 PDF，自动解析文字、按章节和长度切块、向量化后写进向量库
- 提问时先检索再生成，答案带引用编号，编号和 sources 一一对应
- 检索结果全部超出距离阈值时直接拒答，不调用大模型
- 知识库管理：文档列表、单篇分块预览、删除、库容量统计
- 反馈闭环：赞和踩落库，badcase 池可以按天数和场景查
- 多租户隔离 + JWT 登录，免费账号 30 天内只能传 5 篇

## 整体流程

文档入库和问答是两条独立的链路，通过向量库连接起来：

1. **文档入库**：上传 PDF → 逐页提取文本 → 按章节和长度分块 → DashScope 批量向量化 → 写入当前租户的 Chroma 集合。分块时同时保存 `doc_id`、文件名、页码、章节和块序号，供后续溯源。
2. **检索问答**：用户登录后提问 → 根据用户的 `tenant_id` 选择集合 → 问题向量化并召回 top-k → 按距离阈值过滤 → 将保留的文本块拼入 prompt → DeepSeek 生成答案 → 返回答案和引用来源，并写入问答日志。
3. **反馈统计**：用户按 `qa_id` 点赞或点踩 → 反馈写入 PostgreSQL → 汇总问答量、拒答率、点赞率和文档覆盖度，点踩记录进入 badcase 池。

## 技术栈

- Web 框架：FastAPI + Uvicorn，Python 3.13
- 关系库：PostgreSQL 15，SQLAlchemy 2.0 异步 + asyncpg
- 向量库：Chroma 1.5.9，用 Docker 跑成服务端，数据挂载到本地 `chroma_db/`
- 大模型：DeepSeek（OpenAI 兼容接口，用 langchain-openai 调）
- 嵌入模型：阿里云百炼 DashScope 的 text-embedding-v2，1024 维
- PDF 解析：pdfplumber
- 认证：python-jose 签 JWT，passlib 做 bcrypt 哈希

Chroma 和 Postgres 都在 `docker-compose.yml` 里，应用本身跑在宿主机上，没有容器化。

## 跑起来

前置条件：Docker Desktop，Python 3.11 以上。

```powershell
# 1. 起依赖：chromadb(8001) 和 postgres(5432)
docker compose up -d

# 2. 建虚拟环境装依赖
python -m venv .saasrag_venv
.\.saasrag_venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 3. 准备环境变量，然后填两个 API Key
Copy-Item .env.example .env

# 4. 启动（必须在项目根目录执行，不然找不到 backend 包）
.\.saasrag_venv\Scripts\python -m uvicorn backend.app.main:app --reload --port 8000
```

本机冷启动约需 15 到 20 秒，主要耗时在 langchain 和 chromadb 的导入。日志打出"应用启动"之后就可以打开 `http://127.0.0.1:8000/docs` 点着试。

`.env` 里只有 `DEEPSEEK_API_KEY` 和 `DASHSCOPE_API_KEY` 是必填的，其余都有默认值，直接用模板里的就行。

### 启动后验证

接口文档位于 `http://127.0.0.1:8000/docs`。也可以用下面的 PowerShell 命令走完一次注册、登录、上传和问答；账号已注册时跳过注册命令即可。

```powershell
$base = "http://127.0.0.1:8000"
$email = "demo@example.com"
$password = "换成自己的密码"
$tenant = "demo"

# 注册，tenant_id 后续不要随意修改，否则会检索到另一个空集合
Invoke-RestMethod "$base/register" -Method Post `
  -ContentType "application/json" `
  -Body (@{email=$email; password=$password; tenant_id=$tenant} | ConvertTo-Json)

# 登录，/token 接收表单，不是 JSON
$token = (Invoke-RestMethod "$base/token" -Method Post `
  -Body @{username=$email; password=$password}).access_token
$headers = @{Authorization="Bearer $token"}

# 上传仓库内的样例 PDF，需要 PowerShell 7 的 -Form 参数
$file = Get-Item ".\samples\doc\融合AI与知识图谱的智慧教学模式构建与实践_刘胜男.pdf"
$upload = Invoke-RestMethod "$base/upload" -Method Post -Headers $headers -Form @{file=$file}
$upload.doc_id

# 后台入库需要等待，看到文档出现在列表中后再提问
Start-Sleep -Seconds 10
Invoke-RestMethod "$base/kb/documents" -Headers $headers

$question = @{question="KAPS-5D一体化知识图谱体系包含哪四类图谱？"} | ConvertTo-Json
Invoke-RestMethod "$base/ask" -Method Post -Headers $headers `
  -ContentType "application/json; charset=utf-8" -Body $question
```

正常情况下，文档列表中能看到文件名、页码和块数；`/ask` 返回 `refused=false`、非空的 `sources` 和对应的 `qa_id`。如果等待 10 秒后仍看不到文档，应查看后端终端中的后台任务日志，而不是重复上传。

## 目录结构

```
Agent/
├── backend/app/
│   ├── main.py                  入口，建表 + 注册路由
│   ├── api/
│   │   ├── dependencies.py      JWT 解析、上传配额检查
│   │   └── routes/              auth / upload / ask / kb / feedback / admin
│   ├── core/
│   │   ├── config.py            环境变量统一读取
│   │   └── database.py          异步 engine 和 session
│   ├── models/
│   │   ├── db_models.py         user / qa_log / feedback 三张表
│   │   └── schemas.py           请求和响应的 pydantic 模型
│   ├── services/
│   │   ├── vector_store.py      Chroma 读写、文档聚合、统计
│   │   ├── embedding_service.py 调 DashScope 批量向量化
│   │   ├── llm_service.py       DeepSeek 调用，带超时和重试
│   │   ├── prompt_service.py    system prompt、上下文拼装、拒答文案
│   │   ├── ops_service.py       运营统计、场景分类、badcase 查询
│   │   ├── subscription.py      订阅周期和上传配额
│   │   └── auth.py              注册、登录、密码哈希
│   └── utils/text_utils.py      章节识别和切块
├── scripts/build_samples.py     生成 samples/ 下的接口快照
├── samples/                     样例 PDF 和 8 份真实接口返回
├── main_version/                最早的单文件版本，留着看演进过程
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

`main_version/` 是刚开始学的时候写的单文件脚本，不参与运行，纯粹留个对照。

## 搭建过程

项目按先跑通主链路、再补功能和拆模块的顺序推进：

1. **先实现基础问答**：用 FastAPI 提供 `/ask`，接入 DeepSeek，先确认请求、模型调用和响应能够跑通。
2. **接入文档和向量检索**：增加 `/upload`，用 pdfplumber 提取 PDF 文本，按 500 字一块、50 字重叠切分；再把文本块写入 Chroma，提问时检索相关块并拼进 prompt，形成基本的 RAG 流程。
3. **调整上传处理方式**：解析、向量化和入库比较耗时，因此改用 `BackgroundTasks` 放到后台执行；嵌入统一使用 DashScope，避免本地加载模型带来的额外依赖。
4. **拆分代码结构**：单文件版本中，配置、请求模型、PDF 处理、向量库和接口都写在一起，后续修改容易互相影响。现在按 `api`、`core`、`models`、`services`、`utils` 分包，路由负责参数校验和流程编排，具体实现放到对应模块。

早期版本使用 `PersistentClient` 和固定的 `docs_collection` 集合；当前版本改为连接 Docker 中的 Chroma 服务，并按租户创建集合。`main_version/01.py` 保留了早期实现，可以直接和 `backend/app/` 对照。

## 接口

除了 `/register`、`/token` 和 `/`，其他接口都要带 `Authorization: Bearer <token>`。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/register` | 注册，body 传 email / password / tenant_id |
| POST | `/token` | 登录换 token，注意是表单提交不是 JSON |
| POST | `/upload` | 上传 PDF，返回 doc_id；超出配额返回 403 |
| POST | `/ask` | 提问，`top_k` 可选，1~10，覆盖默认召回数 |
| POST | `/feedback` | 赞或踩，同一个 qa_id 再评会覆盖前一条 |
| GET | `/kb/documents` | 文档列表，按 doc_id 聚合出页数和块数 |
| GET | `/kb/documents/{doc_id}/chunks` | 分块预览，`limit` 默认 100，最多 500 |
| DELETE | `/kb/documents/{doc_id}` | 删一篇，连带删它所有的块 |
| GET | `/kb/stats` | 库体检：总块数、文档数、平均块长、无元数据的历史块 |
| GET | `/ops/stats` | 运营统计，`days` 默认 7，范围 1~90 |
| GET | `/ops/badcases` | 点踩清单，带当时的引用来源，`days` 默认 30 |
| POST | `/admin/upgrade` | 把当前账号切成 pro，演示用 |

`/ask` 的返回结构：

```json
{
  "answer": "……四类图谱[1]。\n\n1. 知识图谱（K）[1]",
  "qa_id": 20,
  "refused": false,
  "hit_count": 4,
  "sources": [{"source": "xx.pdf", "page": 2, "section": "2 模式构建", "distance": 0.7533, "similarity": 0.6233}],
  "latency_ms": 4318
}
```

其中 `distance` 是 Chroma 返回的 L2 距离，也是阈值过滤实际使用的字段；`similarity` 按 `1 - distance / 2` 换算并限制在 0~1，只用于展示，不参与是否召回的判断。

## 实现上的一些说明

**切块分三级：页 → 章节 → 字数。**

早期版本先把整篇 PDF 拼成一段文本，再按 500 字一块、50 字重叠做定长切分。这个方式实现简单，但没有保留页码，也可能把一句话或同一章节的内容从中间切开。当前版本改为先按页解析，再按章节标题切段，最后在段内按字数切，同时保留页码和章节。

章节靠正则匹配 `第X章`、`一、`、`1.1`、`附录A`、`Chapter N` 这几种写法，标题超过 40 字就不当成标题，否则整段正文都可能被误判。定长切只在块尾 40% 的范围内找句号问号，找不到宁可超一点也不切在句子中间。500/50 沿用了早期验证过的参数，不是所有文档都适用，可以在 `.env` 中调整。

**引用编号必须和 sources 对得上。**

拼上下文时有总字数上限（2400 字），超了会丢掉后面的块，所以拼装函数会把实际用了几块返回出来，sources 只取前几块。不这么处理的话模型写了 `[3]`，sources 里可能只有 2 条，引用就串位了。

**拒答发生在检索之后、调模型之前。**

早期版本在没有检索结果时，仍会把用户问题直接交给模型，因此可能回答知识库之外的内容。当前版本先按 L2 距离过滤召回结果，全部超过阈值就返回固定文案，不再调用模型。实测库外问题 255ms 返回，正常问答要 4 到 6 秒，延迟差主要来自是否调用模型。这样做既减少无效调用，也避免模型根据常识补出库里没有的答案。

**多租户用集合隔离。**

早期版本的所有文本块都写入固定的 `docs_collection`，只适合单用户测试。当前版本的集合名是 `tenant_{tenant_id}`，读写都带同一个名字，用户表里的 tenant_id 决定进哪个集合，避免不同租户的数据混在一起。这里填错不会报错，只会查到一个空集合然后一直拒答，算是最容易踩的坑。

**元数据是平铺的。**

早期版本只保存文本和向量，回答后无法定位到原文位置。当前版本在分块时同时记录 `doc_id`、文件名、页码、章节和块序号。Chroma 的 metadata 只收标量值，所以这些字段都平铺保存，不做嵌套。早期传进去的块没有 doc_id，`list_documents` 会把它们统一归到一个叫 legacy 的条目里，不然这些块在统计里能看到却在列表里找不到来源。

**问答日志里的 sources 存成字符串。**

asyncpg 处理 JSONB 和 SQLAlchemy 默认行为有冲突，干脆序列化后存 Text 字段，读的时候再 `json.loads`。

**上传处理放到后台任务。**

早期版本在 `/upload` 请求内依次完成 PDF 解析、向量化和入库，文件较大时请求会一直等待。当前版本收到文件后先生成 `doc_id`，再把处理任务交给 `BackgroundTasks`，接口可以先返回。代价是返回 200 不代表入库完成，需要通过文档列表或分块接口确认处理结果。

**上传配额在依赖阶段就扣。**

`check_upload_limit` 在进入路由之前完成配额校验和计数，所以上传非 PDF 文件被 400 拒绝时，本周期额度也已经增加了一次。这是当前实现的行为；如果后续需要严格处理并发限额，应把校验和自增改为数据库中的条件更新或事务操作。

## 配置项

配置全在 `.env`，`.env.example` 里分好组也写了注释。常用几个：

| 变量 | 模板值 | 说明 |
| --- | --- | --- |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 500 / 50 | 切块长度和重叠字数，重叠必须小于块长 |
| `CHUNK_BY_HEADING` | true | 是否先按章节切，文档没有标题层级就关掉 |
| `RETRIEVAL_TOP_K` | 4 | 默认召回条数，请求里可以临时改 |
| `RETRIEVAL_DISTANCE_THRESHOLD` | 1.44 | L2 距离上限，小于等于 0 表示不启用 |
| `LLM_TEMPERATURE` / `LLM_MAX_TOKENS` | 0.15 / 800 | 问答不想让它发散，温度压低 |
| `ASSISTANT_ROLE` / `DOMAIN_NAME` / `ESCALATION_TEXT` | 见模板 | 助手身份，换行业改这三个就够 |
| `SCENE_RULES_FILE` | 空 | 场景分类规则的 json 路径，留空则覆盖率按文档算 |

表中的“模板值”指 `.env.example` 写入的值，不是代码中的缺省值。代码里的检索阈值缺省为 1.1，模板填的是 1.44。1.44 是拿这个项目的文档标出来的：库内问题的距离在 0.874 到 1.412 之间，库外的在 1.467 到 1.816 之间，取中间偏库内的位置。换一批文档要重新测一遍，不能直接照搬。

## 样例和实测数据

`samples/` 下有一份 4 页的中文论文 PDF，还有 8 份当时跑出来的接口返回，具体说明写在 `samples/README.md`。样例文档为刘胜男《融合AI与知识图谱的智慧教学模式构建与实践》，《电脑知识与技术》2026 年第 22 期，DOI：10.14004/j.cnki.ckt.2026.1130，仅用于功能演示。

想重新生成这些文件，先起服务，再跑 `scripts/build_samples.py`，脚本会自己上传、提问、抓接口，最后把文档删掉。脚本使用固定的测试账号和租户，正式环境使用前应修改脚本中的账号、密码和租户配置。

## 踩过的坑

**chromadb 的健康检查曾经一直显示 unhealthy。** 原因是当时用 curl 做检查，但镜像里没有安装 curl。当前 `docker-compose.yml` 已去掉这项检查；判断服务是否正常可以访问 `http://localhost:8001/api/v2/heartbeat`，有返回即可。

**建表用的是 `create_all`。** 它只会新建表，不会给已有表加字段。本地开发且没有需要保留的数据时，可以删表重建；正式环境应使用 Alembic 管理迁移。

**上传接口返回 200 只代表文件收到了。** 向量化在后台任务里做，要等几秒才会出现在文档列表里。后台任务跟着进程走，服务重启时正在处理的文档会丢。

**双栏 PDF 会被串栏。** pdfplumber 按行取文字，先读完左栏再读右栏，句子经常从中间断开；部分章节标题因为和正文粘在同一行而识别不出来，22 块里有 8 块 `section` 为空。要根治得改成按栏裁切（`page.crop` 左右两半），或者先把 PDF 转成带层级的文本再入库。

**免费账号 5 篇的额度按 30 天滚动算。** 调试时传多了会 403，把测试账号改成 pro 或者清一下计数就行。

**`/admin/upgrade` 只验证登录不验证权限。** 登录了谁都能把自己升成 pro，上线前要去掉。目前保留是为了演示方便。

**没有 rerank、多轮对话和流式输出。** 检索使用向量 top-k，每次提问独立，回答等模型全部生成完才返回。当前按单进程运行设计；多 worker 下各进程缓存不共享，后台任务也没有统一队列，尚未针对这种部署方式做适配。这些是现有限制，后续仍需完善。

## 数据在哪

向量和元数据在 `chroma_db/chroma.sqlite3`，由 Docker 挂载；用户、问答日志、反馈在 PostgreSQL 的命名卷 `pgdata` 里。两边都不在项目目录下，也不会进版本库。`.env` 里有 API Key，已经被 `.gitignore` 排除，提交前留意一下别把 `.env` 带上去。

## 相关文件

- [`.env.example`](.env.example)：全部配置项及说明。
- [`samples/README.md`](samples/README.md)：样例文档、接口返回字段和重新生成方法。
- [`scripts/build_samples.py`](scripts/build_samples.py)：接口快照生成脚本。
