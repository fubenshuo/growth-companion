# AI成长陪伴 · MVP

按方案里说的第一步跑通的最小可用版本：Web聊天窗口 + 多轮话题状态机 + 2个话题（1个待你补充真实素材，1个可直接演示）。

## 目录结构

```
growth-companion/
├── backend/
│   ├── main.py               # FastAPI，session状态 + 轮次流转 + 防跑题 + 审核接口
│   ├── topics.py             # 话题库（结构化5轮脚本）
│   ├── llm_client.py         # 大模型调用（OpenAI兼容接口，无key时自动mock）+ 内容审核调用
│   ├── db.py                 # 会话持久化（SQLite）
│   ├── guardrails.py         # 防跑题检测（输入侧越权指令识别 + 输出侧兜底校验）
│   ├── content_moderation.py # 话题素材入库前的内容安全审核（关键词规则 + 语义审核）
│   ├── validate_topics.py    # 独立脚本：批量审核 topics.py 里已填的内容
│   ├── requirements.txt
│   └── .env.example
└── frontend/
    └── index.html            # 单文件聊天界面，直接双击用浏览器打开
```

## 怎么跑起来

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

不用配任何 API key 就能跑——`llm_client.py` 检测到没有 `LLM_API_KEY` 时会自动进入 **mock 模式**：
AI回复直接用 `topics.py` 里预设的台词，这样你可以先把"多轮话题会不会卡壳、状态机对不对"这件事验证完，
再决定要不要接真的大模型。

后端跑起来之后，直接用浏览器打开 `frontend/index.html` 就能聊了（不需要额外起前端服务）。

会话现在存在 `backend/sessions.db`（SQLite）里，重启后端不会再丢会话；换个存储路径可以在 `.env` 里设
`SESSIONS_DB_PATH`。

## 怎么接真的大模型

1. 把 `backend/.env.example` 复制成 `.env`，填入你的 API key
2. 默认按 DeepSeek 的接口配置（`.env.example` 里有通义千问的替换示例）
3. 重启后端，顶部的"mock模式"提示会自动消失
4. 如果想换会话数据库的存放路径，在 `.env` 里加一行 `SESSIONS_DB_PATH=你的路径`（不设则默认放在 `backend/sessions.db`）

## 怎么给新话题内容做安全审核

往 `topics.py` 里填新素材（比如把 `zhang_xue_ji_che` 第3-5轮的 `[TODO]` 换成家长上传文章里核实过的内容）
之前，建议先过一道基础审核：

```bash
# 方式一：批量扫描 topics.py 里已经填好的所有内容
cd backend
python validate_topics.py

# 方式二：后端跑起来之后，对着还没落库的一段文字单独测
curl -X POST http://127.0.0.1:8000/api/admin/moderate \
  -H "Content-Type: application/json" \
  -d '{"text": "你要检查的这段素材"}'
```

审核分两层：关键词规则（零成本，本地跑）+ 语义审核（配了 `LLM_API_KEY` 才会调用，mock 模式下自动跳过）。
`/api/admin/moderate` 不是给最终用户（青少年）用的接口，是给开发/内容运营在后台用的。

## 已知的简化 / 还没做的事

- `topics.py` 里 `zhang_xue_ji_che` 这个话题第3-5轮是 `[TODO]` 占位：
  涉及真实人物的具体情节和引用，我没有替你编，需要你从已核实的素材（家长上传的公众号文章）里填，
  填完记得跑一遍 `validate_topics.py`
- 防跑题现在有了输入侧越权指令识别 + 输出侧兜底校验（`guardrails.py`），但都是关键词/长度层面的
  启发式规则，不是语义级判断，漏检和误判都可能发生。输入侧命中越权模式（如"忽略之前的设定"）会
  直接跳过大模型调用，用固定话术拉回主线；输出侧检测到拒答/空回复/异常长度则回退到本轮参考台词。
  如果发现漏得多，可以考虑接一个专门的"话题符合度"打分调用做二次判断
- 内容审核（`content_moderation.py`）目前只覆盖了几类明显违禁词，关键词表需要按实际场景持续扩充；
  语义审核依赖大模型自身的判断，不能完全替代人工复核
- 家长上传内容 → 向量库 → RAG检索这条链路还没做，现在话题是硬编码在 `topics.py` 里的，
  等确认"多轮聊天体验没问题"之后再加这层
- SQLite 是单机文件数据库，真要多实例部署（比如后端起多个进程/容器）会有并发写入的问题，
  到那一步建议换 Postgres/Redis
