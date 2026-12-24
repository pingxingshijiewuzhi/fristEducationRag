# 传智教育 EduRAG 集成问答系统

一个集成 **MySQL + Redis + BM25 + Milvus（RAG）+ FastAPI** 的问答系统：

- `mysql_qa/`：MySQL/Redis 数据、BM25 关键词检索（`bm25_search.py`）
- `rag_qa/`：Milvus 向量库（BGE-M3 稠密+稀疏混合检索、bge-reranker 重排）、查询意图分类、RAG 流程
- `static/`：Web 前端（`index.html`）
- `app.py`：实际给前端提供页面的 FastAPI 服务（8005 端口，含 `/api/*` 与 WebSocket `/api/stream`）
- `api.py`：另一个简化版接口（8000 端口，仅 `POST /query` 的 SSE 流式接口）
- `old_main.py` / `new_main.py`：命令行入口

## 功能特性

- **FAQ 高频问答（MySQL + Redis + BM25）**
  - MySQL `jpkbSelfTest` 表保存高频问题/答案；`jieba` 分词后用 `BM25Okapi` 打分，Softmax 归一化后与阈值（默认 `0.85`）比较。
  - Redis 同时做两层缓存：`qa_original_questions` / `qa_tokenized_questions` 缓存全部原始问题和分词结果（避免每次实例化都查 MySQL + 重新分词）；`answer:{query}` 缓存已经回答过的问题，命中直接返回，不再走 BM25。
- **Milvus 本地知识库 RAG**
  - 支持 `.pdf / .docx / .ppt / .pptx / .jpg / .png / .txt` 文档加载；支持按学科（`source`）过滤。
  - 父子分块（父块 `1200`、子块 `300`、重叠 `50`，可在 `config.ini` 的 `[retrieval]` 调整），子块入库、命中后按父块内容召回，降低切片导致的上下文割裂。
  - **BGE-M3** 同时生成稠密（dense）与稀疏（sparse）向量，Milvus 内做混合检索（`WeightedRanker(0.7, 0.3)`，稠密权重 0.7、稀疏权重 0.3）；再用 **bge-reranker-large（CrossEncoder）** 精排，返回 Top-`CANDIDATE_M` 个父文档。
- **意图识别与检索策略**
  - BERT 二分类（通用知识 / 专业咨询）：通用知识直接用 LLM 回答，专业咨询才进 RAG 检索。
  - LLM 根据问题选择检索策略：直接检索、假设问题检索（HyDE）、子查询检索、回溯问题检索。
- **大模型问答**
  - 当前默认走 **DeepSeek**（`[deepseek]` 配置，OpenAI 兼容接口），也保留了 DashScope（`[llm]`）配置；支持流式输出。
  - 支持带入最近 5 轮对话历史（Redis 缓存，MySQL `conversations` 表持久化）拼接 Prompt。
- **Web 前端 + FastAPI**
  - `app.py` 提供页面、`/api/*` 接口和 WebSocket `/api/stream`；`static/index.html` 提供对话界面、学科筛选、流式 Markdown 渲染、会话历史。
- **会话历史**
  - 每次会话生成 UUID `session_id`，问答写入 MySQL `conversations` 表；接口可查询/清空当前会话历史（默认保留最近 5 轮）。
- **RAGAS 评估**
  - `rag_qa/rag_assesment/rag_as.py` 使用 `rag_evaluate_data.json` 评估忠实度、答案相关性、上下文精度、上下文召回率，支持 DashScope / Ollama / DeepSeek 三种配置。

## 系统架构

### 整体链路

```mermaid
flowchart TD
    U["用户输入 query"] --> API["app.py FastAPI (8005)"]
    API --> G["问候语规则匹配"]
    G -->|命中| GA["返回模板回复"]
    G -->|未命中| BM["bm25_search.search (阈值 0.85)"]
    BM --> RC["Redis 缓存 answer:{query}"]
    RC -->|命中| CA["返回缓存答案"]
    RC -->|未命中| BM2["MySQL FAQ 问题 + jieba 分词 + BM25 + softmax"]
    BM2 --> TH{"最高分 > 0.85 ?"}
    TH -->|是| MA["MySQL 取答案 → 写 Redis 缓存"]
    MA --> CA
    TH -->|否| WS["WebSocket /api/stream"]
    WS --> NM["new_main.query → RAGSystem.generate_answer"]
    NM --> CL["BERT 意图分类 QueryClassifier"]
    CL -->|通用知识| LLM1["LLM 直接回答（无检索上下文）"]
    CL -->|专业咨询| SS["StrategySelector：LLM 选择检索策略"]
    SS --> VS["vector_store.hybrid_search_with_rerank"]
    VS --> EM["BGE-M3：query → 稠密 + 稀疏向量"]
    EM --> MS["Milvus 混合检索：WeightedRanker 0.7 / 0.3"]
    MS --> PD["子块命中 → 父块去重"]
    PD --> RR["bge-reranker-large 精排 → Top CANDIDATE_M"]
    RR --> PR["上下文 + 历史 + query → Prompt"]
    PR --> LLM2["LLM 生成答案"]
    LLM1 --> OUT["逐 token 流式返回 (WebSocket)"]
    LLM2 --> OUT
    OUT --> DB["写入 MySQL conversations"]
```

### 离线知识入库

```mermaid
flowchart LR
    D["rag_qa/data/ai_data 等目录中的文档"] --> L["document_processor 加载器<br/>pdf/docx/ppt/pptx/图片/txt"]
    L --> M["元数据: source / file_path / timestamp"]
    M --> P["父块切分 (1200/50)"]
    P --> C["子块切分 (300/50)"]
    C --> E["BGE-M3 向量化 (稠密 + 稀疏)"]
    E --> V["Milvus upsert：edurag_final 集合"]
```

### 模块职责

| 模块 | 主要文件 | 职责 |
|---|---|---|
| Web/API 服务 | `app.py`、`static/index.html` | 托管前端页面、会话接口、问答接口、WebSocket 流式输出 |
| 简化接口 | `api.py` | 8000 端口，仅 `POST /query`（SSE），与当前前端不配套 |
| 配置/日志 | `base/config.py`、`base/logger.py` | 读取 `config.ini`、日志初始化 |
| FAQ 检索 | `mysql_qa/db/MySQLClient.py`、`mysql_qa/cache/RedisClient.py`、`mysql_qa/retrieval/bm25_search.py`、`mysql_qa/utils/preprocess.py` | MySQL 问题/答案读写、Redis 缓存、jieba 分词、BM25 打分 |
| 文档加载/切分 | `rag_qa/core/document_processor.py`、`rag_qa/edu_document_loaders/`、`rag_qa/edu_text_spliter/` | 多格式文档加载、元数据、父子块切分（含 ModelScope 语义切分） |
| 向量库 | `rag_qa/core/vector_store.py` | Milvus 建表/索引、BGE-M3 编码、混合检索、bge-reranker 精排 |
| 意图分类 | `rag_qa/core/query_classifier.py` | BERT 二分类（通用知识/专业咨询），模型在 `core/bert_query_classifier/` |
| 策略选择/Prompt | `rag_qa/core/strategy_selector.py`、`rag_qa/core/prompts.py` | 调用 LLM 选择检索策略、封装 RAG/回溯/子查询/HyDE 等 Prompt |
| RAG 流程 | `new_main.py` 直接导入 `rag_qa/core/rag_system_new.py`；`old_main.py` 和 `rag_qa/rag_main.py` 直接导入旧版 `rag_system.py` | 意图分支、策略调度、检索、拼接上下文、调用 LLM、流式返回 |
| 会话/历史 | `new_main.py`、`old_main.py`、`app.py` | 组合 MySQL/Redis/BM25/RAG，维护 `conversations` 会话历史 |
| 评估 | `rag_qa/rag_assesment/rag_as.py`、`rag_evaluate_data.json` | RAGAS 指标评估 |

## 处理流程

### 1. 在线问答（Web）

1. 浏览器访问 `http://localhost:8005/`，`app.py` 返回 `static/index.html`；页面调用 `POST /api/create_session` 生成 `session_id`，并调用 `GET /api/sources` 加载学科下拉项。
2. 用户提交问题后，前端 `POST /api/query`（携带 `query`、`source_filter`、`session_id`）。
3. 后端先做问候语规则匹配；命中则直接返回模板回复（不查库、不调 LLM）。
4. 未命中则进入 `bm25_search.search(query, threshold=0.85)`：
   - 先查 Redis 缓存 `answer:{query}`，命中直接返回；
   - 否则 `jieba` 分词 → BM25 打分 → Softmax → 最高分 `> 0.85` 时从 MySQL 取答案并写回 Redis；
   - 否则 `need_rag=True`，`/api/query` 返回 `{"is_streaming": true, ...}`。
5. 前端收到 `is_streaming=true` 后连接 WebSocket `/api/stream`，发送 `{query, source_filter, session_id}`。后端发送 `start` 帧后调用 `new_main.query()`（内部会再次执行 BM25，未命中才走 RAG）：
   - 取该 `session_id` 最近 5 轮历史（`conversations` 表，倒序查后反转）；
   - `QueryClassifier` 分类为「通用知识」→ 直接用 LLM 回答（上下文为空，仍带历史）；
   - 分类为「专业咨询」→ `StrategySelector` 让 LLM 返回检索策略 → `retrieve_and_merge` → `vector_store.hybrid_search_with_rerank`；
   - 检索结果（父文档 `page_content`）拼成 `context`，与问题、历史、客服电话组装 RAG Prompt，调用 LLM 生成答案；
   - 逐 token 通过 WebSocket `token` 帧返回，结束后发 `end` 帧，并把问答写入 `conversations`。
6. 前端将 token 累积后用 `marked.js` 渲染 Markdown，并调用 `/api/history/{session_id}` 刷新侧边栏。

### 2. 离线向量入库

1. 将课件/文档放到 `rag_qa/data/<source>_data/`（例如 `ai_data/`、`java_data/`、`bigdata_data/`）。
2. `document_processor.load_documents_from_directory` 遍历文件，按格式选择加载器，写入元数据：`source`（文件夹名去掉 `_data`）、`file_path`、`timestamp`。
3. `process_documents` 先按 `PARENT_CHUNK_SIZE` 切父块并生成 `parent_id = doc_{i}_parent_{j}`，再把父块切成子块，子块元数据带 `parent_content`、`child_id`。
4. `VectorStore.add_documents`：
   - `BGEM3EmbeddingFunction` 对文本批量编码，得到稠密向量和稀疏 CSR 向量；
   - 以 `md5(page_content)` 作为主键 `id`，组装 `text / dense_vector / sparse_vector / parent_id / parent_content / source / timestamp`；
   - `client.upsert` 写入 Milvus 集合（不存在时由 `_create_or_load_collection` 自动建集合与索引）。

### 3. 检索策略（专业咨询分支）

| 策略 | 说明 | 实现位置 |
|---|---|---|
| 直接检索 | 用原 query 做 Milvus 混合检索 | `rag_system_new.retrieve_and_merge` 的 else 分支 |
| 假设问题检索（HyDE） | LLM 先根据 query 生成一段假设答案，再用假设答案去检索 | `_retrieve_with_hyde` |
| 子查询检索 | LLM 把复杂问题拆成多行子查询，逐个检索后按 `page_content` 去重合并 | `_retrieve_with_subqueries` |
| 回溯问题检索 | LLM 把问题改写成更简单的问题再检索 | `_retrieve_with_backtracking` |

> 注意：`strategy_selector.py` 的 Prompt 让 LLM 返回「假设问题检索」，而 `rag_system_new.py` 中判断的条件是「假设文档检索」；
> 名字不一致时该策略会落到默认「直接检索」分支。

### 4. 配置要点

- `source_filter` 目前使用去掉 `_data` 后的学科名（`ai/java/test/ops/bigdata`）；前端下拉框与后端 `/api/sources` 保持一致。
- `RETRIEVAL_K` 是粗排（Milvus 混合检索）返回的候选数，`CANDIDATE_M` 是精排后交给 LLM 的最终文档数（父子块召回）。
- 稠密向量字段为 `FLOAT_VECTOR`（CPU 推理输出 float32）；集合字段和索引由 `vector_store.py` 自动创建。

## 目录结构（仓库）

```
integrated_qa_system/
├── app.py                     # FastAPI 后端（8005），托管 static 前端
├── api.py                     # 简化版 API（8000）
├── old_main.py / new_main.py  # 命令行入口
├── config.ini                 # 本地配置（已 .gitignore，不入库）
├── base/                      # Config 配置与日志
├── mysql_qa/                  # MySQL / Redis / BM25 检索
├── rag_qa/
│   ├── core/                  # vector_store、rag_system(_new)、query_classifier 等
│   ├── models/                # 模型目录（只保留目录结构，权重按本文档下载）
│   ├── data/                  # 数据（PDF / CSV / 训练数据）
│   ├── edu_document_loaders/  # 文档加载器
│   ├── edu_text_spliter/      # 文本切分
│   └── rag_assesment/         # RAGAS 评估
└── static/                    # 前端页面与静态资源
```

> `.gitignore` 已排除所有模型权重及训练产物：`rag_qa/models/` 下各目录通过 `.gitkeep` 保留目录结构，
> 克隆后需按下面「模型下载」把模型放到对应位置。
> 微调后的意图分类模型 `rag_qa/core/bert_query_classifier/` 和训练输出 `bert_results/` 等也不在仓库中。

## 运行环境

- Python 3.12（开发时使用 conda 环境 `rag_env`）
- 主要依赖（开发环境实际版本，仅供参考）：
  `torch 2.7.0`、`transformers 4.51.3`、`sentence-transformers 4.1.0`、`huggingface-hub 0.36.2`、
  `FlagEmbedding 1.3.4`、`milvus-model 0.2.12`、`pymilvus 2.5.4`、`numpy 1.26.4`、`pyarrow 25.0.1`、
  `datasets 3.2.0`、`modelscope 1.25.0`、`rank-bm25`、`jieba`、`pymysql`、`redis`、
  `fastapi`、`uvicorn`、`openai`、`langchain`、`langchain-openai`、`langchain-community`、`langchain-text-splitters`
- 完整依赖建议自行导出：`pip freeze > requirements.txt`。

## 模型下载（重要）

仓库**不包含模型权重**，`rag_qa/models/` 下面只保留了空目录结构。请在项目根目录
（`integrated_qa_system/`）下把模型下载到对应目录，**每个模型都要下载完整仓库**：

| 本地目录（`rag_qa/models/` 下） | 用途 | ModelScope（国内推荐） | Hugging Face |
|---|---|---|---|
| `bge-m3/` | 稠密+稀疏 embedding（`vector_store.py` 中 `BGEM3EmbeddingFunction`） | [BAAI/bge-m3](https://www.modelscope.cn/models/BAAI/bge-m3) | [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) |
| `bge-reranker-large/` | 检索结果精排（`CrossEncoder`） | [BAAI/bge-reranker-large](https://www.modelscope.cn/models/BAAI/bge-reranker-large) | [BAAI/bge-reranker-large](https://huggingface.co/BAAI/bge-reranker-large) |
| `bert-base-chinese/` | 意图分类器 `QueryClassifier` 的分词器/预训练权重，也是微调起点 | [tiansz/bert-base-chinese](https://www.modelscope.cn/models/tiansz/bert-base-chinese) | [google-bert/bert-base-chinese](https://huggingface.co/google-bert/bert-base-chinese) |
| `nlp_bert_document-segmentation_chinese-base/` | 文档语义切分（`AliTextSplitter`，`modelscope.pipelines`） | [damo/nlp_bert_document-segmentation_chinese-base](https://www.modelscope.cn/models/damo/nlp_bert_document-segmentation_chinese-base) | —（ModelScope 专用模型） |

说明：

- **bge-m3 必须包含完整文件**：`config.json`、tokenizer 文件、`pytorch_model.bin`、`modules.json`、
  `1_Pooling/`，以及 `colbert_linear.pt`、`sparse_linear.pt`（FlagEmbedding 的稠密/稀疏向量需要）。
- bge-reranker-large 需要 `config.json`、`sentencepiece.bpe.model`、`pytorch_model.bin` 等完整文件。
- `nlp_bert_document-segmentation_chinese-base` 是 ModelScope 上的模型，需要 `modelscope` 的
  `document-segmentation` pipeline 格式，建议用 ModelScope 下载。

### 下载方法（三选一）

**方式一：ModelScope 命令行（推荐，国内网络友好）**

```bash
pip install "modelscope>=1.19"

cd integrated_qa_system
modelscope download --model BAAI/bge-m3 \
  --local_dir rag_qa/models/bge-m3
modelscope download --model BAAI/bge-reranker-large \
  --local_dir rag_qa/models/bge-reranker-large
modelscope download --model tiansz/bert-base-chinese \
  --local_dir rag_qa/models/bert-base-chinese
modelscope download --model damo/nlp_bert_document-segmentation_chinese-base \
  --local_dir rag_qa/models/nlp_bert_document-segmentation_chinese-base
```

**方式二：ModelScope Python API**

```python
from modelscope import snapshot_download

pairs = {
    "BAAI/bge-m3": "rag_qa/models/bge-m3",
    "BAAI/bge-reranker-large": "rag_qa/models/bge-reranker-large",
    "tiansz/bert-base-chinese": "rag_qa/models/bert-base-chinese",
    "damo/nlp_bert_document-segmentation_chinese-base":
        "rag_qa/models/nlp_bert_document-segmentation_chinese-base",
}
for model_id, local_dir in pairs.items():
    snapshot_download(model_id, local_dir=local_dir)
```

**方式三：Hugging Face（备选，需要能访问 HF）**

```bash
pip install huggingface_hub

cd integrated_qa_system
hf download BAAI/bge-m3 --local-dir rag_qa/models/bge-m3
hf download BAAI/bge-reranker-large --local-dir rag_qa/models/bge-reranker-large
hf download google-bert/bert-base-chinese --local-dir rag_qa/models/bert-base-chinese
# 国内访问不了 huggingface.co 时，可在命令前加环境变量：
#   export HF_ENDPOINT=https://hf-mirror.com      （Linux/macOS）
#   $env:HF_ENDPOINT = "https://hf-mirror.com"    （PowerShell）
```

> 也可以 `git clone https://www.modelscope.cn/BAAI/bge-m3.git rag_qa/models/bge-m3`
> （需要安装 git-lfs；文件很大，注意磁盘空间）。

## 本地配置文件 `config.ini`

`config.ini` 已被 `.gitignore` 排除，克隆后请自行创建（参考下面结构，值按自己的环境填写）。
**注意：ConfigParser 不会去掉值两侧的引号，所以 URL/key 不要加引号。**

```ini
[mysql]
host = 192.168.88.101
user = root
password = 你的密码
database = subjects_kg

[redis]
host = 192.168.88.101
port = 6379
password = 你的密码
db = 0

[logger]
log_file = D:/path/to/integrated_qa_system/logs/app.log

[milvus]
host = 192.168.88.101
port = 19530
database_name = demoDml
collection_name = edurag_final

[llm]
model = 你的模型名
dashscope_api_key = 你的 DashScope key
dashscope_base_url = https://dashscope.aliyuncs.com/compatible-mode/v1

[deepseek]
api_key = 你的 DeepSeek key
base_url = https://api.deepseek.com
model = deepseek-chat

[retrieval]
parent_chunk_size = 1200
child_chunk_size = 300
chunk_overlap = 50
retrieval_k = 3
candidate_m = 2

[app]
valid_sources = ["ai", "java", "test", "ops", "bigdata"]
customer_service_phone = 12345678
```

## 导入与路径约定

新旧入口固定绑定各自实现：`new_main.py` 使用 `rag_system_new.RAGSystem`（历史、流式回调），`old_main.py` 和 `rag_qa.rag_main` 使用 `rag_system.RAGSystem`（完整文本）。`app.py`、`api.py` 使用新入口。无需修改 `rag_qa/__init__.py` 切换版本；包级别不再导出含义不明确的 `RAGSystem`。

先激活 `rag_env`，然后在项目根目录运行命令。项目内使用包导入，不再修改
`sys.path`，也不依赖 IDE 的 Sources Root 或自动添加 `PYTHONPATH` 功能。

```powershell
conda activate rag_env
python app.py
# 以下命令按需单独运行：
python -m mysql_qa.main
python -m mysql_qa.test
python -m rag_qa.rag_main
python -m rag_qa.core.query_classifier
python -m rag_qa.rag_assesment.rag_as
```

子目录中的脚本请用 `python -m 包名.模块名` 启动，不再使用
`python rag_qa/core/query_classifier.py` 这类直接运行内部文件的方式。
在 PyCharm 中，将运行配置设为 **Module name**（例如 `rag_qa.rag_main`），
工作目录设为项目根目录，解释器选择 `rag_env`。
根目录的 `app.py`、`api.py`、`new_main.py`、`old_main.py` 仍可直接运行。

`project_paths.py` 统一定位项目自带资源：配置、模型、默认训练数据、示例文档和
训练输出不再依赖启动目录。`config.ini` 中相对日志路径相对于项目根目录；
配置文件参数的相对路径也相对于项目根目录。调用函数时显式传入的数据路径仍由调用方指定。
评估数据固定从评估脚本所在目录读取，评估仅在显式运行模块时执行。

导入和路径回归检查（不连接数据库、不加载模型权重、不调用 API）：

```powershell
python -m unittest discover -s tests -v
```

## 历史缓存、连接池与线程池

历史服务已接入 `new_main.py`、Web 和 SSE 入口。旧版 `old_main.py` 仍使用旧版 RAG，
共享的 MySQL 客户端升级为连接池；无需切换包导出。运行环境需要 `SQLAlchemy>=2,<3`
（当前 rag_env 已安装），不使用 ORM，业务 SQL 仍通过 PyMySQL 执行。

- 读取：Redis 命中直接返回最近 5 轮，空列表也缓存。未命中时，同一会话由一个持锁请求查询
  MySQL，其余请求短暂等待。缓存固定 TTL，读命中不续期。
- 保存：MySQL 事务内 INSERT 和裁剪，提交后原子更新缓存版本并删除历史缓存。不再额外 SELECT。
  `update_session_history` 现在返回 `None`；需要历史时调用 `get_session_history`。
- 清空：数据库提交后失效缓存。回填时同时检查锁所有者及缓存版本，避免旧读取重新填入已清空的历史。
- 连接池：每次操作借一个连接和独立游标，提交/回滚后归还，最大连接数有界。
  禁止再使用 `mysql_client.cursor` / `mysql_client.connection`；新代码使用 `with mysql_client.transaction() as cursor:`。
- 同一会话的数据库写入，通过新增 `conversation_sessions` 表中的 InnoDB 行锁串行处理。
  该表随程序启动自动创建；原有 `conversations` 数据不迁移、不清空。部署账号需要 CREATE 权限。
  事务保证依赖 InnoDB；原有会话表也应使用 InnoDB。
- HTTP 历史/FAQ 操作通过 Starlette 线程池执行，WebSocket/SSE 的同步生成器逐步在线程池中推进，
  关闭流时释放生成器。每个请求不会独占数据库连接等待大模型完成。
- Web 的非流式 FAQ 命中也会写入历史；问候模板仍沿用原行为，不记录历史。

可选配置（已有配置不添加这些字段也能使用默认值）：

```ini
[mysql]
# 将以下字段合并到已有 mysql 节，不要重复创建节名
port = 3306
pool_size = 8
pool_timeout = 2
connect_timeout = 3
io_timeout = 5

[redis]
socket_timeout = 1
max_connections = 32

[history]
cache_ttl = 30
wait_seconds = 2
lock_seconds = 30
```

Redis 故障时读取回退 MySQL，每个历史服务最多同时执行 `pool_size` 个数据库操作。
数据库提交失败会抛异常；提交成功但缓存失效失败只记录告警，不重试写入，旧缓存依靠 TTL 到期恢复。
这是最终一致方案，数据库提交与缓存失效之间也存在短暂窗口。其他程序直接修改会话表不会主动失效缓存。
连接池/回填等待超时，HTTP 历史接口返回 503；客户端不应盲目重试已经完成的问答写入。

`pool_size` 是每个进程的上限，多个 worker 的总连接数需要累加。线程池用于避免阻塞事件循环，
不是吞吐量保证；模型推理仍受 CPU/GPU、模型服务额度限制。同一会话同时发送多个问题可能使用相同的
先前上下文，当前只串行化数据库写入，不锁住整个模型生成过程。
缓存版本键与会话锁表记录会保留；只在会话确定退役且没有在途请求时协调清理，不应给版本键单独加短 TTL。

验证命令：

```powershell
python -m unittest discover -s tests -v
# 可选真实服务集成测试：仅读取连接配置，创建并清理 UUID 命名的测试表和 Redis 键
$env:RUN_HISTORY_INTEGRATION = '1'
python -m unittest discover -s tests -p test_history_integration.py -v
Remove-Item Env:RUN_HISTORY_INTEGRATION
```

## 运行方式

- **Web 页面（最常用）**：

  ```bash
  cd integrated_qa_system
  python app.py
  ```

  浏览器访问 <http://localhost:8005/>（不要直接双击打开 `static/index.html`，页面会请求同源的
  `/api/create_session`、`/api/sources`、`/api/history/...`、`/api/query` 和 WebSocket
  `/api/stream`，这些接口由 `app.py` 提供）。

- **命令行入口**：`python old_main.py` / `python new_main.py`

- **`api.py`** 是简化版本（8000 端口，仅 `POST /query` 的 SSE 返回），与 `static/index.html` 不配套。

## 数据存储

- **MySQL**
  - `jpkbSelfTest`：FAQ 高频问答表（`id`、`subject_name`、`question`、`answer`），供 BM25 检索和答案获取；
    `MySQLClient.fetch_questions()` 读取全部问题构建 BM25 索引，`fetch_answer(question)` 按问题查答案。
  - `conversations`：会话历史表（`id`、`session_id`、`question`、`answer`、`timestamp`，`session_id` 索引），
    由 `new_main.init_conversation_table()` 创建；`get_session_history` 优先读取 Redis，未命中才查询 MySQL；`update_session_history`
    在事务内写入并删除超出 5 轮的旧记录，提交后失效缓存，`clear_session_history` 同样在提交后失效缓存。
- **Redis**
  - `qa_original_questions`：FAQ 原始问题列表（JSON）
  - `qa_tokenized_questions`：问题分词结果列表（JSON）
  - `answer:{query}`：问答缓存（由 `RedisClient.set_data` 写入、`get_answer` 读取，`bm25_search` 命中后直接返回）
- **Milvus**（默认库 `demoDml`，集合 `edurag_final`）
  - 字段：`id`(VARCHAR 主键)、`text`(VARCHAR 65535)、`dense_vector`(FLOAT_VECTOR, dim=1024)、
    `sparse_vector`(SPARSE_FLOAT_VECTOR)、`parent_id`(VARCHAR 100)、`parent_content`(VARCHAR 65535)、
    `source`(VARCHAR 50)、`timestamp`(VARCHAR 50)
  - 索引：`dense_vector` 为 `IVF_FLAT`（`nlist=128`，`IP`）；`sparse_vector` 为 `SPARSE_INVERTED_INDEX`
    （`IP`，`drop_ratio_build=0.2`）
- **本地文件**
  - `rag_qa/data/<source>_data/`：原始文档（PDF/PPT/DOCX/图片/TXT 等）
  - `rag_qa/models/`：本地模型权重（脚本里按绝对/相对路径加载）
  - `rag_qa/core/bert_query_classifier/`：微调后的意图分类模型（不入库，见「注意事项」）
  - `logs/app.log`：运行日志（不入库）

## API 接口一览

### `app.py`（默认端口 8005，前端使用）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 返回 `static/index.html` |
| GET | `/static/*` | 静态资源（`StaticFiles` 挂载） |
| POST | `/api/create_session` | 生成新的 UUID `session_id`（仅生成，不落库） |
| POST | `/api/query` | 接收 `{query, source_filter, session_id}`；问候语/FAQ 直接回答；需要 RAG 时返回 `is_streaming: true` |
| WebSocket | `/api/stream` | 接收 `{query, source_filter, session_id}`，按 `start / token / end / error` 帧流式推送答案 |
| GET | `/api/history/{session_id}` | 返回该会话最近 5 轮历史 `{session_id, history:[{question, answer}]}` |
| DELETE | `/api/history/{session_id}` | 清空该会话历史 |
| GET | `/api/sources` | 返回 `config.VALID_SOURCES` |
| GET | `/health` | 健康检查 `{"status": "healthy"}` |

### `api.py`（8000 端口，简化版）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/query` | 请求体 `{query, source_filter, session_id}`，返回 `text/event-stream` 的 SSE 流；不提供 `/api/*` 与 WebSocket |

### 命令行入口

- `old_main.py` / `new_main.py`：初始化 `IntegratedQASystem`（MySQL + Redis + BM25 + VectorStore + RAGSystem），
  在终端循环读入 query / source_filter 并调用 `query()`；`new_main.py` 额外支持流式生成器与会话历史。

## RAGAS 评估

`rag_qa/rag_assesment/rag_as.py` 用 `rag_evaluate_data.json`（每条含 `question`、`context`（列表）、`answer`、`ground_truth`）
构建 RAGAS Dataset，评估以下指标：

- `faithfulness`：忠实度（答案是否基于给定上下文）
- `answer_relevancy`：答案相关性
- `context_precision`：上下文精度
- `context_recall`：上下文召回率

脚本里预留了三种模型配置（当前按需开关）：

| 编号 | LLM / Embeddings |
|---|---|
| 3.1 | `ChatOpenAI` + `DashScopeEmbeddings`（DashScope 远程） |
| 3.2 | `ChatOllama` + `OllamaEmbeddings`（本地 Ollama，需 `ollama serve`） |
| 3.3 | `ChatOpenAI` 指向 DeepSeek（`DEEPSEEK_*` 配置）+ `DashScopeEmbeddings` |

> DeepSeek 没有 embedding 接口，使用 3.3 时 embeddings 仍需另选服务（DashScope 或本地 Ollama/bge-m3）。
> 另注意 `ragas 0.4.4` 声明依赖 `datasets>=4`，而 `modelscope` 侧需要 `datasets 3.2.0`，评估脚本建议在独立环境运行。

## 注意事项（踩坑记录）

1. **密钥安全**：`config.ini` 含 MySQL/Redis 密码和 DashScope/DeepSeek API Key，已被 `.gitignore`
   忽略。仓库设置公开（Public）时注意检查 `git status`，不要把 `config.ini` 提交进去；若 key 曾泄露请重置。
2. **模型不进仓库**：BGE-M3、BGE-Reranker、BERT 等模型共约 5GB，GitHub 单文件上限 100MB。
   `.gitignore` 已排除模型权重，模型目录用 `.gitkeep` 保留结构。
3. **微调模型不在仓库**：`rag_qa/core/bert_query_classifier/` 是通过 `rag_qa/core/query_classifier.py`
   用 `models/bert-base-chinese` 微调得到的（约 390MB），不入库。首次使用请先训练，或把已有模型复制到该目录；
   训练/分类相关产物 `bert_results/`、`bert_logs/` 也已排除。
4. **意图分类微调保存（Windows）**：从 `bert_query_classifier` 加载后再 `save_pretrained` 回同一目录，
   safetensors 的文件映射未释放会报 `SafetensorError ... code: 1224`（文件被占用）。建议训练时输出到新目录，
   或先备份再替换。
5. **Milvus `source` 命名要一致**：`document_processor.py` 入库时把文件夹名末尾的 `_data` 去掉作为
   `source`（`ai_data` → `ai`、`java_data` → `java`、`bigdata_data` → `bigdata`）。
   前端下拉框/检索过滤传的值也必须是 `ai/java/...`；否则过滤结果为空（RAG 会因上下文为空而退化为通用回答）。
6. **向量类型**：CPU 上 BGE-M3 输出的是 `float32`，Milvus 集合的 `dense_vector` 字段应使用
   `DataType.FLOAT_VECTOR`（不是 `FLOAT16_VECTOR`），否则 upsert 报
   “Expected an np.ndarray with dtype=float16”。
7. **内存占用**：`VectorStore()` 会加载 BGE-M3（约 2.3GB）和 bge-reranker-large（约 1.3GB）。
   运行 `app.py` 的同时再跑 `vector_store.py` 插入数据，会重复加载一套模型，容易因内存不足导致原生崩溃
   （退出码 `-1073741819` / `0xC0000005`）。插入数据前先停掉 `app.py` 或确保内存充足。
8. **绝对路径**：部分脚本里有写死的 Windows 绝对路径，例如
   `rag_qa/edu_text_spliter/edu_model_text_spliter.py` 里的 `model=r'D:\...\rag_qa\models\nlp_bert_document-segmentation_chinese-base'`、
   `rag_qa/core/vector_store.py` `__main__` 里的 `directory_path`、`config.ini` 的 `log_file`。
   换机器后请改成自己的路径。
9. **依赖版本冲突**：`modelscope 1.25.0` 需要 `datasets < 4`（本项目用 3.2.0，且 `huggingface-hub<1.0` 适配
   `transformers 4.51.3`）；而 `ragas 0.4.4` 声明需要 `datasets>=4.0.0`。RAGAS 评估
   （`rag_qa/rag_assesment/rag_as.py`）建议单独建环境或用兼容版本运行。
10. **前端 CDN**：`static/index.html` 引用了外网 `marked.js` 和 Font Awesome；离线/国内网络不通时
    页面会加载失败或出现 `marked is not defined`，可自行下载到本地 `static/` 并改成本地引用。
11. **首次建库**：首次需在 Milvus 创建集合（`vector_store.py` 的 `_create_or_load_collection` 会自动建），
    并把 `rag_qa/data/` 下的文档通过 `process_documents` + `add_documents` 入库；Milvus/MySQL/Redis
    需先启动并保证网络可达。

## 后续可完善

- 固定依赖版本（生成 `requirements.txt` / `pyproject.toml`），隔离 RAGAS 评估环境
- 补充 Dockerfile / docker-compose（MySQL、Redis、Milvus、应用一键启动）
- 侧边栏支持多会话列表（后端增加会话列表接口，前端持久化当前会话、增加「+ 新建会话」累积展示）
- 检索策略命名统一（「假设问题检索」与代码里的「假设文档检索」）
- 模型路径、端口、超时等改为配置项，去掉脚本里的绝对路径
- 增加接口鉴权、限流与前端 CDN 资源本地化

### 网页历史会话

网页侧栏通过浏览器 localStorage（`edurag.sessions.v1`）保存会话 ID、首个问题标题、最近轮数和当前选择。新建只追加入口；点击旧会话通过原有历史接口读取内容；刷新恢复上次选择。清空当前需要确认，只清除当前会话内容，其他会话入口不受影响。生成回答期间暂时禁用新建、切换和清空，避免请求串到其他会话。

会话入口限当前浏览器、当前站点地址，不跨设备同步；清除站点数据或更换浏览器后不能恢复入口。存储不可用时页面会显示提示。历史内容仍由后端 MySQL / Redis 提供，目前每个会话仅保留最近 5 轮；这不是完整聊天归档。修复前未保存的会话 ID 无法通过此列表自动找回。

前端回归测试（无需模型和数据库）：`node --test tests/test_frontend_sessions.cjs`，覆盖新建保留、切换与刷新恢复、清空隔离、接口失败、回答期间的切换保护及浏览器存储不可用。
