# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Cloud test framework v4.2 §7.4 P1 (`scripts/cloud/`)**: the T2 suite now runs with a per-round
  **ephemeral API key** (generated when `API_KEY` / `DOCUVISION_TRIAL_API_KEY` is empty, injected into the
  server process and the UI leg through their environment only, never logged; `summary.txt` records
  `api_key_set=ephemeral|provided|none`), prints a plan-phase **duration estimate** banner for the platform
  auto-shutdown timer (`cloud_estimate.py` → `estimate.json`; per-scenario `elapsed_seconds:` lines feed the
  next round's P90), writes the `SUITE_DONE` sentinel last via the EXIT trap (missing = round cut off), runs
  `cloud_triage.py` after the judge loop (tracebacks with ±15 lines, task end states, GPU / version
  fingerprint, pin diff, scope_guard re-check computed last, key redaction; hints such as the W7
  `NameError: name 'cv2' is not defined` pattern), and uploads the tarball plus up to 3 screenshots through
  `cos_put_verify.py` (SDK `PutObject` ETag-vs-MD5, coscmd fallback `unverified-etag`, `B-NOT-OBTAINED`
  when no tool). `SUITE_FAIL_FAST=0` keeps going after a FAIL (default unchanged). `cloud_fetch_verify.py`
  gains `--pointer-only` (pointer set + ≤3 `ui_*.png`, `--api-base` optional with an archive) and
  `--tarball-sha256` (producer-side pin). `cloud_ui_verify.mjs` extracts the calibrated G5 criteria into a
  pure `evaluateG5()` with `--self-test` (10 synthetic cases), adds the cross-origin `/api/v1/*` clause and
  a `third_party_route_fulfilled` observation. Four spec templates with `est_seconds` + `_guide` land in
  `scenario_specs/_templates/`. Self-tests: suite 9/9, judge 27/27, fetch 27/27, put 19/19, triage 24/24,
  estimate 15/15, mjs 10/10 (local only; GPU / COS legs verified on Cloud).

- **P-063 — Field-level verification contract (flag-gated, default off)**: new `KIE_VERIFICATION_ENABLED`
  setting wires a `verification_step` (after `evidence_step`, before `pii_mask_step`) that injects four
  contract params into the pure judge `services/kie/verification.py` (`assign_verdict` + `quote_match` +
  `resolve_input_basis`). Every `fields_v2` field (minus `items`) gains a closed `verification` object
  (`source` ∈ quote_grounding/paddlex_rec/none — none writes only `{"source": "none"}`; `verdict` ∈
  verified_grounding/consistency_checked/flagged; `score` rounded to 4 decimals; legacy numeric
  `confidence` key untouched). Quote grounding matches field values against the persisted text-first page
  text (whitelist {pico, coi} PDFs, three closed tiers verbatim=1.0/near=0.7/miss=0.0); the paddlex_rec
  join aggregates overlapping word-box `rec_scores` with `min`, fail-closed behind a bounds-containment
  same-source guard against the probed OCR page size (`frame` is a provenance label only). Data sources:
  `kie_step` persists `kie_text_first_sources`; envelope backfill annotates `bbox_page` (flag-on only);
  `OCRService.recognize_rec_by_page` collects per-page word boxes (new pure-logic module
  `ocr_rec_by_page.py`); both layout engines retain raster page images on success via the
  `rasterized_pages` transfer key (exception paths self-clean), and `layout_step` pops the key and deletes
  page images in a `try/finally` so default-off output stays byte-identical (G1). report.json gains
  per-row `verification`/`input_basis` keys and a top-level `verification` section (four-bucket verdict
  counts + source grouping; `score_threshold` single-sourced from the backend constant) — absent
  entirely when the flag is off. Frontend (S4) and e2e (S5) are out of this batch; the 6 new mock test
  files are registered `kind: full` in `test_registry.json`.

### Removed

- **Google Fonts render-blocking stylesheet** (`frontend/index.html`): the two `preconnect` links and the
  `fonts.googleapis.com` stylesheet were a render-blocking external request that timed out on intranet /
  mainland hosts (first paint blocked until connection timeout, cloud smoke S6 2027-01-02). The page now
  relies on the system font stack already declared in `styles.css` / `shared/tokens.css`
  (`--font-sans` / `--font-mono` keep `'Inter'` / `'JetBrains Mono'` as first choice when installed locally,
  then fall back to the platform fonts). Decision: option C, 2027-01-02.

- **P-061 — Sheets push writes KIE rows (`KIE_<doc_type>` + `LineItems` tabs)**: the single-task
  `POST /api/v1/tasks/{task_id}/sheets-push` now writes the task's `kie_fields` (v1) as one row into a
  per-type tab `KIE_Invoice` / `KIE_Receipt` (columns = the base schema's scalar keys in schema order,
  23 / 14, derived at runtime — nothing hardcoded) and its line items into a shared `LineItems` tab
  (9-column union, `line_no` per item); both are task-scoped idempotent upserts like `MappedRows`, and
  KIE rows never share a tab with mapping rows (foreign header fails closed). Values are unwrapped from
  both v1 forms (`{value, confidence, presence}` objects and bare strings after a HITL correction);
  `kie_fields_v2` is never read (it would push pre-correction values); container literals never land in
  a cell. The base-schema reader is injected by the router (`kie_schema_loader`) because services may
  not import across domains (`lint_services` S1b, allowlist frozen at 0). Response gains an additive
  `worksheets` list (`[{worksheet, appended}]`); `appended` is the total across tabs.
- **Frontend**: a `skipped` Sheets response now renders as an amber warning `No rows pushed: <reason>`
  (`notification-warning`, zero CSS) instead of the misleading green "Pushed 0 rows" success; the
  button enable rule is unchanged. `unit_suite_pin` 147 → 149 cases.

### Removed

### Changed

- **docs housekeeping (PR #156)**: operations guides and tooling profiles moved to local-only
  storage; no code or contract changes. Adds the reverse-invariant guard `scripts/local_only_guard.py`
  (a local-only path re-tracked into the git index fails the audit); the rules-sync audit skips with
  a WARN when the profile is not present in a checkout.

- **`replaced_tasks` on sheets-push reports the tasks actually replaced (route B, Ying 2026-12-28)**:
  `_upsert_rows` previously returned `len(current_task_ids)` whenever the worksheet header already
  existed, so a push matching zero existing rows answered `1` — this tripped the AC6 Cloud probe
  (`p4_evidence_verify.sh` expects push1 `replaced_tasks == 0` on a shared spreadsheet whose
  `KIE_Invoice`/`LineItems` tabs were written by earlier runs). It now counts the distinct task_ids
  whose rows were actually matched and replaced. Idempotency readings are unchanged (same-task
  re-push still answers `replaced_tasks >= 1`); +1 regression test
  (`test_p061_push_into_existing_tabs_with_foreign_tasks_reports_zero_replaced`).

- **`skipped` reason on `sheets-push`**: `"no mapping rows"` is kept for tasks without KIE; a KIE task
  with nothing writable (empty / `raw_output`-only fields, unresolved doc type) answers
  `"no mapping rows, no kie rows"`. Mapping-row path, `MappedRows` default and the batch closure are untouched.

### Fixed

- **`cos_put_verify.py --self-test` was not hermetic from the host (cloud R2, 2027-01-02)**: on a machine
  that has `~/.cos.conf` and a real `coscmd` on `PATH` (the cloud host keeps the CLI in `<venv>/bin`,
  a directory whose name does not contain `coscmd`), 2 of 19 cases failed -- removing `COS_SECRET_KEY`
  from the env was undone by `resolve_cos_conf` re-reading the operator's config, and the "no tool"
  case found the real CLI and invoked it twice with the scratch files under the test prefix `p063/w7`
  (outside the authorized prefix, which the prefix-scoped policy denied in W7). The self-test now points
  `HOME` / `USERPROFILE` at its scratch dir for the run (restored afterwards) and drops every `PATH`
  entry that ships a `coscmd`, matched by the file rather than by directory name. Production upload
  paths are unchanged; still 19/19 on clean and contaminated hosts.

- **P-061 — "Push to Google Sheets" wrote 0 rows on Invoice / Receipt KIE results and reported success**:
  the push only read `mapped_table_rows`, which KIE results never carry, so the request never reached
  Google and the UI showed a green `Pushed 0 rows` toast (defect report `runs/P-061/defect-report-v1.md`).
  Fixed by the KIE row path above; the misleading toast is replaced by the amber `No rows pushed` warning.

## [1.15.0] — 2026-12-26

> **P-KIE-P3 — KIE enhanced 域右栏五段直出（2026-12-25，PR #139）**: enhanced 域结果页右栏重构为五段理想态（fields 卡 / other-tables 面板排除判据 header≥2 line-keys AND 行数==items.length / 导出行 zip / 三按钮区），P3 主干 + follow-up（d554249）两笔并入 merge；补核销含 result.js bar 复位、overlay-render tooltip confidence 取值修正（P2b F1 同型缺陷第三触面）、e2e UI-EN 三 case 把 P3 核心验收 e2e 化。vitest 128/128、F1-F7/C1-C9 全绿。域边界裁决沿袭：layout 等非增强域零改动。

> **P-058 — KIE 守恒行完整性修复（2026-12-25，PR #140）**: `_declared_items_count` 解包 fields_v2 items 委托 `sum_items_count`——守恒 row completeness 等式此前对 v2 结构恒假阴（残缺样本 1 行 2 列本应 1==1 PASS 却触发误报）。修复后目标等式 invoice 1==1 / receipt 2==2 双 PASS（live 严格复算），守恒红行对真实缺失照常报警——判据与合法残缺语义对齐。Cloud trial_judge 复跑全绿。

> **P-059 — KIE prompt 列完整约束 + GT 列级期望（2026-12-25，PR #141）**: invoice/receipt prompt 列锁（schema 固定列逐行输出 + 行计数先验 + 装饰行排除 + 尾部格式强化 + 不得提前结束 JSON）+ GT `expect.items_columns` 列级期望 + trial_judge v2.2 判据消费。**Cloud N=5 独立复跑行完整率 80%→0%（5/5，kie_input UUID 互异）· judge 35/35 ×5**（残缺形态 = 生成层抽行不稳定，取证批 N=5 4/5 残缺 + 三次独立复现定性）；judge 27 项 pinned 零回归；pytest 880（**876+4 纯增量 @ #141 时点口径，非 v1.15 全量**；#142 后全量 = 894 passed/14 skipped，见能力卡 v1.14 行 6）。GT 判据以票面实证为准（17:31 基线 unit 值系模型编造，row2 UM 列票面空白——**禁从模型历史输出反推 GT**）。

### Added

- **P-KIE-P4 — 云侧一键取证脚本（`scripts/cloud/p4_evidence_verify.sh`）**: P4 三按钮接线（W1 弹层 / W2 Proof Pack image 分支 / W3 单任务 Sheets 直推）的 Cloud 轮次一键 runner，骨架沿用 `cloud_r003_r004_verify.sh`（版本核验默认钉 `f0f882b` 祖先模式 / 自包含 Python 探针 / 三态判定 / verdict 草稿 + 回传清单 + tar 打包，`--self-test` 8/8）。可自动面：P4 契约单测（mock 无 GPU）、W2 真链（analyze 图片样本 → proofpack 下载 → zip 五条目 / manifest `input_kind:image` / report 三键 / 负向 404）、W3 真链（映射样本 → `sheets-push` 幂等两跑 → 行数守恒 + `cred_leak` 核验，凭据经环境变量/请求体、目标 worksheet 独立命名避开旧 e2e 残留）、无凭据 409 腿（`RUN_SHEETS_409=1`）、合成 perturbed 收据夹具（`MAKE_PERTURBED=1`，synthetic 标注）。不可自动面（UI trial 截图 8 张）始终生成 `p4_ui_manual_checklist.md` 手工清单；UNRUN 如实申报，never forced pass。鉴权按 `backend/app/core/trial_auth.py` 实现 `X-API-Key`（修正 trace §5 的 Bearer 笔误）。

- **P-054 — 会计导出摄取适配器（四类 CSV/XLSX → 统一规范化 schema）**: 新增 `services/accounting_ingest` 域（models/validators/parsers）与 `POST /api/v1/accounting/ingest` 路由（multipart 上传，D1=甲）；四类报表（trial_balance / ar_ap_aging / budget / gl_detail）× 两平台（xero / qbo）解析为冻结字段名的 AccountingIngest schema，六子类 fail-loudly 异常（零静默修正、零猜小数点）、TB 借贷平衡与账龄桶校验；金样 8 份入 `tests/golden/accounting/` 由独立 `test_accounting_golden.py` 棘轮机检；依赖零新增（pandas 2.1.4 / openpyxl 3.1.2 同栈）；D2=甲电子发票 XML 本批不入。真实样本采集与 CI 云端验证见执行包 v3 §6 / AC1 / AC6。
  **批 2（真实导出归一化）**：新增 `services/accounting_ingest/normalizers.py`——preamble 头行定位（前 12 行扫描）、Xero/QBO 列别名映射、千分位/括号负数/空白借贷位数值归一化、QBO 五桶账龄聚合至冻结四桶 schema（`61 - 90` + `Older` 合入 `bucket_90`）、QBO 双层 Trial Balance 表头摊平、QBO 有符号 `Amount` 派生借贷（零值行剔除）；`parsers.py` 读表改经 `normalize_table`，真实 QBO GL 导出存在合法重复键故移除 gl_detail 的 date+account+summary 唯一性校验（其余三域保留）；`test_accounting_ingest.py` 新增 6 例（preamble / 别名 / 数值格式 / 双层表头 / 动态期间列 / 坏数值仍 fail-loudly）；本机 6 真 + 2 合成样本 8/8 解析通过（`docs/R&D/runs/P-054/` local-only 复验记录）。真实 budget 样本仍缺（synthetic 禁入 real/ 与金样，Ying 2026-12-18 裁决乙），AC1 未宣告完成。**批 3（budget 真实列头映射，agentD channel-scan 行动建议#4，bus@`273352c7`）**：`normalizers.py` budget 分支识别真实 QBO Budget vs. Actuals（Total）形态（`over Budget` 列指纹）——空首列改写为 `Account Name`（account_code 回退同列，沿双层 TB 摊平先例）、期间列显式取 `Budget`（排除派生列 `over Budget`/`% of Budget`，避免 `%` 值触发 BadNumeric）；`budget_qbo.xlsx` 夹具按一手列头重生成（Decipher 结构参照，sample data synthetic-illustrative），golden `budget-qbo-001` 基线同步（再生成方式见 `test_accounting_golden.py` docstring）；新增契约测试 2 例（真实形态 happy path + 缺 `Budget` 列 fail-loudly）。批 3 后真实 QBO budget 导出可解析；AC1 仍等真实客户单样本。

### Removed

### Changed

- **P-054 — golden 棘轮卸载 synthetic budget 条目（裁决乙-B，Ying 2026-12-18）**: 「synthetic 禁入金样」口径明确覆盖 AC3 回归金样——`tests/golden/accounting/samples.jsonl` 移除 `budget-xero-001`/`budget-qbo-001` 两条（棘轮 8→6、budget counts 2→0，只减不增）；budget 回归覆盖由 `test_accounting_ingest.py` 契约测试承接（3 例：xero 动态期间列 + QBO 真实形态 + 缺列 fail-loudly）；`budget_xero.csv`/`budget_qbo.xlsx` 夹具保留为真实形状工件（当前无 golden 引用，真样本到位后重基线用）。硬义务已登记 PENDING P-054：真实 budget 样本到位 → 真样本入 golden 恢复 budget 棘轮护栏。

### Fixed

## [1.14.0] — 2026-11-27

### Added
- **P-034 — KIE text-first channel generalized to `coi`, `carrier` boilerplate fallback truly fixed (2026-10-27)**:
  the P-032 text-first input channel (native text layer cut into `[pN_bM]`-marked blocks, same-source with the
  evidence gate grounding) now serves `coi` in addition to `pico` — the doc-type whitelist lives in
  `text_first.py` as the single decision point shared by the KIE side and the evidence-gate side (mirrored by
  `test_d2_gate_text_first_scope_mirrors_m1` + a coi positive case). `coi.yaml` gets a new-basis prompt
  (**v3.2**: mechanical carrier procedure + worked example; never emit rating boilerplate, empty insurer ⇒
  `carrier == ""`). Cloud round-4 acceptance (feature branch, full runbook in `scripts/cloud/`): tampa on/off
  double run (ON x1 + OFF x3, channel self-cert ON=1/OFF=0, artifacts in `docs/R&D/runs/P034/`) — `carrier`
  key present and empty (the parked P-030 defect is fixed), all five fields on ≡ off with zero missing keys;
  PENDING P-034 → `landed`. Known limitations registered in `docs/architecture/kie.md` §6 (coi `limits` relies
  on visual/table signal and the legacy extractor itself drifts across rounds; body-page thresholds stay
  pico-calibrated, ACORD single-page forms rely on the `or [1]` fallback).
- **Cloud round-test golden sample (`scripts/cloud/`)**: one-click runner distilled from the proven P-034
  round-4 script — venv activation, version gate (baseline-inclusive ancestor check by default,
  `STRICT_HEAD=1` for byte-exact lock), contract tests, flag-on/off x3 with channel self-cert, auto-judge
  (key-presence + boilerplate ban + OFF-majority denominator), artifacts packaged as tar.gz next to the
  script. Rules and judging conventions in `scripts/cloud/README.md`; future GPU/Cloud verification rounds
  reuse it with env overrides only (registered in AGENTS.md task routing).
- **P-042 T2 (R-003) — customer schema column mapping made configurable (AC1 backend half)**: a customer
  schema persisted through the existing KIE template store (`POST /api/v1/kie/templates/{id}` → YAML) or an
  inline `kie_custom_schema` on the batch options now drives table column mapping for every task of the
  batch. New config layer `backend/app/services/kie/schema_mapping.py` (resolve/build/apply, pure functions,
  fail-closed: unusable schema → no mapping) wired into `table_step`'s custom-template branch
  (`orchestration/steps/extraction.py`), which stamps the resolved schema field order on the task result
  (`mapped_table_fields`); the MappedRows export sheet (`batch_export_service.py`) derives its column order
  from that stamp (batch context column `file_name` first; legacy first-seen key order kept when no stamp —
  built-in `bank_statement`/`invoice_line_items` behavior unchanged). No new REST endpoint; no new
  services-layer cross-domain edge (export face reads stamped result keys only); customer schema truth
  values never enter git (test fixtures are fictional, template store monkeypatched to tmp_path).
- **P-042 T1+T3 (R-003) — Google Sheets direct-write with per-task idempotency (AC2)**: new batch-domain
  service `backend/app/services/sheets_export_service.py` — `gspread==6.2.1` (MIT, pure Python) pinned in
  `backend/requirements.txt`; bound to `batch.completed` via the routers-layer composed `on_complete`
  closure (`routers/batch.py`: webhook dispatch + opt-in Sheets export, same fire-and-forget/swallow
  semantics as the webhook — the sync gspread export dispatched off the event loop via
  `asyncio.to_thread`). Opt-in per batch through `options.sheets_export`
  (`spreadsheet_id` + optional `worksheet`, default `MappedRows`); credentials travel by parameter only
  from the operator machine (`GOOGLE_SERVICE_ACCOUNT_FILE` / `GOOGLE_APPLICATION_CREDENTIALS` alias in
  settings, empty = disabled) — never into repo, logs, return values or error text (client errors
  re-raised sanitized). The gspread client gets an explicit per-call timeout (`HTTPClient.set_timeout`;
  6.2.1 defaults to unbounded) and the dispatch runs off the event loop via `asyncio.to_thread` — sync
  gspread inline in the `batch.completed` callback would stall the worker (review round 1). Rows carry
  `batch_id`/`task_id`/`file_name` identity columns + the mapping-result field columns (same source as
  the MappedRows xlsx face, so the T4 comparison lines up field by field); idempotency per AC2: existing
  rows whose `task_id` matches the current batch's tasks are replaced bottom-up and fresh rows appended —
  same-task re-runs never duplicate (uuid4 task ids can never collide across batches); fresh worksheets
  auto-create; header mismatch fails closed. No new REST endpoint; unit tests fake gspread through the
  `_build_client` monkeypatch seam (no network).
- **P-042 T5 (R-003) — per-order CSV split export (AC6, 定稿点 3)**: batch-level `per_order=True` opt-in
  splits the finished batch into one CSV per order — "one CSV file per order in a set format" (Upwork
  demand anchor) — new batch-domain service `backend/app/services/per_order_export_service.py` reusing
  `batch_export_service.render_csv` and the aggregate MappedRows column derivation, so every order file
  carries the identical mapping-result header set (ERP column mapping stays stable across orders).
  Filenames are deterministic (sanitized file stem; duplicate stems get a task-id suffix whose prefix
  width grows until unique — re-runs compute the exact same names), making the export file-level
  idempotent: same-batch re-runs overwrite in place, never duplicate files. Target directory is
  configurable (`options.per_order_output_dir`, fallback `<settings.OUTPUT_DIR>/per_order/<batch_id>` —
  ERP watch semantics); completed tasks without mapping rows are skipped (no empty CSVs for the ERP).
  Bound to `batch.completed` via the same routers-layer composed `on_complete` closure
  (webhook + Sheets + per-order, exports dispatched off the event loop via `asyncio.to_thread`),
  failures swallowed — batch final state unaffected. No new REST
  endpoint; no new services-layer cross-domain edge.
- **P-042 hardening (R-003, consumed by R-004 watch-dir flows)**: `per_order_output_dir` is now confined
  under `settings.OUTPUT_DIR` — new pure helper `resolve_per_order_output_dir` (empty → default
  `<base>/per_order/<batch_id>`; relative → under base; absolute → allowed only inside base; `..`/
  cross-drive escapes raise `ValueError`) with HTTP 422 at batch creation (`_confine_per_order_dir` in
  `routers/batch.py`) and defensive re-confinement at the completion dispatch. Motivated by the R-004
  integration boundary: external automation (n8n) calls the batch API, so a caller-chosen watch
  directory must not become an arbitrary file-write primitive (review finding, low).
- **P-042 T4 + e2e (R-003) — same-source-same-value assertion (AC3) and Pro e2e for one-config batch
  mapping (AC1 frontend half)**: (1) `backend/tests/test_export_service.py` gains
  `TestSameSourceSameValue` — the batch's mapping result (`mapped_table_rows` + T2 stamp) is one source
  flowing to three surfaces, compared field-by-field: the Google Sheets write path (rows captured at the
  service's worksheet seam, mock level, no network), the aggregate xlsx MappedRows sheet (read back via
  pandas), and the T5 per-order CSV files (parsed back); numeric text cells canonicalize to float because
  the xlsx round-trip numericises them ('2' -> 2.0 — a storage artifact, not a value change); the
  empty-mapping case agrees across all three surfaces (nothing written anywhere). (2) New Pro Playwright
  spec `frontend/tests/e2e/batch-table-mapping.e2e.js` (UI-BM-01): the mapping template configured once in
  the Options dialog reaches the batch create payload verbatim (`options.table_template` on
  POST /api/v1/batch) and the whole batch completes under it (2/2 tasks, task table rendered) — backend
  endpoints mocked at the route level, no GPU. The spec is **covered by CI**: the lint.yml e2e job runs
  `npm run test:e2e` = `playwright test`, whose testMatch `**/*.e2e.js` picks up every spec under
  `tests/e2e` automatically (review round 1 correction — the spec was never CI-exempt), and
  check_e2e_allowlist in the lint job enforces the updated suite pin. Suite pin
  `scripts/e2e_suite_pin.json` 5→6 specs / 15→16 tests (only-increase, same-change discipline);
  `test_data/acceptance/UI_VERIFICATION_MATRIX.md` §2.1/§2.2/§2.3 updated accordingly (local reruns of
  `npx playwright test batch-table-mapping` are diagnostic); spec verified green locally (1 passed,
  0 runtime errors, eslint clean).
- **R-004 / P-043 — n8n integration pack (T1/T3/T4 closes; pack v1.2, Ying 2026-11-12 batch)**: n8n import
  templates `docs/integrations/n8n/docuvision-v1-generic.json` + `docuvision-v1.1-outlook.json` (intake
  upload/analyze → `task.completed` callback → result fetch, plus a one-off webhook registration flow; Outlook
  variant watches an M365 inbox, filters PO mail, and writes per-field CSV to an n8n-side watch dir; zero
  credentials, every backend URL via `$env.DOCUVISION_BASE_URL` expressions) with a directory README index
  (`docs/integrations/n8n/README.md`, directory-index + import/prerequisites per pack §5). Generated REST API
  reference `docs/integrations/rest-api.md` (49 distinct paths / 54 HTTP operations + 1 WebSocket = frozen 55;
  hand-edits invalid — `backend/tests/test_route_doc_reconciliation.py` regenerates via
  `DOCUVISION_REST_DOC=write` and diffs the committed file line-by-line in check mode). Webhook event reference
  `docs/integrations/webhook-events.md` (task.completed / batch.completed 触发点·载荷·派发行为·WS 对照，
  每条字段带 governance/batch_runner/webhook_service 真源锚). Reconciliation tests: `test_route_doc_reconciliation.py`
  (doc == openapi == frozen 55; per_order_output_dir escape → HTTP 422 at batch create; n8n template HTTP-node
  endpoint refs — `$env` base-url placeholder stripped, `$json.FIELD` → `{FIELD}` — asserted ⊆ openapi paths,
  unresolvable expressions skipped and reported, never guessed) and `test_webhook_service.py` (same-finalize
  dual capture: webhook `task.completed` ⟺ WS `completed` 帧; `succeeded` alias accepted by both result gates;
  WS route emits the pinned `{"type":"status","status":"completed"}` frame on its current-frame branch). Backend
  half-loop smoke `scripts/integrations/n8n_loop_smoke.py` (local receiver → register → analyze → await callback
  → payload/HMAC assert → result endpoint; admin token from `DOCUVISION_WEBHOOK_ADMIN_TOKEN` env only; same-host
  private-addressed machines get a structural SSRF diagnosis — callback must resolve non-private, e.g. cloud-box
  public IP; n8n docker-side import testing stays manual per pack §5, UNRUN without docker).
- **R-005 / P-046 — runtime AGPL (PyMuPDF) elimination, zero `fitz` imports left in `backend/app` (#119,
  merged 2026-11-15; CHANGELOG backfill — 周检 X1)**: the runtime render/tool/proof path now runs on
  permissively-licensed libraries only — `pypdfium2>=5,<6` (pdf raster & page-text extraction:
  `pdf_raster.py` / `page_type_probe.py` / table side), `pypdf==3.17.4` (`pdf_tools_service.py`: split /
  merge / encrypt / metadata; P0-5/P0-6 pins re-verified), `reportlab>=5.0,<6` (`proof_render.py` visual
  proof sheets; verified on 5.1.0). PyMuPDF is demoted to a **test/measurement-only** dependency
  (`scripts/measure`, fixture creation — `requirements.txt` carries an explicit NOT-runtime note; no
  `backend/app` import remains) and the same three pins are mirrored into
  `backend/requirements-ci-phase-a.txt` so `kie-contract` CI no longer trips on ModuleNotFoundError
  (fix `5d4cb23`). Same batch landed the `scripts/cloud/` verification tool family distilled from the
  R-002/R-005 cloud rounds (`t1_render_compare.py`, `t1b_downstream_diff.py`, `t1c_render_alignment.py`,
  `t1c_visual_overlay.py`, `t1c/t1d-verdict-template.md`, `t1_render_downstream_test.sh`,
  `r005_cloud_verify.sh`, `p046_textlayer_verify.sh` + README) — rules in `scripts/cloud/README.md`.

### Removed
- **PENDING closeout — P-042/P-043 removed (2026-11-27, v1.14 closeout batch)**: both runs (R-003/R-004) fully closed with six-AC verdicts and clean CI; conclusions live in CHANGELOG entries above, docs/integrations/n8n/, and bus verdict chains. No code change.
- **Audit-driven dead-code cleanup + AGENTS.md kernel alignment (#117, merged 2026-11-08; CHANGELOG
  backfill — 周检 X1, same zero-record pattern as #119)**: pure-deletion pass (+14/−390 over 22 files) —
  dead backend models/orchestrator branches (`api_models.py`, `document_pipeline_orchestrator.py`,
  `value_typer.py`, `kie_field_metrics.py`, `services/kie/__init__.py` re-export), dead frontend modules
  (`overlay-render.js` 77 lines, `status-bar.js`, `batch.js` segment), stale test fixtures
  (`pp_structure_invoice.json` / `uie_output_invoice.json`), obsolete `scripts/aistudio_setup.sh`, seven
  redundant `GeneralFiles` samples, and a `.gitignore` line — `AGENTS.md` re-aligned to the kernel
  (14 lines) and `frontend_domain_map.json` tightened accordingly. No behavior change; suite green.

### Fixed
- **Whole-repo pytest collection was broken by two same-named `tests` packages (周检 X2, real defect —
  not environment-specific, predates #119)**: `backend/tests/__init__.py` +
  `packages/docuvision-core/tests/__init__.py` collide under the default prepend importmode —
  `sys.modules['tests']` registers the backend side first, so collecting
  `packages/docuvision-core/tests/test_normalize_for_compare.py` raises `ModuleNotFoundError` and
  **interrupts the whole run**: the file's cases (6 in the audit-time reading) never reached the test
  surface and the non-zero exit was masked as a mere "interruption". Fix (agentD sandbox-verified, bus
  `runs/R-005/steps/audit-pr119-x1-x2-2026-11-18.md`): root `pyproject.toml` with
  `addopts = "--import-mode=importlib"` + `pythonpath = ["backend", "packages/docuvision-core"]`
  (importlib removes the package-name registration collision; pythonpath replaces the implicit basedir
  sys.path injection that importlib drops — bare importlib without it was empirically rejected). Dual
  rejected alternatives on record: deleting the two `__init__.py` (breaks evidence/kie subpackage tree),
  writing an `importmode` ini key (unknown option). `backend/pytest.ini` (P-008
  `--continue-on-collection-errors`) is kept and still governs backend-rootdir runs
  (`pytest backend/tests` → rootdir=backend, configfile=pytest.ini; repo-root runs → rootdir=.,
  configfile=pyproject.toml — both verified). New whole-repo baseline on current `main` (post-#120):
  **959 collected / 0 error; 944 passed, 15 skipped, 0 failed** (audit-time reading was 762→768 collected
  on `main@3070546`; counts legitimately advanced with the R-003/R-004 merges). `test_registry.json`
  entries unchanged (per-file registry, not a case counter).
- **KIE never-omit backfill, scoped to the text-first channel (P-034 P0)**: Qwen may drop keys it cannot
  determine (round 3: `carrier`/`limits` omitted entirely, diluting the acceptance criteria) —
  `field_merge.backfill_schema_keys` restores missing scalar schema keys as `""` at assembly time
  (`steps/kie.py`, only when the text-first channel is active; legacy output byte-identical, list keys
  untouched, fill-confidence/production-hit metrics unaffected since `""` is not a filled value). An earlier
  unconditional variant changed legacy validation semantics (backfilled empties failed date/currency rules
  and fired the HITL enqueue path — caught by cloud regression `test_kie_step_calls_service_and_sets_fields`)
  and was reverted to the scoped form in the same batch; local full suite 720 passed / 0 failed.

## [1.13.0] — 2026-10-26

> **Output contract changes in this release (read before upgrading consumers):**
> 1. **Confidence semantics** (P-027 batch 2): `confidence` on fused blocks and `quality.avg_layout_confidence`
>    are now `Optional[float]` — an unmeasured score is `None` and, via the route-level
>    `response_model_exclude_none=True`, appears as an **absent key** (not `null`, not `0.0`). The OpenAPI
>    baseline declares `anyOf: [number, null]`. Export/CSV consumers are unaffected (existing
>    `None -> score -> 0` fallback retained).
> 2. **Formula output semantics** (P-040 batch): formula blocks swap into their layout position instead of
>    tail-append (block_id / official `reading_order` preserved); recognized blocks carry
>    `payload.text = "$$LaTeX$$"` so formulas flow with body text (`view.pages[].content` and `/blocks`);
>    new `processing_status` value `formula_unrecognized` (region kept in place, payload untouched);
>    `formula_number` labels join the formula path; `view.formulas` is now the view layer's own
>    per-page aggregation. PDF inputs no longer fail formula ROI (`cv2.imread` bug fixed — formula works
>    end-to-end on PDFs for the first time). Route count unchanged (49, snapshot-guarded).

### Added
- **PENDING closeout batch — P-039/P-040/P-041 removed, `runs/split/` deleted** (2026-10-25, PR #108):
  user-ruled removal of the three landed/decided entries with no promotable architecture content;
  their conclusions live in main code + this CHANGELOG + git history (P-039 lazy-paddle-imports:
  the change and the local-openapi-snapshot surface ARE the artifacts, `review.md`'s PR #97
  precedent citation rewritten to drop the entry number; P-040: local 715 passed + four cloud
  smokes PASS, readings in this CHANGELOG; P-041: SMOKE-5 PASS). The local-only
  `docs/R&D/runs/split/` directory (24 files) is deleted in the same batch — its deletion
  preconditions all cleared (P-037 closed/retained, P-038 sealed at 6 leaves, the three entries
  gone; the #21 webhook template and #4 formula criteria were inlined into the entries before
  removal), the `docs/R&D/README.md` runs index is synced, and `docs_refs_audit --check-rnd-index`
  passes. In-text `runs/split 01/03/06/21/22` and "登记 P-040" citations in retained PENDING
  entries now point at git history (stated in the PENDING closing record). PENDING is down to
  **17 entries**: P-034 (decided, the one open work item), P-035/P-036 (open, trigger-gated),
  and 14 retained precedent records.
- **P-040 formula special batch — page-aware PDF ROI, formula_number label fix, in-place
  envelope replacement** (2026-10-25, P-040): the formula chain gets three behavior changes
  (tier C, user-ruled this batch) plus one measurement-only item. **① Page-aware ROI** —
  `formula_step` groups layout formula boxes by page; PDF inputs re-rasterize each page group
  via the registered `pdf_raster` shared leaf (`matrix_scale=2.0`, the exact frame the layout
  PDF branch renders at — that branch never emits a preprocessed page image, which is why the
  old `preprocessed || file_path` chain handed `cv2.imread` a `.pdf` and died softly); the temp
  PNG is deleted after use, image inputs keep the old chain untouched, per-page `recognize()`
  calls aggregate (`_merge_formula_stats`; any page succeeding marks the step succeeded,
  all-fail surfaces the first error). **② formula_number** — the numbered-display-formula label
  (a real PP-DocLayout label, previously routed down the OCR-text path as garbage) joins the
  formula semantics; the canonical set is single-sourced as `EnvelopeBuilder.SKIP_FORMULA_TYPES`
  with a cross-site anti-drift sentinel (`test_formula_label_sets.py`). **③ In-place
  replacement** — the engine stamps `source_id` on every ROI result; `build_formula_replacements`
  maps results back onto their source blocks and `apply_formula_replacements` swaps
  skip_formula placeholders in place across ALL fused pages: block_id / bbox / official
  reading_order survive, payload becomes `{$$LaTeX$$, latex, mathml: None}` so formulas flow
  with the body text, unrecognized regions degrade to `formula_unrecognized` instead of
  vanishing, engine-off regions keep their placeholder; `view["formulas"]` now comes from the
  view builder's own kind aggregation (per page, correct reading order) instead of a tail-append
  adapter overwrite on page 1. `text.js` textLike lists gain formula/inline_formula (2-line
  label addition required by the body-flow ruling). **④** `pipeline_formula_batch_size` 1 vs 8
  A/B is a cloud-readings-only item (defaults unchanged). Local: full suite
  **715 passed / 14 skipped / 0 failed** (+29 new cases across three new test files and
  `test_envelope_builder.py`), `lint_frontend OK`, `lint_file_size OK`, `audit_agent_ops 0/0`.
  **Cloud verification PASS (2026-10-25, HEAD 94a73c8)**: SMOKE-F1 single-page/two-formula PDF
  `attempted True / error_level none / 2 latex / rate 1.0 / body contains $$` (before the fix the
  same input died softly with `runtime_error / recognized 0`); SMOKE-F2 two-page PDF one formula
  per page with distinct latex (page-aware sourcing holds); SMOKE-F3 rotated page (set_rotation
  90) yields a non-empty latex (frame alignment holds). ④ batch A/B: size 1 -> 2/2 in 656 ms,
  size 8 -> 2/2 in 614 ms — noise-level on a two-formula sample, **default stays 1**. Honest
  quality note: plus-M recognition on small matplotlib crops is weak (e.g. `=\frac{\sqrt{\pi}}{2}`
  read as `=1`, `∇·B=0` read as an arrow array) — a model-capability surface, not a pipeline
  defect; the plus-L comparison is left as a future observation, not a new entry.
- **P-041 webhook end-to-end cloud verification PASS** (2026-10-25, P-041): the batch-8 `on_complete`
  injection chain now has its missing end-to-end receipt reading, executed as the dedicated cloud round
  the batch-12 closing deferred. Full chain exercised on a real `WEBHOOK_ENABLED` service:
  registration via `POST /api/v1/webhooks` (header `X-DocuVision-Admin-Token`) returned 200 with a
  `batch.completed` subscription at a public webhook.site receiver (public address, so the SSRF guard
  admits it); a two-file batch (`webhook-smoke`) completed **2/2**; the receiver captured **exactly 1
  POST** whose body carries the correct event name, terminal status and counters
  (`completed_tasks: 2 / failed_tasks: 0`). Verdict **SMOKE-5 WEBHOOK: PASS** per the user's reading.
  Two sub-paths of the gap definition were honestly NOT exercised (registered without a secret, so no
  `X-DocuVision-Signature` header was produced or checked; first delivery succeeded, so the
  `max_retries=2` failure path never ran) - both are unit-testable locally against
  `webhook_service.dispatch_event_async` without GPU, recorded in the PENDING entry rather than
  reopened. Readings and the migrated command essentials now live in the P-041 entry itself, which
  discharges the "inline the runs/split #21 template before directory deletion" precondition - the
  `runs/split` deletion gate is now down to P-040 only. PENDING status `open -> landed`.
- **S1 batch 6 — layout_service split five ways** (2026-10-25, P-037): the 1614-line pinned
  `layout_service.py` splits along the batch-5 mixin seam into the service facade
  (`layout_service.py`, 115 lines — `LayoutService` verbatim + compat re-exports so the
  three file-path-loading tests keep taking `PPStructureEngine` / the worker helpers from
  here), the engine core (`layout_engine_ppstructure.py`, 423 — `BaseLayoutEngine` +
  `PPStructureEngine` with the parse and visualization mixins composed into its base list),
  `layout_pp_parse.py` (497 — `LayoutPPParseMixin`: `_parse_result` (374) +
  `_deduplicate_elements` (110), the parse/sort/dedup tail), `layout_pp_visualization.py`
  (237 — `LayoutPPVisualizationMixin`: rotation rebuild/inverse helpers + block-box
  visualization) and `layout_engine_subprocess.py` (412 — worker entry + dispatch/result
  helpers + `PPStructureSubprocessEngine`; the worker entry stays module-level for spawn
  pickling). All moved bodies byte-identical (AST source-segment equality vs git HEAD
  including decorators; engine class docstring identical; retained-method set = old minus
  moved; call-site counts reconciled — the only textual deltas are the declared re-export
  import lines and docstring mentions). Usage-vs-import hard audit clean on all five
  modules (symtable undefined-name check, checker self-validated against the old monolith
  and a cv2-removed mutant; batch-3 lesson applied BEFORE push). Size ratchet pin removed
  (**7 -> 6 entries**); layout domain 4 -> 8 files. The 497-line parse mixin is flagged
  against the P-017 line-growth discipline: `_parse_result` is a single 374-line method
  that cannot be split without a tier-C method-level rewrite; the documented growth seam
  is its html/preds fallback branches. The `__file__`-relative visualization output path
  is invariant (same directory, same three-level-up project root). Local suite
  681 passed / 19 skipped / 0 errors — identical to the pre-split baseline.
- **S1 batch 6 — `table_cell_confidence` registered as the sixth shared leaf** (2026-10-25,
  P-037/P-038): both remaining `table_cell_confidence`-pointing frozen edges (`layout->table`
  via layout_service.py:24 and `report->table` via proof_report.py:22) dissolve in one move.
  The allowlist target's "move module or invert" adjudication resolves as **move**: inversion
  is structurally impossible — the raw `table_res_list` engine payload only exists at layout's
  `_parse_result` call site, so inverting would change the element data contract (tier C +
  GPU surface) — and relocating the module into the layout domain would create a new
  `report->layout` edge (allowlist-addition red line). Evidence: the module is pure (typing +
  loguru only, zero app-internal imports — cleaner than pdf_raster/page_text_trust which keep
  a deferred fitz), is consumed by layout (producer adapters) / report (summary card) /
  orchestration L2 (attach), and has ZERO table-domain consumers — its table placement was
  historical naming from the P-027 D8 work. Governance-only change: registered in
  `service_domain_map.json` `shared_leaf_modules` + reclassified table -> infra (table domain
  12 -> 11 files, infra 6 -> 7); dependency ratchet **4 -> 2** (remaining: `evidence->hitl`,
  `batch->infra`). No file move, no code change.
- **P-038 ruling A+ — box-geometry family extracted as the 5th shared leaf** (2026-10-25, revised
  from ruling B the same session): all seven pure geometry helpers (`_bbox_tuple`, `_clamp_box`,
  `_h_overlap_ratio`, `_v_overlap_ratio`, `_merged_box`, `_containment_ratio`, `_v_gap`) move
  verbatim from `figure_service.py` into `bbox_geometry.py` (74 lines, L1 zero-outbound / L2 pure
  primitives — the only contextual coupling is the layout bbox dict key shape, recorded honestly /
  L3 stateless). `figure_service` re-exports the family so its 7+ internal call sites are unchanged
  (681 -> 632 lines, pin lowered in the same batch); `table_pseudo_filter` imports the leaf
  directly — the frozen `table->figure` edge dissolves (ratchet **5 -> 4**), clearing the A-12
  worst form (cross-domain import of private symbols). The same-day B-then-A+ trajectory and the
  archived dissent (figure keeps its private geometry home) are recorded in the leaf's L2 evidence
  and runs/split/11 §3. Zero behaviour change on the GPU surface — pure-arithmetic functions only.
- **S1 batch 5 — table_service split three ways** (2026-10-25, P-037): the 795-line pinned
  `table_service.py` splits along the family's established mixin seam into the service facade
  (`table_service.py`, 325 lines — `TableService` verbatim + engine re-export so test import
  paths stay stable), the engine module (`table_engine_ppstructure.py`, 234 — `BaseTableEngine`
  + `PPStructureTableEngine` with the parse mixin composed into its base list) and
  `table_pp_parse.py` (269 — `TablePPParseMixin`: `_extract_from_layout_elements` +
  `_parse_tables`, the verbatim tail of the engine class). Size ratchet pin removed
  (**8 -> 7 entries**); table domain 10 -> 12 files. Deferred heavy imports (bs4/fitz/PIL/
  paddleocr) travel verbatim inside the moved bodies; usage-vs-import hard audit run BEFORE
  push (batch-3 lesson applied; all five flags were function-level deferred imports).
  `table->figure` stays frozen pending a P-038 ruling on the geometry trio — figure_service
  itself uses the three functions at 7+ sites, so a consumer-side move would only flip the
  edge; shared-leaf candidate assessment delivered in the batch record. Merged post-#93 main
  (conflict resolution: table row / contrast line / index rows combined).
- **P-038 ruling D — `page_text_trust` registered as the fourth shared leaf** (2026-10-25): the
  disputed L2 candidate is resolved the "register + de-domain the docstring" way. Evidence: the
  module measures page-level text-layer physical properties (invisible-char ratio, image coverage,
  font signatures, cid rate) that three domains each query with their own question — table backfill
  (the E1 gatekeeper question), evidence grounding (M5 reads the same signals with its OWN
  thresholds), document probing (`VERDICT_*` as shared vocabulary); the E1/backfill-calibrated
  threshold narrative stays with its owning doc `provenance-review.md`. The docstring is rewritten
  from the single-purpose "E1 gatekeeper" framing to the multi-domain contract framing — behaviour
  untouched (P-032 zero-touch covers behaviour; the wording exemption is recorded with the ruling).
  Frozen-edge ratchet **8 -> 5 entries**: `table->document` and `evidence->document` (x2 physical
  edges) dissolve; remaining five one-way edges: layout->table, table->figure, evidence->hitl,
  report->table, batch->infra. Correction recorded: the earlier recommendation said 8->6, miscounting
  evidence->document's two physical entries as one.
- **P-039 registered — lazy paddle imports in main/runtime (unlock the local TestClient face)**
  (2026-10-25): fact-finding showed the local blind spot (fastapi-absent collection errors) is
  actually walled by module-level `paddle` imports in `app/main.py` and `app/core/runtime.py` —
  installing fastapi (~5MB incl. TestClient deps; httpx already present locally) alone would only
  change the error message. Registered as an open work item: defer those imports to engine init so
  `import app.main` works locally; then the TestClient-face tests run locally. Local blind-spot
  attribution also corrected: the 5 collection errors split 3 fastapi + 2 paddle. Interim (zero
  cost): cloud verification stays the gate, as proven by batch 3's caught regression.
- **S1 batch 3 — orchestrator & envelope_builder split; kie->evidence dissolved** (2026-10-25, P-037):
  the two pinned L2 giants are split and both size ratchet entries removed. The 1297-line
  `document_pipeline_orchestrator.py` becomes a 142-line sequencing core plus
  `orchestration/steps/` (perception / extraction / kie / governance / envelope, 115-335 lines
  each, step bodies moved verbatim by line-range script — tier A by construction; per-module
  import headers generated from actual usage, orchestrator class referenced TYPE_CHECKING-only
  to avoid the parent<->steps cycle; the parent re-exports all step names so the test import
  paths and `run()` sequence stay byte-stable — `test_orchestrator_order` passes unchanged).
  `envelope_builder.py` (620) splits its four pure helpers into
  `envelope_builder_helpers.py` (168) and keeps the class at 486 lines with staticmethod
  aliases preserving the `builder._x(...)` surface — envelope tests pass with zero edits.
  The freed room lands the batch-2 deferral: the KIE step now injects
  `evidence.grounding` at the composition point, `kie.text_first` drops its evidence import,
  and the one-way frozen edge `kie->evidence` dissolves — the frozen-edge ratchet moves
  **9 -> 8** and `file_size_allowlist` **10 -> 8** (both giants' pins removed). Full local
  sweep: 657 passed / 19 skipped / 5 pre-existing paddle collection errors (= baseline);
  gates all green. Cloud steps (L2 pipeline face, same template as batch 2, hard gate):
  full `DOCUVISION_CLOUD_TESTS=1` suite, live suite incl. the batch two-file flow, and the
  pico text-first smoke with both flags — acceptance: `text-first engaged: True` via the
  `marker_hint_hits`/`scan_hits` keys (the injected-grounding contract, live end-to-end).
- **S1 batch 2 — both domain cycles broken, graph now acyclic** (2026-10-25, P-037): the frozen-edge
  ratchet moves **12 -> 9 entries** and the services domain graph loses both cycles
  (evidence⇄kie, hitl⇄kie). Two new shared leaves (I-1/P-038, L1 strength A):
  `text_first_contract.py` — the pinned P-032 constants, marker/payload format and the pure
  decision predicates, promoted verbatim from `kie/text_first.py` with ONE tier-B change: the
  `EVIDENCE_TEXT_FIRST` settings read is parameterized out (`flag` argument; `kie.text_first`
  keeps thin settings-reading wrappers with the original signatures), so the evidence gate and
  the KIE channel consume the SAME predicate without any cross-domain edge — dissolves
  `evidence->kie`; `kie_default_rules.py` — the document-type -> default validation rules
  mapping promoted verbatim from `kie/field_validation.py` (which re-exports it), consumed by
  both `field_validation` and `hitl_policy` — dissolves `hitl->kie`. The `kie->hitl` edge is
  inverted through the runtime hub: `apply_kie_fields_to_task` now receives `policy_resolver`
  by injection (the hub may import any service). `kie->evidence` stays as a ONE-WAY frozen
  edge: its dissolution needs orchestrator wiring, and the orchestrator sits exactly at its
  1297 ratchet cap — per the anti-gaming discipline (no pin raise, no line squeezing) it lands
  with the batch-3 orchestrator split instead. New mock test file
  `test_service_shared_leaves.py` (registered, kind: full) pins the flag-parameterized truth
  table, the marker format, the single-source-of-truth identity of the rules mapping
  (`leaf is re-export`), and the payload branches with the grounding layer faked. Cloud steps
  (GPU red line, delivered with this batch): full `DOCUVISION_CLOUD_TESTS=1 pytest tests/ -q
  --ignore=tests/test_live_api.py` plus one live pico text-first run via `POST /api/v1/analyze`
  with `DOCUVISION_EVIDENCE_TEXT_FIRST=1` (acceptance: `kie_fields` + `evidence.stats`
  present, same-source markers align, no new runtime errors).
- **S1 batch 1 — shared-leaf channel + #13 inversion** (2026-10-24, P-037/P-038): the frozen-edge
  ratchet moves **15 -> 12 entries**. (1) `pdf_raster` passes L2/L3 review and is registered as the
  first **shared leaf** (`shared_leaf_modules` in `service_domain_map.json`, front-end F5
  `leaf_services` counterpart): L1 = strength-A zero-outbound predicate is machine-checked
  (a registered leaf with any `app.*`/`docuvision_core.*` outbound import = ERROR), `lint_services`
  accepts it as a legal cross-domain channel, and module-map §2b gains a roster line reconciled
  against the map (A3-style, bidirectional) — this dissolves `kie->infra` and `document->infra`.
  (2) #13 reverse dependency is inverted the "pipeline moves up" way:
  `single_file_pipeline.py` moves **verbatim** (`git mv`, tier-A byte-identical) into
  `backend/app/orchestration/` — it was an orchestration convenience entry living in L3; its only
  caller `routers/batch.py` gets a one-line import-path change (tier-B single hunk), L1->L2 is an
  allowed matrix cell, and `pipeline->L2` dissolves. `services -> orchestration` is now
  zero-exception. To keep `lint_services.py` inside the 500-line budget the 24 negative probes
  (now P1-P13c incl. shared-leaf channel/ghost/roster) moved verbatim to sibling
  `lint_services_selftest.py` (Placement D — host was at 499/500). pipeline domain shrinks to
  `pii_mask.py` (still 15 domains). module-map §1/§2b/§5/§6, kernel routing.md S1b,
  DEVELOPMENT.md rule 7 and doc-sync-ownership updated (services no-contract roster 24 -> 23).
- **S1 services structure gates** (2026-10-24, runs/split batch 0, P-037): the services layer gets the
  same data-driven placement governance the frontend has had since v1.8.3. New `scripts/lint_services.py`
  (stdlib AST, 499 lines, wired through `audit_agent_ops.py` — zero CI-workflow changes) enforces
  **S1a** layer direction (services must not import orchestration/routers/core.runtime; orchestration
  not routers/runtime; core-except-runtime and models stay leaf; packages/docuvision-core keeps zero
  `app.*` imports; app.main stays with R3), **S1b** fail-closed domain placement (every
  `backend/app/services/**` file must be mapped in new `scripts/service_domain_map.json` — 15 domains,
  ruling 1: page_* merged into document), and **S1c** acyclicity (non-exempt cycle = ERROR;
  fully-frozen cycle WARNs once the 90-day clock expires). All measured cross-domain/reverse edges are
  frozen in new `scripts/service_dependency_allowlist.json` — only-shrink ratchet, adding an entry is a
  red line (constraints.md). Baseline correction at landing: the lint's first full run found a 14th
  pre-existing edge (`proof_report.py:22 → table_cell_confidence`, landed with P-027 A on 2026-10-15,
  missed by the runs/split "zero missed edges" audit) — registered as frozen with an erratum note.
  module-map.md gains §2b (services 15-domain table, three-way reconciliation: table vs map vs disk)
  and §5/§6 gate rows (S1a/S1b/S1c/A2b); its §1 dependency law is rewritten to
  `main → routers → services → core` with orchestration as a same-level DI consumer (fixes the S1a-§1
  conflict, runs/split A-6). The delivery footer gains a sixth item **Placement** (R/D/N/X placement
  decision; kernel testing.md), and kernel routing.md gains the S-rules plus services golden samples
  (table_* family / evidence/ / _layout_geometry). DEVELOPMENT.md becomes seven rules (+ services
  placement); operations.md KPI gains the frozen-edge count (derived, no hand-written numbers).
  Verification: `lint_services` 0 error/0 warning, 17 negative probes (P1-P10b incl. fail-closed P4)
  green; `audit_agent_ops` 0/0, `--selftest` 86 checks green; `lint_file_size`/`lint_routes` OK;
  all 14 frozen edges re-verified line-by-line against the worktree before freezing.
- **P-027 A — merged-cell confidence projection** (2026-10-15): the flat per-`<td>` confidence
  payload (`cell_confidence`, D8) is now projected onto the table's 2-D grid. `table_html.py`
  gained a single occupancy-aware walk (`_walk_occupancy`) shared by `_html_to_data` and
  `_extract_html_structure`, so the new `html_structure.span_map` (one `{row, col, rowspan,
  colspan}` anchor per `<td>` in document order, rows indexed like `data`) cannot drift from the
  grid. `attach_cell_confidence` — which runs for every table, unconditionally, decoupled from the
  backfill trust gate — projects the payload into `cell_confidence_grid` (same shape as `data`;
  anchors carry the score, span continuations stay `None`, never 0 or a copied value) plus
  `cell_td_span` for flat-side consumers. Five guards (field shapes, size equality, integer
  anchors, bounds incl. span extent, blank-continuation semantics) degrade to "keys not attached"
  with one warning instead of a fabricated value. The proof pack gains a low-confidence /
  unmeasured-cells metric card and per-table column; `summarize_cell_confidence` reads the flat
  payload with `measured` as the first gate, and `LOW_CONFIDENCE_CUT = 0.90` is a preview constant
  that can be re-cut offline from the score histogram.
- **P-032 — evidence text-first hardening** (2026-10-07): pico KIE gains a text-first extraction channel gated by
  `DOCUVISION_EVIDENCE_TEXT_FIRST` (default off; zero behavior when off): the pico input becomes the PDF's native
  text layer segmented into blocks with globally-unique `[p{page}_b{block}]` markers (per-page calls; pages longer
  than the model window split at block boundaries with a 1-block overlap; page coverage defaults to layout-located
  body pages under the flag), while the evidence gate grounds quotes against the SAME native text deterministically
  — marker hint first, then the V0-V6 ladder scan (lowest page wins), else the best word-prefix page so the ledger
  detail stays the pinned `N/Mw prefix` (never "grounding unavailable"). Evidence-specific trust predicate
  `total_chars > 0 and invisible_ratio < 0.5` (image coverage deliberately ignored; the E1 `judge_page_trust` and its
  other consumers untouched). `evidence.stats.page_injected` on the text-first path counts deterministic verbatim
  hits; per-page input source tags (`text_layer` / `fused_ocr`) recorded in the KIE `debug_input`.
- **E3 - fixture reproducibility gate** (2026-10-08, P-033): the `lint` job now runs
  `node test_data/scripts/generate_general_testfiles_pure.mjs --check`, which writes nothing and exits 1
  when a committed sample drifts from what the zero-dependency generator produces. Four samples had
  drifted silently before this (they predate the ASCII-safe fix and a column-width change; PR #74
  converged them) and no other gate could see it - only a human re-running the generator could. A thin
  Python wrapper was deliberately not added. Registered in `module-map.md` §5 as **E3**; the
  `test_data/testfiles/README.md` R3 rule points at it, and `lint.yml`'s push paths gained the two
  `test_data/**` gate inputs (bypass-only; PRs never filter paths). Scope is that generator's three output
  directories: image fixtures (JPEG/PNG are not byte-reproducible) and the other generators stay out -
  the boundary is written down in the PENDING entry.
- **D8 cell-confidence aggregation (P-027 产品侧立项 D8, source option A)** (2026-10-09): a new pure module
  `backend/app/services/table_cell_confidence.py` turns PP-StructureV3's `table_ocr_pred` recognition
  scores into per-cell confidence. Four Cloud probes on the pinned stack settled the rules: the entries
  are not one-per-cell (`pdf/sample_report.pdf` put up to 3 line-sized entries in one cell, median entry
  area 0.24 of the cell's), `rec_boxes` and `rec_polys` are byte-identical, and the coordinate frame
  cannot be assumed - `GeneralFiles/bank_statement_sample.pdf` needed `page_height - y` for all 19 entries
  while flipping broke the other two fixtures, with rotation 0 and a standard MediaBox on every page. So
  the module groups by containing cell and keeps the min, picks the frame per table by containment (ties
  keep raw) and guards on the hit rate: below 0.8 the whole table is reported unmeasured with a reason
  rather than silently all-`None` or all-1.0. Cells with no entry are `None` ("unmeasured != 0", the same
  semantics harness gate 3 already uses). `backend/tests/test_table_cell_confidence.py` (11 cases, pure
  logic) reproduces all three measured geometries plus the guard boundary, registered `kind: full` - going
  `phase-a-ci` would need a `kie-phase-a.yml` edit, and CI config is a red line. Nothing is wired into the
  pipeline yet: threading `cell_box_list` / `table_ocr_pred` out of `layout_service.py:711-724` (pinned at
  1804) is the next step, along with the open hit-rate threshold and the high/medium/low cut points.
- **D8 wiring + the `layout_service.py` headroom refactor** (2026-10-09, P-027 产品侧立项 D8): the aggregation
  above is now wired. `_parse_result` keeps the whole `table_res_list` entry beside its HTML
  (`table_payload_map`, so the html and OCR-score columns cannot drift apart), takes the page height from the
  payload's own `height` - deliberately **not** `_infer_page_bbox`, whose synthetic 1000x1400 fallback would
  silently pick the wrong frame - and attaches a compact `cell_confidence` payload (one float per cell plus
  scalars, not part of the view contract) to each table element. `document_pipeline_orchestrator` lands it on
  `result["tables"][i]["cell_confidence"]` via `attach_cell_confidence`, matched by **id**, since
  `table_service` names each table after the element it came from. To make room in a file pinned at its
  1804-line cap, two dead methods were deleted (`_reinit_engine`, and `_extract_text_from_parent` whose body was
  literally `return parent_text`) and the six pure geometry/text helpers moved verbatim into
  `services/_layout_geometry.py` as `_LayoutGeometryMixin` (reached via the MRO, so call sites and the three
  path-loading tests are untouched). `PPStructureEngine.analyze` was deliberately **kept**: unreachable in
  production (the worker dispatches `_analyze_pdf`/`_analyze_image` directly) but it implements the
  `BaseLayoutEngine` abstractmethod, so deleting it would make the class abstract and break the worker.
  `layout_service.py` 1804 -> 1614; `document_pipeline_orchestrator.py` now sits exactly at its ratchet cap
  (1297). The projection into `table_backfill`'s grid is deliberately **not** done: `cell_confidence` is a flat
  list aligned with `cell_box_list` / `<td>` order, while the 2-D `data` grid has more positions than `<td>`s
  once cells are merged, so that projection waits for the merged-cell work. Full suite 598 -> 614.
  `doc-sync-ownership.md` gained both new modules on its no-living-contract roster (23 -> 25 there; 24 once the
  pymupdf deletion branch merges - the line needs one manual reconciliation).
- **P-034 Cloud validation delivery doc** (2026-10-15): the coi text-first generalization's GPU-dependent
  acceptance is now pre-registered in its PENDING entry (clearing the outstanding-delivery debt, per the
  red line that GPU-dependent changes ship mock tests + written Cloud steps). It fixes the run protocol
  before anything executes: two prerequisites gate the run (re-calibrate `BODY_PAGE_MIN_TEXT_ELEMENTS/
  CHARS` on ACORD/coi corpora - they are pico-calibrated and a single-page form is the likeliest
  false-negative; inventory which coi fixtures are born-digital, only text-backed pages may enter the
  comparison), then copy verification (whitelist `{"pico","coi"}` on the shared gate + the new
  prompt), an on/off `EVIDENCE_TEXT_FIRST` double run on the same sample (tampa mandatory), the
  five-field pass criteria (`carrier` no boilerplate fallback, the other four non-degrading) with the
  text-only-input risk made an explicit measured obligation, and the return-artifacts list. Not yet
  executed - the entry still says so.

### Changed
- **S1 batch 12 — closing batch: P-038 finalized (6-leaf sealed), P-017 closed, pins zeroed,
  Placement review rule + N semantics codified** (2026-10-25, P-037/P-038/P-017): **P-038** —
  L1 rescan finds 36 zero-outbound files (6 registered leaves + 30 unregistered candidates);
  per-file L2/L3 review seals the shared-leaf scope at **6 leaves, no additions**: 7 fail L3
  (engines/mixins/stateful singletons/SQLite store), 22 fail L2 (domain-semantic leaves), 1
  (pdf_tools_service) formally qualifies but has no cross-domain consumer — registration
  channel stays open only for real cross-domain need (Placement N + user ruling). **P-017** —
  user ruling keeps the global 500-line budget: all eight former giants split under their real
  seams land ≤497, no domain needs a higher budget (the "splitting inflates line count"
  failure mode never reproduced in backend). **pins zeroed** — ocr_service 457 / main.py 257
  sub-budget watch pins removed; `file_size_allowlist` is now empty (every file under the
  global 500 budget; future pins only as in-flight split exemptions). **review.md** gains the
  mandatory "Placement footer ↔ trigger reconciliation" review item (PR #97 whole-footer
  omission as the on-record case). **kernel testing.md** N semantics codifies practice
  (new domain key OR shared-leaf registration, PR #91/#96/#98 precedents), derived via sync.
  operations.md patrol notes the P-037 closure state. Local 688 passed / 14 skipped /
  0 errors; all gates green.
- **S1 closing — P-037 closed: consolidated cloud round green on main 9438458** (2026-10-25,
  P-037/PENDING): full suite **691 passed / 1 skipped / 0 failed** (= 689 cloud baseline + the
  two batch-11 anchors), live suite **10 passed**, pico text-first smoke **eight stats keys
  identical + engaged True + trusted_pages [1..10]** (marker 13 vs batch-6's 15 = KIE model
  non-determinism; hard criteria unaffected). The formula-targeted smoke FAILED and the
  093f7cb baseline comparison attributed it to a **pre-existing defect, not a batch-7
  regression** (identical failure on the pre-split monolith; root cause = cv2.imread cannot
  decode PDFs while extraction.py falls back to the raw upload path for PDF inputs —
  registered as **P-040**; the same round proves the post-split engine chain healthy:
  device=gpu, PP-FormulaNet_plus-M init from cache, rebuild retry and error grading all
  working as designed). Final ratchets: **pins 15 -> 2** (zero files over the 500 budget
  remain; sub-budget watch pins ocr 457 / main 257 left for the batch-12 ruling) and
  **frozen edges 14 -> 0** (allowlist empty; the 90-day cycle clock dies with the last edge).
  Structural governance continues via the S1 gates (lint_services fail-closed + audit
  three-way reconciliation).
- **S1 batch 11 — evidence->hitl inverted; the frozen-edge ratchet reaches zero**
  (2026-10-25, P-037): `run_evidence_gate` no longer imports `hitl_queue` — HITL candidates
  leave the gate as data (`block["hitl_payloads"]`, built from `report.hitl_payloads` which
  was already pure data), and the enqueue side effect moved up to
  `orchestration/steps/governance.py:evidence_step`, isomorphic with the existing
  `steps/kie.py` enqueue site (composition-point pattern, batch-3 precedent). The step pops
  the transient key before storing, backfills `hitl_review_ids`, so the stored evidence
  block keeps its exact API shape. The `evidence->hitl` frozen edge is removed —
  **`service_dependency_allowlist` is now empty (14 -> 0 since batch 0)**. Declared tier C
  (call-site move across layers): behavior anchors added to `tests/evidence/test_gate.py` —
  direct gate call must not enqueue (patched queue stays empty, payloads returned as data)
  and the step enqueues exactly one near_match item with the review id backfilled and no
  transient key persisted. Local 688 passed / 14 skipped / 0 errors (+2 anchors); gates
  green; module-map §2b evidence row edge column cleared. P-037 formal closure awaits the
  consolidated cloud round (runs/split 14 plan section 3).
- **S1 batch 10 — export_service split into a four-file family** (2026-10-25, P-037): the
  544-line pinned `export_service.py` splits vertically by format into the facade
  (`export_service.py`, 233 — `__init__` owning `output_dir` + to_json/to_csv/to_excel/
  to_structured_json/_convert_table_cells, composes both render mixins, re-exports the four
  table-format helpers for pack_export_service and the tests), `export_render_markdown.py`
  (146 — `MarkdownRenderMixin`: to_markdown + to_markdown_file), `export_render_docx.py`
  (154 — `DocxRenderMixin`: to_docx with the lazy python-docx import) and
  `export_table_format.py` (76 — the pure helper leaf: confidence percenting, export
  titles/banners, Excel formula-injection guard). Evidence tier A: 4 helpers + 9 methods
  byte-identical vs HEAD; MRO `[ExportService, MarkdownRenderMixin, DocxRenderMixin, object]`.
  Known pre-existing dead `import io` kept verbatim (dead-code candidate for a future commit).
  Local 686 passed / 14 skipped / 0 errors (31 targeted export/pack tests green); gates green.
  `file_size_allowlist` pins 3 -> 2 — **no file over the 500 budget remains pinned** (only the
  sub-budget watch pins ocr 457 / main 257 are left); report domain 5 -> 8 files.
- **S1 batch 9 — figure_service split two ways** (2026-10-25, P-037): the 632-line pinned
  `figure_service.py` splits along the file's own `# Cropping` section boundary into
  `figure_split_detect.py` (315 — the pure heuristics leaf: label constants, caption binding,
  split/bbox-space warning detection; geometry primitives from the bbox_geometry shared leaf;
  zero IO) and the facade (336 — `FigureService` crop/IO side verbatim: raster rendering,
  per-figure crop isolation, merged re-crops, never-raises contract; re-exports the heuristics
  names plus the existing bbox_geometry re-export block so both test files' import surface and
  perception.py stay unchanged). Evidence tier A: 8 functions + 4 methods + 6 constants
  byte-identical vs HEAD (AST segments); inventory conserved. Local 686 passed / 14 skipped /
  0 errors (51 targeted figure tests green); gates green. `file_size_allowlist` pins 4 -> 3;
  figure domain 1 -> 2 files. Cloud steps deferred to the consolidated round (figure_step runs
  inside the live analyze flow).
- **S1 batch 8 — batch_service split three ways + batch->infra frozen edge dissolved**
  (2026-10-25, P-037): the 686-line pinned `batch_service.py` splits into `batch_models.py`
  (185 — `_StoreLike`/`BatchStatus`/`TaskStatus`/`BatchTask`/`BatchJob` verbatim, pure data),
  `batch_runner.py` (241 — `BatchRunnerMixin`: `_process_batch` + pause/resume/cancel operating
  on the facade-owned instance state, plus the new `_notify_batch_complete` helper) and the
  facade (328 — store wiring/CRUD/queries/start entry, composes the mixin, re-exports the four
  type names so consumers stay unchanged). **Edge dissolution**: the inline
  `webhook_registry` import in `_process_batch` becomes an injected `on_complete` callback —
  `routers/batch.py` gains the module-level `_dispatch_batch_completed_webhook` closure and
  injects it at start/resume; the services-layer `batch->infra` frozen edge is removed
  (allowlist 2 -> 1, only `evidence->hitl` remains). Declared behavior change (separate commit,
  tier C): the resume-with-no-pending-tasks finalize path (crash recovery) now fires the same
  completion callback — previously it silently skipped `batch.completed`; behavior anchor added
  to `test_batch_service_resume_no_pending_finalizes`. Evidence: 5 classes + 15 methods
  byte-identical vs HEAD; tier-B hunks enumerated (3 signatures + 2 call threadings +
  webhook->notify swap); symtable check clean (caught a missing `Protocol` import in
  batch_models during verification, fixed before commit). Local 686 passed / 14 skipped /
  0 errors; gates green. `file_size_allowlist` pins 5 -> 4; batch domain 2 -> 4 files.
  Cloud steps deferred to the consolidated round (runs/split 14 plan section 3).
- **S1 batch 7 — formula_service split three ways** (2026-10-25, P-037): the 734-line pinned
  `formula_service.py` splits into the service facade (`formula_service.py`, 208 lines —
  `FormulaService.__init__/is_ready/get_status/recognize` verbatim, base list composed with the
  engine mixin so the path-loading grading test's monkeypatch points `_ensure_pipeline` /
  `_run_once_with_rebuild` stay on the class MRO; re-exports `adapt_formula_results_for_backend`
  for `steps/envelope.py`), `formula_engine.py` (458 — `FormulaEngineMixin`: lazy
  `_detect_device`/`_init_pipeline` lifecycle + whole-page and ROI inference chains; **all
  paddle/paddlex lazy imports land here**, cv2 is the only top-level heavy import) and
  `formula_adapt.py` (118 — pure view/fused/quality_patch dict shaping, zero heavy imports).
  Evidence tier A: 19 moved symbols byte-identical vs `git show HEAD` (AST source segments incl.
  decorators); symtable undefined-name check clean (self-tested: old monolith 0 false positives,
  cv2-deletion mutant caught — it also caught a real missing `logger` import in the facade,
  fixed before commit); MRO `[FormulaService, FormulaEngineMixin, object]`; import smoke keeps
  paddle out of sys.modules. Local suite 686 passed / 14 skipped / 0 errors; gates all green.
  `file_size_allowlist` pins 6 -> 5. Cloud steps deferred to the consolidated round
  (runs/split 14 plan section 3: full suite + live 10 + new formula-targeted smoke).
- **S1 batch 6.5 — OpenAPI snapshot tests move to the local face** (2026-10-25, P-039 follow-up
  ruling): `test_openapi_snapshot.py` / `test_openapi_snapshot_full.py` drop the
  `DOCUVISION_CLOUD_TESTS` skipif — since P-039 `app.main` imports without the paddle stack and
  router assembly is a static list, so the local schema equals the cloud one (verified: all 5
  tests pass locally against the GPU-box-generated `openapi_baseline.json`, byte-identical).
  `DOCUVISION_OPENAPI_BASELINE=write` regeneration flow unchanged; `test_table_template_analyze`
  keeps its `importorskip("paddle")` full-env marker (genuinely needs paddle). Local suite grows
  681/19 skipped -> **686 passed / 14 skipped / 0 errors**; gates all green (lint_services 0/0,
  audit 0/0, lint_file_size, lint_routes). Cloud-exclusive set shrinks accordingly.
- **P-039 — top-level paddle imports made lazy across main/runtime/layout/ocr, unlocking the local
  TestClient face** (2026-10-25, candidates ①+② merged): `import app.main` no longer requires the
  paddle stack. The startup banner (paddle version print + PaddleX home verification) moves verbatim
  from `main.py` into `app.core.runtime._log_paddle_stack_banner()`, and the GPU self-test is wrapped
  in `_detect_use_gpu()` (ImportError degrades to `use_gpu=False` with a warning) — the assembly order
  on paddle machines is preserved exactly (banner -> GPU self-test -> service singletons).
  `layout_service.py` / `ocr_service.py` drop their top-level `import paddle`, both confirmed **dead
  imports** (zero module-scope use; engines already import paddleocr inside `_init_engine`) — without
  this, the wall simply re-formed one hop upstream of runtime. Test-side changes are comment/guard-
  reason corrections only (no gating behaviour touched): `test_ocr_service_engine_params`,
  `test_layout_types`, `test_table_template_analyze`, `test_openapi_snapshot{,_full}`. Local results
  (with fastapi 0.109.0 + python-multipart + matplotlib 3.11.2 + httpx<0.28 per requirements pin,
  user-approved installs): full suite **681 passed / 19 skipped / 0 collection errors** (batch-3
  baseline: 657 passed + 5 errors); the three target TestClient files pass (11 tests), and
  `test_layout_page_id` (previously a pure-paddle collection error) plus `test_trial_auth` turn green
  as a bonus. Ratchet: main.py pin 268 -> 257; layout/ocr stay pinned (dead import swapped for a
  one-line P-039 marker). Fact correction recorded in PENDING: the five collection errors were
  **4 fastapi + 1 paddle**, not the previously logged 3 + 2. Evidence tier B (assembly-timing change
  on the behaviour face) — cloud round **green same day** (startup `/health` healthy with engines
  populated; full suite 689 passed 1 skipped, matching the batch-3 rerun reading; live suite 10
  passed incl. the batch double-file GPU flow); execution record in `docs/R&D/runs/split/12`
  (local-only).
- **P-027 D8 open items (0)/(2) closed — harness binding unified + non-frozen readings** (2026-10-14, user
  rulings; the harness is local-only under `scripts/measure/**`, so this lands in PENDING + this changelog + the
  harness doc): **(0)** gate 3 keeps a **single** signal - the PRED-side recognition score (`rec_score` carried by
  the pipeline) - and does **not** run the layout-detection score in parallel; the "localisation vs recognition"
  contrast moves to the table corpus (the four docs, where `layout.elements[].confidence` and `cell_confidence`
  share one result JSON), with the grain stated honestly (page-level `avg_layout_confidence` vs cell distribution,
  not row-vs-row). The two signals stay non-interconvertible. **(2)** gates 1/2/3 now share **one** binding -
  **D4'** (T1 in-block whole pair + T2 cross-block endpoint stitch), reused from R4 `rf_sem_eval` (row-rebuild
  1.0000) - because the old in-block scan dropped whole pages (MY-p060's six rows fell into "unmeasured" and left
  the denominator; D4' recovers 65/65). The cut stays 0.95/0.90 and is explicitly **non-frozen** (a preview
  constant plus a shipped histogram, so any cut re-computes offline). Readings are registered **side by side,
  without rewriting R3/R4 history** (X4 rule): D4' v2 `all` row_correct 1.0000 / presence 0.9237 / **flag_rate
  0.0923 (6/65, over the 5% line)** / coverage 1.0000, with the three denominators reported together (5.77%
  T1-measured-only · 9.23% D4' · 24.6% old-binding review-inclusive). The crossed 9.23% is an internal regression
  baseline, not an execution failure, and one flagged row is R4's known taxonomy-#7 failure
  (`IE-000040700000-000040980000` = p079 `40.7-40.98`). A new `gate3_flagged_rows` column (row ids, cap N,
  deterministic order) ships in the CSV/report/summary for manual review. Only the口径 (signal choice / binding /
  aggregation / non-synonymy / unlock trigger) is frozen; the numbers are reproducible, not pinned - and the client
  ≤5% line is explicitly **not** synonymous with this `rec_score` metric. `scripts/measure/test_rf_gates.py`
  11 -> 16 passed.
- **P-027 D8 sister item (3) - `0.0 -> None` for unmeasured confidence** (2026-10-14, batches 1 + 2): an
  unavailable confidence is no longer collapsed to a fake `0.0`. Batch 1 (internal only) drops the `0.0`
  fallbacks in `table_service`'s two table dicts. Batch 2 makes the contract face Optional: block-level
  `confidence` is `Optional[float]` (`None` = detection score not matched), `envelope_builder` keeps `None`
  (None-safe collection; an empty set yields `None`, no longer `0.0`), `tasks_content` stops collapsing `None`
  to `0` on both the envelope and legacy paths, and `FusedBlock.confidence` /
  `QualityLayer.avg_layout_confidence` are `Optional`. **Intent change**: the old public semantics
  ("confidence is a float, a missing score reads `0.0`" - unmeasured merged with measured-zero) become
  "`Optional`, a missing score is `None`, rendered as the key disappearing via `response_model_exclude_none`";
  `tests/test_envelope_builder.py`'s `TestNullConfidence` was rewritten to pin `is None`. One declared spread:
  `figures[]`'s `confidence` now yields `null` (-> empty string in the pack export) instead of `0.0` when an
  element is unmatched. **Cloud TODO (PR gate)**: regenerate `openapi_baseline.json` (cloud-only) and run the
  contract + full suites; the local 617-passed run is not contract-face evidence.
- **P-032 C4**: `kie_configs/pico.yaml` prompt v3 → v4 (quote_block cites block markers; the ambiguous
  "From the provided page text" sentence removed) with `findings_schema.PROMPT_VERSION = v4`, now machine-bound to
  the real template header; golden 45 records restamped with a per-record `prompt_version` (harness metadata) via
  `convert_golden.py`, all 45 invariants re-verified green.
- **P-032 promoted out of PENDING into its living doc** (2026-10-07, docs-only, via the decision log's own
  "结论确认 → 晋升 `docs/architecture/` → 从本清单移除" path): the text-first evidence contract now lives in
  `docs/architecture/evidence-layer.md` - the owning living doc for `backend/app/services/evidence/**` -
  as §2 (module table: `grounding.py` / `text_first.py` / `kie_configs/pico.yaml`) plus §4.1 (text-first
  branch: flag semantics, extraction input, trust predicate, `evidence.stats` keys), with the Cloud
  re-verification (`baffc46`: E1 3/3 verbatim hits / E5 10=10 / E7 620 passed) recorded on its 最近对照
  line. PENDING drops to 19 entries and records P-032 on its history line; the entry had no remaining
  action left (its two follow-ups were dropped by decision, below).
- **P-030 — PII exit mask + COI/ACORD 25 KIE domain** (2026-10-06, PR #64, with landing cleanup in PR #66):
  two Upwork-bid-driven deliverables. (a) `enable_pii_mask` request option (default off = zero behavior;
  four declaration sites; OpenAPI baseline and route-contract freeze regenerated in place — route count
  stays 55): when on, a `pii_mask_step` runs between the evidence gate and `finalize_step` (ordering
  isolation: Gate A verbatim grounding is verified BEFORE masking, so the mask cannot break quote
  checks), rewriting the three US tax-id variants (3-2-4 SSN-style, 2-7 EIN-style, bare 9 digits;
  10/11-digit runs and letter-adjacent runs deliberately do not match) to `[TAX-ID-MASKED]` on a deep
  copy with per-variant counts logged — bare 9-digit is over-masked by design (known limitation, not a
  general PII recognizer); masked output never persists back into the raw envelope. Dead
  `ProcessingOptions` model dropped on the way. (b) `coi` becomes the sixth KIE doc-type (ACORD 25
  five-field schema: `carrier` / `policy_type` / `eff_date` / `exp_date` / `limits`, prompt v1), wired
  through the doc-type touchpoints plus the seventh discovered in landing
  (`kie_field_metrics._PRODUCTION_KEY_HINTS` — missing it made the UI show a false `kie_production`
  warning and froze confidence at 0.0; PR #66; rule registered: adding a KIE doc-type now touches six
  surfaces + the production-key hints table), with a 5-fixture ACORD 25 corpus (2 real certificates, 2
  synthetic, 1 negative exemption) and classifier keywords pinned to ACORD disclaimers. The known
  `carrier` fallback on empty INSURER rows (rating boilerplate instead of blank) was parked at landing
  and is being fixed properly by P-034 (text-first structured input). Unit cover: `test_pii_mask.py`
  (213 lines) + classifier both-ways regression; living doc: `docs/architecture/kie.md` §4.2.
- **P-031 — PICO evidence-extraction KIE domain** (2026-10-06, PR #65, with landing cleanup in PR #66):
  `pico` becomes the seventh KIE doc-type (RCT findings extraction) — the KIE-side counterpart of the
  P-029/P-032 evidence layer: same six-plus-one touchpoints as P-030b, a domain-consistency sentinel test
  (`test_kie_domain_consistency.py`: classifier keywords == KIE supported set == registry keys, 7 == 7
  == 7), an M1 calibration corpus of 5 open-access RCT papers (BMC ×3, PLOS ONE, Springer,
  PMC-traceable), and frontend radio entries labeled `Evidence Extraction (PICO)` / `Certificate of
  Insurance (COI)`. Classifier keywords X1-calibrated on the committed fixtures. The E2E run surfaced
  the P-029 page-attribution gap (fixed below). Docs: `docs/architecture/kie.md` §4.2,
  `KIE_ACCEPTANCE_CRITERIA.md` §Required key hints.
- **PENDING hygiene round** (2026-10-07, user decisions; docs-only, zero product change): P-024's
  "compaction-detectability" re-test obligation was dropped as uncontrollable and unnecessary (the kernel
  ① clause kept its original conditional text at that point; the "auto-invalid if unrecognizable" branch is
  no longer tracked, and the clause itself was rewritten to best-effort wording on 2026-10-08 - see the
  round-2 entry below); P-029's remaining 待办 were all closed - ② the RCT report stays a **report-scope asset, not
  committed**, with `capability-card-v1.12` 行 12 as its **only citation surface**, ③ the ZH-12 hedge words
  / three-tier causal verbs seeding was **deleted outright** (no seed, no entry, and deliberately **not** a
  trigger condition; the Chinese-domain Gate B/C blind spot stays covered by the card §3 boundary line);
  P-032's two follow-ups (`raw_output` page counter, E5 companion assertion) were deleted as not tracked.
  `docs/R&D/README.md`'s runs index was corrected in the same pass: the two dead links
  (`P020-…执行包`, `P021-…执行清单`) removed, the P-029/P-030/P-031/P-032 local-only packs recorded as
  cleaned, and the runs-P027 retention rule stated (kept while P-027 is not `landed`).
  `Promotion-check: 1 eligible (P-032) -> promoted`.
- **PENDING clear-out batch** (2026-10-07, docs-only): six entries whose conclusions were already carried by
  living docs were promoted out and removed via the decision log's own "结论确认 → 晋升 → 移除" path -
  **P-002** (`provenance-review.md` §4/§5), **P-021** (`docuvision-system-design.md` §3.2–§3.4 +
  `ocr-quality-harness.md` §5 + `docs/demo/QUALITY_CASE_STUDY.md` + the engine-param contract test),
  **P-028** (`provenance-review.md` §4.4), **P-029** (`evidence-layer.md` + capability card 行 13), and
  **P-030 / P-031** - the last two needed their carrier written first: `kie.md` §4 now lists all seven KIE
  document types and gains **§4.2「新增 doc-type 的登记触面（七处）」** (the seven touch points incl. the
  historically-missed `_PRODUCTION_KEY_HINTS`, the `test_kie_domain_consistency.py` 7==7==7 sentinel, and the
  "auto-enable is frontend-side" boundary), while `docuvision-system-design.md` §7.1 gains the
  `enable_pii_mask` Form row and §7.1/§7.8 list `coi` + `pico`. `provenance-review.md`'s code-ownership line
  was refreshed for the P-028 F1 split (`table_layout.py` / `table_cell_geo.py` / `table_band_range.py`).
  P-021's F1 lesson (an allowlist-pinned file has a tighter cap than the 500 budget - check the allowlist
  first) moved into `DEVELOPMENT.md` rule 1 so the judgement survives the entry. PENDING drops to 13
  entries; the removals are recorded on its history line.
- **Three `landed` entries reclassified as `retained`** (2026-10-07, docs-only): **P-015** (kernel carries the
  rule; the entry keeps the Git-LFS rejection rationale and the revisit trigger), **P-020** (spec promoted
  2026-09-26; the entry is the harness evidence annex - cloud readings and the 1958 vs 1205 deviation) and
  **P-023** (rule + gate `check_stub_scope` / T2 shipped; the entry keeps the two failure-mode precedents).
  Each states its reason in the entry, so DOC-3 no longer clocks them.
  `Promotion-check: 6 eligible (P-002 P-021 P-028 P-029 P-030 P-031) -> promoted; 3 landed -> retained (P-015 P-020 P-023)`.
- **id_card classifier: bare `license` keyword narrowed + single-evidence guard** (2026-10-08): the
  `document/profile` suggestion misfired on any page-1 text containing the generic word "license" -
  4/5 OA RCT papers (P-031 observation), the workers-compensation exemption letter
  (`coi_negative_fl_exemption.pdf`, its only hit was the contractor "LICENSE NUMBER") and the
  transaction-ledger fixture all classified `id_card` at confidence 1.0. The `id_card` keyword list now
  uses driver-specific phrases only (US + British spellings), and a single keyword hit across all types
  no longer suggests a type (previously: a 100%-confident hint). Measured over all 33 committed PDFs:
  exactly one pinned expectation flips (`coi_negative_fl_exemption.pdf` id_card 1.0 -> auto 0.0,
  re-pinned with rationale), the ledger fixture joins the negative arm, the four pico papers rise
  0.667/0.75/0.667/0.8 -> 1.0 (type unchanged), and a synthetic (fully fictional, no real PII)
  driver-license fixture now covers the positive arm (`test_data/testfiles/id_card/`, produced by the
  zero-dependency generator with its sha256 recorded in the fixture README). Heuristic boundary noted in
  `kie.md` §4.2. Touches `POST /api/v1/document/profile` only - KIE/pipeline untouched, P-032 E1-E7
  unaffected.
- **PENDING / document hygiene round 2** (2026-10-08, docs-only, zero product change): **P-024**
  reclassified `retained` - its rule and both generated copies shipped, and the 2026-10-07 decision
  dropped the compaction-detectability re-test, so no action remained (its `decided` status had become
  stale); the kernel `constraints.md` ① clause now reads "best effort" instead of promising a re-test,
  and the two generated copies were regenerated by `scripts/sync_agent_rules.py` (not hand-edited). The
  closed-list "to be seeded later" trigger statements - declined on 2026-10-07 - were aligned in three
  places (`closed_lists.json` seed_provenance, the `verifier.py` comment and `evidence-layer.md` §2); two
  of them also pointed at the removed P-029 entry and a deleted local-only record. `docs/R&D/README.md`'s
  `reference/` table lost a dead link (`capability-card-v1.10-v1.0.md`) and gained the corrected
  `reference/azure/` path.
- **Batch B decision freeze: three product-side gaps registered** (2026-10-09, user rulings; docs-only, zero
  product change). The three gaps previously parked as "goes to the product side as its own project" are now on
  the decision log with frozen scopes; PENDING goes to **15** entries (P-034 added, header index and count synced).
  **P-027 A** (R3 gap 1, IE merged-cell semantics): merged-cell parsing lands in the **layout model's row/column
  structure output** (`table_layout.LayoutModel` / `build_layout_model`), not in the recognition layer - so
  P-028's "flag, never fix" stance at the recognition layer is untouched, and this round is explicitly allowed to
  **really fix** the semantic-structure layer (trigger files are post-P-028 splits and not in the size allowlist;
  `table_service.py` is pinned at 1613 and must not gain lines). Single source of merge semantics =
  `html_structure`'s `rowspan`/`colspan` (already persisted on the table dict), with a `data`
  empty-placeholder fallback for SLANeXt HTML without per-cell bboxes. Verification: merged-cell goldens plus a
  Cloud re-read of the P-027 R4 semantic scale - **run 2026-10-15 and the reading did not move**: IE column
  binding `0.5278` and merged-cell completeness `0.7917` are bit-identical to the pre-A run (all 23 per-page
  CSV rows byte-equal; the returned pack's `sha256` verified 9/9). Both figures are **page-macro means**; the
  count ratios, which are the readings to quote, are `7/11 = 0.6364` for column binding and `5/7 = 0.7143` for
  merged cells (see PENDING P-027 for the three-way macro / micro / coverage presentation). Root cause: that scale's predicted side reads only
  `tables[].data` (`scripts/measure/rf_sem_eval.py`), which this item does not change, and on this corpus the
  merged cells are **rowspan-only** (`colspan` is always 1) - so a span-anchor column rule is an identity. All four
  unbound families share one shape: a footnote token that is also printed in *another* column (a regulation cell
  citing "5.925", the footnote-definition prose column, and a `rowspan` band cell that absorbed a lower row's
  label). That is a boundary of the D5 injectivity criterion, not of merged-cell semantics - so the earlier
  "should rise" expectation is **withdrawn**, not met. The IE 0.2308 line-GT reading stays unfudged. **P-027 D8** (Confidence product source) is defined as
  **OCR block confidence (`rec_score`) propagated through row/field aggregation** - explicitly not a native model
  probability (the Qwen path emits no logits) and not the fill-rate heuristic `kie_confidence_avg`; the two must
  not be mixed. The only existing anchor holding OCR blocks *with* confidence is
  `table_service._reconstruct_table_with_ocr` (which currently takes only the text), so the first move must be a
  **net-zero extraction** into a sibling module (raising the ratchet is a red line needing separate authorization).
  The harness side must change too: gate 3 reads the **GT** rows' `Confidence` column, already marked underivable,
  so it has to read the **pred** envelope instead - both sides are required. **P-034** (new entry, sub-item C):
  P-032's text-first channel is generalized from pico-only to include **coi** - the real fix behind P-030's parked
  `carrier` follow-up (pure prompt tuning failed twice on flattened ACORD text; the block-marked text layer is a
  different substrate). Single switch at `text_first.py:44`; the KIE step and the evidence gate go through the
  same predicate, so no orchestrator-side branch, and no new doc-type registration is needed (coi is already in
  all seven touch points). Prerequisites: recalibrate `BODY_PAGE_MIN_*` (calibrated on the 5 pico corpora) and
  inventory which coi fixtures are born-digital. Four sub-points are recorded as **provisional** with recommended
  values: D8's cell/row aggregation rule (min) and the high/medium/low thresholds, A's exposure surface (internal
  only for now), and D8's exclusion of KIE field-level confidence.
  `Promotion-check: 0 eligible -> deferred`.
- **F1 split: the OCR-block cluster extracted out of `table_service.py`** (2026-10-09, zero behaviour change).
  The D8 pre-step. `_reconstruct_table_with_ocr` plus its four bbox/cell helpers (`_parse_cell_bbox` /
  `_filter_text_blocks_in_bbox` / `_find_text_blocks_in_cell` / `_find_row_for_y`, 278 lines) moved **verbatim**
  into a new sibling module `backend/app/services/table_ocr_blocks.py` as `TableOcrBlocksMixin`, inherited by
  `PPStructureTableEngine` through the MRO - so the method surface that the call sites and the two
  "load `table_service.py` by file path" tests rely on is unchanged. The cluster reads and writes no `self.*`
  engine state and had no test coverage of its own, which is what made a byte-identical move safe: the moved
  block was diffed against `HEAD` and is identical line-for-line, and the full suite is unchanged (598 passed /
  19 skipped / 5 errors). It was required because `table_service.py` was pinned at its 1613-line cap and could
  not accept the `cell_confidence` work; the ratchet was lowered to the new count (1613 -> 1336, the prescribed
  "only down" direction - the unrelated 5-line slack `--update` also tightened on
  `document_pipeline_orchestrator.py` was deliberately reverted to keep this change focused).
  `provenance-review.md`'s code-ownership line gained the new module. The OCR confidence each block carries is
  still deliberately unread: the D8 aggregation is the next step, not this one.
  `Promotion-check: 0 eligible -> deferred`.

### Removed
- **`pymupdf_table_engine.py` deleted** (2026-10-09): the PyMuPDF `find_tables` fallback engine never
  had a caller - `git grep` only ever hit its own definition, and `TableService` registers the
  PP-Structure engine only. `doc-sync-ownership.md` drops it from the no-living-contract roster,
  which lands at **25 -> 24** once the two modules this batch adds are counted with it (the count is
  settled in one step rather than by replaying the branch's own 23 -> 22), and records why it leaves
  the list entirely rather than staying as a contract-less module.

### Fixed
- **D8 `attach_cell_confidence` docstring vs implementation mismatch** (2026-10-15): the docstring claimed
  tables with an unmeasured payload are "left untouched", but a `measured=False` payload is a non-empty
  (truthy) dict and IS attached - verified locally (`measured=False` + `cells=[None,None]` -> `attached=1`)
  and in the E2E records (`pico measured=false` was reported). Reworded to the settled semantics: attach
  as-is, consumers must check `measured` before trusting `cells`. Documentation-only; zero behavior change.
- **D8 `cell_confidence`: worker crash on `np.ndarray` table fields** (2026-10-14): the aggregation wiring
  read `table_ocr_pred`'s arrays through truthiness (`field or []`), and `bool(ndarray)` raises
  `ValueError: The truth value of an array with more than one element is ambiguous` - thrown inside
  `_parse_result`, which runs in the worker subprocess for the page-by-page PDF driver, so **every
  table-bearing page died** (four fixtures reported `layout_elements_n=0` and four `[NO_TABLES]`).
  A new `_as_sequence()` list-ifies the fields instead of testing them (`rec_boxes` still preferred,
  `rec_polys` fallback unchanged); three numpy regression cases added (array aggregation, `rec_polys`
  fallback with scalar tolerance, array `height` degrading to `0.0`). Verified end-to-end on the Cloud
  box: four fixtures x both paddlex builds `[ALL PASS]`, `bank`'s frame now splits by build
  (`flip` official -> `raw` patched) while `html` / `td_texts` stay byte-equal across builds, the
  `pico p3` reverse sentinel flips `measured=false -> true`, and `rep` / `inv` are byte-identical
  (`cells_sha256` unchanged). `DOCUVISION_CLOUD_TESTS=1` suite green (659 passed / 1 skipped).
- **P-029 follow-up — evidence findings attributed to the KIE-processed page** (2026-10-07, PR #67/#68;
  gap surfaced by the P-031 E2E): findings' `grounding_page_key` stayed null because KieManager never
  injects block ids or page text into the prompt (`quote_block` is a fabricated index that never maps
  to a fused block_id) and single-page runs never write `kie_fields_by_page`. Fix (option 1): inject the
  page KIE actually processed (`kie_meta.kie_pages_processed`, or the single key of
  `kie_fields_by_page`), locate multi-page findings by scanning the fused per-page text for the
  normalized quote, keep `quote_block` as a last-resort hint, and add `evidence.stats` self-diagnostics
  (page_injected / page_texts_pages / trusted_pages). Cloud E2E: page=1 injected, ledger detail moves
  from `grounding unavailable` to `N/Mw prefix` — page attribution fixed; the residual fail-closed
  digit-punctuation item is tracked separately. Contract pinned in tests (4d822ff).

## [1.12.0] — 2026-10-05

### Added
- **P-029 — Evidence-grounded extraction verification layer (gates A/B/C)** (2026-10-05): ported the RCT-validated
  three-gate method (verbatim quote grounding / hedge fidelity / PICO slot completeness) from the sciextract
  handover assets into an in-process `backend/app/services/evidence/` layer: `findings_schema.py` (FindingRecord
  contract, `evidence-findings/1.0`, PROMPT_VERSION=v3 bound to the new `kie_configs/pico.yaml` template header —
  mismatch is a gate ERROR), `closed_lists.json` (single-source closed word lists, EN 14 hedge seed),
  `normalize.py` + `verifier.py` (V0-V6 normalization ladder, pinned near_match prefix criterion, never silently
  corrected, zero imports from KIE code), and `gate.py` (fail-closed export, failure ledger, HITL routing).
  Optional pipeline hook `evidence_step` gated by `EVIDENCE_ENABLED` (default False; zero behavior when off).
  Golden-set ratchet sentinel: 45-record baseline in `backend/tests/evidence/golden/` asserted by
  `test_golden_baseline.py` (35 verbatim_exact / 3 near_match / 7 unsupported, 38/38 faithful, 0 overclaim,
  0 empty slots, statement_type 28/13/4/0); offline QA tools under `scripts/qa/` (make_spotcheck,
  make_test_report, convert_golden with a byte-identical double-run check). Ratchet bump on
  `document_pipeline_orchestrator.py` 1248->1268 authorized by Ying 2026-10-05 (X2-2). Evidence chain in
  PENDING P-029; execution record `docs/R&D/runs/P029/` (local-only).

## [1.11.0] — 2026-10-05

### Added
- **P-027 — RF frequency-table weak GT + line-level reconciliation (R2)** (2026-10-02): migrated the P-018 P1
  text-layer weak-GT route onto the RF allocation corpus (MY/BD/IE client PDFs, quarantine zone; internal
  regression only — no sales-facing numbers). Local-only instruments under `scripts/measure/` (untracked by
  the `scripts/*` policy): `rf_gt.py` (text-layer line GT with cross-span bbox merge, Tr3 invisible-text
  quality gate, deterministic 23-page subset rules v1, C9 on-the-fly derivation), `rf_eval.py` (greedy
  IoU>=0.5 line pairing in the image px frame + character-DP CER over paired rows, D10-style read-only pred
  cache, byte-identical double-run), `rf_cli.py` (`build-rf-gt` / `evaluate-rf` standalone entry),
  `rf_overlay.py` (paired/unpaired overlay + ink-coverage probe). Readings: MY 0.9945 line_match_rate /
  0.0128 cer_micro, BD 0.9885 / 0.0039, IE 0.2308 / 0.0073 — IE merged-cell text-layer line boxes are
  structurally taller than OCR rows (counts match 1:1, text reads fine): the taxonomy #7 battlefield, feeding
  R3/R4; the IE borderless probe page pairs normally (17/20). Third reconciliation leg (visual-block IoU)
  registered as a gap: RF pages carry frame-only drawings. Evidence chain in PENDING P-027; the harness
  architecture doc §2/§9 are refreshed (TEDS row corrected to implemented via WTW S-TEDS, 2026-09-28).
- **P-027 — three-gate acceptance harness (R3)** (2026-10-03): the client acceptance spec (5 Targets) turned into a
  reproducible row-level scale over the RF corpus (internal regression only — no sales-facing numbers). Local-only
  instruments under `scripts/measure/` (untracked): `rf_rows.py` (frozen 28-column row schema; band-anchor row
  derivation with x0 column-window geometric attribution; gold-row gate 4/6 full-match on Row_ID + ITU/National
  footnotes, 2/6 Row-ID-level for IE under the X4 known-limitation verdict), `rf_gates.py` (gate 1 row join +
  footnote-token presence + row-correct; gate 2 full text-layer band enumeration vs OCR presence with missing-list
  reported both ways; gate 3 flag rate — Confidence has no product source yet, read as None, gap registered for R4;
  invented values = OCR freq pairs absent from the text layer), `rf_gates_cli.py` (`build-rf-rows` /
  `evaluate-rf-gates` external shell), `harness_cli.py` mounted via a 3-line `register(sub)` hook. Gate-1 X3
  pre-research verdict: **NO-GO** (all four criteria fail; root cause = IE text layer is corrupted at word level —
  median word height 25pt across ~2.5 visual lines plus duplicated columns), IE stays on the line-GT
  known-limitation path (R2 0.2308 unchanged) pending the R4 semantic-layer fix. Readings over 23 pages / 65 rows
  (R2 cache reused, zero new inference): gate 1 row-correct MY 0.6000 / BD 1.0000 / IE 0.8750 / all 0.8000
  (footnote-set 1.0000), gate 2 presence MY 1.0000 / BD 0.8065 / IE 0.8205 / all 0.8550, gate 3 flag rate None.
  Conservation assertion rows==anchors per page; GB2 byte-identical double-run (CSV `51c89fe6…`); test_metrics
  43→58 passed (+15 R3 assertions); `lint_file_size.py` OK. Evidence chain in PENDING P-027 (X3/X4 verdicts +
  blind-spot #1/#5 candidate solutions registered for adjudication); execution record
  `docs/R&D/runs/P027/R3-执行记录.md` (local-only).
- **P-027 — IE merged-cell / borderless semantic harness (R4)** (2026-10-03): the semantic-layer scale for the hardest
  client page family (borderless + in-cell sub-intervals + merged cells), built after the X3 word-box pre-research proved
  word-box geometry unreliable on IE (word-level text-layer degradation) — semantic signals only, no word-bbox pairing
  geometry (D2). Local-only instruments under `scripts/measure/` (untracked): `rf_sem_gt.py` (IE semantic GT — strict
  full-match band anchors that reject prose pseudo-anchors, three footnote code families as semantic columns
  (5.xxx→ITU / ECA→Regional / IRL→National), ITU RR service vocab, merged-cell units = band column-window content
  coverage; gold pages 9/9; conservation rows==anchors + zero unclassified), `rf_sem_eval.py` (four metrics: row rebuild
  with D4-prime cross-block endpoint pairing — the X3-4 granularity fix (cell vs visual row → band row) landed; column
  binding = family→pred-column injectivity; merged-cell = band-range completeness + sub-intervals present, no geometric
  IoU; #1 scope-conflict and #5 no-space-token glue observation counters; pipeline-envelope-dependent metrics read
  **None** until the cloud run returns — unmeasured ≠ 0), `rf_sem_cli.py` (`build-rf-sem-gt` / `evaluate-rf-sem`
  external shell + `register(sub)` hook). Readings (text side, 23 pages, R2 cache reused, zero new inference): row
  rebuild MY/BD/IE/all **1.0000** (R3 gate 1 read 0.8000 on the same data — the MY cross-block sub-interval cases now
  join), #5 glue BD 3/114 = 0.0167 (`RADIONAVIGATION5.470`/`5.337` — the taxonomy #5 morphology), all 0.0049; the third
  reconciliation leg (visual-block IoU) is registered as **structurally untestable** on IE (R3 word-level degradation
  propagates; no proxy invented); Confidence product source stays unmeasured by design (D8). GB2 byte-identical
  double-run (CSV `12476506…`); test_metrics 58→**71 passed** (+13 R4 assertions); `lint_file_size.py` OK. Evidence
  chain in PENDING P-027 (X4 verdict amended: X3-4 granularity fix landed by R4; blind-spot #1/#5 solutions adopted per
  PENDING §801); execution record `docs/R&D/runs/P027/R4-执行记录.md` (local-only). Same-day envelope return (9/9 sha256
  verified; cloud tree `ed38bd0c`, paddle stack = pinned versions): column binding IE 0.5278 / merged-cell completeness
  IE 0.7917 (after fixing a GT trailing-comma false-miss; tests 72 passed) — **p079 band cell `40.7-4098MHz` (decimal
  point of 40.98 lost) registered as P-002 follow-up trigger evidence** (taxonomy #7-family product-side failure while
  the same page's column binding is fully correct); footnote-definition pages read as 2-column tables score 0 by
  definition (no semantic-column structure, recorded as-is).

### Removed

### Changed
- **Asset-manifest verification: dual schema + deterministic content fingerprints** (2026-10-05):
  `test_data/scripts/verify_assets.py` now reads both manifest shapes — source assets
  (`assets[].path`, byte-level sha256) and output packs (`artifacts[].file`) — and an empty or
  unrecognised manifest exits non-zero instead of reporting "0 rows OK" (a pack manifest was silently
  scored as a pass). Pack artifacts additionally carry `fingerprint.kind = "content"`
  (`text_sha256` + `pages` + `words` + `rotation`) instead of a byte sha256, because **PyMuPDF writes
  a random `/ID[1]` on every `save()`**: regenerating the same page twice yields different bytes
  (verified — two identical runs of the P-028 generator gave `4d5aa2e0…` vs `62801eb3…`), so a byte
  sha256 is not a reproducible basis for derived PDFs. The content fingerprint is stable across runs
  and still discriminates the two IE-p079 artifacts by `rotation` (90 = original, skipped by backfill
  §6/D10; 0 = the G4 flag-reading evidence pack) — they share one `text_sha256` because
  `set_rotation(0)` touches metadata only. Content-level entries verify through PyMuPDF and report
  `UNVERIFIED` with a non-zero exit when it is unavailable, never a silent pass. The source-asset byte
  path is unchanged.
- **P-028 — F1 pure-move split (PR1)** (2026-10-04): zero-behavior file split to clear the 500-line budget — the
  layout block (``W_*`` word indices, P-002 geometry constants, ``RowCluster``/``ColGroup``/``LayoutModel``/
  ``build_layout_model``) moved verbatim from `table_alignment.py` (499→312) into new `table_layout.py` (202 lines);
  the candidate/geometry/text-layer block (``is_candidate_cell``/``derive_cell_bbox``/``_extract_cell_text_layer``/
  ``_words_union_bbox``/``_pt_rect`` plus the pinned symbol set and candidate regexes) moved verbatim from
  `table_backfill.py` (497→394) into new `table_cell_geo.py` (121 lines). Both main modules re-import the moved
  symbols, so every existing import path (including the test-facing re-export bridge) is unchanged. Verified: pytest
  full suite 442 passed / 9 skipped / 5 collection errors — identical to baseline; audit 0/0; lint OK.
- **P-028 — merged-cell band-range hardening (PR2, L1-L3)** (2026-10-04): pattern-driven flag for frequency band
  cells whose interval magnitude jumps (> 2 decades) — the IE-p079 `40.7-4098MHz` case (decimal point of 40.98 lost
  at recognition, P-002 follow-up evidence; C1 three-way reconciliation verdict **X1=B recognition-layer** with
  zero assembly loss). New `table_band_range.py` (88 lines, pure functions): `parse_band_range` (「number - number -
  unit」 pattern, MHz/GHz/kHz/Hz case-folded, thousand-separator spaces folded) + `validate_band_range` (value
  domain + `magnitude_gap`); hook in `backfill_table_cells` (between `_solve_candidate` and `_finalize`): a flagged
  cell gets `text_mismatch` + the new 9th reason value `band_range_incomplete` with the **original string passed
  through verbatim** (no silent fix) and a `band_range` diagnostic (`raw`/`flags`/`start_text`/`end_text`) in
  `mismatch_details`; legal intervals walk the original funnel. Old 8 reason values unchanged (pure addition,
  enum-closure pins updated 8→9; golden pins carry `band_range_incomplete: 0`). G1 golden `build_merged_band_table`
  (merged span with endpoints on two rows + small-font decimal point + control row) and the ≥12-case G2 parser
  table are pinned in tests; optional L4 retry stays **off** by default (`settings.TABLE_BAND_RETRY`, zero code
  path). Local gates: pytest 451 passed / 9 skipped / 5 collection errors, audit 0/0, lint OK. BACKFILL-001 cloud
  re-verification **PASS (three gates)**: G4 bank PASS (12× value_match, 9th key present and 0 — non-band cells
  undisturbed); G4 IE-p079 flag-visibility PASS (rot0 evidence pack with `/Rotate` cleared — `reason=band_range_incomplete`,
  `flags=["magnitude_gap"]`, original string passed through verbatim); G5 INV PASS (zero violations, p12 ≈ 0.8%,
  p29 ≈ 25.4% — no regression); G6 WTW sentinel PASS (local no-op scoring, 300 fixtures, `wtw_metrics.csv`
  sha256 `e44d5e6d…b770968` byte-identical to the P-002 control; the scorer's `extract_predictions` reads only
  rows/cols/html/bbox/polygon, so the P-028 change surface is orthogonal to it). Known non-P-028 reading: G4 symbol
  2/4 vs baseline 4 (`is_candidate_cell` moved verbatim; L2 only fires on band patterns) — per-cell dump pending,
  routed to Ying. Readings local-only (runbook in the P-028 execution package §3).

### Fixed

## [1.10.0] — 2026-09-30

### Added
- **P-020 — OCR quality measurement harness M1+M2** (2026-09-22): a **machine-local** bypass instrument under
  `scripts/measure/` (deliberately **not versioned** — `scripts/*` is a user-requested untracked folder, so only
  this note and the PENDING entry land in git). It never imports the app — it consumes the pipeline's result
  JSON (P-018 contract: read the API output, do not import the pipeline's internals), so historical results
  stay re-measurable on the same scale. M1 synthesises degraded specimens (`identity` / `rotate:{deg}+jpeg:{q}`) from one forward
  affine matrix; M2 extracts weak GT from a born-digital PDF's text layer (PyMuPDF, `find_tables` for zoning
  only); `metrics.py` scores line-level CER (micro/corpus/macro), LCS reading order, table/non-table/digit
  slices and cell accuracy, and `harness_cli.py` writes a pinned 15-column CSV plus an HTML report.
  Three pinned points: **D2** the edit-distance DP is character-only with a fixed equal-cost tie-break
  (sub > del > ins, so `12`→`21` is stably 2 substitutions and the failure fingerprint stays reproducible);
  **D7** every GT box is quad-ised through the same forward affine and IoU is exact Sutherland-Hodgman
  clipping; **D8** character-level provenance inside a line is structurally unmeasurable (the OCR side emits
  line-level boxes only) and is declared in the report header. Verified locally: G1 identical-render hash,
  G2 11 known-answer assertions, G3 byte-identical repeat runs, audit 0/0. The cloud anchors and the G4 smoke
  run live in `docs/R&D/runs/P020-ocr-harness-M1M2-执行包.md` §10 — no GPU locally, so nothing is claimed as
  cloud-verified by this repository. Read out on 2026-09-24 from 15 returned result JSONs: the per-layer
  coordinate anchor **passed** (the view layer, tables and figures alike, is inverse-rotated back into the input
  frame when the preprocessor rotates), and the result JSON was confirmed to carry **no** cell-level geometry at
  all — so cell accuracy stays a table-level IoU join plus an in-table sequence comparison. **base B
  (`POST /api/v1/ocr`) is not in the specimen frame**: measured, it differs by a similarity (scale 1.00–1.14,
  residual rotation tracking the spec from −0.3° to −19.7°), because the OCR path passes PaddleOCR's polygons
  through verbatim and renders PDFs at 2×/144 DPI; a base-B space gate now blocks publication on that (§10.11).
  Per decision **D-A**, line text is therefore paired by **reading order** (each side ordered by a scale-invariant
  rule, then aligned monotonically) with geometry reserved for base-A block/table/figure IoU, so no coordinate
  ever crosses the frame boundary. G4 smoke: 15 rows × 15 columns, and `cer_micro` is monotone non-decreasing
  from identity → rotate:3 → rotate:15 on all five fixtures. **Deviation:** 1958 new lines vs the 1205 budget
  (+62.5%, above the §9 ±20% guardrail; accepted by decision on 2026-09-22), of which `metrics.py` (569) is past
  the 500-line file budget — logged in `docs/R&D/PENDING.md` P-020.
- **P-022 — retired-reference (tombstone) gate** (2026-09-24): `scripts/docs_refs_audit.py` fails an
  outward-facing doc that references a path / port / command / module deleted by a past retirement
  (`apps/lite/`, `supabase/`, `:8001`, `core_table_extractor`, `docuvision-core[lite]`, ...) **unless the same
  line states that it was retired** - a notice is documentation, a stale instruction is a defect. Literal
  substring tokens only: no regex tokens, no `subprocess`, no writes (a doc is data, never a program).
  Scope is an allow-list (`README.md`, `docs/README.md`, `docs/demo/**`, `docs/architecture/**`,
  `packages/**/README.md`); archived material (CHANGELOG, `docs/release/**`, `docs/R&D/**`, `docs/agent-ops/**`,
  frozen acceptance checklists, archived roadmaps) is exempt **with a printed reason**, and a 2-entry literal
  allow-list with a downward-only cap covers the frozen v1.2-v1.4 release-gate rows in `CLOUD_VALIDATION.md`.
  Wired by import into `audit_agent_ops.py`, so the existing required `agent-ops-audit` check runs it - **no CI
  configuration change**. That file drops **500 -> 462** lines because the pre-existing `check_doc_drift` moved
  into the new module, keeping the F1 budget green without touching `file_size_allowlist.json` (raising it is a
  red line). Verified: gate 0 error on the tree; **positive control** (temporary
  `docs/demo/_tmp_bad_sample.md` containing `cd apps/lite/backend && python run_lite.py`) -> 1 ERROR / exit 1,
  sample removed; audit 0 error / 0 warning unchanged; `audit_agent_ops.py --selftest` 16 -> 26.
  Explicitly **not** done this round: the markdown link-target rule (a bare version would red 4 genuinely dead
  links and 9 false positives - README comment blocks, planned-but-unrecorded GIFs). Those 4 were fixed in this
  PR's second commit: `docs/architecture/docuvision-system-design.md` used `./release/...` where `../release/...`
  was meant (KNOWN_LIMITATIONS + RELEASE_1.0_CHECKLIST x2 + RELEASE_1.0.1_NOTES), i.e. pointing into a
  `docs/architecture/release/` directory that has never existed.
- **P-023 — test stub scope is now both a rule and a gate** (2026-09-25, born from a P-021 CI run): that run reddened
  Phase A CI in a file the branch never touched, because a **module-level** `sys.modules["paddle"]` stub is installed at
  *collection* time - it outlived the test that needed it and stopped `test_table_template_analyze.py`'s
  `pytest.importorskip("paddle")` gate from skipping, which then died on the `fastapi` import that guard was only
  *indirectly* protecting. The cause was a rule gap rather than context: the pytest-boundary rule only asked "does your
  test need Paddle/GPU?", never "does it fake Paddle for someone else?", and both existing precedents taught module-level
  stubbing without noting that it is safe only outside the Phase A list. Now: kernel `docs/agent-ops/core/testing.md`
  states the criterion (a file in the Phase A list must scope its stub - `monkeypatch.setitem` in a fixture, or
  `unittest.mock.patch.dict` around a module load) and names both failure modes (a wrong red; worse, silent loss of
  coverage when a gate only decides *whether to run*); `scripts/test_registry_audit.py` gains **check 5**
  `check_stub_scope()` (stdlib AST: a module-level `sys.modules[...]` write anywhere under `backend/tests/**` is an ERROR,
  an unparsable test file is fail-closed ERROR), wired into `audit_agent_ops.py`; `module-map.md` registers it as gate
  **T2** and extends the A6 row. Selftest 26 -> 31. **Positive control on real facts**: the first run flagged exactly the
  two legacy offenders with their line numbers, plus   the two kernel-copy drifts; after fixing them the audit returned to
  0 error / 0 warning.
- **P-026 — public quality case study** (2026-09-26):
  `docs/demo/QUALITY_CASE_STUDY.md` tells the P-021 story end to end — a silent OCR coordinate
  defect (scale drift 1.1084–1.2257, non-rigid, rotations flattened) found by the local
  measurement harness, traced to one engine preprocessing default, fixed by one init parameter,
  and locked by contract tests; before/after evidence: 12/15 fixture×spec combos improved,
  0 regressions, text volume recovered up to 2.1×, and 26/26 responses byte-identical across
  two independent cloud runs. Numbers are date-stamped and cross-checked against this
  changelog. This PR carries only the case-study doc, two index/guide links, and this registration.
- **P-027 — table-structure GT reconciliation on WTW (P-018 P2)** (2026-09-28):
  the local measurement harness gains a structure-side scale for tables, built on the public
  WTW dataset (ICCV 2021; 14,581 photographed/scanned/web table images). The instrument stays
  machine-local and unversioned (P-020): a dataset adapter (XML -> GT records), a self-implemented
  structure-only TEDS (APTED-style ordered-tree distance with pinned insert/delete/update costs),
  and an `evaluate-table` CLI subcommand scoring table detection recall/IoU on the view layer
  (greedy 1:1 pairing), row/column/merge occupancy agreement (exact and F1-style partial credit),
  and S-TEDS. Pipeline predictions are captured once into a content-addressed cache and scoring
  only ever reads that cache, so metric revisions cost no GPU time. WTW's ground truth carries
  no cell text, so the content dimension of TEDS is out of scope here and remains covered by the
  born-digital weak GT; scores are reported as our own protocol, not an official
  leaderboard. Doubles as the structural acceptance baseline for the table-mapping rework (P-002)
  and a regression sentinel for table capability across engine upgrades.
  Baseline read out on 2026-09-28 from a 300-image stratified subset (seed=42, `language=ch`,
  cloud tree `f3517c74`, paddle 3.3.0 / paddleocr 3.3.2): `grid_exact` 145/300, `grid_f1` mean
  0.8989, `mean_s_teds` 0.8399, `table_recall` 0.8300 (272/341 GT tables paired). All 300 images
  returned a result JSON, the manifest's per-image sha256 set re-verified clean, and scoring the
  same cache twice is byte-identical. One scorer defect surfaced by this first real batch and is
  fixed under assertion (`grid_compare` padded columns but not rows, so any row-count mismatch
  aborted the run; the earlier equal-shaped fixtures could not reach it, and the previously
  registered C4 reading stays byte-identical after the fix).
- **P-002 — 表格逐格对齐三层对应重构（value match → geometric → cluster）** (2026-09-29):
  `table_backfill` 的单一「均匀网格几何包含」路径升级为三层：**T1 值匹配**（行带+列窗双锚定，
  同值碰撞交列窗消解；治"准确数字被标红"）、**T2 几何包含**（现状三关零改动）、**T3 文本聚类**
  （行簇×列窗词集，治非等宽列与多行格）。琥珀分支（值替换）前置 sanity 闸 `is_ocr_confusion`
  （双向混淆集 + 长度差 1 先去尾再去首 + 替换数上限），封死"推导框装下邻居值 → 回填错值"的
  注入路径。新代码宿主 `backend/app/services/table_alignment.py`（D1 零迁移：既有三函数原地
  不动，单向 import backfill→alignment）。契约增量（纯加法）：`cell_align_reason` 逐格 8 值
  reason 网格（value_match/geometric/cluster/sanity_reject/no_aligned_line/crossing/multi_line/
  shape_mismatch；非候选格 null）、`quality.table_backfill.align_reason_counts`（8 键恒在场、
  sum==candidates）、`mismatch_details[]` 与 debug 记录增 `reason`、review 表第 6 列（col_reason
  双语）、`sibling_bboxes` 兄弟表邻域剔除（D9）。几何常数经 C0 实样标定（mamba p12/p29/p34 +
  金样布局 dump）：EXP_X_MIN_RATIO 0.15→0.05（0.15×表宽在多列窄表致 2~5 列零锚定），其余维持。
  期望翻转 4 处（设计稿 §3.6 列 3 处 + 执行期新发现 1 处）：跨界词→绿/value_match；两行堆叠→
  绿/cluster；mismatch 记录增 reason 键；"1234"/"1284"（3↔8 非混淆对）由琥珀改红 sanity_reject
  （sanity 闸本义，裁决 X1）。golden 三件套 pin（白名单经 Ying 审阅）：bank 12×value_match
  （原 6 绿 6 红）、symbol 4×value_match（原 4 红，根因=均匀列越界吸入邻列词）、新增非等宽
  金样 7 候选 = 5 绿（value_match×4 + cluster×1）+ 2 诚实红 no_aligned_line（Ying-2A 别列拒绝 +
  故意无解格）。本机门禁全绿（pytest 442 passed、audit/lint/docs_refs 0/0）。云端验证（2026-09-29）：
  G4 判据 1-6/9 PASS（bank 12×value_match、symbol 全绿）；G5 INV-A1/A2/A3 零违规、候选格恒等，
  p12 红率 58.2%→0.8%、p29 97%→25.4%（硬线按设计口径 p12/p29 双 PASS；sanity 上界改观察口径，
  裁决 X5）；**正确性实证：旧漏斗对 mamba p12 四格静默错填（数字格 '89.48' 被回填成列头标签
  'ppl ↓' 等），P-002 sanity 闸全部拦截为可复核红**。G6 WTW 哨兵 PASS（5 单 no-op 强断言逐键
  复现旧缓存；本机重判分 `wtw_metrics.csv` sha256 与 P-027 GB2 基线逐位一致）。

### Removed
- **Lite track references stripped from all outward-facing material** (2026-09-24; `apps/lite/**` itself was deleted in
  v1.8, so this is documentation catching up with the code, not a capability change). `docs/demo/TRIAL_DEMO.md` and
  `docs/demo/SAMPLES.md` are now single-track (Pro) — including the Supabase PoC section, whose
  `supabase/migrations/001_trial_schema.sql` was deleted in the same v1.8 train; `docs/architecture/shared-ui-shell.md`
  is rewritten as a Pro-only shared-shell spec; `docs/architecture/media/README.md` drops the G4 Lite row and the whole
  Lite recording guide; `docs/architecture/docuvision-system-design.md` drops the `lite-api.md` index row (that file no
  longer exists) and the two Lite clauses in its current-spec export entries.
- **Dead Lite instructions removed from living docs**: root `README.md` (Lite demo-GIF section, `apps/lite/` in the layout
  tree, the Pro-vs-Lite table, the four Lite setup steps, and the dead `lite-api.md` link);
  `packages/docuvision-core/README.md` + `models/README.md` (the `[lite]`/`[ocr-heavy]` extras were dropped in v1.8, so
  `pip install -e ".[lite]"` only warned, and the bootstrap scripts those docs documented imported
  `utils/easyocr_config` / `utils/model_paths`, which core retirement deleted);
  `docs/release/KNOWN_LIMITATIONS.md` (the whole `DocuVision Lite (since 1.0.1)` section, plus the Lite clauses inside the
  Pro rows — its born-digital claim at `pdfplumber / Camelot` was also stale since F6 moved Pro to layout-first).
- Kernel: `docs/agent-ops/core/constraints.md` 通用工程纪律 no longer reads "Pro/Lite 验证在 Cloud/CI";
  `scripts/sync_agent_rules.py` drops `apps/lite/backend/**/*.py` from the `009-doc-sync` globs (copies regenerated,
  audit 0/0).
- Code comments that pointed at deleted paths: `backend/install_pro_gpu.sh`, `backend/requirements.txt`,
  `frontend/shared/components.css`.
- **Lite-era files deleted** (explicitly authorized, second pass):
  `docs/architecture/media/DocVision_Lite.gif` (2.9 MB marketing asset, inbound links already cleared);
  `frontend/tests/e2e/lite/lite-preview.e2e.js` (dead spec — already excluded by `playwright.config.js`, and its
  `test:e2e:lite` script was removed in v1.8); `packages/docuvision-core/scripts/bootstrap_lite_models.{py,sh}` (broken:
  they imported `docuvision_core.utils.easyocr_config` / `model_paths`, deleted in v1.8 — now-orphan `scripts/` dir gone);
  the whole `packages/docuvision-core/models/` tree (README + `.gitkeep` placeholders, no consumer for
  `DOCUVISION_MODELS_DIR`/`DOCUVISION_OFFLINE` anywhere in the repo); `packages/docuvision-core/tests/README.md`
  (described `tests/extractors/`, `tests/engines/`, `core.*` imports and a `requirements-test.txt` that no longer exist) and
  `packages/docuvision-core/tests/conftest.py` (every fixture mocked a retired module and it imported numpy/PIL, which the
  slimmed core no longer depends on — i.e. a latent breakage for a core-only venv, not just dead weight).
  Verified after deletion: `pytest -q` in `packages/docuvision-core` still reports **13 passed**, matching the v1.8 baseline.
- **`.zcode/` retired by user decision** (2026-09-26): the ZCode working folder is expected to stay unused for the next six
  months, so it was deleted rather than left around, together with its `.gitignore` rule (`.zcode/plans/`, three lines).
  Nothing was lost from git: the folder was never tracked - its only content was one gitignored session plan
  (`plan-sess_7a359984-...md`, a superseded v1.8.1 Proof Pack implementation plan whose substance lives in the release docs
  and CHANGELOG). PENDING **P-006** (the `.zcode` tracking policy) is removed with it, recorded on PENDING's history line as
  a removal rather than a promotion - the subject is gone, so there is nothing to promote; reopening it is just a new item
  if the tool returns.
- **ZCode retired from the agent roster** (2026-09-26, same decision): the roster line and the rules-layer item are gone from
  `AGENTS.md`, its verbatim red-line block stays but the section is retitled **会话红线与任务分流（所有 Agent）** so the
  entry summary no longer belongs to one retired tool; kernel `docs/agent-ops/core/agents.md` drops the row and records the
  retirement instead - **review duty becomes "whoever takes the round", not a named agent** - with the way back in
  (add a roster row, then wire it up); `docs/agent-ops/review.md` no longer says "current main user: ZCode";
  `docs/agent-ops/glm-sandbox-patch.md` stays as the historical archive, now with no active reference. While editing
  `agents.md`, its stale CI sentence was corrected too: `pull_request.paths` was removed on 2026-09-20 (every PR runs), and
  the check list now names the gates that exist (doc-drift + tombstone + PENDING DOC-3 + module-map check 3 + test-registry
  check 4/5 + unit pin E2), not just check 3.

### Changed
- **Acceptance material is now explicitly archived**: `MERGE_MAIN_v1.3.0/1.3.1/1.4/1.5/1.6_CLOUD_CHECKLIST.md` each got an
  `Archived / frozen (2026-09-24)` header (precedent: the v1.7 checklist archive) naming the inert Lite parts
  (`:8001`, `apps/lite/**`, `LITE-*` gates, `docuvision-core[lite]`), and `docs/architecture/CLOUD_VALIDATION.md` §2
  carries the same note over its v1.2–v1.4 门禁表. Bodies are deliberately untouched — frozen is not the same as rewritten.
- `test_data/acceptance/UI_VERIFICATION_MATRIX.md` is **living**, so it was cleaned rather than frozen: §3 «Lite UI»
  (LITE-UI-* mapping, Lite automation commands, the removed CI job) is deleted, the later sections are renumbered, and
  the Lite rows in §按代码改动/发版最小集 are dropped.
- `packages/docuvision-core/pyproject.toml` description and `docuvision_core/__init__.py` docstring now describe what the
  package actually is (utils + `table_column_mapping`).
- **CI core install line: de-Lite'd, then dropped** (this paragraph supersedes earlier wording that said the line was
  kept): `.github/workflows/kie-phase-a.yml` first lost the dead `[lite]` extra, then the whole
  `pip install -e ../packages/docuvision-core` line went in `33f5df5` — `backend/tests/conftest.py` already puts the core
  dir on `sys.path` (the kept modules are stdlib-only) and the core pytest step gets `pythonpath = ["."]` from its own
  pyproject, so the line was installing nothing. A comment in the workflow now records why no install is present, so it is
  not re-added without a failing test as evidence. Also mirrored in the hand-maintained
  `.cursor/rules/006-cloud-testing.mdc`, whose Phase A block claims to mirror that workflow and still carried the install.
- Phase A CI list grew one entry: `tests/test_ocr_service_engine_params.py` (see **Fixed** / P-021). It is a pure mock
  (stubs `paddle`, no `import app.main`), so it fits the same CPU/no-Paddle step as the AST-scan route tests.
- `docs/agent-ops/doc-sync-ownership.md` gains a row for `backend/app/services/ocr_service.py`, which had **no** ownership
  entry: its owning anchor is `docuvision-system-design.md` §3.2–§3.4, whose "当前固定为 False，引擎 init 硬编码" claim
  about `use_doc_unwarping` is exactly the invariant P-021 broke (so the doc was right and the code was wrong).
- Cursor-local rules (not part of the generated copies): `003-git.mdc` no longer claims PRs auto-run the deleted
  `CI Lite` workflow (now `Lint` / `KIE Phase A`, with `Lint` noted as unfiltered); `006-cloud-testing.mdc` drops the
  `[lite]`/`[lite,dev]` installs and the `test_table_stitch.py` / `test_table_result_mapper.py` invocations (both retired
  with the idle core modules in `1c9807c`).
- `frontend/playwright.config.js` drops the now-vacuous `testIgnore: '**/lite/**'` (the Lite spec is deleted), and
  `scripts/e2e_suite_pin.json`'s note no longer describes that exclusion. Pin counts (5 specs / 15 tests) are unchanged.
- `scripts/check_e2e_allowlist.py` loses the matching `IGNORED_DIR_PARTS = {"lite"}` guard for the same reason, and its
  selftest case now asserts only the `*.e2e.js` suffix filter (`--selftest` green).
- `.gitignore`: the two now-dead ignore blocks for `packages/docuvision-core/models/**` and
  `packages/docuvision-core/scripts/**` are removed with the directories they guarded.
- Kernel `docs/agent-ops/core/testing.md` also gains a validation obligation tied to check 5's finding: when a test **joins
  the Phase A CI list**, the local verification must run that command's **whole file list**, not a single file -
  cross-file contamination only shows up in a full run (the first version of that test was green in isolation and only
  failed in CI). The generated `.cursor/rules/004-project.mdc` / `.codebuddy/rules/004-project.md` copies were
  regenerated by `scripts/sync_agent_rules.py`, not hand-edited.
- **P-022 promoted out of PENDING and into a living doc** (2026-09-25, via the decision log's own "结论确认 → 晋升
  `docs/architecture/` → 从本清单移除" path): the tombstone-gate spec now lives in
  `docs/architecture/doc-governance.md` - rule text, scope, exemptions, the ALLOWLIST cap, the two deliberate 不做 items
  and the three honestly-registered 口径边界 - indexed from `docs/README.md`, registered in `module-map.md` §5 as
  **DOC-1** / **DOC-2**, and assigned an owning row in `docs/agent-ops/doc-sync-ownership.md`. The token list is
  deliberately **not** copied into the doc: `RETIRED` / `SCAN_GLOBS` / `EXEMPT` / `ALLOWLIST` stay in
  `scripts/docs_refs_audit.py` as the single source - both to avoid a second source of truth and because
  `docs/architecture/**` is itself scanned, so copying the literals would trip the gate on its own specification.
  `docs_refs_audit.py`'s docstring now points at the living doc rather than the PENDING id. PENDING drops to 16 entries
  (13 待裁决) and records P-022 on its history line, together with the index omission noticed earlier.
- **P-024 — the "propose a new chat" rule gains forced trigger points instead of pure introspection** (2026-09-25): the
  four observable proxies in `constraints.md` (compaction event / repeated file read >= 2 / consecutive tool failures >= 2 /
  self-reversal) never fired in practice because nothing *forces* the evaluation - the rule was a conditional statement
  whose execution depended on remembering to check, and compaction deletes the very ledger the counting needs. Kernel
  `constraints.md` (沟通方式节) now adds two mandatory checkpoints: (1) an input *recognizable* as a compaction/handoff
  summary counts as the trigger already fired - recognizability is **not** guaranteed by the platform, so the clause is
  conditional and must be verified at the next compaction with the result recorded back into PENDING P-024; (2) every
  commit/PR and every CHANGELOG/PENDING write carries one line
  `Session-check: rereads=<n> failures=<n> reversals=<n> compaction=<0|1> -> propose=<yes|no>`, **zero counts included**,
  so skipping leaves a visible blank in the commit message / PR body where a reviewer can spot it. Deliberately **no CI
  machine check**: `audit_agent_ops.py` runs on a checkout and cannot read PR bodies, and a shallow CI clone usually
  cannot see the PR's own commits (a machine check would need a fetch-depth change or a push-only scan - both CI-config
  red lines). Per the user's ruling, option (c) (persisted session ledger) is parked and option (d) is downgraded to the
  commit-message/PR-body field above. Generated copies `.cursor/rules/001-general.mdc` / `.codebuddy/rules/001-general.md`
  were regenerated by `scripts/sync_agent_rules.py`, not hand-edited.
- **PENDING clear-out batch** (2026-09-25): four entries whose conclusions had long been carried by living docs were
  promoted out and removed via the decision log's own "结论确认 → 晋升 → 移除" path - **P-007** (KIE meta row gate,
  conclusion lives in `docs/architecture/v1.9-roadmap.md` §Scope S1), **P-010** (frontend style linter, conclusion in
  `docs/agent-ops/operations.md` §CI 成本与配额 + the ESLint config itself), **P-013** (service-layer owning-doc split,
  conclusion in `docs/agent-ops/doc-sync-ownership.md` 主表+脚注 2) and **P-016** (inline-handler ReferenceError, root
  cause + fix in code, reusable conclusion recorded in kernel `frontend.md`'s known gaps). Detailed evidence remains in
  earlier CHANGELOG entries and git history; all four are recorded on PENDING's history line. **P-011** (CI main-only
  triggering) stays as a closed-but-kept record because its 2026-09-17 paths ruling is the reference for re-narrowing
  `pull_request.paths` if the repo ever goes private - nothing else carries that list. PENDING drops 17 → 13 entries
  (7 真待裁决); **P-018**'s status line was corrected in the same batch: its P0 harness and P1 weak-GT synthesis already
  shipped via P-020 (2026-09-24), so the next open decision is the P2 table-structure GT reconciliation dataset choice
  (PubTabNet / FinTabNet / WTW). Docs-only; audit 0 error / 0 warning unchanged.
- **P-025 — R&D promotion was an obligation with no trigger point, so it now has a gate and a checkpoint** (2026-09-26):
  the kernel said "promote stable R&D conclusions into `docs/architecture/`" and nothing checked it - the six audit checks
  read neither the R&D folder nor the decision log, and `docs_refs_audit.py` even exempts `docs/R&D/**` from the DOC-1 scan.
  The structural half cannot be fixed: `.gitignore` lets only `README.md` and `PENDING.md` out of that folder, so CI never
  has the other files in its checkout. The half that *can* be checked was worth checking. **(a) gate DOC-3**: every entry in
  `docs/R&D/PENDING.md` must carry one `> status: <open|decided|landed|retained> · since: YYYY-MM-DD` line (single source of
  truth; the header keeps an id index and **no** hand-written state counts - that copy had already drifted, counting five
  closed entries as "待裁决" before the clear-out), and a `landed` entry older than `PENDING_STALE_DAYS = 90` raises a WARN
  asking to promote it or to reclassify it as `retained` with a stated reason. Missing / malformed / future-dated metadata,
  duplicate headings and a header index that disagrees with the `### P-xxx` headings are ERRORs (fail-closed, same shape as
  A6 orphan staleness). The check lives in `scripts/docs_refs_audit.py` and is imported by `audit_agent_ops.py`, so the
  existing required `agent-ops-audit` check runs it - **no CI configuration change**, and no new tracked file under
  `scripts/` (which would have needed another `.gitignore` exception from the user's never-track list). Regression:
  `docs_refs_audit.py --selftest` 10 -> 23, `audit_agent_ops.py --selftest` 31 -> 44. **(b) checkpoint**: kernel
  `doc-sync.md` now requires every PENDING / CHANGELOG write to answer "did anything reach promote-or-remove this round?"
  with one `Promotion-check: <n> eligible (P-xxx…) -> promoted|deferred` line in the commit message / PR body (zero
  included), the same blank-leaves-a-trace shape as `Session-check`; the generated copies `.cursor/rules/009-doc-sync.mdc` /
  `.codebuddy/rules/009-doc-sync.md` were regenerated by `scripts/sync_agent_rules.py`, not hand-edited. **Two KPIs were
  unmeasurable**: `operations.md`'s "记忆回流及时率" cited `MEMORY.md`, which exists nowhere in the repo, and
  "待决决策滞留" had no measurement at all - both now derive from the PENDING metadata (DOC-3), and the 巡检 list no longer
  states a self-test case count (two earlier numbers had already gone stale). Registered as PENDING **P-025**, with its
  capability boundary written down: `docs/R&D/*` other than README/PENDING stays uncheckable, and `Promotion-check` is
  deliberately **not** machine-checked (the audit cannot read PR bodies and a shallow clone cannot see the PR's own commits).
- **E2 — the unit suite can no longer shrink silently** (2026-09-26, P-008's last residual): the vitest suite has run
  inside the required `lint` job since 2026-09-20, so a red test blocks a merge - but nothing caught *shrinkage*: deleting
  a spec file or adding `it.todo` removes protection while CI stays green (the same failure shape E1's `e2e_suite_pin.json`
  guards on the e2e side). `scripts/unit_suite_pin.py` measures collected files and case declarations straight from
  `frontend/tests/unit/**/*.test.js` (mirroring vitest's scope) and compares them with `scripts/unit_suite_pin.json`;
  `it.skip` / `it.todo` / `test.skip` / `describe.skip` / `describe.todo` anywhere is an ERROR rather than a count, an
  empty suite is fail-closed, and unknown pin keys are rejected. Wired by import into `audit_agent_ops.py`, so the
  existing required `agent-ops-audit` check evaluates it - **no CI configuration change**. First pin: 7 files / 67 case
  declarations / 0 skips, which matches `npm run test:unit` (7 passed files, 67 passed tests) on the same tree. Registered
  as **E2** in `module-map.md` §5 (E1's counterpart) and in the ownership table. Regression: `unit_suite_pin.py --selftest`
  15 cases; `audit_agent_ops.py --selftest` 44 -> 59.
- **OCR quality-measurement harness promoted into a living doc** (2026-09-26, from PENDING P-020 + P-018):
  `docs/architecture/ocr-quality-harness.md` now carries the spec and the measurement口径 - the two axes (accuracy /
  layout fidelity), the three `review_list` boundaries it answers (domain / truth / sampling), the four-truth-tier frame,
  the metric family (CER micro-corpus-macro, LCS reading order, `line_exact_rate`, table/non-table/digit slices, cell
  accuracy), the pinned design points (**D2** char-only DP with a fixed sub>del>ins tie-break, **D7** GT quad-ised through
  one forward affine with exact clipping, **D8** char-level provenance declared structurally unmeasurable, **D-A**
  reading-order pairing with geometry reserved for base A), the base-A / base-B coordinate rules and the space gate that
  became a **regression sentinel** on 2026-09-25, the acceptance evidence (G1-G4 local, cloud anchors, round2/round3
  read-outs) and the explicit 不做 list. Registered in the docs index (item 15) and as the owning doc of `scripts/measure/**`.
  Two constraints are written down rather than glossed over: the implementation is **local-only** (`scripts/*` is gitignored
  by the standing user policy, so CI never sees it, the F1 line ratchet does not apply to it, and this doc is its only
  committed spec), and **M3 consensus triage / M4 golden fields / TEDS are not implemented** (TEDS waits for P2). The two
  transitional local-only drafts (`ocr-quality-measurement-harness.md` proposal, `ocr-quality-measurement-design.md` design)
  were deleted here; their substance lives on in the promoted doc, the execution packages and git history. `docs/R&D/README.md`
  was fixed in the same pass - its index listed two files that no longer exist (`data-flow-diagram-legacy.md`, `upwork/`) and
  omitted three live ones, and it now records the promotion path.
- **Two stale figures in the CI workflow comments corrected** (2026-09-26, user-authorized edit to a red-line file): the unit
  step claimed "the existing 80 unit tests ... geometry's only coverage" - geometry's tests retired in v1.9 S4, and the count
  is now 67, so the comment no longer carries a number at all: it points at `scripts/unit_suite_pin.json` (gate E2), which is
  the single source and the thing a reviewer can check. The e2e step name said "14 cases" while the pin records 15, so it too
  now points at its pin instead of restating a count. The header's "two blocks need Node" became three (ESLint, vitest, e2e).

### Fixed
- **Two `kind: full` test files no longer leak their stubs** (P-023; found by the new check 5 on its first real run):
  `backend/tests/test_layout_types.py` and `test_layout_page_skip.py` installed their `paddle` / `cv2` stubs at module
  level, so *any* session that collected the whole directory defeated `test_table_template_analyze.py`'s
  `importorskip("paddle")` gate - meaning the local suite was already red for that reason alone (`1 failed`), with zero
  involvement from the P-021 work. Both now stub inside `unittest.mock.patch.dict(sys.modules, ...)` around the module
  load, so the fakes are gone by the time the next file is collected; the same selection now reports `1 skipped` (the
  guard behaving as designed - no coverage lost) and the Phase A list here is `42 passed, 1 skipped`. The 5 local
  collection errors are pre-existing and unrelated (no `fastapi` locally), tolerated by `backend/pytest.ini`.
- **P-021 — `POST /api/v1/ocr` returned polygons outside the uploaded pixel frame** (fix landed 2026-09-24; the cloud
  before/after evidence is from session `a73468b`, taken on NVIDIA A10 / driver 580.65.06 with Python 3.11.1,
  paddleocr 3.3.2, paddlex 3.3.12 and PyMuPDF 1.25.5. Two reproducibility notes: `ocr_service.py` was blob-identical
  (`80c1fc5`) in that tree and in this one, so the readings transfer even though the cloud checkout was 7 days behind;
  and that session's patch was the bare `+1` line where this one is net-zero on lines, so the two diffs must not be
  compared byte-wise. The session's code-state snapshots were captured the day after and its restart log does not
  prove a restart - both caveats are recorded in PENDING P-021): `ocr_service._init_engine` built the engine **without**
  `use_doc_unwarping`, so PaddleOCR's doc preprocessor ran UVDoc unwarping (default on) and the returned `dt_polys`
  described a **warped canvas** rather than the input image - measured as a non-rigid frame (scale 1.11-1.23 varying per
  probe, rotations flattened, `frame_w` 2227-4067 with no rule). `layout_service` and `formula_service` already pinned the
  flag; this path was the only one that did not, so the endpoint's *undeclared* coordinate-frame guarantee was broken.
  One-line fix, **net-zero on lines**: the file sits on the `file_size_allowlist.json` ratchet at **457**, and rule R-b
  caps an allowlisted file at its *recorded* count (not at the 500 budget) - the earlier PENDING note that read
  "458 < 500, no gate touched" was wrong, so the comment was compressed 4 -> 3 lines to pay for the added dict entry.
  Locked by `backend/tests/test_ocr_service_engine_params.py` (stubs `paddle`, loads the module by path - no GPU/Paddle):
  it asserts `use_doc_unwarping is False` on **both** device branches, `device in {cpu, gpu}` and
  `use_doc_orientation_classify is False`, plus `is_ready()` so kwargs recorded on a swallowed failure cannot fake a pass.
  **Negative control**: flag flipped to `True` or the line deleted -> test fails; unmodified source -> passes. The test is
  registered in `backend/tests/test_registry.json` (`phase-a-ci`) **and** added to the `kie-phase-a.yml` Phase A list -
  registering without wiring would trip audit check 4's WARN and break the 0/0 discipline. Post-fix cloud readings on the
  same build: `scale` 0.9992-1.0001, residual 0.6-1.1px, rotation -2.99°/-14.99° (amplitude preserved, i.e. not deskewed),
  all 8 raw responses changed byte-wise, and text usability on the 15 specimens was **12 improved / 0 regressions /
  3 unchanged** (recovering text the warping had eaten: cosent rotate:3 2712 -> 4963 chars).
  **Accepted side effect**: `book.jpg` (genuinely curved spread) loses 27% of its text and its minimum confidence halves
  (0.37 -> 0.18) - unwarping does help that class, kept as an edge case; the "dedicated curved-page channel" option was not
  taken. **Curve monotonicity becomes 3/5 (was 5/5)** and the deviation is a metric artifact, not a regression: on
  `cosent` (identity 0.6509 vs rotate:3 0.5646) `cer_macro` points the other way (0.2758 vs 0.3022) with
  `line_exact_rate`/`matched_rate` nearly equal; on `financial_report_01` (rotate:3 0.9581 vs rotate:15 0.9443)
  `matched_rate` 1.0 -> 0.5, `cer_macro` 0.3616 -> **0.7857** and `cer_nontable` 0.3663 -> 0.5714 all say rotate:15 is
  worse while `cer_micro` alone disagrees on a 2-line denominator. `cer_corpus` breaks monotonicity on 4/5 fixtures in
  **both** states, so the family was never uniformly monotone - full attribution in `docs/R&D/PENDING.md` P-021, with a
  multi-metric sanity rule flagged as a separate (to-be-registered) decision. This repository claims **no** cloud
  verification of the landing itself: the cloud numbers were produced by the round-2 session and read back locally; the
  landing is validated locally by the contract test, the reverse control and `audit_agent_ops.py` 0/0.
  **The first CI run then caught a trap in the test itself**: it stubbed `paddle` at module scope, and pytest imports
  every test module at *collection* time, so the fake kept another file's `pytest.importorskip("paddle")` guard from
  skipping - `test_table_template_analyze.py::test_analyze_form_accepts_table_template` then died on the `fastapi`
  import that guard was *indirectly* protecting, reddening Phase A in a file this change never touched. Fixed by
  scoping both stubs with `monkeypatch.setitem` inside the fixture, plus
  `test_paddleocr_stub_is_not_installed_at_module_scope` so a future move back to module level fails loudly. The
  affected guard is worth knowing about: it skips on the *wrong* dependency (paddle) relative to what it imports
  (fastapi), so any future test that stubs `paddle` globally can break it again.
- **P-019 — module-map §6 A3 row single-sourced** (2026-09-21): the assertion-table row
  carried its own copies of the five §3 infra numbers, and one had already drifted
  (`boot_sequence` said 17; the json fact source and the §3 registration line both say 16 —
  the audit's count regex requires the "N 项" suffix, so the bare "（17）" copy was structurally
  unauditable). The copies are gone; §3 is the single numeric source and the A3 cell now points
  at it. Found while building a project overview doc; fix chosen over a one-character
  "17→16" patch to kill the whole recurrence class (same instinct as C9: derive, don't snapshot).
  Originally drafted as P-017 on 09-18; renumbered when the v1.9 train claimed that slot
  for the F1 budget question (`9f3e546`).

## [1.9.0] — 2026-09-20

Tag: **v1.9.0**（本地已切 2026-09-20；远端推送为单独一步，同 v1.8.4 口径）。`APP_VERSION` 1.8.4 → 1.9.0。
本版是**前端批次**：范围、逐项实测与验收记录在 [v1.9-roadmap.md](docs/architecture/v1.9-roadmap.md)。

### Fixed
- **非 KIE 任务不再显示 KIE 元信息（P-007）**：结果面板的 `KIE confidence` / `KIE fields` 汇总行改为按
  `kie_confidence_source` 判定——后端保证该字段只在 `attempted && succeeded` 时非空，因此 layout 任务
  与 `runtime_error` / `skipped_doc_type` 等失败路径不再出现 `0%` 误显；KIE 警告块（失败 / 跳过原因）
  仍按 `kieAttempted` 显示，对用户有信息量。同批覆盖：vitest 4 态 + e2e 1 例（含 e2e mock 的
  quality preset 扩展，此前 quality 面板的可见渲染路径在 e2e 里零覆盖）。

### Removed
- **浮动进度卡（D11）退役**：`index.html` 的 `#floatingProgressCard` 标记与其 `styles.css` 样式一并清除。
  该卡片自 v1.8.2 起无 JS 驱动（模块不被任何文件 import、浏览器从不加载），属死 UI，用户可见面只是
  少了一段从不显示的标记。
- **`modules/utils/geometry.js` 退役**：唯一生产 importer 在 v1.8.3 清账时已作为死 import 删除，5 个几何
  助手再无调用方；同时移除仅覆盖它的单测（死代码的纸面覆盖）。

### Internal（无产品行为变更）
- 6 个巨函数按功能切分（`result-panels/{text,tables,figures}`、`overlay-render`、`pipeline/run`），
  逐字搬移、零行为变更；`pipeline` 域新增同域兄弟 `task-socket.js` 承载 WebSocket / 回退轮询实现
  （文件行数预算所迫，见 roadmap §S2 的裁决记录）。
- 治理 / CI 条目**不并入本段**（2026-09-20 归并策略：治理批次已由 `v1.8.4` 止血）。本列车期间的 CI 与门禁
  改动（vitest 进 CI、lint F6/F7 守卫、tsc 评估结论）见 roadmap §S0 / §S3 与提交记录。

## [1.8.4] — 2026-09-20

Tag: **v1.8.4.0**（本地已切，远端推送为单独一步）。**维护版本**：本版只有治理 / CI / 文档改动，
**无产品行为变更**（`APP_VERSION` 1.8.3 → 1.8.4）。切它的理由是把两批已绿但未发版的治理改动止血
（2026-09-17 治理批次 + 2026-09-20 e2e 进 CI），避免 `[Unreleased]` 长期悬空——v1.7 曾出现
"tag pending / tag not cut" 的文档漂移（P-009 清账）。v1.9 列车与范围见
[v1.9-roadmap.md](docs/architecture/v1.9-roadmap.md)。

### Added
- **v1.9 opened — the train is a frontend batch, decided before any code is written** (2026-09-20):
  `docs/architecture/v1.9-roadmap.md` (registered in `docs/README.md`, with the giant-function table in
  `main-tracked-issues.md` handing over to it). Scope: **S1** P-007 option B (the KIE meta row must stop
  being rendered for non-KIE tasks — a frontend display-condition fix, no contract change, with vitest
  and e2e coverage because the e2e suite is now a CI gate); **S2** the six giant-function splits, with
  the module line counts re-measured today (474/347/305/226/390 — unchanged since 2026-09-17) and the
  warning that the table's old line *ranges* are a v1.8.1.0 snapshot that must be re-derived per module;
  **S3** a *conclusion-only* evaluation of JSDoc + `tsc --allowJs --checkJs --noEmit` as the fix for F6's
  name-level weak assertion (introducing it stays a separate decision); **S4** wire-or-retire for the two
  registered orphans (`floating-progress.js` D11 and `modules/utils/geometry.js`), each in its own commit
  with the fact sources (`frontend_domain_map.json`, module-map §3/§5, README_FRONTEND, ratchets) updated
  together. Explicitly out of scope: P-002 (needs real customer documents), the retired P-001 items, and
  branch protection / required checks (P-008 residual, P-011). The document carries its own acceptance
  command list and an adversarial section, including the honest note that this train adds **no** cloud
  GPU gate because it has no GPU-dependent work.
- **P-008 gap 2, step 2 — the Pro e2e suite is a CI gate, and the gate's own hygiene is checked**
  (2026-09-20, user-authorized):
  - `.github/workflows/lint.yml` gains an **`e2e` job**: `checkout@v5` → `setup-python@v6` (3.11, the
    Playwright `webServer` runs `scripts/e2e_static_server.py` with python3) → `setup-node@v5`
    (22, `cache: npm`) → `npm ci` → **`actions/cache@v5`** on `~/.cache/ms-playwright` keyed by
    `frontend/package-lock.json` (the lock pins `@playwright/test`, so a stale cache cannot outlive a
    version bump) → `npx playwright install --with-deps chromium` → `npm run test:e2e` → report
    artifacts (`if: always()` + `if-no-files-found: ignore`, 7 days). Trigger stays **main-only**
    (P-011 status quo, re-decided 2026-09-20) and, with no branch protection on `main`, the job is
    **advisory** — that half of gap 2 stays open and is recorded as such. Actions use node24 majors
    (`cache@v5`, `upload-artifact@v6`; `upload-artifact@v5` still declares node20, which is removed on
    2026-09-23).
  - Why it is worth its cost: the runtime-error assertion (2026-09-17) is the only gate that sees a
    page which throws while every DOM assertion still passes — P-016 was **8 pageerrors behind a 14/14
    green suite**. Until now it protected a local run only.
  - The assertion's tolerance list became **data**: `frontend/tests/e2e/expected-errors.json`
    (`.gitignore` re-includes it, like `backend/tests/test_registry.json`, because the fixture reads it
    and it *is* the gate's tolerance). Entries carry `match` / `reason` / `added`; `match` is a
    **literal substring** (regex metacharacters rejected — one `.*` would tolerate a whole class of
    failures while looking like a single line of config); `PW_COVERAGE=0` remains the total escape
    hatch. A malformed file now fails loudly at import instead of silently deciding the tolerance.
  - New **E1** gate `scripts/check_e2e_allowlist.py` (stdlib, so it runs in the **`lint` job's stdlib
    block**, not in the e2e job: a path filter that skips the browser work must not skip these rules):
    fail-closed on a missing/unknown field, a short or boilerplate match, a regex metacharacter, a
    malformed or future date, an entry count above the ratchet cap (`scripts/e2e_allowlist_ratchet.json`,
    5 as headroom, lowered only by `--update`), a `test.skip` / `test.fixme` in the counted specs, or a
    suite that no longer matches `scripts/e2e_suite_pin.json` (**4 spec files / 14 cases** — a gate also
    rots by shrinking silently); `added` older than 90 days = WARN (A6's mechanism). 33 in-memory
    `--selftest` cases. The pin lives here rather than in a vitest test because vitest is **not** in CI,
    where such a test would have protected the local run only.
  - Evidence: e2e **14/14 with 0 runtime errors** (11.7s locally, 19.3s under `CI=true`), E1 `--selftest`
    **33/33**, E1 clean on the repo; probe: a deliberately malformed allowlist fails the module load
    with the file path and line, i.e. it fails closed in both directions rather than silently tolerating
    everything or silently tolerating nothing.
  - **First CI run** (push `67d3083`, Lint run `35485821396`): both jobs green — `lint` **18s**, `e2e`
    **44s** (`Install Chromium` 19s on a cold browser cache, suite 7.6s / 14 passed at 2 workers,
    0 runtime errors; the lockfile-keyed browser cache was written for later runs). The 1.5-3 min
    estimate was an order of magnitude too high and is corrected in `operations.md`.
- **P-001 retired — the 2026-08-31 Upwork slice & retrofit advice group is removed by user decision**
  (2026-09-20): `docs/R&D/PENDING.md` drops the group (pending: 7 → 6) and nothing is kept as an archive —
  a direction that returns gets a fresh proposal. Verified with a tree-wide search that no other file
  referenced it: every remaining `P-001` hit is a *different* id (`PACK-ZIP-001`, `MP-001`), and the
  `docs/R&D/upwork/` references that exist are the local-only Upwork R&D directory, unrelated to this group.
  The two items it had partially delivered stay recorded where they were delivered — v1.8.1 Proof Pack
  (uncertainty markers into the deliverable file, and the "real P0" part) — not in this group.
- **P-008 — docs-and-tests governance gates** (2026-09-17, governance batch):
  - `scripts/lint_frontend.py`: new **F7** orphan-reachability rule — every
    `frontend/modules/**` file must be imported by `app.js`, `index.html` or another script;
    an acknowledged orphan is *registered* in `scripts/frontend_domain_map.json`
    (`known_orphans`, with date + evidence) — registration is data, not a permission. The first
    full scan found exactly one orphan (`floating-progress.js`, D11), matching P-008.
    Also fixed `_iter_imports` to scan the whole file: a line-wise scan silently missed every
    multi-line `import { ... } from "..."` (measured: it reported 11 of 33 wired modules as
    orphans, and F3/F5 were blind to those same lines).
  - `scripts/test_registry_audit.py` (**audit check 4**) + `backend/tests/test_registry.json`:
    three-way reconciliation between the registration table, the `test_*.py` files on disk
    (recursive, so `tests/kie/` counts) and the Phase A list in `.github/workflows/kie-phase-a.yml`
    (parsed **read-only** — editing CI config is a red line). Unregistered test file / ghost entry /
    a CI test that is unregistered or whose kind is not `phase-a-ci` = ERROR; a `phase-a-ci` entry
    CI no longer runs = WARN. Six `--selftest` regressions added (9 → 15).
  - `backend/pytest.ini`: `addopts = --continue-on-collection-errors` — P-008 measured that one
    collection error left 430 tests unrun; errors are still reported and the exit code stays non-zero.
  - `frontend/eslint.config.mjs` + `"lint": "eslint ."` (**P-010 stage 1**, CI not wired): flat
    config with only `no-unused-vars` (`args:"none"`) + `no-undef`, scoped to `app.js` +
    `modules/**` + `shared/**`   (`tests/**` is the second batch). First pass: 76 findings.
  - **P-010 stage 3 — ESLint is a CI gate** (2026-09-17, authorized): `.github/workflows/lint.yml` gained
    `actions/setup-node` (Node 22; eslint 10.10.0 needs `^20.19.0 || ^22.13.0 || >=24`), `npm ci`
    (`working-directory: frontend`, lockfile already tracked) and `npm run lint`, placed **after** the four
    stdlib gates so a stdlib failure never pays for `npm ci`. `frontend/**` was already in the workflow's
    `paths`, so the trigger filter is untouched. ESLint is the only gate that can see dead code / unused
    bindings — F1-F7 and C1-C8 are structural. Scope is still batch 1 (`frontend/tests/**` pending).
  - **P-008 gap 1 closed (option B) — injected-dependency fidelity as C9**: `frontend_coupling.py`
    `check_injection_keys()`, run by `check_frontend_baseline.py`, asserts that the key set `app.js` passes to
    each `initXxx` **equals** the set of `deps.*` keys that module's body reads. F6 only checks that an init is
    *called*: a missing key leaves the module's stub standing silently (`no-undef` cannot see it — the
    identifier is declared; that is the v1.8.3 B5a failure mode), and a surplus key is a dead injection
    (`no-unused-vars` cannot see an object property passed as an argument). An init whose parameter is neither
    empty nor `deps` fails closed. Two landing choices, both toward "CI-enforceable": it went into the C-series
    instead of a vitest test because vitest/e2e do **not** run in CI (a local-only test would not close the
    gap), and the contract is derived from the module source rather than recorded in
    `frontend_domain_map.json`, because a hand-kept copy goes stale exactly when a module grows a dependency —
    the case it is meant to catch. Evidence: 25 init exports / 24 compared (one is injected rather than called)
    plus five negative probes — missing key, surplus key, injection into a no-deps init, non-`deps` parameter,
    and a clean baseline — all fired as designed. The intermediate scope-analysis answer (JSDoc +
    `tsc --allowJs --checkJs --noEmit`) is recorded for the v1.9 frontend batch.
  - **P-015 closed — big-binary policy**: LFS migration is declined (an environment without `git-lfs` yields
    pointer files that e2e/C1-C8 would silently consume — a worse failure than a larger repository — and it
    adds a toolchain prerequisite this repo deliberately avoids). Instead kernel `constraints.md` now requires
    a new >5 MB binary to be justified in the PR description ("reason + is it a test fixture"), derived into
    both rule copies by `sync_agent_rules.py`.
  - **P-011 (the part that was authorized) — `backend/tests/**` added to the audit workflow's
    `pull_request.paths`**: check 4's truth sources are the registry and the test files themselves, so a PR
    that adds / renames / deletes a test must re-run the audit. Measured before changing it: `backend/tests/`
    holds no untracked files at all (only ignored `__pycache__/*.pyc`), and a `paths` filter only ever sees
    committed diffs — so the extra trigger costs nothing (the `push` trigger has no filter and always ran).
    `docs/agent-ops/operations.md` mirrors the list.
  - **P-008 gap 2, the half that can be machine-checked — audit A6 orphan staleness**:
    `frontend_coupling.py` `check_orphan_staleness()` requires every `known_orphans` entry to carry an ISO
    `added` date (missing or malformed = ERROR, fail closed) and WARNs once an entry is older than
    `ORPHAN_STALE_DAYS = 90`, turning "remember to re-read the registry" into a line of audit output instead
    of a human habit. Registered as A6 in module-map §6; `--selftest` case16 covers stale / missing-date /
    fresh. The runtime-coverage report (option B proper) stays open.
  - **P-013 closed (option C) — service-layer ownership split into two buckets**: a double scan (module
    filename *and* derived class name) of the living doc set shows 2 of the 25 modules have a carrier
    (`batch_service.py` / `hitl_queue.py` -> `v1.5-roadmap.md`, now rows of the owning table) and 23 have no
    standing living contract — listed explicitly in footnote 2, so the empty cell becomes a stated conclusion
    instead of a question. The judge rule ("a carrier describes this module's own contract; a passing mention
    does not count") and the five near-miss mentions are recorded for the next reviewer.
  - **CI cost/quota policy recorded** — `docs/agent-ops/operations.md` gains a "CI 成本与配额" section (2026-09-17):
    the repository is **public**, so Actions minutes are free and only concurrency slots (~20) and signal quality
    actually bind. Measured job durations (`gh run list` created→updated): Agent-ops Audit 11-12s, Lint 12-16s
    before the ESLint block, KIE Phase A 21-27s; after the block landed the first real run took **19s**, the block
    itself costing ~6s (setup-node 1s + `npm ci` 4s on a **cold** npm cache + `eslint .` 1s) - far below the
    30-60s estimate it replaced. GitHub bills per
    job rounded up to the minute, so the ESLint-in-CI decision only carries a quota cost **if the repo becomes
    private** — then a PR push costs 3-4 billed minutes (~500-650 pushes/month against the Free 2,000-minute
    plan). The section records the re-evaluation order for that case (narrow `paths` by "can this flip the
    verdict" -> drop coarse globs -> only then consider dropping the ESLint step, which is the only gate that can
    see dead code) and the noise levers already in place (`cancel-in-progress`, `paths` filters, the `[run ci]`
    gate, and the fact that an unprotected `main` makes checks advisory rather than blocking).
    `lint.yml`'s header now points at it.
  - **Node 20 deadline handled - every action upgraded to a node24 major** (2026-09-17, authorized): the run's
    deprecation annotation was not cosmetic. GitHub's changelog (2025-09-19, edit notes through 2026-08-25)
    has runners defaulting to Node 24 since 2026-06-16 and **removing Node 20 on 2026-09-23**, after which
    actions still declaring `node20` stop working - and all three workflows used such actions. Verified per tag
    by reading each action's own `action.yml` through `gh api` (`runs.using`): `actions/checkout@v4`,
    `actions/setup-python@v5` and `actions/setup-node@v4` declare node20, while `checkout@v5`,
    `setup-python@v6` and `setup-node@v5` declare node24. 7 occurrences across 3 workflows, all bare calls or
    plain parameters (no `fetch-depth`, submodules or token overrides).
  - **P-011 closed via route B (coarse paths)**: the audit's `pull_request.paths` now covers every
    verdict-relevant input - `scripts/**` replaced the enumerated script entries (the audit's implementation
    modules, the gate scripts A0 looks symbols up in, `frontend_domain_map.json`), and `CHANGELOG.md` (A5
    freshness input) plus `.github/workflows/kie-phase-a.yml` (check 4 parses it) joined the
    `backend/tests/**` entry. Chosen over the precise list because the precise list had already drifted once
    (making `frontend_coupling.py` an implementation dependency did not update it) and a missed input fails
    silently, whereas the coarse cost is ~12s per run on a public repository.
  - **P-008 gap 2 MVP - e2e runtime coverage report**: `npm run test:e2e` now also writes
    `test_data/TestResult/PhaseUI/coverage-<date>.md` (module loading, per-module listener registered-vs-fired,
    directory roll-up, runtime errors) through `helpers/coverage.js` (a recorder installed via the `page`
    fixture that attributes each registration to a module by walking the registration stack),
    `helpers/coverage-report.js` (the globalTeardown merge) and `helpers/coverage-setup.js` (globalSetup, clears
    stale fragments); the four Pro specs each changed one import line. It is a report, never a gate, and
    `PW_COVERAGE=0` disables the recorder. First run: 14/14 in 12.2s, 31 of 33 modules loaded (the two missing
    are exactly the registered orphans - an independent cross-check of F7), 5 modules registered listeners that
    never fired, and **8 real pageerrors** (next item). Two defects in the report itself were found by running
    the suite rather than by reading it: a wrapper that forgot to forward `type` (registering every listener
    under a garbage event name, which turned the suite red 14/14) and fragments from a previous run being
    merged as if current.
  - **P-016 registered - `onload="adjustDocumentSize()"` throws on every preview image load**: found by the
    report above. `modules/preview-paging/nav.js:108` and `render.js:87,103` build
    `<img ... onload="adjustDocumentSize()">` inside template literals; inline handlers evaluate in global
    scope, where the module-scoped binding does not exist. Every other gate is structurally blind to it -
    `no-undef` does not analyse strings, C9 compares `deps.*` key sets, F6/F7/C1-C9 are structural, and e2e
    asserts behaviour rather than "no page errors" - which is how the suite stayed green with the error
    present. A module-scope `setTimeout(() => adjustDocumentSize(), 100)` fallback currently masks the
    consequence; the fix is a separate frontend-behaviour commit (three options recorded in PENDING).
  - **P-016 fixed at the root (option 1) - no inline handlers left in frontend code**: the three
    `<img ... onload="adjustDocumentSize()">` templates (plus render.js's inline `onerror`) now go through a new
    module-scope helper `core.js::bindDocumentImageLoad(onError?)`, called right after the HTML is inserted.
    `image.complete` is re-checked because a cached image may never fire `load`, and the failure UI became
    `render.js::showPreviewImageFailed()` instead of a doubly-escaped inline string.
    `frontend_domain_map.json` registers the new D5 function in the same commit. Evidence: inline-handler
    occurrences 3 -> 0; the runtime coverage report went from 8 pageerrors to **0**, and
    "registered-but-never-fired" dropped 5 -> 4 (the preview core load listener now actually fires, so the fix
    improved the coverage signal too); e2e 14/14 (11.4s), vitest 80/80, `npm run lint` 0, F1-F7 / C1-C9 / audit
    all green. The reusable lesson - an inline handler evaluates in global scope and is a structural blind spot
    for `no-undef` - is now a rule in kernel `frontend.md`.
  - **P-008 gap 2, step 1 - runtime errors are asserted, not just reported** (2026-09-17, authorized): the e2e
    fixture now fails a test whose page threw or logged an error, on top of writing the coverage report. This is
    the half of gap 2 that needs neither a CI change nor branch protection to be useful, and it is exactly what
    would have caught P-016 (8 pageerrors behind a 14/14 green suite). `EXPECTED_ERRORS` starts empty because the
    first full run measured zero - the same "clean it before you wire it" rule ESLint was gated under - and
    `PW_COVERAGE=0` disables the recorder and the assertion together. Verified in both directions: a probe whose
    test body passes but whose page logs `console.error` fails with the error text and both remedies; the same
    probe passes once its error is listed in `EXPECTED_ERRORS` (and the report still records it honestly); the
    full suite is 14/14 with 0 runtime errors. Step 2 - gating it in CI - stays open: of the three candidate
    scopes, the runtime-error gate is the only one worth wiring, the module-loading gate overlaps F7, and a
    listener-coverage gate is rejected because coverage is not a correctness property (and editing tests would
    flip its colour).
- **P-004 — current-state module map + fail-closed recon** (PR #21, merge `a88fdb4`):
  - `docs/architecture/module-map.md`: backend `routers/` 13 domains × frontend
    `modules/` 15 domains, dependency laws L1-L5, the cross-end consumer table, the
    invariant gate table (R1-R3 / INV-1 / INV-2 / S-a/b/c / F1-F6 / C1-C8, incl. the
    retired rows) and its own recon protocol A0-A5. Registered in `docs/README.md`;
    owning rows added to `docs/agent-ops/core/doc-sync.md`.
  - `scripts/audit_agent_ops.py` **check 3 (module-map recon)**, fail-closed:
    ERROR on a missing/duplicated anchor, an empty or column-broken anchored table,
    referenced-path drift, router-count / endpoint-count drift, frontend domain-set or
    infra-count drift, gate-symbol drift and missing registration; WARN on 最近对照
    freshness vs CHANGELOG. New `--selftest` (9 in-memory parser regressions).
  - `docs/architecture/shared-ui-shell.md`: two stale references to files removed in
    v1.8.3 B0b/B1 fixed — the last standing living-doc drift WARN; the audit is now
    0 error / 0 warning.
- **P-004 PR-B — frontend rules promoted into the kernel** (PR #23, merge `1853610`):
  - `docs/agent-ops/core/frontend.md` (new, kernel file 7): frontend hard rules F1-F6,
    dependency laws L1-L5, the mandatory actions for new or modified frontend code
    (landing point / fact sources to sync / whitelist registration / ratchet), the local
    lint commands and the known gaps (F6 is a name-level weak assertion; the orphan
    module has no reachability check).
  - `docs/agent-ops/core/constraints.md`: three self-protection red lines — raising a
    ratchet cap (`*_size_allowlist.json` counts only decrease), widening the frontend
    whitelist (`module_import_whitelist` / `leaf_services` / `shared_state_modules`) and
    changing the `frontend/index.html` entry script or load order.
  - `scripts/sync_agent_rules.py` maps `frontend.md` to `.cursor/rules/011-frontend.mdc`
    and `.codebuddy/rules/011-frontend.md` (kernel and copies in one commit);
    `AGENTS.md`'s frontend task-routing row now points at `frontend.md` +
    `python scripts/lint_frontend.py` (previously `node --check` only).

### Changed
- **`lint.yml` is two jobs; the suite's own config is CI-aware** (2026-09-20): the `lint` job keeps
  the four stdlib gates plus the new E1 step and ESLint; the `e2e` job runs the browser suite.
  `frontend/playwright.config.js` pins `workers: 2` under CI (over-subscribing is the failure mode the
  256-deep accept backlog in `scripts/e2e_static_server.py` exists for) and keeps `retries: 0`
  everywhere — a flake that disappears on retry is a finding, not noise, and a red run ships its
  trace/report as an artifact. Known accepted cost: the `e2e` job has no job-level `paths`, so
  backend-only PRs run it too (~2-3 min; a separate `frontend/**`-paths workflow was the alternative,
  declined to keep the workflow count unchanged). Recorded in `docs/agent-ops/operations.md`.
- **P-008/P-010 governance batch** (2026-09-17):
  - Repo governance: the 6 committed `test_data/testfiles/GeneralFiles_staging/` files are untracked
    (`git rm --cached`, worktree kept) and the directory is re-ignored **after** the
    `!test_data/testfiles/**` negations — the earlier ignore line alone did not hold, because those
    negations re-include every PDF (verified with `git check-ignore`).
  - `docs/architecture/v1.8-cloud-validation.md` → `docs/release/v1.8-cloud-validation.md`
    (v1.8 pre-release validation manual; v1.8.0–v1.8.3 all shipped), internal link fixed and indexed
    in `docs/release/README.md`. It had **no inbound references**: both `README.md` and
    `docs/README.md` point at `docs/architecture/CLOUD_VALIDATION.md`, a different, still-living file.
  - Kernel: `doc-sync.md` mechanism 2 ownership table extracted to the new appendix
    `docs/agent-ops/doc-sync-ownership.md` (so the table can grow without pushing the kernel past its
    ~60-line soft limit; 78 → 56 lines) and mechanism 1 now names the footer check as a PR-review gate;
    `testing.md` gained the test-registration rule; `frontend.md` gained F7 and the "orphan module has
    no reachability check" gap is closed. Copies re-derived with `scripts/sync_agent_rules.py`
    (kernel + copies in one commit).
  - `scripts/frontend_domain_map.json`: `known_orphans` added (2 entries); two write-only state entries
    removed (`lastStatusUpdateTime`, `forcePureLayoutBboxOverlay`) with the status-bar leaf-service
    evidence updated to match.
  - ESLint cleanup (delete-only, no behaviour change): 49 dead imports in `frontend/app.js`
    (211 → 173 lines; ratchet lowered with `--update`), 24 unused variables / catch bindings across 11
    modules, `catch (e)` → `catch` where the binding was unused. `modules/utils/geometry.js` became a
    registered orphan as a direct result — its only production importer was one of those dead imports
    (its 5 functions are now covered only by `tests/unit/geometry.test.js`).
  - 3 unit tests re-pointed: their assertion was "app.js imports X", i.e. it pinned exactly the dead
    imports; it is now "X is imported by a consumer" (shared helper `frontend/tests/unit/_sources.js`),
    which also mirrors F7's `known_orphans` exemption.
  - `docs/architecture/module-map.md`: F7 and T1 (test registry) rows added to §5, D11 row updated,
    §6 A4 widened to the owning-table appendix + new A6 row; `docs/agent-ops/operations.md` inspection
    routine and `DEVELOPMENT.md` / `frontend/README_FRONTEND.md` updated for F1-F7 and `npm run lint`.
  - `docs/R&D/PENDING.md`: P-008/P-010/P-011 status written back, P-012 recorded as
    "registered, awaiting cloud verification" (**not** marked done), new P-013 (service-layer owning
    docs unverified — TODO instead of guesswork), P-014 (`shell/tools.js` `startProcessing` unbound)
    and P-015 (Git LFS assessment: 4 tracked files > 5MB, measured and listed; migration not done).
  - **P-014 resolved in its own follow-up commit** (user decision: retire outright, option 2-prime):
    `npm run lint` now reports **0 errors**. The dead `initAnalysisView` boot step was removed end to
    end — its only body wired a `#startProcessBtn` listener for an id that does not exist in
    `index.html`, and `startProcessing` was never bound in `modules/shell/tools.js` (the D4 sibling
    `shell/ui.js` receives it via `initShellUi`, and Run Analysis is wired there). `boot_sequence` and
    `domains["D4 shell-init"]` went 17 -> 16 **in the same commit as the code** (C3 fails closed
    otherwise), together with module-map section 3, the `README_FRONTEND.md` boot snippet, the ratchet
    (173 -> 172) and two stale `options-dialog.js` comments that attributed the D6 hook to
    `initAnalysisView` instead of `shell/ui.js::initResultTabs`. Evidence: F6 26 -> 25 init exports all
    wired, C3 "16 steps, all defined", vitest 80/80, e2e 14/14.
  - ESLint resolved to **10.10.0** (the plan said 9; flat config and both rules behave identically).
  - Gate evidence: `lint_file_size` / `lint_routes` / `lint_frontend` (F1-F7) /
    `check_frontend_baseline` (C1-C8) / `audit_agent_ops` (+`--selftest`, 15 cases) all green;
    vitest **80/80**; Playwright **14/14**.
- `.github/workflows/agent-ops-audit.yml`: also runs on push to `main` and when
  `backend/app/routers/**`, `frontend/modules/**`, `scripts/frontend_domain_map.json`,
  `docs/architecture/**` or `docs/README.md` change; new `--selftest` step.
- `docs/agent-ops/operations.md` / `docs/agent-ops/review.md` / `docs/README.md`:
  module-map recon and `--selftest` added to the inspection routine, the review
  checklist and the kernel index.
- `docs/architecture/module-map.md`: 最近对照 refreshed to `v1.8.3.0 / commit 1853610`
  (doc-sync mechanism 4 — refresh when merging to `main`).
- `docs/release/**` cleanup batch: the release index is now explicitly **historical**
  (v1.6 and earlier), release notes are documented as living in this file **from v1.7
  on** (no new `RELEASE_*_NOTES.md`), the known-limitations scope is bumped to v1.8.3,
  and the `MERGE_MAIN_v1.7_CLOUD_CHECKLIST.md` orphan link is restored.
- `CHANGELOG.md`: the v1.7.0 release notes were moved out of a stale
  `## [Unreleased] — v1.7.0 train (tag pending)` heading into a proper
  `## [1.7.0] — 2026-09-07` section, and five places claiming "tag pending" /
  "tag not cut" were corrected (`tag v1.7.0` was cut 2026-09-07, commit `a72ec1d`).

### Fixed
- **`TASK-PERSIST-001` verified on cloud — `v1.7-roadmap.md` no longer says `pending`** (2026-09-17):
  a completed Pro analyze task survives an `:8000` restart. Run on `main` `a73468b`
  (`git describe` = `v1.8.3.0-23-ga73468b`), Tencent Cloud Studio A10, `backend/install_pro_gpu.sh`;
  `task_id = 0691cc4a-5366-4259-9a83-c5d2842bfc07`, `/health` `api_version = 1.8.3` (operator-confirmed, matched
  expectation), document `test_data/testfiles/PDF_Parsing/03_page11.pdf` (1 page / 408,464 B; uploaded to the
  cloud instance manually for the run, then **committed in the same batch** so a clone reproduces with the same
  fixture).
  Pre- and post-restart both 4/4: task **200 `completed`**; result **200** (`tables=1`,
  `figures.figure_count=2`); ZIP **200** with magic `PK`, `manifest.json`, `tables/`x3, `figures/`x3;
  figure `p1_e3` **200** with `\x89PNG` header. Evidence table lives in the roadmap's Acceptance section.
  **Baseline caveat (recorded on purpose)**: this ran on `main`, not on the `v1.7.0` tag —
  `backend/app/services/persistence/**` is unchanged since the tag (zero diff), but the route and
  orchestration layers were refactored by v1.8.2 SPLIT-U (`routers/tasks.py` +219,
  `routers/tasks_content.py` +425, `document_pipeline_orchestrator.py` +47, `core/config.py` 11 lines;
  106 commits since the tag). The conclusion is "persistence works across restart on the main
  baseline", **not** a byte-for-byte replay of the tag-time gate. Not collected: `SQLITE_DB_PATH` / `OUTPUT_DIR`
  resolved values (not gate criteria).
- `docs/architecture/v1.7-roadmap.md`: Train identity row `Tag \`v1.7.0\` = not cut` corrected to
  `shipped (2026-09-07, commit a72ec1d)` — a sixth residual of the P-009 release-docs batch, which had
  fixed five other "tag pending" / "tag not cut" claims but missed this one, and it contradicted the
  same file's own header plus `git tag -l v1.7*`. The `APP_VERSION 1.7.0` line is now explicitly scoped
  to the train-open commit so it cannot be read as the current version (`main` reports `1.8.3`).
- `docs/R&D/PENDING.md`: **P-012 closed and removed** — its conclusion was promoted into
  `docs/architecture/v1.7-roadmap.md` per the file's own rule (pending: 10 -> 9 groups).
- `docs/release/MERGE_MAIN_v1.7_CLOUD_CHECKLIST.md` (**moved** from `test_data/acceptance/`): the v1.7 merge-gate
  checklist is archived and frozen now that its gate is verified. Internal links were re-pointed for the new depth,
  the header no longer says the tag is pending, and an archive note warns that section 0 is stale (`feature/v1.7` no
  longer exists; the `docuvision-core[lite]` extra was dropped in v1.8). The three inbound references
  (`docs/architecture/v1.7-roadmap.md`, `docs/release/README.md`, `docs/release/KNOWN_LIMITATIONS.md`) were updated,
  and the release index now lists this file under the archived validation material.
- `03_page11.pdf` provenance is recorded instead of left open: it is page 11 extracted from
  `test_data/testfiles/PDF_Parsing/03_paper_arxiv-mamba_multicolumn_glyph-tables.pdf` (operator-confirmed). The roadmap
  also records why neither ① nor ② is filled in for the historical question — there is no in-repo evidence either way
  (`git grep TASK-PERSIST` hits documents only, the KIE run tracker has no v1.7 row, and the tag shares the feature
  commit's date) — so what gets written down is the absence of a record, not a guess.
- `docs/R&D/PENDING.md` P-011 wording corrected: the audit workflow's `paths` filter applies to `pull_request` only
  (`push` to main has no filter, so the audit always runs there). The gap is narrower but real: in a PR, editing
  `backend/tests/**`, `backend/pytest.ini`, `scripts/test_registry_audit.py` or the Phase A workflow does not trigger
  the audit, so a check-4 regression would only surface after merging.

## [1.8.3] — 2026-09-16

Tag: **v1.8.3.0**. Branch: `feature/v1.8.3`. Front-end split: `frontend/app.js`
5708 → **211 lines / 1 function** (assembly + mediator only), 33 modules under
`frontend/modules/**` (15 domains). Acceptance: local gates (lint F1-F6, C1-C8,
`--syntax` 34/34 incl. app.js, vitest 80/80, e2e 14/14) plus **FRONT-C1** on
Cloud Studio (38/38 assets 200 + JS MIME; walkthrough 9/9; cache revalidation
green on a plain F5 via the gateway's content-MD5 ETag; SPLIT-C1 re-check green;
SPLIT-U4 **430 passed / 0 failed**). See
[docs/architecture/CLOUD_VALIDATION.md](docs/architecture/CLOUD_VALIDATION.md)
§ 阶段 FRONT-C1.

### Added
- **v1.8.3 B0a — frontend governance & measurement baseline** (structure-only, no
  frontend behaviour change):
  - `scripts/lint_frontend.py`: four machine-checkable rules — F1 line budget
    (500 lines, `splitlines()` metric), F2 `frontend/app.js` top-level function
    ratchet, F3 import direction inside `frontend/modules/**` (no `../app.js`, no
    sibling-domain imports), F4 assembly shape (one `app.js` entry, no module file
    loaded directly by `index.html`, phase flags for the `type="module"` conversion
    and the `panel-resize.js` removal).
  - `scripts/check_frontend_baseline.py` + `scripts/frontend_coupling.py` +
    `scripts/frontend_domain_map.json`: the C0 calibration gate (measured vs design
    expectation, exits non-zero on drift), the cross-domain coupling scan
    (`--edges`), the C0 snapshot writer (`--report-out=PATH`) and a `--syntax`
    `node --check` pass over the module files. Replaces the original C0 snippet,
    which used `sed`/`wc` and could not run on win32 + PowerShell.
  - `scripts/frontend_size_allowlist.json`: frontend-only ratchet record
    (`frontend/app.js` 5708 lines, `app_js_functions` 145; both only decrease).
- CI: `lint.yml` gains a third step (`python scripts/lint_frontend.py`) and watches
  `frontend/**`; `kie-phase-a.yml` now also runs
  `tests/test_route_contract_freeze.py` and `tests/test_route_inventory.py`, so
  route-contract drift fails at PR time instead of only locally (PENDING P-003).

### Changed
- **v1.8.3 B5b — docs and version close-out**: `DEVELOPMENT.md` grows from "three hard
  rules" to **six** - the three front-end invariants the gates already enforce (module
  ≤500 lines + import only downward; `app.js` assembly-only with ratchets; every
  `initXxx` must be wired and cross-domain deps injected, no `window.*` bridges) are now
  stated where contributors will look for them. `frontend/README_FRONTEND.md` gets its
  **file structure / initialisation / main modules** sections rewritten against the
  split reality (33 modules, the three-stage boot, the injection assembly, the 17-step
  boot sequence) - the stale v1.1.0 section is gone, remaining sections are labelled
  functional-only. `APP_VERSION` **1.8.2 → 1.8.3** (`backend/app/core/config.py`;
  `info.version` is excluded from the OpenAPI baseline, so the route-contract snapshot is
  unaffected). Entry cache-bust token **`?v=20260915-b0b` → `?v=20260915-v183`** (D9:
  the token tracks assembly/dependency-structure changes - this is the terminal one).
- **v1.8.3 B5a — shell extracted, entry at terminal state**: `frontend/modules/shell/`
  (`ui.js` + `tools.js`, D4's 12 functions plus the `globalTooltip` state; no cross-half
  calls, so no extra injection). The shell's cross-domain calls are **injected - 10
  deps / 15 call points**, five times the design's estimate of 2, because D6-D10 are all
  extracted by now and F3 forbids importing sibling domain modules (the design assumed
  the callees would still live in app.js): D8 `startProcessing` ×2, D6
  `openAnalysisOptionsDialog` + `setSyncProcessingModeUI`, D7 ×4, D9
  `updateEnhancementTabs` ×4, D15 `refreshHitlReviews`, D1 `refreshActiveEngineFooterLine`,
  D10 `highlightResultItem`. The `:744` `window.DocuVisionPreview` bridge (R1's last
  standing window bridge) is **removed** - verified it had no consumer besides
  `previewHelpers`, which now imports `shared/queue_preview.js` directly (whitelisted
  `shared/*`). The window-resize listener left behind by B4 moved into
  `preview-paging/core.js`. `app.js` is at its **terminal state: 211 lines / 1 function**
  (the `updateResultsDisplay` mediator) - imports, dependency wiring, boot sequence,
  mediator; **5708 → 211 lines (-96%)**, far inside the ≤600 acceptance.
  New gate **F6 assembly completeness**: every `export function initXxx` must be called
  from app.js. Its first run caught 3 over-exported inits (module-private now); a known
  gap is recorded - F6's name-based weak assertion cannot catch "referenced but not
  imported" (that bit us once this batch; e2e + a pageerror probe caught it).
  Gate evidence: lint F1-F6, C1-C8, `--syntax` 34/34 (incl. app.js), vitest 80/80,
  e2e 14/14.
- **v1.8.3 B-decision — same-domain splits switch from injection to sibling imports**:
  `preview-nav.js` / `preview-render.js` move into `frontend/modules/preview-paging/`
  (`core.js` + `nav.js` + `render.js`) and `pipeline-run.js` / `pipeline-result.js`
  into `frontend/modules/pipeline/` (`run.js` + `result.js`). F3 gains one allowed
  target - a same-directory sibling inside a domain sub-directory (the `modules/` root
  is excluded, so true cross-domain pairs stay red; leaf-service L1 is unaffected
  because F5 validates registered modules independently of F3) - and the 8
  same-domain injection points from B4 are retired: D5's hub functions
  (`previewHelpers` / `resolveResultPageCount` / `syncPreviewPaginationControls` /
  `revokeCurrentPageImageUrl` / `getPdfPageImage` / `adjustDocumentSize`) moved to
  `preview-paging/core.js`, which turns the split into a one-way DAG
  (`nav -> render -> core`) with **no circular import and no ESM TDZ hazard**
  (D8's run -> result was already one-way). The 36 cross-domain injections, the
  domain-to-function map and the edge table are unchanged; every function body stays
  byte-identical. `app.js` 806 → 805 lines (13 functions, ratchet lowered).
  Gate evidence: lint F1-F5, C1-C8, `--syntax` 32/32 (now including `app.js`),
  vitest 80/80, e2e 14/14.
- **v1.8.3 B4 — orchestration chain extracted (D3 upload-queue + D5 preview-paging + D8
  pipeline)**: new `frontend/modules/preview-nav.js` + `preview-render.js` (D5, 14
  functions split by the design's line cut), `pipeline-run.js` + `pipeline-result.js` (D8,
  6 functions - `updateResultsDisplay` stays in app.js as the result mediator), and
  `upload-queue.js` (D3, 10 functions). `app.js` **2320 → 806 lines**, **43 → 13**
  top-level functions (the entry is now imports + dependency wiring + the mediator +
  the boot sequence).
  The D3 ↔ D5 ↔ D8 cycles are closed by injection: 36 cross-domain call points (D1
  api-base, D3, D5, D6, D7) plus 8 same-domain-split points. The split of D5 and D8
  **exposed a new problem** the design's line cuts had not accounted for - the two halves
  of each domain call each other (D5 nav ↔ render 6 points; D8 run → result 2 points) -
  and those same-domain calls are injected from app.js as well, so F3's "no
  module-to-module imports" rule is kept unchanged (no new exemption, no path change).
  The B3 leftovers are re-pointed: `initOverlayRender`'s 7 D5/D8 deps now pass the
  preview-nav.js / preview-render.js / pipeline-result.js exports, and
  `initResultPanelsFigures` passes preview-render's `fetchAuthedImage` (call sites
  untouched). `known_edge_pairs` drops D5 → D8 / D5 → D7 / D5 → D10 (all resolved by
  injection). Gate evidence: lint F1-F5, C1-C8, `--syntax` 30/30, app.js `node --check`,
  vitest 80/80, e2e 14/14.
- **v1.8.3 B3 — result-panels + overlay extracted**: `frontend/modules/result-panels/`
  (D9 as seven sub-modules per design §3.1 - quality / demo-transaction / tables / text /
  figures / enhance / json; 16 functions, plus `TABLE_TEMPLATE_COLUMNS` and the 46-line
  top-level style block now owned by figures.js) and `frontend/modules/overlay-render.js`
  (D10 rendering half, 9 functions + its 3 overlay state values; the geometry half has
  been in utils/geometry.js since B0b). `app.js` **3798 → 2320 lines**, **68 → 43**
  top-level functions.
  Injections (11 deps / 12 call sites, all via the same-name module-scope binding trick
  so every call site stays byte-identical): `overlay-render.js` 9 (D5 previewHelpers /
  resolveResultPageCount / syncPreviewPaginationControls / revokeCurrentPageImageUrl /
  getPdfPageImage / adjustDocumentSize, D8 fetchTaskBlocks, D9 updateContentText, D4
  initAnnotationInteractions), `result-panels/tables.js` 1 (D12 bindTableCardCsvExport),
  `result-panels/figures.js` 1 (D5 fetchAuthedImage). The D5/D8 wirings are re-pointed
  to the module exports in B4 (call sites untouched).
  The seven sub-modules import nothing from each other (verified: every D9 internal call
  lands in the same sub-module). `known_edge_pairs` drops D10 → D4 and D10 → D9 (both
  resolved by injection). `envelope_display.test.js` is re-pointed to the real modules -
  the inline copies of updateEnhancementTabs / updateContentFormulas /
  updateContentSeals / escapeHtml are deleted, so production drift can no longer hide
  there (R9). Gate evidence: lint F1-F5, C1-C8, `--syntax` 25/25, vitest 80/80, e2e 14/14.
- **v1.8.3 B2 — options-dialog + kie-mapping extracted**: `frontend/modules/options-dialog.js`
  (D6: the analysis-options dialog - 6 functions plus the `syncProcessingModeUI` hook, now
  assigned through `setSyncProcessingModeUI`) and `frontend/modules/kie-mapping.js` (D7: 12
  functions - table-mapping eligibility, document-profile pre-scan, KIE field payload and
  Fields rendering). `app.js` **4318 → 3798 lines**, **86 → 68** top-level functions.
  The D6 ↔ D7 cycle is broken by app.js assembly injection (D6 needs D7's
  `clearTableMappingEligibility` / `updateKieQueryFieldsAvailability` /
  `buildKieQueryFieldsPayload`; D7 needs D6's `getSelectedProcessingMode`), and D6 → D9
  `updateEnhancementTabs` (result-panels, not yet extracted) is injected from app.js too -
  the same-name module-scope binding trick keeps every call site byte-identical. The
  `syncProcessingModeUI` hook moved with D6; D4's `initAnalysisView` now assigns it through
  `setSyncProcessingModeUI`. `known_edge_pairs` drops D7 → D6 (the cycle is no longer a
  static edge). Gate evidence: lint F1-F5, C1-C8, `--syntax` 17/17, vitest 80/80, e2e 14/14.
- **v1.8.3 B1b (part 3) — batch / hitl-review + the single injection (B1b complete)**:
  `frontend/modules/batch.js` (11 functions; `getProcessingOptions` is injected into
  `initBatchProcessing` through a module-scope binding so `createBatch`'s call site stays
  byte-identical) and `frontend/modules/hitl-review.js` (7 functions + its selection state).
  `app.js` **4816 → 4318 lines**, **104 → 86** functions. `getBatchResults` moves as
  exported-but-unused (no call site; flagged for v1.9).
  B1b is now complete: **9 module files**, `app.js` **5708 → 4318 lines**, **145 → 86**
  top-level functions.
- **v1.8.3 B1b (part 2) — api-base / floating-progress / export-csv**:
  `frontend/modules/api-base.js` (5 functions; a normal domain module — it calls status-bar
  and owns a refresh timer, so it is not a leaf service), `frontend/modules/floating-progress.js`
  (3 functions) and `frontend/modules/export-csv.js` (4 functions). `app.js` **5136 → 4816
  lines**, **116 → 104** functions.
  Dead-code note (no cleanup performed, per the structure-only rule): `showFloatingProgressCard`
  / `updateFloatingProgress` and the app.js `exportResults` have no call sites — the
  processing flow uses the status bar and the export UI uses `shared/export-ui.js` — so they
  move as exported-but-unused and are flagged for v1.9 review.
- **v1.8.3 B1b (part 1) — base services + notifications fold-in**:
  - new `frontend/modules/status-bar.js` (5 functions + its presentation-only throttle
    state; a leaf service with no imports), `frontend/modules/api-state.js`
    (`lastHealthPayload` + setter — the shared-state module from design §4.1, needed because
    the value is re-written after boot so a "pass it once" injection would go stale), and
    `frontend/modules/notifications.js` (fold-in of `frontend/shared/notifications.js` plus
    the app.js facade).
  - `frontend/shared/notifications.js` (classic IIFE `window.DocuVisionNotify`) and
    `frontend/shared/panel-resize.js` (Lite dead code) are removed, and `index.html` no
    longer loads the notifications script. The two `notify: (m, t) => DocuVisionNotify.show(m, t)`
    sites in app.js now use the imported `showNotification`.
  - The boot-sequence gate (C3) and the bootstrap test now accept *imported* functions too,
    not just declared ones, since `updateStatusBar` (boot step 2) is now imported.
  - `frontend/app.js` **5357 → 5136 lines**, **124 → 116** top-level functions.
- **v1.8.3 B2 prep — `modules/kie-config.js`**: the five KIE / table-mapping constants
  (`KIE_DOC_TYPES`, `KIE_FIELD_NAME_RE`, `TABLE_MAPPING_MODE`, `TABLE_MAPPING_ELIGIBLE`,
  `TABLE_MAPPING_IMAGE_EXTENSIONS`; `const` in app.js `:1462-1466`, never reassigned)
  moved verbatim into a read-only leaf service that imports nothing, so no setter channel is
  needed. Required before B2 because the options dialog (D6) and kie-mapping (D7) both read
  them and F3 forbids domain-to-domain imports — without it, moving the options dialog would
  hit an unavoidable D6 → D7 import. The dependency only became visible once the state-read
  scan stopped skipping declaration lines (previous commit). `frontend/app.js` 5358 → 5357
  lines; the export surface is pinned in `tests/unit/kie-config.test.js`.
- **v1.8.3 B1a follow-up — `lastFetchedBlocks` shared, state-read scan blind spot fixed**:
  `frontend/modules/preview-state.js` now also owns `lastFetchedBlocks` (pipeline state
  read by `updateContentText` in the result panels), so all four of its write sites are
  behind a setter and `app.js` keeps only reads — without this, the batch that moves the
  result panels could not compile. It was found by fixing `scripts/frontend_coupling.py`:
  `state_read_rows` skipped *every* `const`/`let`/`var` line (the intent was to skip the
  state's own declaration), so reads on declaration lines such as
  `const blocksData = lastFetchedBlocks;` were invisible. Now only lines that declare a
  tracked state are skipped, whereupon the cross-domain state-read count went **29 → 61**,
  also exposing `TABLE_MAPPING_MODE` (read by the options dialog — the next batch) and
  `lastHealthPayload` (read by the pipeline, B4) as real dependencies.
  `frontend/app.js` **5368 → 5358 lines**; 23 assignments became 21 setter call sites.
- **v1.8.3 B1a — shared base extracted**: `frontend/modules/preview-state.js`
  (7 live-binding states: the 6 preview slots plus `lastRenderedAnalysisResult`, which
  the overlay domain reads at `:2936-2937`; 8 setters/reset) and
  `frontend/modules/api-config.js` (the four immutable `API_BASE_URL` / `API_ROOT_URL` /
  `HEALTH_URL` / `ENGINES_URL` constants plus the two URL helpers that build them).
  `app.js` **5386 → 5368 lines**, top-level functions **126 → 124**: 19 assignment sites
  became setter calls, every read expression stayed byte-identical, and all three
  `URL.revokeObjectURL` call sites stayed exactly where they were (absorbing the revoke
  into the setters is not byte-equivalent: it would evaluate `createObjectURL` before the
  revoke, and would move the page-image revoke across an `await`).
  The URL helpers deliberately did **not** go to `frontend/modules/utils/`: the C6 gate
  asserts zero `document`/`window.` references there and `resolveApiBaseUrl` has 7, so
  they live inside `api-config.js`, which now imports nothing at all.
  New: `frontend/tests/unit/preview-state.test.js` (export surface pinned by the domain
  map, setter/live-binding and reset semantics).
- **v1.8.3 B0a follow-up — leaf-service whitelist + lint rule F5**: `notifications`
  (65 call sites / 8 domains) and `status-bar` (12 / 3) are now whitelisted import
  targets for `frontend/modules/**`, each registered in
  `scripts/frontend_domain_map.json` with its qualification evidence (L1 no
  reverse dependency / L2 no domain semantics / L3 no domain-owned state).
  `api-base` is deliberately not registered yet (it calls `status-bar`, which
  conflicts with L1) - B4 decides the trade-off. New rule **F5** keeps this
  mechanical: a whitelisted file must be registered, a registered leaf service may
  reach `utils/` and `shared/` only (so it can never become a hub or close a
  cycle), and every registration needs a date plus evidence - the whitelist cannot
  grow silently.
- **v1.8.3 B0b — frontend entry converted to native ESM + pure helpers extracted**
  (structure-only, no behaviour change):
  - `frontend/index.html`: the app entry is now
    `<script type="module" src="app.js?v=20260915-b0b">` (module scripts are deferred
    by default, so load order is unchanged; the classic shared scripts and the inline
    `queue_preview` bridge stay as-is until B1/B5a).
  - `frontend/app.js` **5708 → 5386 lines**, top-level functions **145 → 126**.
  - new `frontend/modules/utils/`: `geometry.js` (5 functions, bbox / coordinate-space
    math), `csv.js` (8, CSV & Markdown formatting), `text.js` (5, text / role-label
    normalisation), `dom.js` (1, `escapeHtml`). All 19 bodies were moved verbatim
    (only the declaration line gained `export `); `app.js` keeps calling them through
    an explicit import block.
  - new unit tests: `tests/unit/geometry.test.js` (17 cases incl. the v1.8
    coordinate-space regression), `tests/unit/csv.test.js` (14 cases),
    `tests/unit/bootstrap.test.js` (7 static boot-order + extraction guards).
  - frontend ratchets lowered to the measured values (`frontend/app.js` 5386,
    `app_js_functions` 126); `app_js_module` phase flag flipped to `true`.

### Fixed
- **UI e2e determinism (FRONT-U1)** — two test-infrastructure fixes, no application code
  touched:
  1. new `scripts/e2e_static_server.py` (stdlib `ThreadingHTTPServer`, 256-deep accept
     backlog) replaces `python -m http.server` as the Playwright `webServer`. The stdlib
     default backlog is **5**, Playwright defaults to cores/2 workers (10 on this host) and
     each page loads ~12 files, so connections were refused and `app.js` *itself* failed to
     load in some pages — `#documentPage` still held the raw index.html placeholder, i.e.
     the app had never booted, which is why affected tests looked like "the click did
     nothing". Serial runs were always 14/14 while parallel runs failed 2-6 of 14 with a
     different set each time (the B0b baseline failed too, so this was pre-existing).
  2. new `frontend/tests/e2e/helpers/app-boot.js` (`gotoApp` / `waitForAppBoot`), used by
     every spec so no test can click before the boot sequence has finished. It waits for
     the last boot step's DOM side effect (`#documentPage .empty-skeleton`) — a test-only
     signal, no new global — and turns any future load failure into an explicit "boot never
     finished" error instead of a misleading assertion failure.
  Verified: three consecutive full runs at the default worker count — 14/14, 14/14, 14/14.
- `frontend/package-lock.json` now actually contains **jsdom 25.0.1**. It was
  declared in `frontend/package.json` but absent from the lock (no
  `packages["node_modules/jsdom"]` entry; the only "jsdom" strings in the lock
  were vitest's optional peer declaration), so any lock-driven install —
  `npm ci` on a fresh clone or in CI — could never produce it and
  `npm run test:unit` failed with `Cannot find dependency 'jsdom'`. CI was
  unaffected so far only because no workflow runs vitest yet.
- `scripts/lint_frontend.py` now enumerates with
  `git ls-files --cached --others --exclude-standard`, so a newly created module is
  linted *before* it is `git add`-ed. Previously F1/F3 silently skipped it.
- Baseline recalibration against `frontend/app.js` (mechanical scan, not grep):
  - preview-state **writes are 17, not 12** as the design stated (16 `current*`
    plus `previewPaginationInitialized`; the design missed `:2947`, `:2957` and
    `:1018`).
  - the cross-domain coupling surface is **219 call sites / 49 domain pairs**
    plus **29 cross-domain state reads**, versus the 11 / 9 hand-built table in
    the design. Evidence: `docs/R&D/PLAN/v1.8.3-frontend-split/cross-domain-edges.md`
    (local only), which also lists the F3-whitelist decision that blocks B1.
  - `convertToMarkdown` is a pure function (0 DOM references): the earlier
    "DOM-tainted, 3 hits" note came from a bare `document` grep matching
    `data.document.name`.

## [1.8.2] — 2026-09-15

### Changed
- **Backend architecture**: `backend/app/main.py` split from 2644 lines into a
  268-line assembly layer (app factory + middleware chain + startup hooks +
  pinned `include_router` table), 13 domain routers under
  `backend/app/routers/`, and shared singletons/state in
  `backend/app/core/runtime.py`. All 55 routes moved verbatim; a pre-split
  OpenAPI snapshot baseline locks the contract (zero-diff gate).
- Agent-ops: retire `.GLM` rules dir (generated copies); ZCode reads `AGENTS.md`
  + `docs/agent-ops/core/` directly; sandbox patch protocol archived
  (`docs/agent-ops/glm-sandbox-patch.md`); `.GLM/` added to `.gitignore`.
  Adds kernel spec `docs/agent-ops/core/routing.md` + Cursor rule `010-routing`.

### Added
- `DEVELOPMENT.md`: three hard rules (500-line budget, routes only in domain
  routers, leaf modules must not import `app.main`).
- `scripts/lint_routes.py` and `scripts/lint_file_size.py`
  (+ `scripts/file_size_allowlist.json`): route-architecture lint and the
  500-line ratchet gate.
- `.github/workflows/lint.yml`: runs both gates on push/PR touching
  `backend/**` or `scripts/**`.

## [1.8.1] — 2026-09-14

Tag: **v1.8.1.0**. Branch: `feature/v1.8.1` (base f2ad595 = v1.8.0 content).
Release gates: PROOF-001/002/003 all green (2026-09-13/14, Cloud Studio GPU) —
BACKFILL-001 numbers identical to v1.8.0 baseline; pure-scan zero-hallucination
form verified; OpenAPI snapshot + pipeline regression green.

### Added
- Proof Pack (customer-facing trust evidence, pure post-processing — pipeline untouched):
  `proof_render.py` burns three-state provenance boxes into the original PDF's content
  stream (green=verified / amber=corrected / red=review; color + line-style double
  encoding for color-blind readers; cell bboxes re-derived from the raster-px table bbox
  via uniform grid, parity-pinned against `table_backfill.derive_cell_bbox`);
  `proof_report.py` one-page self-contained HTML report (en/zh literal tables, inline CSS,
  zero JS) + full machine-readable JSON; `proof_pack.py` packager + thin
  `scripts/trial/proof_pack.py` CLI (exit 0 / 2 contract-missing / 3 render-failure).
- `text_mismatch` provenance value: funnel-stage-4 failures are labeled instead of
  staying `vision`, so a review list ("cells we recommend you check") is finally
  possible; `quality.table_backfill.mismatch_details` (cap 50 + `mismatch_details_truncated`).
- Task result (GET `/api/v1/tasks/{id}/result`) now carries `preprocessing` metadata
  (coordinate_space / angle_deg / use_doc_unwarping) merged from the envelope.

### Changed
- `backfill_tables` gains an optional `angle_deg`/`use_doc_unwarping` gate: pages whose
  table bboxes live in preprocessed raster space are skipped and counted in
  `pages_skipped_preprocessed` instead of being aligned against the original PDF text
  layer (which fabricated mismatches). Defaults keep v1.8 behavior — upright fixtures
  (BACKFILL-001) produce identical numbers.
- `APP_VERSION` default **1.8.1**.
- TRIAL runbook: new P1-6 proof pack manual checks, including the real result-export
  command (`/tasks/{id}/result` — the envelope endpoint has no `tables`) and the honest
  deskew-skip limitation note.

## [1.8.0] — 2026-09-10

Tag: **v1.8.0** (f2ad595). Branch: `feature/v1.8`.

### Added
- Page-level text-layer trust gatekeeper (`page_text_trust.py`): invisible-rendered character ratio (Tr3) + full-page image coverage, per-page verdict `text_layer`/`overlay`/`mixed`/`no_text`.
- Selective cell backfill (`table_backfill.py`, four-layer funnel): amount/code/date/symbol cells are char-verified or backfilled from the text layer; `cell_provenance` / `cell_ocr_text` parallel grids + `quality.table_backfill` summary. Kill switch `TABLE_TEXT_BACKFILL=off`.
- Unified `AnalyzeOptions` (`models/analyze_options.py`) for both analyze routes; `table_text_backfill: off|auto` request switch.
- OpenAPI contract snapshot test (cloud-only), page-type calibration CLI (`page_type_probe.py`).
- `normalize_for_compare` in `docuvision_core.utils.pdf_text_utils` (NFKC + whitespace strip + punctuation fold).

### Changed
- `file_type_detector` from "first 3 pages accumulate 30 chars" to per-page gatekeeper judgement (mixed PDFs handled naturally).
- `APP_VERSION` default **1.8.0**.

### Removed
- `apps/lite/` (Lite app retired), `supabase/` (trial PoC with `to anon` RLS hole), `.github/workflows/ci-lite.yml`.
- core retirement: `processing/` adaptive family / evaluator / stitch / processor / result_mapper, `extractors/`, `engines/`, `models/`, `export/`, `demo/`, and utils config family. `pyproject.toml` drops camelot-py/pdfplumber/pandas/Pillow/numpy/scipy.
- `backend/app/services/core_table_extractor.py` (zero callers).

### Fixed
- `GET/POST /kie/templates/{template_id}` template id whitelist (`[A-Za-z0-9_-]+` path validation).
- `.gitignore`: ignore `backend/debug/` and `frontend/test-results/`.
- `QualityLayer` 缺失 `table_backfill` 字段：`GET /api/v1/jobs/{id}/result` 的 `quality.table_backfill` 被 Pydantic (`extra=ignore`) 静默丢弃，BACKFILL-001 验收误判为未启用；补字段后可正常回传。

## [1.7.0] — 2026-09-07

Tag: **v1.7.0** (commit `a72ec1d`). Branch: `feature/v1.7`.
See [v1.7-roadmap.md](docs/architecture/v1.7-roadmap.md).

### Added
- Pro single-task result persistence: `analyze_jobs` on the existing `QueueStore` SQLite plus `OUTPUT_DIR/{task_id}/result.json`. Startup hydrates the in-memory `tasks` dict. In-flight jobs become `interrupted` (no auto GPU resume). FIFO `TASK_KEEP_LAST_N` (default 50) deletes the DB row and output directory together. Builder: `analyze_job_store.py`. Tests: `backend/tests/test_task_persistence.py`. Cloud gate **TASK-PERSIST-001**.

### Changed
- `APP_VERSION` default **1.7.0** (`/health` `api_version`). Tag `v1.7.0` was cut on 2026-09-07 (commit `a72ec1d`), not in this commit.

## [1.6.0] — 2026-09-06

See [RELEASE_1.6_NOTES.md](docs/release/RELEASE_1.6_NOTES.md) and [v1.6-roadmap.md](docs/architecture/v1.6-roadmap.md).

### Added
- Pro single-task artifact pack: `GET /api/v1/tasks/{id}/export/zip` (`include=tables,figures,json`) and sidebar **ZIP** button. Layout: `manifest.json` + `tables/` + `figures/` (`is_merged` under `figures/merged/`). Builder: `pack_export_service.py`. Tests: `backend/tests/test_pack_export_service.py`.
- Trial hardening: API-key middleware (`DOCUVISION_TRIAL_API_KEY`, HTTP `X-API-Key` / WS `?key=`), configurable CORS allowlist (`DOCUVISION_CORS_ORIGINS`), enforced `MAX_FILE_SIZE` (413) on all four upload endpoints, frontend key bridge (`shared/trial-key.js`). See [TRIAL_REMOTE_60MIN.md](docs/demo/TRIAL_REMOTE_60MIN.md) §3 P0-1.
- Figure crop export + integrity checks: `figure_service.py`, pipeline `figure_step`, `result.figures` / `envelope.figures` + `quality.figure_*`, routes `GET /tasks/{id}/figures[/{figure_id}]`, option `enable_figure_export`. Split-figure merge veto, caption binding (F3), crop-to-detection-box (no pad).
- Layout-first tables via PP-StructureV3; reading order from `block_order`; `LAYOUT_TYPES` expanded to 23 classes; multi-level table headers (F1/F2/F4). Per-page layout timeout with bad-page skip.
- Trial sample generator (`scripts/trial/generate_trial_samples.py`): multi-column techdoc with merged-cell symbol table, flowchart and architecture diagram PDFs into `test_data/testfiles/trial/`.
- Ground-truth diff: `app/services/trial/gt_diff.py` (CLI + HTML report), routes `POST /api/v1/trial/gt-diff/{task_id}` + `GET .../report`. §3 P1-4.
- Symbol survival benchmark (`scripts/trial/symbol_benchmark.py`, GPU): PP-OCR vs Qwen2.5-VL. §3 P1-5.
- Trial ops scripts: `trial_preflight.py` (readiness gate), `trial_reset.py` (data wipe between prospects); `.GLM/` assistant rules.

### Changed
- `APP_VERSION` default **1.6.0** (`/health` `api_version`).

### Fixed
- `MAX_FILE_SIZE` was configured but never enforced; now wired into `/ocr`, `/upload`, `/analyze`, `/documents:analyze`.
- pytest collection interrupted on `test_api_contract_smoke.py` / `test_api_pipeline.py`: those legacy manual scripts use top-level `from _sample_paths import ...` while package-mode collection (tests/__init__.py) only puts `backend/` on sys.path. `tests/conftest.py` now inserts the tests dir into sys.path; the scripts collect 0 items harmlessly and stay runnable via `python tests/test_api_pipeline.py`.
- Table CSV/Excel cells starting with `=`/`+`/`@` or non-numeric `-` are prefixed so Excel does not treat them as formulas.
- PaddleX #17446 empty-detection crash: drop predict kwargs that trigger it; uniquify figure crop ids.

## [1.5.0] — 2026-08-05

### Added
- Pro Queue persistence (Batch + HITL): single-file SQLite (`backend/data/docuvision.sqlite`), `queue_store.py`, `BatchService` / `HitlReviewQueue` `load_from_db` + `_persist`, HITL `edited_fields` / `resolved_at`. See [RELEASE_1.5_NOTES.md](docs/release/RELEASE_1.5_NOTES.md) and [MERGE_MAIN_v1.5_CLOUD_CHECKLIST.md](test_data/acceptance/MERGE_MAIN_v1.5_CLOUD_CHECKLIST.md).

### Fixed
- `resume_batch` finalizes when no pending tasks remain after restart demotion (avoids stuck `PROCESSING`).

### Changed
- `APP_VERSION` default **1.5.0**; `hitl_queue.enqueue` / `resolve` are async.

## [1.4.1] — 2026-07-31

### Added
- Lite `POST /api/v1/lite/extract/tables` now accepts `table_template` (`bank_statement` / `invoice_line_items`), forwarding it to `extract_tables_from_pdf`; results return in `mapped_table_rows` + `table_template`. Parity with `POST /extract/auto` (non-breaking, optional param). See [lite-api.md §7.4](docs/architecture/lite-api.md).

### Fixed
- `apps/lite/backend/tests/test_lite_health.py`: `LITE_RESULT_TOP_KEYS` constant drifted from `LiteResult` schema (missing `mapped_table_rows`, `table_template` added in v1.4.0); `test_lite_result_schema_keys` now passes. Test-only contract alignment.

## [1.4.0] — 2026-06-30

Table mapping productization, HITL editable review, PDF Tools nav tab, batch mapped-row Excel export, and backend hardening (webhook auth/SSRF, Phase1 form parity, dead-config cleanup). See [RELEASE_1.4_NOTES.md](docs/release/RELEASE_1.4_NOTES.md) and [MERGE_MAIN_v1.4_CLOUD_CHECKLIST.md](test_data/acceptance/MERGE_MAIN_v1.4_CLOUD_CHECKLIST.md).

### Added

- Pro **Table mapping** processing mode: `processingMode=table_mapping` + `table_template` (`bank_statement`, `invoice_line_items`) → `mapped_table_rows` UI tab.
- Document profile **eligibility** hint on upload (`Ready for table mapping` for `pdf_digital`).
- Pro **Reviews** tab: editable KIE fields, Save (`PATCH /tasks/{id}/kie-fields`), Approve/Reject; **`hitl_policy`** profiles (`full` / `lite` / `off`).
- Pro **PDF Tools** tab: merge, split, metadata (UI); API stubs remain for searchable / form-fill.
- Batch manifest set **`mapped_bank_statement_3`**; XLSX **MappedRows** sheet; script `run_batch_mapped_acceptance.ps1` (**MAPPED-BATCH-001**).
- `POST /api/v1/documents:analyze` (Phase1 Job endpoint) now accepts the full Form parameter set previously only on legacy `POST /api/v1/analyze`: `enable_layout`/`enable_table`/`enable_formula`/`enable_seal`/`enable_kie`, `language`, `ocr_engine`/`layout_engine`/`table_engine`, `table_allow_fullpage_fallback`, formula thresholds (`formula_disable_layout`/`formula_disable_preprocess`/`formula_two_stage_threshold_retry`/`formula_primary_layout_threshold`/`formula_fallback_layout_threshold`/`formula_layout_threshold`/`pipeline_formula_batch_size`), `table_template`, `enable_hitl`. Defaults mirror legacy; `document_type=invoice/receipt/id_card` auto-enables KIE. Non-breaking (all new params optional with legacy-matching defaults).
- Contract tests: `test_table_template_analyze.py`, `test_hitl_policy.py`, `test_task_kie_fields_patch.py`, `test_pdf_tools_service.py`, `test_phase1_analyze_form.py`, `test_webhook_service.py`; core `test_table_column_mapping.py`, `test_table_result_mapper.py`.
- `accelerate` dependency for KIE `device_map=auto`; multi-cloud KIE model path discovery; `GET /api/v1/health` for AI Studio `api_serving`.

### Changed

- `APP_VERSION` default **1.4.0**; Phase A CI extended with v1.4 contract files.
- Table mapping routes born-digital PDF via `enable_layout=false` + docuvision-core TableProcessor (no KIE / no HITL enqueue on this path).
- `batch_export_service._task_kie_fields`: removed dead `quality` branch (`if isinstance(quality, dict): pass` had no effect).
- Debug artifact download endpoint (`GET /api/v1/jobs/{job_id}/debug/{filename}`): replaced `os.path.abspath(...).startswith(...)` with `Path.is_relative_to` to block sibling-directory traversal (e.g. `./debug2/...`).

### Security

- Webhook registration hardened (breaking). Two-layer gating:
  - `DOCUVISION_WEBHOOK_ENABLED` (default `false`): when disabled, `GET/POST /api/v1/webhooks` return `404` and `dispatch_event_async` returns `[]` (no outbound POST even for previously registered subscriptions).
  - `DOCUVISION_WEBHOOK_ADMIN_TOKEN`: when enabled, `GET/POST /api/v1/webhooks` require `X-DocuVision-Admin-Token` header to match. Fail-closed: empty configured token rejects registration with `401` (no open registration when enabled without a token).
- SSRF guard on webhook registration: URLs whose host resolves to private/loopback ranges (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.0.0/16`, `192.168.0.0/16`, `172.16.0.0/12`, `::1`, `fc00::/7`, `fe80::/10`) are rejected with `400`. Does not defend against DNS rebinding (v1.5+ roadmap).

### Removed

- `enable_ocr` per-block OCR dead config removed from `ProcessingOptions`, `/api/v1/analyze` Form, frontend payload, and tests. Standalone `/api/v1/ocr` endpoint and `OCRService` are unchanged.
- `chart_step` and `enable_chart` removed from orchestrator pipeline and Pro UI. `ChartService` deleted (no remaining callers).
- `financial_report` document type removed from KIE registry, orchestrator allow-list, frontend `KIE_DOC_TYPES`, and docs. API callers passing `document_type=financial_report` now hit `unsupported_document_type` (breaking).
- `table_areas` ROI removed across Pro/Lite/core: orchestrator, `table_service`, `core_table_extractor`, Lite `/extract/auto` Form field, Lite `table_pipeline`, core `TableProcessor`/`CamelotExtractor` params, and dead methods `extract_camelot_lattice`/`extract_camelot_stream`. Lite `/extract/auto` no longer accepts `table_areas` (breaking API change).
- `POST /api/v1/pdf-tools/searchable` now returns `501 Not Implemented`. The previous `make_searchable_pdf` was a placeholder that inserted the supplied text into a fixed rectangle (not a real OCR text layer) and has been deleted. Searchable PDF remains on the v1.5+ roadmap (breaking).

### Fixed

- PDF Tools split page list coercion and file-selection hints.
- Pro tab typography; Quality panel gated on KIE-enabled runs.
- Queue reprocess prefers selected completed item; API probe fallback to `/engines` on AI Studio.

## [1.3.1] — 2026-06-23

Maintenance release: remove unused Lite/Pro UI scope, add Lite server-side PDF preview. See [RELEASE_1.3.1_NOTES.md](docs/release/RELEASE_1.3.1_NOTES.md) and [MERGE_MAIN_v1.3.1_CLOUD_CHECKLIST.md](test_data/acceptance/MERGE_MAIN_v1.3.1_CLOUD_CHECKLIST.md).

### Added

- Lite **server-side preview** API (`POST /preview`, `GET .../page-image/{n}`) with PyMuPDF rasterization.
- Lite contract tests `test_lite_preview.py`; Playwright **LITE-PREVIEW-01** (`npm run test:e2e:lite`).

### Removed

- Pro **Auto-detect** UI and analyze classify shortcut.
- Lite **Batch API/UI** (`/api/v1/lite/batch`).
- Lite **Table ROI** UI; client-side **pdf.js** in Lite frontend.

### Changed

- `APP_VERSION` default **1.3.1**; Pro E2E mock routes extended for queue/options regression.
- Cloud merge gate v1.3.1 replaces **LITE-BATCH-001** with **LITE-PREVIEW-001**.

## [1.3.0] — 2026-06-17

Roadmap **P0** (PDF core routing + IDP validation + Lite batch). See [RELEASE_1.3.0_NOTES.md](docs/release/RELEASE_1.3.0_NOTES.md) and [MERGE_MAIN_v1.3.0_CLOUD_CHECKLIST.md](test_data/acceptance/MERGE_MAIN_v1.3.0_CLOUD_CHECKLIST.md).

### Added

- Pro **pdf_digital** → `docuvision-core` TableProcessor; **table stitch** MVP; PyMuPDF `find_tables` fallback.
- **KIE field validation** (`kie_validation`); batch CSV validation columns; custom templates API.
- Lite **Batch API** (`/api/v1/lite/batch`) with CSV/XLSX export.
- Pro MVP APIs: classify, document profile, HITL, webhooks, PDF tools.
- Cloud checklist [MERGE_MAIN_v1.3.0_CLOUD_CHECKLIST.md](test_data/acceptance/MERGE_MAIN_v1.3.0_CLOUD_CHECKLIST.md).

### Changed

- `APP_VERSION` default `1.3.0`; Pro `requirements.txt` adds `docuvision-core[lite]`, `pdfplumber`, `pymupdf`.

## [1.2.1] — 2026-06-17

Maintenance patch (deferred from v1.2.0). See [RELEASE_1.2.1_NOTES.md](docs/release/RELEASE_1.2.1_NOTES.md).

### Added

- Batch **Excel** export: `GET /batch/{id}/export.xlsx` + UI **Download Excel**.
- Playwright E2E P0 (UI-S + UI-Q); Shared UI Shell PR2 (`shared/components.css`, `pro-only.css`).

### Changed

- [KNOWN_LIMITATIONS.md](docs/release/KNOWN_LIMITATIONS.md): Batch Excel delivered; Playwright P0 spec added.

## [1.2.0] — 2026-06-12

Pro **multipage PDF KIE** (`kie_pages`) and **Batch Processing** productization (API export + UI tab). Cloud merge gate passed; see [RELEASE_1.2_NOTES.md](docs/release/RELEASE_1.2_NOTES.md) and [KIE_TEST_RUN_TRACKER.md](docs/architecture/KIE_TEST_RUN_TRACKER.md).

### Added

- **Multipage PDF KIE**: `kie_pages` on analyze / jobs (`1`, `1-3`, `all`; max 5 pages). Per-page VL + document-level field merge; `kie_fields_by_page` + `quality.kie_pages_*`.
- **Batch productization**: batch jobs use full document orchestrator (KIE + envelope); `GET /batch/{id}/export.csv` (kie/summary/failures) and `export.json`; Pro UI Batch tab wired.
- Test fixtures script `test_data/scripts/build_multipage_kie_fixtures.py`; batch manifest `test_data/testfiles/batch/manifest.json`; acceptance `multipage_kie.md`, `batch_kie.md`.
- Merge gate checklist `test_data/acceptance/MERGE_MAIN_v1.2_CLOUD_CHECKLIST.md` (Cloud Studio zsh/bash).

### Changed

- `APP_VERSION` default `1.2.0`; batch KIE concurrency defaults to 1 (`BATCH_MAX_CONCURRENT_KIE`).
- Batch `resume` re-schedules pending tasks when `process_func` is provided.

### Fixed

- Batch KIE acceptance script: merge manifest set-level `document_type` into `options` before `POST /batch` (fixes `skipped_doc_type` / 0/6 `kie_production_hit`).
- Batch manifest: duplicate `document_type` inside each set `options` for API clarity.
- Acceptance script: print `export BATCH_ID=...`, validate CSV `kie_production_hit`, exit non-zero on BATCH-002 failure.
- `pdf_page_count`: return `0` when PDF cannot be opened so `resolve_document_page_count` can fall back to `view.pages` / layout (fixes Phase A `test_document_page_count_from_view_pages`).
- Pro UI: queue processes selected item only (no auto-run of other pending); multipage preview page count; batch JSON download as file.

## [1.1.0] — 2026-06-04

Pro **KIE query fields** (extend-only runtime schema). Cloud Phase F accepted; see [RELEASE_1.1_NOTES.md](docs/release/RELEASE_1.1_NOTES.md) and [KIE_TEST_RUN_TRACKER.md](docs/architecture/KIE_TEST_RUN_TRACKER.md).

### Added

- **Pro KIE query fields** (`kie_query_fields`): extend built-in YAML schema at runtime (Azure Query Fields aligned, max 20 fields). API: `POST /api/v1/analyze`, `POST /api/v1/documents:analyze`, batch `options`. See [kie-custom-fields.md](docs/architecture/kie-custom-fields.md).
- Pro UI: Analysis Options → Advanced → Additional KIE fields (comma-separated or JSON).
- `quality.kie_query_fields_requested` / `kie_query_fields_filled`.

### Changed

- `KieManager` / `QwenDocumentKIEService` accept merged schema for VL prompts.
- `APP_VERSION` default `1.1.0`.

## [1.0.1] — 2026-06-02

Maintenance release: **DocuVision Lite** on `main`, dead-code cleanup, CI/docs alignment. Pro KIE scope unchanged from 1.0.

### Added

- **DocuVision Lite** (CPU): [`apps/lite/`](apps/lite/), [`packages/docuvision-core/`](packages/docuvision-core/), [`docs/architecture/lite-api.md`](docs/architecture/lite-api.md).
- Lite: digital PDF tables (Camelot / pdfplumber), Document Profile, scan/image Text OCR (EasyOCR / Tesseract), JSON / CSV / Markdown / Word export.
- Shared UI shell [`frontend/shared/`](frontend/shared/); GitHub Actions **CI Lite**.
- Pro: `install_pro_gpu.sh`, `gpu_lib_path`, live API tests skip when `:8000` is down.

### Fixed

- Lite EasyOCR Reader process cache and multi-page reuse.
- Lite Analysis Options: hide Tables for raster documents.
- Phase A CI: lazy-import `requests` in `conftest.py`.

### Removed

- Dead code: `page_processor`, `base_processor`, broken `file_utils`, `paddleocr_model_preloader`, core `paddleocr_engine`, `generate_kie_card_samples.py`, `test-canvas-display.html`.

### Pro vs Lite (summary)

| Area | Pro (`:8000`) | Lite (`:8001`) |
|------|---------------|----------------|
| Engines | PP-StructureV3 + Qwen KIE | pdfplumber / Camelot + EasyOCR / Tesseract |
| KIE | 5 fixed document types | None |
| GPU | Recommended | CPU |
| Tables | Layout + complex PDF | Born-digital PDF; raster tables frozen by default |
| Batch | Backend API | Not available |

See [Known limitations](docs/release/KNOWN_LIMITATIONS.md) and [RELEASE_1.0.1_NOTES.md](docs/release/RELEASE_1.0.1_NOTES.md).

## [1.0.0] — 2026-05-21

First self-hosted release: Azure Layout–style analysis (PP-StructureV3) plus optional Qwen2.5-VL KIE for five fixed document types.

### Added

- FastAPI pipeline: layout, table, optional formula/seal, envelope (`raw` / `fused` / `view` / `quality`).
- **Qwen KIE** via `QwenDocumentKIEService` + `kie_configs/*.yaml` for `invoice`, `receipt`, `id_card`, `passport`, `bank_card`.
- KIE acceptance rules **KIE-ACCEPT-001/002/003** and `quality.kie_*` / `kie_id_card_precision_*` metrics.
- Synthetic Chinese ID card samples `id_card_sample_02~04.jpg` with layout self-check scripts under `test_data/scripts/`.
- GitHub Actions workflow **KIE Phase A** (CPU contract tests, no Paddle / no Qwen weights).
- Root **MIT License**; release notes and [Known limitations](docs/release/KNOWN_LIMITATIONS.md).

### Fixed

- PDF invoice KIE: rasterize page 1 instead of passing `.pdf` to PIL (`e7dc4ab`).
- Phase A CI: remove eager Paddle imports from `app/services/__init__.py`; slim CI dependencies.

### Changed

- Strengthened `id_card.yaml` prompt and **KIE-ACCEPT-003** (18-digit `id_number` + `name` for Chinese ID regression).
- Cloud validation docs, Tracker, and architecture doc **Release 1.0** / **v1.1 custom fields** roadmap (v1.12).

### Verified (Cloud Studio GPU, see [KIE_TEST_RUN_TRACKER.md](docs/architecture/KIE_TEST_RUN_TRACKER.md))

- **Phase C** (invoices): 3/3 — 001 + 002.
- **Phase D** (`images/kie/`): 6/6 — 001 + 002; id_card **02~04** — 003.
- **Phase E** (receipt): 1/1 — 001 + 002.
- **Phase A** (GitHub Actions): contract pytest green on `main`.

### Known limitations (1.0)

See [docs/release/KNOWN_LIMITATIONS.md](docs/release/KNOWN_LIMITATIONS.md). Summary:

- `id_card_sample_01.jpg` is a legacy non–Chinese-ID layout; **003 may fail** while 002 still passes.
- No user-defined KIE schema, Batch UI productization, multi-page PDF KIE, or field bbox overlay.
- Full `pytest tests/` green not required; live `:8000` integration tests remain manual.

### Out of scope for 1.0

- Custom fields MVP (planned v1.1).
- `PP-DocTranslation`, PaddleOCR-VL long-document QA.

---

## Pre-1.0 history (high level)

| Period | Highlights |
|--------|------------|
| Phase 1–2 | PP-StructureV3 layout, envelope layers, formula/seal, table layout-first. |
| KIE migration | Qwen2.5-VL replaces PaddleNLP UIE; `kie_step` + `view.fields`. |
| 2026-05-20 | Cloud 7-sample KIE baseline; PDF KIE fix (`e7dc4ab`). |
| 2026-05-21 | id_card samples 02–04, ACCEPT-003, Phase A CI, Release 1.0 prep (`2c9c58b`). |

[Unreleased]: https://github.com/livezingy/DocuVision/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/livezingy/DocuVision/releases/tag/v1.1.0
[1.0.1]: https://github.com/livezingy/DocuVision/releases/tag/v1.0.1
[1.0.0]: https://github.com/livezingy/DocuVision/releases/tag/v1.0.0
