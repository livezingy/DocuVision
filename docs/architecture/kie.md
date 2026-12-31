# 文档级 KIE（关键信息抽取）

> 本文档描述 **当前实现** 与 **对外契约**；系统总纲见 [docuvision-system-design.md](./docuvision-system-design.md) §7.8、§9。云端验收记录见 [KIE_TEST_RUN_TRACKER.md](./KIE_TEST_RUN_TRACKER.md)。**GPU 环境验证顺序**见 [CLOUD_VALIDATION.md](./CLOUD_VALIDATION.md)。

## 1. 目标与范围

- **目标**：对 `invoice` / `receipt` / `id_card` / `passport` / `bank_card` / `coi` / `pico` 等类型（当前在册七类），在通用版面与表格流程之后，输出 **结构化字段（当前为 Qwen2.5-VL 按 YAML schema 解析得到的 JSON 字典）**，供 API 与前端 **Content > Fields** 与最终任务 JSON 展示。
- **不在本文**：字段级 bbox 与画布联动（可后续增量）；通用 OCR、表格单元格解析、公式/印章（见总纲）。
- **依赖与显存**：主流程 KIE 使用 **Hugging Face `transformers` + Qwen2.5-VL**，与 Paddle GPU 栈可共存于同一机，但 **峰值显存叠加**，部署时需预留或分时。

## 2. 当前引擎与代码入口

| 项目 | 说明 |
|------|------|
| 推理引擎 | **Qwen2.5-VL**（`Qwen2_5_VLForConditionalGeneration` + `AutoProcessor`） |
| Prompt / Schema | `backend/app/services/kie/kie_configs/*.yaml`，由 [`KieManager`](../../backend/app/services/kie/KieManager.py) 加载 |
| 服务入口 | **`QwenDocumentKIEService.extract_fields(...)`**（[`kie_qwen_service.py`](../../backend/app/services/kie_qwen_service.py)） |
| 编排 | `kie_step` 在 `document_pipeline_orchestrator.py` 中于表格等步骤之后执行；`phase1_envelope_step` 将非空 `kie_fields` 写入 `view.fields` |

环境变量（可选）：`DOCUVISION_KIE_QWEN_MODEL_ID`（默认指向 ModelScope 本地缓存：`/root/.cache/modelscope/hub/models/Qwen/Qwen2___5-VL-3B-Instruct`）、`DOCUVISION_KIE_QWEN_DEVICE_MAP`、`DOCUVISION_KIE_QWEN_TORCH_DTYPE`（见 `app/core/config.py`）。**`DOCUVISION_KIE_WARMUP`**：设为 `1`/`true`/`yes`/`on` 时，进程启动后在后台预加载 KIE 模型（不阻塞服务就绪；失败仅打日志）。**`backend/.env.cloud` 中默认写入 `DOCUVISION_KIE_WARMUP=1`**，便于云端首次分析前完成冷加载；显存紧张的本机复制为 `.env` 时可注释该行。首次真实推理仍可能较慢，取决于缓存与 GPU。

## 2.1 进度与可观测性

- WebSocket / 任务进度：进入 KIE 后依次推送 **`KIE: preparing model and inputs...`** 与 **`KIE: inference running...`**，完成仍为进度 80 的完成文案。
- 服务端日志：`kie_step` 打 **`KIE step start`** / **`KIE step completed`**（含 `task_id`、`document_type`、`fields_count`、`kie_infer_ms`、`kie_wall_ms` 等）；跳过与失败路径带 `stage` / `error_code`。

## 2.2 Python 依赖（torch / transformers）

- **清单**：见仓库根下 [`backend/requirements.txt`](../../backend/requirements.txt) 中 **KIE** 小节：`transformers`、**`accelerate`**（`device_map=auto` 必需）与 **`torch` + `torchvision`**（均在 [`requirements-gpu-torch.txt`](../../backend/requirements-gpu-torch.txt)；GPU 环境用 PyTorch **cu124** 索引，勿只装 `torch`）。
- **与 Paddle 同机**：两者可能同时占 GPU 显存，请预留或分时；KIE 首次加载模型可达数十秒，可用 `DOCUVISION_KIE_WARMUP` 在空闲时预热。

## 3. 数据流（简图）

```mermaid
flowchart LR
  img[preprocessed or per-page PDF raster]
  km[KieManager + YAML prompts]
  merge[merge_kie_fields optional]
  fields[kie_fields dict]
  view[view.fields]

  img --> km --> merge --> fields --> view
```

- **输入图像**：
  - 优先 **栅格图** 形式的 `preprocessed_image_path`（layout 预处理输出，扩展名 `.png`/`.jpg` 等）。
  - 编排器 **不会** 再用原始 `file_path` 回填 `preprocessed_image_path`（避免 PDF 被 PIL 直接打开）。
  - 若无有效栅格预处理图且上传为 **PDF**，按 `kie_pages` 栅格化所选页（默认 **仅第 1 页**，与 v1.1 一致）；见 `pdf_raster.rasterize_pdf_page`。
- **`kie_pages`**（v1.2，PDF only）：`1`（默认）、`all`、`2-4`、逗号列表；上限 `DOCUVISION_KIE_MAX_PAGES`（默认 5）。多页时多次 VL → `merge_kie_fields` → 顶层 `kie_fields`，明细在 `kie_fields_by_page`。
- **文本类 layout/tables**：传入 `extract_fields` 仅用于 `debug_input` 溯源；**VL 推理不依赖**版面全文拼接。
- **输出**：`extract_fields` 返回 `fields`（纯 JSON 兼容 dict，可能含 `raw_output` 键表示模型未产出合法 JSON）、`confidence_avg`（关键字段填充率启发值）、`items_count`、`metadata`（含 `engine: qwen2.5-vl` 等）、`debug_input`。

## 4. Schema 与 `document_type` 路由

- VL 的 schema 与 prompt 模板按类型定义于：`backend/app/services/kie/kie_configs/`（`_registry.yaml` 登记类型）。

`kie_step` 支持的 `document_type`：`invoice`、`receipt`、`id_card`、`passport`、`bank_card`、`coi`、`pico`（单一真源：`KIE_SUPPORTED_DOC_TYPES`，见 [`query_fields.py`](../../backend/app/services/kie/query_fields.py)）；`coi`（ACORD 25 五字段）与 `pico`（RCT findings）为 **v1.13.0 增量**。

- `auto` + `enable_kie=true` 跳过 KIE，`kie_meta.error_code = auto_document_type_requires_explicit_choice`（`stage=skipped_auto_doc_type`）——提示用户选择具体类型，而非笼统的 `unsupported_document_type`。
- 其他非支持类型跳过 KIE，`kie_meta.error_code = unsupported_document_type`（`stage=skipped_doc_type`）。
- `custom` / `template`（inline schema / `kie_template_id`）**v1.4 未接线**：已从 `KIE_SUPPORTED_DOC_TYPES` 移除，`resolve_custom_schema` 保留为预留（见 [kie-custom-fields.md](./kie-custom-fields.md) §"未接线"）。表映射侧的 `document_type=custom` 标记（`hitl_policy`、`table_step` 兜底）与此无关，仍生效。

### 4.1 自定义字段（v1.1 Query Fields）

- 请求参数：`kie_query_fields`（JSON 数组，最多 20 项，**仅追加**内置 YAML 顶层键）。
- 实现：[`query_fields.py`](../../backend/app/services/kie/query_fields.py)、设计说明 [kie-custom-fields.md](./kie-custom-fields.md)。
- **KIE-ACCEPT-002 不检查** query 字段是否填充；观察性指标见 `quality.kie_query_fields_requested` / `kie_query_fields_filled`。

### 4.2 新增 doc-type 的登记触面（七处，v1.13.0 起）

新增一个 KIE `document_type` 必须**同批**更新七处——缺任一处都是静默不一致（不会红，只会在运行期表现为"跳过"或假告警）：

| # | 落点 | 缺了会怎样 |
|---|---|---|
| 1 | `KIE_SUPPORTED_DOC_TYPES`（[`query_fields.py`](../../backend/app/services/kie/query_fields.py)，单一真源） | 请求被判 `unsupported_document_type` 跳过 KIE |
| 2 | `kie_configs/_registry.yaml` | `KieManager` 找不到模板 |
| 3 | `kie_configs/<type>.yaml`（prompt + schema） | 无字段契约（coi = carrier/policy_type/eff_date/exp_date/limits） |
| 4 | `KIE_DOC_TYPES`（前端 [`kie-config.js`](../../frontend/modules/kie-config.js)，`Set`） | 前端不自动开 `enable_kie`（`options-dialog.js` 按它派生） |
| 5 | KIE 类型 radio（`frontend/index.html`） | 用户选不到该类型 |
| 6 | `_KEYWORDS`（`document_type_classifier.py`，`auto` 路由） | 上传该类型时 `auto` 判不中（`document/profile` 的 suggested 失真） |
| 7 | `_PRODUCTION_KEY_HINTS`（[`kie_field_metrics.py`](../../backend/app/services/kie/kie_field_metrics.py)） | **历史漏项**：UI 出 ⚠ `kie_production` 假告警，且 `kie_confidence_avg` 恒 0 |

- **一致性哨兵**：`backend/tests/test_kie_domain_consistency.py` 断言 `_KEYWORDS` == `KIE_SUPPORTED_DOC_TYPES` == `_registry.yaml` keys（三向相等，当前 7==7==7）；`auto` 的错误消息文案也从该 frozenset 派生（防第二份清单漂移）。
- 第 7 处的人读数据表见 [KIE_ACCEPTANCE_CRITERIA.md](../../backend/tests/KIE_ACCEPTANCE_CRITERIA.md) §Required key hints。
- **`enable_kie` 的自动启用是前端行为**：后端 `auto` 兜底硬编码集合（invoice/receipt/id_card）自 v1.4 起未扩面，`coi`/`pico` 靠前端 `KIE_DOC_TYPES` 命中后显式传参（扩后端兜底属另行立项）。
- **分类器边界**：`document_type_classifier` 为关键词启发式（MVP），`/document/profile` 的 `suggested_document_type` 仅作提示、可误判——词表裸词即假阳源（2026-10-08 已收窄：`id_card` 去掉裸 `license`、改 driver-license 家族（含英式拼写），并加"全类型仅 1 词命中不建议"护栏）。改词表须重跑负向臂（`test_document_type_classifier.py`）+ `document/profile` 云端单点复验。

## 5. 对外契约（稳定）

以下字段应视为 **API/前端依赖的稳定契约**；更换底层引擎时优先保持兼容。

### 5.1 `view.fields` / `kie_fields`

- 当前为 **扁平或嵌套的 JSON 友好 dict**（非强制 Azure `BaseField` 形态）；前端 `formatKieFieldForExtract` 对非 Azure 结构会回退为 `JSON.stringify` 展示。
- 编排器仅在 `kie_fields` 非空时写入 `view.fields`。

### 5.2 `quality.kie_*`

见总纲 §7.8 表格。实现位置：`document_pipeline_orchestrator.py` 中 `phase1_envelope_step` 对 `kie_meta` 的映射。

增量（v1.10）：

- `kie_fields_count`：有意义字段数（排除仅 `raw_output`、空值不计），见 `kie_field_metrics.count_meaningful_kie_fields`。
- `kie_production_hit` / `kie_production_reason` / `kie_production_keys`：**KIE-ACCEPT-002** 生产验收，见 [KIE_ACCEPTANCE_CRITERIA.md](../../backend/tests/KIE_ACCEPTANCE_CRITERIA.md)。
- `kie_confidence_avg`：关键字段填充率启发值（`compute_fill_confidence`），非模型原生置信度。
- `kie_error_message`：失败路径摘要（与 `kie_meta.error_message` 一致）。

增量（v1.11）：

- `kie_query_fields_requested` / `kie_query_fields_filled`：运行时追加字段名与命中名（v1.1）。

增量（v1.2）：

- `kie_pages_requested` / `kie_pages_processed` / `kie_pages_truncated` / `kie_multipage_merge`。
- 任务结果可选 `kie_fields_by_page`：`{"1": {...}, "2": {...}}`（多页 PDF 且 `kie_pages` 选中多页时）。

### 5.3 任务结果中的 `kie_meta` / `kie_fields` / `kie_input`

- `kie_meta`：`attempted`、`succeeded`、`stage`、`error_code`、`error_message`、成功时的 `confidence_avg`、`items_count`、`items_source`、`kie_model_load_ms`、**`kie_infer_ms`**（服务内纯推理毫秒）、**`kie_wall_ms`**（编排器包裹 `extract_fields` 的墙钟毫秒）、`ocr_text_length`（Qwen 路径下 `ocr_text_length` 可能为 0）。
- `kie_input`：`file_path`、`preprocessed_image_path`、`layout_present`、`table_meta`、`tables_count`。
- 前端：`pickKieFieldsMap` 优先 `result.kie_fields`，否则 `result.view.fields`。

### 5.4 字段级验证 `verification` / `input_basis`（P-063，旗标默认关）

- 旗标 `KIE_VERIFICATION_ENABLED`（默认 False）：关时全链路零新增键（golden 逐字 diff 为空）；开时编排新增 `verification_step`（`evidence_step` 后、`pii_mask_step` 前）。
- 判定真源 = `backend/app/services/kie/verification.py` 纯函数（`assign_verdict` 四参 + keyword-only validation/conservation，kie 域）；判定依据一律按**字段页 source**（`kie_text_first_sources`），禁用文档级 `input_basis`（仅呈现用）。
- `view["fields_v2"].fields[name].verification = {source, score, verdict}`：source ∈ {`quote_grounding`, `paddlex_rec`, `none`}（none 只写 `{"source":"none"}`，无 score/verdict）；verdict ∈ {`verified_grounding`, `consistency_checked`, `flagged`}；`items` 与非 dict 字段不产 verification。既有数值 `confidence` 键 = 模型置信度契约，零触碰。
- quote 线：text-first 白名单（{pico, coi} PDF）∧ 字段页 source=text_layer ∧ 页文本存在；三档闭表 verbatim=1.0 / near=0.7 / miss=0.0（归一化 NFKC→casefold→空白折叠→剥零宽）。paddlex_rec 线：非 text_layer 页 + bbox_page 合法 + regions 坐标全部落在 OCR 页图尺寸内（1px 容差，同源判定）+ 词框重叠面积>0，取重叠词框 `rec_scores` min；任一不满足降 `none`（fail-closed）。`frame` 仅来源标签不作判据。
- 采集通路：`OCRService.recognize_rec_by_page(image_path, frame)`（`ocr_rec_by_page.py` 承载 payload 纯逻辑）；PDF 栅格页图由布局引擎透传 `rasterized_pages`（成功才保留、异常自清），`layout_step` pop 透传键 + `try/finally` 删图（默认关与旗标开两态均零残留）；单图路径页图 = `preprocessed_image_path or file_path`。
- `bbox_page` 由 envelope backfill 标注（Channel A=页号 / Channel B=`regions[0].pageNumber`），仅旗标开写入。
- report.json：字段行增 `verification` / `input_basis`（有值才出现）；顶层 `verification` 段（enabled / `score_threshold` 单源透出 / input_basis / verdict 四桶 + source 分组，字段集 = fields 键减 `items`）仅旗标开出现；前端阈值不持第二份常量。
- 测试：`test_kie_verification.py`（G2a 桶）、`test_verification_input_basis.py`、`test_verification_join_guard.py`、`test_ocr_rec_by_page.py`、`test_layout_step_rec_collection.py`、`test_layout_raster_lifecycle.py`（均 `kind: full`）。

## 6. 已知局限（当前架构）

- **多页成本**：`kie_pages=all` 线性增加 GPU 时间；合并策略为后页非空覆盖（`items` 列表拼接），无 `kie_merge_policy`。
- **非 PDF**：`kie_pages` 仅支持默认第 1 页语义；其他 spec 返回 400。
- **解析鲁棒性**：模型若输出非严格 JSON，字段区会退化为 `raw_output` 文本块。
- **字段精度**：基线样本已通过 Cloud 验收；身份证等场景可能仅命中部分关键键（如 `name` 无 `id_number`），需按样例继续调 prompt/schema。
- **text-first coi `limits`（P-034 round-4 登记，2026-10-27）**：ACORD 的 limits 表依赖视觉/表格信号——`PER STATUTE` 等评级行仅存在于 layout 表格 OCR 层，text-first（纯文本层）取不到属预期；同时 **legacy 图像通道的 `limits` 抽取自身跨轮漂移**（同夹具实测 `PER STATUTE` ↔ `EACH OCCURRENCE…` ↔ `''`）——该字段在两通道下均不稳定；round-3 曾评 hybrid 输入方案（注入 layout 表格 OCR），round-4 同轮 on/off 对照无退化故未立项，若后续对 limits 绝对精度有需求须另立项。载体：`runs/P034/`（P-034）。
- **text-first 正文页阈值（P-034 round-1 登记，2026-10-27）**：`BODY_PAGE_MIN_TEXT_ELEMENTS=8` / `BODY_PAGE_MIN_TEXT_CHARS=500` 校准自 pico 学术语料；ACORD 类单页表单的页元素数/字符数可低于阈值，coi 依赖 `or [1]` 单页兜底进入 text-first（四轮云端实测有效）。per-doc-type 重校准未立项，登记为已知局限。

## 7. 参考与测试

- 契约单测：`backend/tests/test_kie_return_raw_contract.py`、`backend/tests/test_kie_service.py`（mock `KieManager`，不下载权重）。
- 轻量脚本：`python -m tests.kie._smoke_check`（委托 `tests/kie/test_value_typer.py` pytest，无模型）。

### 7.1 云端 GPU-environment 针对性 pytest（本阶段）

在 **`backend/` 目录**、已激活与线上一致依赖的 venv 下执行（本地无完整依赖时不要求跑）：

```bash
cd backend
pytest tests/test_kie_field_metrics.py tests/test_kie_service.py tests/test_kie_return_raw_contract.py tests/test_orchestrator_order.py -q
```

**期望**：上述文件内用例全部 **passed**。说明：`test_kie_service.py` 不加载真实 Qwen 权重；若 `import app` 链仍依赖 Paddle 等，须在已安装 backend 的云端环境执行。

**全量 `pytest tests/`**：须满足 `requirements.txt` 中的 **`httpx<0.28`**（与 FastAPI 0.109 的 `TestClient` 兼容）。若 venv 里误装了 `httpx>=0.28`，会出现 `Client.__init__() got an unexpected keyword argument 'app'`，请先执行 `pip install "httpx>=0.24,<0.28"` 再跑全量。

**在修好 httpx 前临时跳过** 仅依赖 `TestClient` 的用例（不推荐长期如此）：

```bash
pytest tests/ -q --ignore=tests/test_analyze_kie_options.py
```

**按主题分批（期望均为 passed）**：

```bash
# KIE 与编排契约
pytest tests/test_kie_service.py tests/test_kie_return_raw_contract.py tests/test_orchestrator_order.py tests/test_kie_acceptance_baseline.py -q

# Envelope / 表格策略等（不 import app.main 全量 Paddle 的优先单独列——若某文件 import main 仍会慢）
pytest tests/test_envelope_builder.py tests/test_table_strategy_meta.py -q

# kie 子包纯单测（value_typer 等，不跑 main）
pytest tests/kie/test_value_typer.py -q
```

全量回归：`pytest tests/ -q --tb=short`（耗时与 Paddle 模型缓存命中情况视环境而定）。
