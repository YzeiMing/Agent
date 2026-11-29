"""生成 samples/ 下的接口快照。

前置：docker compose up -d（chroma 8001 / postgres 5432），且 uvicorn 已在 8000 端口运行。
用法：项目根目录下  .\\.saasrag_venv\\Scripts\\python scripts\\build_samples.py

流程：登录 → 上传 samples/doc 里的样例 PDF → 轮询到入库完成 → 跑一轮问答会话
      → 依次抓 8 个接口 → 最后删除该文档，保持知识库干净。
"""
import json
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
PROJ = Path(__file__).resolve().parents[1]
PDF = PROJ / "samples" / "doc" / "融合AI与知识图谱的智慧教学模式构建与实践_刘胜男.pdf"
API = PROJ / "samples" / "api"

EMAIL, PASSWORD = "qa_calib@example.com", "Test123456"

# 库内 3 问、库外 2 问，用来把运营统计凑出有意义的分布
QUESTIONS = [
    ("hit", "KAPS-5D一体化知识图谱体系包含哪四类图谱？"),
    ("hit", "教学改革成效分析中，实验班和对照班的理论测试平均分分别是多少？"),
    ("hit", "BOPPPS教学流程分为哪几个环节？"),
    ("out", "今天广州天气怎么样，需要带伞吗？"),
    ("out", "公司年假有几天，可以跨年使用吗？"),
]


def dump(name, desc, obj):
    path = API / name
    payload = {"说明": desc, "response": obj}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  {name:26} {path.stat().st_size:>5} bytes")


def main():
    API.mkdir(parents=True, exist_ok=True)
    c = httpx.Client(base_url=BASE, timeout=180)

    c.post("/register", json={"email": EMAIL, "password": PASSWORD, "tenant_id": "123456"})
    token = c.post("/token", data={"username": EMAIL, "password": PASSWORD}).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    print("登录成功")

    with open(PDF, "rb") as f:
        r = c.post("/upload", files={"file": (PDF.name, f.read(), "application/pdf")}, headers=h)
    r.raise_for_status()
    doc_id = r.json()["doc_id"]
    print(f"上传成功 doc_id={doc_id}，等待后台入库")

    for _ in range(25):
        time.sleep(3)
        docs = c.get("/kb/documents", headers=h).json()["documents"]
        if any(d["doc_id"] == doc_id for d in docs):
            break
    else:
        raise RuntimeError("等待入库超时（检查 uvicorn 日志里的后台任务报错）")

    docs = c.get("/kb/documents", headers=h).json()
    dump("01_kb_documents.json", "GET /kb/documents，只保留本次上传的文档（legacy 条目原样保留）", {
        "tenant_id": docs["tenant_id"],
        "documents": [d for d in docs["documents"] if d["doc_id"] == doc_id],
    })

    dump("02_kb_chunks.json", "GET /kb/documents/{doc_id}/chunks，分块预览：页码与章节归属",
         c.get(f"/kb/documents/{doc_id}/chunks", headers=h, params={"limit": 100}).json())

    dump("03_kb_stats.json", "GET /kb/stats，知识库体检：总块数、文档数、平均块长、历史块数",
         c.get("/kb/stats", headers=h).json())

    # 一轮问答：库内 3 问 + 库外 2 问，结果同时写进 qa_log 供运营统计使用
    answers = []
    for kind, q in QUESTIONS:
        t0 = time.perf_counter()
        r = c.post("/ask", json={"question": q}, headers=h).json()
        r["_client_elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
        d = min([s["distance"] for s in r["sources"]], default=None)
        print(f"  [{kind}] refused={r['refused']} hit={r['hit_count']} "
              f"minDist={d} {r['latency_ms']}ms  {q[:24]}")
        answers.append((kind, q, r))

    first_hit = next(r for k, q, r in answers if k == "hit")
    first_out = next(r for k, q, r in answers if k == "out")
    dump("04_ask_hit.json", "POST /ask，库内问题：答案带 [编号] 引用，sources 带页码/章节/距离/相似度", first_hit)
    dump("05_ask_refused.json", "POST /ask，库外问题：拒答且不调模型（延迟应远低于正常问答）", first_out)

    # 反馈：两个赞 + 一个踩（踩的那条进入 badcase 池）
    dump("06_feedback.json", "POST /feedback，对一次回答点赞",
         c.post("/feedback", json={"qa_id": first_hit.get("qa_id"), "rating": 1,
                                  "reason": "引用页码正确"}, headers=h).json())
    third = answers[2][2]
    c.post("/feedback", json={"qa_id": answers[1][2].get("qa_id"), "rating": 1, "reason": "答案准确"},
           headers=h)
    c.post("/feedback", json={"qa_id": third.get("qa_id"), "rating": -1, "reason": "不完整",
                              "comment": "只列了六个环节名称，没说明每个环节对应的教学活动，图2 里的信息没被用上"},
           headers=h)

    dump("07_ops_stats.json", "GET /ops/stats?days=7，运营周报数据源",
         c.get("/ops/stats", headers=h, params={"days": 7}).json())

    dump("08_ops_badcases.json", "GET /ops/badcases?days=30，点踩清单（badcase 池）",
         c.get("/ops/badcases", headers=h, params={"days": 30}).json())

    d = c.delete(f"/kb/documents/{doc_id}", headers=h)
    print(f"清理完成：删除 {d.json().get('deleted_chunks')} 块，知识库恢复原状")


if __name__ == "__main__":
    main()
