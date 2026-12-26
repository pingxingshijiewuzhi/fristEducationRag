# 清选：电商智能导购与商品对比 RAG

这是从 EduRAG 重构出的独立电商项目。输入预算和使用需求得到候选商品，也可以指定两至三款商品进行有证据的对比。原教育问答、学科分类、教育 FAQ、旧入口和旧前端已移除。保留本地 BGE-M3 模型目录，避免重复下载权重。

**所有演示商品、评价、价格均为虚构数据，不能用于真实购买决策。** `fixture://` 是样例来源标识，不是可访问的购物网站。

## 快速运行

在项目根目录，使用已有 `rag_env`：

```powershell
conda activate rag_env
# 已有 config.ini 可直接复用 mysql / milvus / deepseek 连接项
# 新环境：复制 config.example.ini 为 config.ini，并填写连接信息
# 仅首次初始化需要执行；已有数据可跳过
# python -m commerce.seed
python app.py
```

打开 http://127.0.0.1:8005 。接口文档为 http://127.0.0.1:8005/docs 。首次查询需要加载本地 BGE-M3，CPU 推理有等待时间。

也可以使用 `python -m uvicorn app:app --host 127.0.0.1 --port 8005` 启动。如果 8005 已有旧服务，请在原终端停止后重新启动，或使用 `python app.py --port 8006`。修改代码不会自动替换已经运行的旧进程。

新环境需要 `pip install -r requirements.txt`，并准备完整 BGE-M3 权重于 `rag_qa/models/bge-m3`，或设置 `SHOP_COMMERCE_EMBEDDING_PATH`。本次复用了已有环境，没有重新安装。MySQL 数据库与 Milvus database 须已存在；脚本仅创建新表/集合。

`commerce.seed` 幂等 upsert：写入 4 款商品、16 条知识、3 条 FAQ。再次执行会将这些演示 SKU 的价格库存恢复成样例值；不要将它作为生产同步任务。

默认复用 `[deepseek]` 模型配置。模型不可用时返回事实对比表与原始证据，并标记 `llm_unavailable_evidence_template`；这属于降级，不代表模型已成功调用。若希望完全不调用外部模型：

```powershell
$env:SHOP_COMMERCE_USE_LLM='false'
```

## 一条流程合并两种功能

```mermaid
flowchart TD
    U[用户问题 / 预算 / 勾选商品] --> P[校验输入与解析预算、商品编号]
    P --> F{审核 FAQ 精确或同义问命中?}
    F -->|是| FA[MySQL FAQ 直接答复]
    F -->|否| I{指定商品?}
    I -->|未指定| C[MySQL 查价格库存 → 预算及有货筛选 → 需求标签排序]
    I -->|指定| S[MySQL 读取指定 SKU → 标注超预算与缺货]
    C --> K[最多三款候选商品]
    S --> K
    K --> E[每款 SKU 分别检索手册与评价]
    E --> V[BGE-M3 dense + sparse → Milvus 加权混合检索]
    V --> G[补充公共选购知识 → 编号 E1/E2 等]
    G --> T[确定性参数对比表 + 来源证据]
    T --> L[LLM 基于证据解释适用人群与取舍]
    L --> O[统一返回导购结论、商品对比、来源与查询时间]
    T -->|LLM 失败| O
```

这里的“助手”是受控 RAG 工作流：模型负责解释，不允许自主写数据库或执行购买。没有沿用教育领域 BERT 分类，也不让模型凭空生成商品事实。

## 数据来自哪里，放在哪里

| 数据 | 真实业务来源 | 本项目存储 | 是否入 Milvus |
|---|---|---|---|
| SKU、型号、规格、适用标签 | 商家 PIM/商品中心、审核参数表 | MySQL `shop_products` | 规格用 SQL 精确比较；说明文本可入向量库 |
| 当前价格、库存 | 价格服务、库存服务、ERP 同步 | 演示使用 MySQL 价格库存列，每次查询读取 | 否，避免召回过期报价 |
| 产品说明、功能限制 | 品牌说明书、商品详情页、售后手册 | `shopping_knowledge_v1` 的 `manual` | 是，绑定 SKU |
| 已审核用户评价 | 自有评价库、商家授权导出、允许采集的网站 | `shopping_knowledge_v1` 的 `review` | 是，清洗后保留来源、原始 ID、日期、SKU |
| 通用选购知识 | 运营审核的知识文章 | `shopping_knowledge_v1` 的 `guide` | 是，SKU=`GLOBAL` |
| 稳定高频问答 | 客服日志统计 + 人工整理审核 | MySQL `shop_faq` | 当前不入，直接命中审核问句 |
| 搜索、点击、聊天、订单日志 | 埋点平台、客服系统、业务日志库 | 原日志系统/离线统计 | 不整库导入；不能把模型回答当商品事实 |

完整采集、清洗、增量同步、FAQ 边界与逐步代码讲解见 [实现说明](docs/implementation.md)。

## 文件与实现步骤

| 步骤 | 文件 | 做什么 |
|---|---|---|
| 1. 准备数据 | `commerce/seed.py`、`data/demo.json` | 构造四款扫地机器人、正负面体验与稳定 FAQ |
| 2. 存商品事实 | `commerce/repository.py` | 建 MySQL 表，价格库存每次请求读取，FAQ 审核同义句匹配 |
| 3. 存检索证据 | `commerce/vector_store.py` | BGE-M3 编码、Milvus schema/index、稳定 ID upsert、按 SKU/类型过滤 |
| 4. 合并导购对比 | `commerce/service.py` | 需求解析、筛选排序、分组检索、事实表、LLM 解释和失败降级 |
| 5. 提供页面/API | `app.py`、`static/index.html` | 展示商品、预算、选择对比对象、答案与来源 |
| 6. 接入评价 | `commerce/ingest.py` | 标准 JSONL 验证、脱敏、绑定 SKU、更新入库 |
| 7. 发现 FAQ | `commerce/faq_candidates.py` | 统计已审核日志的高频问句，输出待人工审核候选 |
| 8. 验证 | `tests/test_commerce.py`、`scripts/smoke.py` | 单元测试和真实数据库/API 冒烟测试 |

## 可以直接尝试的问题

- `预算3000元，家里养猫，希望少打理`：优先 B2，排除超预算 C3 和缺货 D4。
- `对比B2和C3，预算3000元`：两款都有说明与评价证据，C3 明确标注超预算。
- `A1和D4对比`：允许查看缺货 D4 的参数，但不会把它当有货商品推荐。
- `自动集尘和自动洗拖布有什么区别`：走 FAQ。
- `预算500元以内`：明确无匹配，不强行推荐。

API 示例（PowerShell）：

```powershell
$body = @{query='家里养猫，比较这两款'; product_ids=@('SW-B2','SW-C3'); budget=3000} | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8005/api/query -Method Post -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($body))
```

自然语言解析目前支持目录中的 SKU、商品名、A1/B2 等型号，以及“预算3000”“3千以内”等格式。复杂预算区间、品牌排除、跨品类需求尚未实现，明确条件可通过 API 字段传入。页面保留预算与勾选，但后端不自动解析“上一款”“它”等多轮指代。

## 验证与数据接入

```powershell
python -m unittest discover -s tests -p 'test_*.py' -v
python -m scripts.smoke
python -m commerce.ingest data/reviews_export.jsonl
python -m commerce.ingest data/reviews_export.jsonl --apply
python -m commerce.faq_candidates data/query_logs.jsonl
```

`scripts.smoke` 访问真实 MySQL/Milvus，经 FastAPI TestClient 测试路由；输出 [测试结果](docs/smoke-results.json)，含实际引用证据和模型是否成功。单元测试使用内存替身，不冒充实际数据库验证。

当前范围为教学可运行原型：单品类、小规模全量 SQL 读取、无账户权限/会话持久化、无交易操作；混合检索没有额外加载 CrossEncoder 重排。生产扩展需要 SQL 索引与分页筛选、版本化索引、评价删除同步、质量评估和服务鉴权。
