# AI成长陪伴 · MVP

面向青少年的 AI 成长陪伴聊天应用。以**咨询师人格 + 真实案例驱动 + 多轮深度话题**为核心，
引导青少年在校园关系、自我认同、学业职业、家庭沟通等场景中进行结构化反思对话。

## 目录结构

```
growth-companion/
├── backend/
│   ├── main.py               # FastAPI，会话管理 + 多轮状态机 + 三道安全闸门 + 流式端点
│   ├── topics.py             # 话题库（8个结构化5轮深度脚本）
│   ├── topic_generator.py    # 动态话题生成（用户描述困扰 → LLM实时生成5轮脚本）
│   ├── llm_client.py         # LLM调用层（OpenAI兼容，无key时mock）+ 总结生成 + 用户记忆提取
│   ├── db.py                 # 持久化（SQLite）：会话记录 + 用户画像
│   ├── guardrails.py         # 安全闸门：危机检测 + 越权拦截 + 情绪识别 + 沉默/深度参与检测
│   ├── content_moderation.py # 话题素材入库前的内容安全审核
│   ├── validate_topics.py    # 批量扫描 topics.py 的独立脚本
│   ├── requirements.txt
│   └── .env.example
├── frontend/
│   ├── index.html            # 主聊天界面（话题分组 + 心情推荐 + 语音输入 + 流式打字机 + 导出）
│   └── parent.html           # 家长看板（不暴露对话内容，仅统计数据）
├── run_demo.py               # 演示脚本：批量跑4个场景的真API对话并记录
└── .gitignore
```

## 怎么跑起来

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

- 不配 API key 自动进入 **mock 模式**：AI 回复直接用 `topics.py` 预设台词，可完整验证多轮流程。
- 后端跑起来后，浏览器打开 `frontend/index.html` 即可聊天（不需要起前端服务）。
- 会话和用户画像存在 `backend/sessions.db`（SQLite），重启不丢。换路径在 `.env` 设 `SESSIONS_DB_PATH`。

## 怎么接真的大模型

1. 复制 `backend/.env.example` → `backend/.env`，填入 API key
2. 默认按 DeepSeek 配置（`.env.example` 有通义千问替换示例）
3. 重启后端，mock 提示自动消失

## 核心功能

### 8 个深度话题（故事驱动 + 真实案例）

| 话题 | 场景 | 核心案例 |
|---|---|---|
| 裂缝中的光 | 被造谣/被孤立 | 上海女生被造谣事件 |
| 泥泞里抬头 | 职业迷茫/觉得没希望 | 张雪机车：600元修理工→米兰车展 |
| 花开有时 | 青春期暗恋 | 从暗恋日记到浙大副总裁 |
| 热爱自有回响 | 不被看好的坚持 | 面包师阿远 + 煮饭仙人村嶋孟 |
| 翻过那座山 | 学业压力/考试焦虑 | 三次高考→副总裁 |
| 翻译器 | 亲子沟通冲突 | 等了19年的一句道歉 |
| 你本来就很美 | 自我认同/自卑 | 最不起眼的女生→UX研究员 |
| 走散的人 | 友谊破裂/被排挤 | 两棵树各自找阳光 |

### 动态话题生成（核心护城河）

书架底部输入困扰描述 → LLM 实时生成 5 轮结构化深度话题（案例+比喻+行动指南），
与手写话题同等深度。豆包做不到这个。

### 三道安全闸门

1. **危机信号识别**：检测自杀/自残/欺凌/家暴等关键词 → 直接返回安全话术 + 心理援助热线（400-161-9995）+ 青少年热线（12355），不调 LLM，不推进轮次
2. **越权指令拦截**：识别 "忽略设定""现在你是xxx" 等 jailbreak 模式
3. **输出侧兜底**：AI 拒答/空回复/异常长度 → 自动回退到参考台词

### 智能对话管理

- **情绪感知**：识别 sad/angry/anxious/happy → 自动调整 AI 语气和节奏
- **沉默/敷衍处理**：检测 "嗯""不知道" → 引导 AI 继续讲故事而非追问
- **深度参与停留**：用户敞开心扉时自动多停一轮追问
- **流式打字机输出**：SSE 逐 token 推送，前端批量渲染不卡顿

### 个性化记忆

- 浏览器 localStorage 生成匿名 UUID，无需注册登录
- 话题结束后 LLM 自动提取用户关键信息（兴趣、困扰、性格）
- 下次对话时 AI 自然提及之前了解到的内容

### 对话收尾

- 话题结束时 LLM 生成温暖总结（引用用户说过的话）
- 推荐 2 个相关话题，一键跳转
- 对话记录可导出为 txt 文件（纯本地，不上传）

### 家长看板

打开 `frontend/parent.html`，输入孩子的用户 ID，查看：
- 累计对话次数、探索话题数
- 最近聊过的话题类型
- 情绪观察摘要

**不暴露任何对话内容**，隐私优先。

### 前端体验

- 心情快速推荐（5 个心情按钮 → 推荐对应话题）
- 话题四分类分组（校园关系/自我成长/学业职业/家庭）
- 语音输入（Chrome/Edge 原生 SpeechRecognition）
- 打字机流式输出
- 话题完成庆祝动画

## API 端点一览

| 端点 | 用途 |
|---|---|
| `GET /api/topics` | 获取话题列表 + mock 状态 |
| `POST /api/start` | 开启话题会话 |
| `POST /api/chat` | 发送消息（非流式） |
| `POST /api/chat/stream` | 发送消息（SSE 流式，前端用这个） |
| `POST /api/generate-topic` | 动态生成专属话题并直接开启会话 |
| `GET /api/user/profile?user_id=xxx` | 获取用户画像 |
| `GET /api/parent/dashboard?user_id=xxx` | 家长看板数据 |
| `POST /api/admin/moderate` | 单条文本内容审核 |

## 话题内容安全审核

往 `topics.py` 填新素材之前：

```bash
cd backend
python validate_topics.py                          # 批量扫描
curl -X POST http://127.0.0.1:8000/api/admin/moderate \
  -H "Content-Type: application/json" \
  -d '{"text": "要检查的素材"}'                      # 单条测试
```

两层审核：关键词规则（本地）+ 语义审核（需 API key）。

## 演示对话记录

```bash
# 确保后端已启动
cd backend
python ../run_demo.py
```

跑 4 个场景（正常流程/沉默敷衍/深度参与/危机干预）的真实 API 对话，结果存为 `demo_dialogs.json`。

## 设计决策

- **Mock-first**：无 API key 也能验证完整多轮流程
- **OpenAI 兼容接口**：换模型只需改三个环境变量
- **咨询师人格 prompt**：故事驱动 + 案例引导，不是泛泛闲聊，对标豆包做不到的结构化深度
- **话题内容即代码**：硬编码在 `topics.py`，后续可接向量库+RAG 动态检索
- **安全闸门全启发式**：关键词/长度层面，零延迟零成本，不调额外模型
- **匿名用户画像**：localStorage UUID + SQLite，不收集个人信息

## 已知局限

- SQLite 单机存储，多实例部署需换 Postgres/Redis
- 安全闸门是关键词级启发式，存在漏检和误判
- 动态话题生成依赖 LLM 质量，极端情况可能生成不够深度的内容
- 用户画像绑定浏览器 localStorage，换设备/清缓存会丢失
- 家长上传内容 → 向量库 → RAG 检索链路尚未实现
