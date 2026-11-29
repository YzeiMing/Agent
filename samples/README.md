# samples —— 效果快照

这里放的是跑通之后真实抓下来的接口返回。目的是**不用装环境、不用 API Key、不用等 Docker 起**也能看到系统长什么样；面试时对方问"效果如何"，直接打开这几个 json 比当场起服务稳。

## 样例文档

`samples/doc/融合AI与知识图谱的智慧教学模式构建与实践_刘胜男.pdf`

刘胜男. 融合AI与知识图谱的智慧教学模式构建与实践[J]. 电脑知识与技术, 2026, 22(22): 130-133.

4 页、双栏排版、带 `0 引言 / 1 研究现状 / 1.1 / 1.2 / 2 / 3.x / 4 / 5 结束语` 这种编号标题，正好能验证分块器对中文章节标题的识别能力。**这份文件仅用于本地演示**，正式对外分享前建议换掉或只保留前两页。

## 目录

```
samples/
├── README.md
├── doc/
│   └── 融合AI与知识图谱的智慧教学模式构建与实践_刘胜男.pdf
└── api/
    ├── 01_kb_documents.json   # GET  /kb/documents
    ├── 02_kb_chunks.json      # GET  /kb/documents/{doc_id}/chunks
    ├── 03_kb_stats.json       # GET  /kb/stats
    ├── 04_ask_hit.json        # POST /ask   库内问题
    ├── 05_ask_refused.json    # POST /ask   库外问题
    ├── 06_feedback.json       # POST /feedback
    ├── 07_ops_stats.json      # GET  /ops/stats
    └── 08_ops_badcases.json   # GET  /ops/badcases
```

## 每份文件看什么

| 文件 | 关键字 | 这份数据说明了什么 |
|---|---|---|
| `01_kb_documents` | `chunks=22`、`pages=[1,2,3,4]`、`page_count=4` | 结构化沉淀：4 页切成 22 块，页码元数据完整 |
| `02_kb_chunks` | `page`、`section`、`chunk_index`、`char_len`、`text` | 分块质量：页码分布 7/5/6/4，平均块长 348 字，14 块带章节名 |
| `03_kb_stats` | `total_chunks=30`、`document_count=3`、`avg_chunk_chars=374` | 知识库体检：库里 3 篇文档、30 块、平均 374 字/块 |
| `04_ask_hit` | `answer` 里的 `[1]`、`sources` 的 `page`/`section`/`distance`/`similarity` | 一次命中召回 4 条，最相关在第 2 页第 2 章，距离 0.7533 |
| `05_ask_refused` | `refused=true`、`hit_count=0`、`latency_ms=255` | 库外问题 255ms 返回，对照命中的 4.3s，证明没调模型 |
| `06_feedback` | `qa_id`、`rating` | 反馈落到对应的问答记录上，同一 qa_id 再评会覆盖而不是累加 |
| `07_ops_stats` | `total_questions=5`、`refusal_rate=0.4`、`positive_rate=0.67`、`coverage` | 一次 5 问的真实会话：3 中 2 拒，2 赞 1 踩 |
| `08_ops_badcases` | `question`、`answer`、`reason`、`comment`、`sources` | 点踩的问答连同当时的引用来源一起归档，可原样复现 |

## 怎么重新生成

```powershell
# 1) 起依赖（chroma 8001 / postgres 5432）
docker compose up -d

# 2) 起服务（必须在项目根目录）
.\.saasrag_venv\Scripts\python -m uvicorn backend.app.main:app --port 8000

# 3) 跑抓取脚本
.\.saasrag_venv\Scripts\python scripts\build_samples.py
```

脚本做的事：登录 → 上传 `doc/` 里的 PDF → 轮询等入库完成 → 跑 3 个库内问题 + 2 个库外问题 → 依次抓 8 个接口 → 打 2 个赞 1 个踩 → 最后删掉这篇文档，让知识库回到原状。

脚本会打印每问结果，方便核对：

```
[hit] refused=False hit=4 minDist=0.7533 4318ms  KAPS-5D一体化知识图谱体系包含哪四类图谱？
[hit] refused=False hit=2 minDist=0.6179 4764ms  教学改革成效分析中，实验班和对照班...
[hit] refused=False hit=1 minDist=0.9769 6067ms  BOPPPS教学流程分为哪几个环节？
[out] refused=True  hit=0 minDist=None   255ms  今天广州天气怎么样...
```

## 需要知道的事实

**一、双栏串行，句子会被截断。** `pdfplumber` 默认按行取文字，双栏论文先读完左栏再读右栏，块里就会出现 `富的教学资源。目前，我们已经依托学习通平台完成` 这种从中间开始的句子；而且 `3`、`3.1`、`4` 三个标题因为和正文粘在同一行、超过 40 字上限而没被识别成章节，22 块里有 8 块 `section` 为空。这是**已知限制**：要解决得改成按栏裁切（`page.crop` 左右两半），或者先把 PDF 转成带层级的文本再入库。

**二、`similarity` 是换算值。** 底层存的是 L2 距离，`similarity = 1 - distance/2`，所以 `0.7533` 对应 `0.6233`。面试被问到"相似度怎么来的"要能答出这一层。

**三、255ms 和 4318ms 的差值就是设计本身。** 库外问题在阈值过滤后没有候选，直接返回固定拒答文案，不进模型——既省 token，也不给模型胡编的机会。

**四、`07` 的数字来自一次 5 问会话，不是编的。** 3 个库内命中、2 个库外拒答，拒答率 0.4；`coverage.mode=document` 说明没配场景规则时自动降级成按文档统计覆盖率。

**五、`08` 这条 badcase 是真踩的。** BOPPPS 六个环节答对了，但没展开每个环节对应什么教学活动——论文图 2 里其实有，属于"答案正确但不够用"，点踩原因照实写。这种样本比"胡编乱造"更有讨论价值。

**六、免费额度会挡住重跑。** 免费用户 5 篇/30 天，脚本跑到第 6 次会 403。调试时直接把测试账号改成 pro：

```powershell
docker exec agent-db-1 psql -U postgres -d rag_saas -c "UPDATE ""user"" SET plan='pro', documents_uploaded_this_cycle=0 WHERE email='qa_calib@example.com';"
```

**七、PDF 1.9 MB。** 里面嵌了 5 张统计图。仓库能放，但在意 clone 体积的话，可以只保留前两页（文字层完整），或换纯文字版。

## 面试时的用法

先贴 `04_ask_hit.json`：讲"答案里的 `[1]` 对应 sources 的页码和章节，dist 0.7533 是 L2 距离，similarity 是 `1-d/2` 换算值"。

再贴 `05_ask_refused.json`：讲"库外问题 255ms 就返回，因为阈值过滤后没候选，根本没调模型——省 token，也不给模型胡编的机会"。

最后贴 `07` + `08`：讲"这些数字是 `qa_log`、`feedback` 两张表算出来的；点踩的问答连当时的引用来源一起进 badcase 池，下一步就是拿它去调 prompt 或调阈值"。
