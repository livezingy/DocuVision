# scripts/cloud/ — 云测轮次一键金样例（golden sample）

> 出处：P-034 云测第 4 轮实证（2026-10-27，`feat/p034-text-first-coi`，tampa on/off 双向
> + 通道自证全链通过；venv 激活 / 基线包含核验 / 产物打包改进经同一轮云端实操验证）。
> 后续 GPU/Cloud 验证轮次**复用本脚本，只改环境变量，不改流程**；
> 流程级变更须同批更新本 README 并在 CHANGELOG 登记。

## 工具

| 文件 | 用途 |
|---|---|
| `cloud_round_test.sh` | 一键云测：venv 激活 → 版本核验 → 契约单测 → ON 跑夹具（通道自证）→ OFF ×3（分母稳定性）→ 自动判定 → **产物打包 tar.gz**（与本脚本同目录） |
| `t1_render_downstream_test.sh` | R-002 T1/T1b 一键：venv/版本核验 → 双引擎渲染对比集 →（`MODE=t1b`）T1b GPU 双集 diff（pack v1.2 过闸面）/（`MODE=full`）四闸 pdfium 双侧 /（`MODE=preflight`）fitz 基线 → 判定 → verdict 草稿 + 产物打包 |
| `t1_render_compare.py` | T1 附件脚本：PyMuPDF vs pypdfium2 同 scale 渲染，产出 `fitz/*.png` / `pdfium/*.png` / `t1_report.jsonl` |
| `t1b_downstream_diff.py` | T1b/T1d 附件脚本（pack v1.4 落位）：双渲染集逐页喂 `PPStructureEngine._analyze_image` 直入口；v1.4 判据 = 检出面零容忍（块数 ∧ type 序列）→ 序号一一配对 → bbox 坐标差直判（\|Δcx\|≤1.0%W ∧ \|Δcy\|≤2.5%H ∧ \|Δw\|≤5% ∧ \|Δh\|≤5%，归一化页尺寸，`coord_blocks` 全量留痕）；exit 0=PASS / 3=DRIFT / 4=UNRUN |
| `t1c_render_alignment.py` | T1c 附件脚本（pack v1.3 §7）：pdfium 渲染参数矩阵实验（P1 default / P2 annots+forms / P3 P2+no-smoothing，预写死禁增组），自动判定判据 A（P* 相对 P1 像素差降幅 ≥50% → 定对齐参数）/ B（无组达标 → 引擎重评回 Ying） |
| `t1c_visual_overlay.py` | T1c 附件脚本（pack v1.3 §7 + 本仓 local-compat-patch 2 处）：4 页预写死双引擎块框叠加图，人工二值判读；解释性证据，不改判定 |
| `t1c-verdict-template.md` | T1c verdict 回填模板（pack v1.3 §7） |
| `t1d-verdict-template.md` | T1d verdict 回填模板（pack v1.4 §8 判据面修订复测；全自动判据，无肉眼环节） |
| `r005_cloud_verify.sh` | R-005 / P-046 v2 Cloud 侧一键取证：版本核验 → 生产 pin 复核（P0-5/P0-6）→ V4 尺度 →（M1 落地后）V1/V3 schema diff + 50+ 页性能 → V6/V10/V11/G5 证据 → 判定 → verdict 草稿 + **回传数据清单** + tar 打包。自包含 Python 探针，纯 ASCII，`--self-test` 8/8 |
| `p046_textlayer_verify.sh` | P-046 文本层/端点云测一键（批次④，`feat/r005-render-swap` 起）：契约单测（含 `_page_words` 3pt 链回归）→ G3-ocr 侧（pypdfium2 渲染自证 + `_call_ocr`）→ A7 UserUnit=2 自洽闸（fitz 漂移登记）→ B1 引文归属往返 → B2/B3/B5 语料单遍（校准分布 / 判定稳定性 / coverage GAP 暴露）→ B4b 表格 bbox 几何 → C2 API 冒烟（`REAL_APP=1` 加真实 uvicorn 拉起）→ 判定 → verdict 草稿 + 回传清单 + tar。自包含探针，纯 ASCII，`--self-test` 7/7 |
| `r004_n8n_rebuild.sh` | R-004 n8n 容器一键重建（Cloud Studio）：删卷/保卷（`DEL_VOLUME=0` 幂等恢复）双模式，内置加密密钥幂等固化（/root/.n8n_enc_key）、平台代理域名 URL、/files/watch 文件白名单、5678 端口哨兵（python3 → 15678 桥接）、四验（healthz ×2 / pin 版本 / 域名透传）；删卷前自动快照至 `BACKUP_DIR`（不进 git）。真源 = `runs/R-004/attachments/2026-11-16-n8n-local/handoff-flowb-closure-2026-11-20-v3.md` §3 |
| `cloud_r003_r004_verify.sh` | R-003 (P-042) + R-004 (P-043) 云侧一键取证：版本核验 → 契约单测面（R-004 webhook 对账/文档==55/OpenAPI + R-003 batch export/同源同值 + E1 pin + docs 对账）→（`RUN_E2E=1`）R-004 AC1 闭环观察（GPU 后端 + n8n `database.sqlite` 的 `execution_entity` trigger success 计数 + watch CSV 落盘，只读）→（`RUN_SHEETS=1`）R-003 Sheets 真连接幂等（Google SA 凭据；探针走被测服务 `export_batch_to_sheets` 同 batch 两跑，断言 rows 相等 + `replaced_tasks>=1`，独立 worksheet 不碰 sheet1）→ 判定 → verdict 草稿 + 回传清单 + tar 打包。自包含 Python 探针，纯 ASCII，`--self-test` 8/8（出处 = `runs/R-004/attachments/2026-11-16-n8n-local/handoff-cloud-verify-2026-11-17.md`） |
| `p4_evidence_verify.sh` | P-KIE-P4 (W1/W2/W3) 云侧一键取证（2026-12-25，真源 = `runs/kie-presentation/pack-p4-wiring-v1.md` @ `11f47738` + trace §5 命令清单，鉴权按 `trial_auth.py` 修正为 `X-API-Key`）：版本核验（默认钉 `EXPECTED_HEAD=f0f882b` 祖先模式）→ P4 契约单测（endpoints/proofpack CLI/sheets rows/route faces，mock 无 GPU）→（`RUN_PROOFPACK=1`）W2 真链：analyze 图片样本 → `GET /tasks/{id}/proofpack` → zip 五条目/manifest `input_kind:image`/report 三键/负向 404 断言 →（`RUN_SHEETS=1`，需 `GOOGLE_CRED`+`GOOGLE_SHEET_ID`）W3 真链：`table_template` 映射样本 → `sheets-push` 幂等两跑（`appended>0`/`replaced_tasks 0→≥1`/行数守恒 + `cred_leak` 布尔核验）→（`RUN_SHEETS_409=1`）无凭据后端 409 腿 →（`MAKE_PERTURBED=1`）合成 perturbed 收据 PNG（UI-EN-04 手工夹具，synthetic 标注）→ 判定 → verdict 草稿 + 回传清单 + tar 打包。UI trial 截图面不可自动化，始终生成 `p4_ui_manual_checklist.md` 手工清单。自包含 Python 探针，纯 ASCII，`--self-test` 8/8 |
| `scenario_suite_verify.sh` | **统一多场景总控（T2，2027-01-01 P-063 框架首轮；2027-01-02 v4.2 §7.4 P1 扩展）**：读 `scenario_specs/p063.json` 场景表 → 逐场景串行 `stop_server → start_server(env -u/env_set) → wait_up → auth_preflight → run → collect → judge → stop_server`，fail-fast **仅对 FAIL 停场**（`SUITE_FAIL_FAST=0` 可选：记录 FAIL 后继续下一场景；BLOCKED 记录 NOT-OBTAINED 后继续）、不重试不回改判据；每夹具按 spec `runs` 重复 `fixture<j>_run<r>`；**鉴权预检**（`/api/v1/engines` 401/403 → `AUTH-DENIED` exit 8）、**提交/取件落盘校验**（非 200 不落正件，错误体留 `.tmp` + 状态码）；超时 `TASK_TIMEOUT`(1800s 轮询) / `SCENARIO_TIMEOUT`(900s 场景硬预算，轮询钳制 + pytest/node 受 `timeout`)。**临时 key 默认**（v4.2 §3.4 O3；冒烟 S7：网关转发回环端口 ⇒ key 是唯一守卫）：`API_KEY`/`DOCUVISION_TRIAL_API_KEY` 为空则 `openssl rand -hex 24` 每轮生成，经 **env 注入**服务进程与 UI 腿（不走 argv），不落盘、随进程消亡；summary 只记 `api_key_set=ephemeral|provided|none`（永不记值）。**计划阶段预估横幅**（`cloud_estimate.py` → `estimate.json` + 一行 `ESTIMATE: ~N min | set the platform auto-shutdown timer >= M min`）；逐场景 `elapsed_seconds:<name>=<n>` 入 summary 供下轮历史 P90。judge 循环后、tar 前跑 `cloud_triage.py`（`SUITE_TRIAGE=0` 关）。EXIT trap **最后**写 `SUITE_DONE`（`run_id/exit/ts/tarball/api_key`；缺 = 轮次被截断）。UI 腿 base-url 自动带 `/frontend/index.html`，node 输出 `tee` 到 `ui_stdout.txt`（WAIT_NOTE 留证）。`summary.txt` 按计划顺序列出**每个**场景判定（disabled=`SKIPPED-T0`、未跑到=`NOT-RUN (...)`、中断=`ABORTED (rc=N)`）；manifest.json（逐文件 sha256/size，**含 summary.txt 与 triage**）+ tar.gz 在场景循环之后仍写出；可选 `COS_UPLOAD=1` → `cos_put_verify.py` 上传 tarball + 最多 `COS_MAX_SCREENSHOTS`(3) 张 png 到 `COS_PREFIX/`（`upload_verify.json` + 旧式 `cos_upload.txt`；`B-NOT-OBTAINED`/`upload-failed` 如实记录）；**不关机**。钉版 = scope_guard 模式（见下 §钉版口径扩展），基线已于 2027-01-02 重锚 `0b2f3e6` -> `2f1ed9e`（proof_report 字面量表拆分入基线，守卫面对 2f1ed9e 干净）。`--self-test` 9/9（scope_guard 五例 + spec 解析 + 临时 key 形状 + 四模板 `est_seconds`/`_guide` + 嵌套 DRY 校验 plan LF-only、summary 判定行、`SUITE_DONE`、`estimate.json` 与横幅） |
| `scenario_judge.py` | 判定器（⑨ 机械层）：读 spec + 场景结果目录 → 冻结判据逐条出 `PASS/FAIL/NOT-OBTAINED`，场景聚合 `PASS/FAIL/BLOCKED/SKIPPED-T0`；归一化剔除集 + sha256 复算（report 锚 `e7bb861a7c64e53b` 由 spec `normalization` 定义）；缺件**与不可读件**（截断 JSON、非 zip 的 proofpack、缺 report.json）一律 `NOT-OBTAINED` 不补造、不抛栈；UI readings 的 `BLOCKED`/`AUTH-DENIED` 记 `NOT-OBTAINED`。`--self-test` 27/27（合成夹具，不碰网络/GPU/仓内夹具；自检拆至 `scenario_judge_selftest.py` 以守 500 行预算；2027-01-01 `requires_key` 扩展后 23→27） |
| `cloud_fetch_verify.py` | 本机双路取数（⑧A/⑧B）+ 双源对账：A 路 `requests` + `X-API-Key` 头取 `/api/v1/health|engines|tasks/{id}/result|proofpack`（**禁 `?key=`**；401/403 → `AUTH-DENIED`(8)，404/5xx → `FAIL`，传输错误 → `BLOCKED`）；B 路 COS **按套件真实产物=单个 tarball** 支持 bundle（`--cos-bundle-key` SDK 单对象 / `--cos-url` 的 `.tar.gz` 条目 / `--cos-archive`/`--cos-dir` 的 tarball 或按 manifest 命名的目录），亦支持逐名对象（自动建父目录）；`qcloud_cos` SDK import 后校验 `__file__` 落在 `sys.prefix`（`commonpath`）内，外借包不可用；传输/凭据/权限错误降级 `NOT-OBTAINED`（不记 FAIL），**空获取不报 PASS**；对账只认 B 路得件（A 路是独立活样本），逐 manifest 条目 sha256/size，拒绝 `..`/绝对路径条目。优先级 `FAIL > AUTH-DENIED > BLOCKED > PASS`（401 不被缺 COS 掩盖）。**指针优先（2027-01-02 P1，v4.2 §7.1/§10-B）**：`--pointer-only` 把 B 路与对账收窄到指针集（manifest/summary/plan/readings/env.set/triage/upload_verify/shutdown/estimate/SUITE_DONE/ui 读数/pytest rc/标记 + ≤3 张 png，`ui_*.png` 优先），默认取回 <1MB，整包按需不加旗标；`--api-base` 在给了 `--cos-archive`/`--cos-dir` 时可省（A 路记 `SKIPPED-T0`）；`--tarball-sha256 <hex>` 钉 tarball 的生产侧 sha256（不符 → `B-tarball-sha256` FAIL，先于解包），tarball sha256/size 总是记入 notes。`--self-test` 27/27（loopback mock，断言服务端实收路径无 `?`；2027-01-02 +10：指针集/png 上限/整包基线不变/tarball 钉） |
| `cloud_ui_verify.mjs` | T4 UI 真链（P-063 G5，参数化晋升自 `TEMP/p1/ui_g5_check.mjs`）：`--base-url/--api-key-env/--out-dir/--expect default-off`；key 经 `addInitScript` 写 localStorage（对齐 `frontend/shared/trial-key.js`），禁 `?key=`、key 不落日志；冻结断言 = **结果真渲染（`resultsRendered` 前置断言）** + verification chip/分区/字样全 0 + Console 0 error + **应用自身请求**（同源 ∪ `/api/v1/*`）0 failed + **全部 `/api/v1/*` 200 ∧ 必要调用集 ⊇ {health, document/profile, analyze, tasks/*/result}**（计数记 observation；2027-01-02 Ying 裁判据校准，出处 spec G5 provenance / 冒烟 5.1-6c——原「恰好 7 个」是一次性计数）；`fonts.googleapis.com`/`fonts.gstatic.com` route+fulfill 空样式表作 harness 兜底并计 `third_party_route_fulfilled`（产品侧同日裁决 C：`frontend/index.html` 删 Google Fonts 链接改系统字体栈 ⇒ 该读数**期望 0**，非 0 = 第三方字体请求回流）；`waitForFunction(fn, null, {timeout: 240000})` 签名修复（原 options 被当 arg，实际 30s 超时，冒烟 5.1-6a）；读数增记 `browser_version`/`api_call_count`/`third_party_failed_requests`；判据纯函数 `evaluateG5()` 独立于浏览器 ⇒ `--self-test` 10/10（合成 readings：冒烟 9 调用形态、缺必要调用、401、第三方失败不计、跨源 `/api/v1/*` 计入、空页/零调用不空过、不可解析 URL fail-closed、console error）；判定 `PASS`/`FAIL`/`AUTH-DENIED`(任一 `/api/v1/*` 401/403)/`BLOCKED`(流程跑不起来)；退出码 0/1/8/7/2(config)；截图 + `ui_g5_readings.json`，异常落读数不裸栈。真跑需本机 Playwright（`frontend/node_modules`）+ 活后端；**base-url 须带 `/frontend/index.html`**（后端无根路由，`backend/app/main.py:123-125`） |
| `cloud_host_bootstrap.sh` | **云端 UI 腿一次性引导（2027-01-02，Ying 授权 chromium）**：`--check`（只报缺，0 ready / 1 missing）→ `--install`（`frontend/` 下 `npm ci` + `npx --no-install playwright install chromium`，全部用户态：`frontend/node_modules` + `~/.cache/ms-playwright`）→ `--probe [--base-url U --out P --api-key-env E]`（headless 启动；可选 GET + 截图）。**永不** `install-deps` / `--with-deps`（apt = 改系统配置 = 红线）：缺系统库即停并回报；CDN 慢可用 `PLAYWRIGHT_DOWNLOAD_HOST` 换源（操作者决定）。`--self-test` 5/5（参数互斥 / 假仓 `--check` / 无 playwright 探测 / `install()` 文本扫描禁 install-deps） |
| `cloud_estimate.py` | **时长预估（2027-01-02 P1，v4.2 §4.2）**：容器无关机原语（冒烟 S10）⇒ 操作者先在平台界面设自动关机时间，本件告诉设多少。来源 1 = spec 每场景 `est_seconds`（缺省按 kind：analyze = 启动 60s + 首跑冷 70s + 后续 25s/跑，仅计有 path 的夹具；ui = 180s；pytest = 120s 平值，收集数 0.5s/条因 S2 归 T0 暂缓）；来源 2 = 上轮 `summary.txt` 的 `elapsed_seconds:` 行取最近秩 P90；`est = max(spec, p90)`。余量 = tar 体积 2MB/min（`--tar-mb`，默认 3）+ 固定 10 分钟；输出 `estimate.json` + 横幅 `ESTIMATE: ~N min (scenarios Ss + upload Us) | set the platform auto-shutdown timer >= M min`（M = N+10 向上取整到 5）。套件计划阶段自动调用（`EST_HISTORY`/`EST_TAR_MB` 可覆盖）。`--self-test` 15/15 |
| `cloud_triage.py` | **失败现场抽取 + scope_guard 复核（2027-01-02 P1，v4.2 §3.1/§3.5）**：judge 后、tar 前由套件调用，`--dir` 也可独立跑在拉回的 bundle 上。段落（.json/.md 同序，scope_guard **最后**算）：verdicts（summary 判定行 + readings 非 PASS case）→ tracebacks（每个 `*.log` 的 Traceback 块：异常行、`raise_frame` = 最内层 backend 帧、入口帧、±15 行上下文）→ task_states（`fixture*_run*/task_status.json` 状态/进度/message + 正件在场）→ gpu（`nvidia-smi` 查询，`--no-probe` 跳过）→ fingerprint（python/platform/git HEAD/node/包版本，`importlib.metadata` 不 import）→ pin_diff（`git diff --stat <expected_head> -- backend packages`）→ scope_guard（CLEAN/DIRTY_DIFF/DIRTY_PORCELAIN/UNKNOWN）→ hints（规则线索：`NameError`/`name 'x' is not defined` → missing-import（W7 cv2 模式）、task-failed、criteria-fail、auth-denied、ui-wait-timeout、pytest-failed、scope-dirty）。**硬边界**：不读任何 `*KEY*/*TOKEN*/*SECRET*/*PASSWORD*` env（fingerprint 不碰 os.environ）、不改树（只写 `triage.json/.md`）、每行过 `redact()`（X-API-Key 头/字典形态、40–64 hex、AKID）。产物 = 线索非判定（判定留本机）。退出 0 写出 / 2 目录缺。`--self-test` 24/24（临时 git 仓合成 W7 run4 形态：cv2 NameError 从日志 Traceback **与** 任务 message 两处抽到；密钥不泄漏；DIRTY_DIFF/DIRTY_PORCELAIN/UNKNOWN；UI/pytest 证据） |
| `cos_put_verify.py` | **COS 上传 + 云侧 ETag-vs-MD5 校验（2027-01-02 P1，v4.2 §3.1/§7.2）**：云侧密钥仅 PutObject（冒烟 S8：download 失败、delete AccessDenied）⇒ 不回读，用 PutObject 响应自证：单段 PUT 的 ETag = 内容 MD5，与本地 MD5 比对。路径 1 = `qcloud_cos` SDK（复用 `cloud_fetch_verify.load_cos_sdk()` 的 sys.prefix 口径；凭据取 `COS_BUCKET/REGION/SECRET_ID/SECRET_KEY/TOKEN` env，缺则读 coscmd 自己的 `~/.cos.conf` 或 `--cos-conf` 的 `[common]`），SDK 报错（AccessDenied 等）如实记 failed **不**再走 coscmd；路径 2 = SDK 模块或凭据不可用时退 `coscmd upload`（status=`unverified-etag`，仅记 sha256/size）；都不可用或无 `--prefix` → `B-NOT-OBTAINED`。上传集 = 位置参数文件（key = `<prefix>/<basename>`）。产物 `upload_verify.json {status, via, files:[{file, cos_key, size, sha256_local, md5_local, etag, match, status}]}` + 旧式 `cos_upload.txt`（`status=ok|unverified-etag|upload-failed|B-NOT-OBTAINED` + 每文件 `object=` + `reason=`）。密钥不进任何产物/stdout（SDK logger 钳 WARNING）。退出 0 全部上传 / 1 任一失败或 ETag 不符 / 7 B-NOT-OBTAINED / 2 配置。`--self-test` 19/19（mock SDK 算真 MD5 + PATH 上 stub coscmd 记 argv；无网络；**与主机隔离**：自测期间 `HOME`/`USERPROFILE` 指向临时目录、含 `coscmd` 可执行文件的 PATH 目录按**文件**而非目录名剔除——操作者的 `~/.cos.conf` 与真实 coscmd 都读不到、调不到；2027-01-02 云端 R2 在已配置主机上 17/19 的教训） |
| `scenario_specs/_templates/` | **四模板（2027-01-02 P1，v4.2 §7.2/§6.2）**：`analyze.json` / `ui.json` / `pytest.json`（单场景，含 `est_seconds`）+ `suite.json`（完整 spec 骨架：pinned_head + scope_guard + normalization + 三 kind）；每个带 `_guide`（字段说明 + 判据 provenance 纪律 + 检查清单）。套件/判定器忽略未知键，模板可直接作 SPEC 跑（`suite.json` 已过嵌套 DRY）；套件 `--self-test` 守护：四件齐、可解析、enabled 场景必有 `est_seconds` |

## 用法

```bash
# 上传 scripts/cloud/ 到云端（或云端 git clone 后直接用），任意临时目录执行：
bash cloud_round_test.sh
REPO_DIR=/path/to/DocuVision bash cloud_round_test.sh   # 仓库非默认位置时
```

## 可配置参数（环境变量；默认值 = P-034 worked example）

| 变量 | 默认 | 说明 |
|---|---|---|
| `VENV_DIR` | `~/docuvision_env` | 云端虚拟环境；置空 = 跳过激活用系统 python；缺失 = 停 |
| `REPO_DIR` | 自动探测 | 仓库根（脚本目录逐级向上找 `backend/`，兜底常见安装位置） |
| `BRANCH` | 当前分支 | 拉取目标 |
| `EXPECTED_HEAD` | 空（仅告警） | **钉基线短 hash**；正式轮次必填 |
| `STRICT_HEAD` | `0` | `1` = 严格锁定 HEAD == EXPECTED_HEAD；默认「基线包含」模式（见下） |
| `PROMPT_CHECK` | `kie_configs/coi.yaml:v3.2` | `path:version` prompt 版本核验，空 = 跳过 |
| `FIXTURE` / `DOC_TYPE` | tampa / `coi` | 被测夹具与 doc-type |
| `FIELDS` / `BOILER` | 五字段 / 样板句特征 | 判定字段集与禁出值特征（逗号分隔） |
| `CHANNEL_GREP` | `KIE text-first` | 通道自证日志锚（ON ≥1 / OFF =0） |
| `UNIT_TESTS` | P-034 四文件 | 契约单测清单（旗标关）；空或 `RUN_UNIT=0` 跳过 |
| `PREFIX` | `round` | 产物文件名前缀 |

### 版本核验两模式

- **基线包含（默认）**：`EXPECTED_HEAD` 已合入当前 HEAD 即通过（`git merge-base --is-ancestor`）——
  允许分支前进到更新提交；**仅当前进提交不触被测面时读数仍可比**，判定时须核对 HEAD 与 EXPECTED_HEAD
  之间是否触及被测代码（P-034 第 4 轮实证：跑在 `dcf99a2`，被测 `c2b46e2` 已合入，且其间仅
  scripts/docs 改动、`backend/**` 逐字节一致 ⇒ 读数有效）。
- **严格锁定（`STRICT_HEAD=1`）**：HEAD 必须逐字等于 `EXPECTED_HEAD`；对被测面敏感的轮次用此模式。

## 产物契约（打包为 `<PREFIX>_artifacts_<HEAD>_<时间戳>.tar.gz`）

`run_on.log` / `run_off.log`（通道自证证据）· `<PREFIX>_on.json` / `<PREFIX>_off_{1,2,3}.json`
（result JSON）· `<PREFIX>_summary.txt`（判定读数，回传重点）。

## 判定口径（与 P-034 复核记录 P1 判据一致）

1. **键存在（never-omit）**：字段键缺失一律记退化/违约——不区分「值=空」与「键省略」。
2. **样板句禁出**：`BOILER` 特征在任一字段值出现即 FAIL。
3. **不退化 = 同轮 on/off 对照 + OFF ×3 取多数为分母**：OFF 自身漂移是移动靶，单跑 OFF 不作分母
   （P-034 第 3 轮教训：OFF 轮间 `PER STATUTE` ↔ `EACH OCCURRENCE` ↔ `''` 漂移）。
4. **通道自证先行**：ON 侧服务日志必须有通道锚行、OFF 侧必须为 0——**无通道自证的 on/off 结论无效**
   （P-034 第 2 轮教训：通道未证 ⇒ prompt 失效结论不成立）。

## 纪律（与本地规则红线一致）

- 本机无 GPU ⇒ **不宣称云端已验证**：只有本脚本产物（tar.gz 内七件齐）解包核验后，读数方可登记；
  产物须落 `docs/R&D/runs/<ID>/` 并同批更新 `docs/R&D/README.md` runs 索引
  （`python scripts/docs_refs_audit.py --check-rnd-index` 必须 0/0）。
- 判据不因读数难看而回改；缺口如实登记回设计复核，不硬凑通过（PENDING ③ 协议）。
- 版本不符 = 停，不得「顺手在新 HEAD 上跑」；基线包含模式下放行前必须核对前进提交不触被测面。

---

## R-002 T1 渲染下游验证（`t1_render_downstream_test.sh`）

> 真源：`runs/R-002/pack.md` §3/§6（`agent-bus@7c1ee869`）+ 附件 `t1_render_compare.py` / `t1-verdict-template.md`。
> 本脚本 = pack §6 命令清单的可执行形态；骨架沿用 `cloud_round_test.sh`（版本核验 / 通道自证 / 判定 / 产物打包）。

### 用法（云端 Linux，在 `scripts/cloud/` 下）

```bash
bash t1_render_downstream_test.sh                       # preflight：基线四闸 + 渲染对比（不构成过闸）
MODE=t1b bash t1_render_downstream_test.sh              # pack v1.2 过闸面：双渲染集 → T1b GPU diff（须 GPU 栈）
P027_CMD='<仪器命令>' MODE=t1b bash t1_render_downstream_test.sh   # 指认后顺带补 P-027
MODE=full bash t1_render_downstream_test.sh             # 四闸双侧（佐证形态；须已有渲染源切换面）
bash t1_render_downstream_test.sh --self-test           # 本机判定逻辑 mock 自测（9/9，不装依赖/不跑 GPU）
REPO_DIR=/path/to/DocuVision bash t1_render_downstream_test.sh
EXPECTED_HEAD=8fc9345 STRICT_HEAD=1 bash t1_render_downstream_test.sh   # 正式轮次钉版
```

> Cloud Studio 常以 **detached HEAD** 检出：脚本用 `git symbolic-ref` 判定，此时跳过 `fetch` / `ff-only`，只以当前检出 commit 做基线核验（产物记 `branch=detached`）。**不要设 `BRANCH=HEAD`**；若需同步远端分支，显式 `BRANCH=main`（仍不自动 merge，`AUTO_FF=1` 才快进）。
>
> 若云端检出的是**旧基线**（如 tag `v1.13.0 = e8d0ee2`，2026-10-26）而非契约基线 `8fc9345`（2026-11-08），版本核验会**正确拦截**（`8fc9345 未合入 e8d0ee2`）。先补全对象并检出基线再跑：
> `git fetch --unshallow origin main && git checkout --detach 8fc9345`。
> **禁止** `EXPECTED_HEAD=` 置空硬跑；确需在旧基线执行时，须按 pack §2 重跑 A1–A7 锚点并回报 Ying 裁决。

### 执行顺序（与 pack §6 逐条对应）

1. venv 激活（`VENV_DIR`，默认 `~/docuvision_env`）
2. 仓库定位 + 版本核验（`EXPECTED_HEAD` 默认 `8fc9345`，基线包含；`STRICT_HEAD=1` 严格锁定；detached HEAD 跳过 fetch/快进，默认 `AUTO_FF=0` 不自动改工作区）
3. 依赖 `pymupdf / pypdfium2 / pillow`（**临时对比用，不进 `requirements*.txt`**）
4. `t1_render_compare.py --pdf-dir test_data/testfiles/pdf` → 双渲染集 + `t1_report.jsonl`
5. 四闸 fitz 基线：`test_golden_baseline` / `test_table_alignment` / `test_table_backfill` / `test_formula_step_pdf_roi`（在 `backend/` 下以 `PYTHONPATH=.` 跑，等价于 pack §6 的仓根 `pytest backend/tests/...`）
6. `MODE=full` 时带 `RENDER_ENGINE_VAR=pdfium` 重跑四闸
7. 通道自证（pdfium 侧日志须命中 `ENGINE_PROOF_GREP`）+ 双侧读数 diff
8. `P027_CMD` 可选复跑三指标（**只比对禁重算**；未提供即如实标注未执行）
9. 判定 → 10. 生成 `t1_verdict_draft.md` → 11. 打包 `t1_artifacts_<HEAD>_<时间戳>.tar.gz`

### 参数（环境变量）

| 变量 | 默认 | 说明 |
|---|---|---|
| `VENV_DIR` | `~/docuvision_env` | 置空 = 用系统 python（此时自动 pip 需 `ALLOW_SYSTEM_PIP=1`） |
| `REPO_DIR` / `BRANCH` | 自动探测 / 当前分支 | `BRANCH` 仅作 fetch 目标；detached 时为空并跳过 fetch，脚本不自动切分支；与 `PACK_BRANCH` 不符只告警 |
| `EXPECTED_HEAD` / `STRICT_HEAD` | `8fc9345` / `0` | pack §2 写稿日锚；置空跳过钉版 |
| `AUTO_FF` | `0` | `1` = 显式允许 `git merge --ff-only origin/<BRANCH>`；需正常分支，detached 直接报错 |
| `MODE` | `preflight` | `t1b` = pack v1.2 过闸面（T1b GPU diff）；`full` = 四闸双侧（佐证形态） |
| `T1B_ARGS` | `--gpu` | `t1b` 模式传给 `t1b_downstream_diff.py` 的附加参数 |
| `RUN_GATES` | `0` | `t1b` 模式默认跳过四闸（佐证非过闸）；`1` = 强制跑逻辑层佐证 |
| `RENDER_ENGINE_VAR` / `RENDER_ENGINE_PDFIUM` | `DOCUVISION_PDF_RENDER_ENGINE` / `pdfium` | 仅 `full` 模式使用 |
| `ENGINE_PROOF_GREP` | `pypdfium2` | 通道自证锚（仅 `full`）；0 命中 = 无切换面，结论无效 |
| `READING_GREP` | `passed\|failed\|restamp\|sanity\|roi\|PASSED\|FAILED` | 双侧读数提取与 diff（耗时已归一） |
| `P027_CMD` | 空 | P-027 仪器命令，按 local instrument 惯例注入 |
| `RENDER_OUT` | `test_data/local/t1_renders` | 临时输出（gitignore）；`PACK_PNGS=1` 才把 PNG 入包 |
| `GATES` / `PREFIX` / `INSTALL_DEPS` | 四闸 / `t1` / `1` | 闸门清单、产物前缀、依赖安装开关 |

### 判定口径（pack v1.2 §3 T1b）

- **`MODE=t1b`（过闸面，pack v1.2 Ying 22:16 批「①A」）**：以 `t1b_downstream_diff.py` 的 exit code 直接裁决——`0=PASS`（全部页一致 → `PASS_GATE` 退出 0）/ `3=DRIFT` / `4=UNRUN`（→ `BLOCKED(7)` 退出 7）。判据预写死：块数一致 ∧ type 序列一致 ∧ 同 type 配对 IoU≥0.9 占比≥95%。
- **`MODE=full`（四闸佐证形态）**：四闸 rc 全 0 **且** 通道自证 ≥1 **且** 双侧读数无差异 → `PASS_GATE`；否则 `BLOCKED(7)`。注意 pack v1.2 注 2：四闸形态为**佐证非过闸证据**。
- **`MODE=preflight`**：仅产证据，`BLOCKED(7)`，永远不构成过闸。
- 任一模式漂移/缺证 → **停 + 回报 Ying，无自愈分支**；像素差本身**不是** fail 判据。
- 机检结论**不替代** Ying 回填 `runs/R-002/t1b-verdict.md` 与 agentD 审读的过闸令；过闸后 **AgentE 进 T2**（逐点对账），T3 全量替换在其后。

### 纪律与当前边界

- 本机无 GPU ⇒ 不宣称云端已验证；`--self-test` 只验判定逻辑（纯 bash，5 组 mock：`bash -n` + 5/5 passed）。
- 产物落 `scripts/cloud/`（与本脚本同目录）；运行后按 P-034 同口径落 `docs/R&D/runs/<ID>/` 并同批更新 `docs/R&D/README.md` 索引。
- **过闸路径（pack v1.2，Ying 22:16 批）**：`MODE=t1b` 是唯一过闸形态——双渲染集（`t1_render_compare.py`）→ `t1b_downstream_diff.py --gpu` 走 `PPStructureEngine._analyze_image`（`layout_engine_ppstructure.py:277`）图像直入口，判据预写死，exit 0/3/4 直接裁决；四闸（preflight/full）均为**佐证形态**，不构成过闸。`detached@8fc9345` 已由 agentD 追认（T1b = 验证非施工，T0 建分支留 AgentE 施工）。
- **版本核验不自动改工作区**：默认 `AUTO_FF=0`，以当前检出 commit 为实测版本，避免远端 `main` 前进后跑到已含替换的新 HEAD 上；此时 `git fetch` 失败只 WARN（本地新建分支远端无同名分支/离线仍可核验），仅 `AUTO_FF=1` 把 fetch 成功作为硬前置。detached HEAD 用 `git symbolic-ref` 判定——`git rev-parse --abbrev-ref HEAD` 会返回字面量 `HEAD`，导致 `fetch origin HEAD` 只更新 `FETCH_HEAD`、`merge origin/HEAD` 必失败（2026-11-12 云端首跑实证，已修）。

### bus 资产来源登记（引用制）

| bus 资产 @ sha | 落点 / 处置 |
|---|---|
| `runs/R-002/attachments/t1_render_compare.py` @ `agent-bus@7c1ee869` | `scripts/cloud/t1_render_compare.py`（原文 + provenance 注记）；`TEMP/bus/.../*.provenance.txt` 留证 |
| `runs/R-002/attachments/t1b_downstream_diff.py` @ `agent-bus@cb827680` | `scripts/cloud/t1b_downstream_diff.py`（原文 + provenance 注记，pack v1.2 §6 注 1 落位） |
| `runs/R-002/attachments/t1-verdict-template.md` @ `agent-bus@7c1ee869` | 结构内化进 `t1_render_downstream_test.sh`（preflight/full 草稿；v1.2 起由 t1b 模板承接） |
| `runs/R-002/attachments/t1b-verdict-template.md` @ `agent-bus@cb827680` | 结构内化进 `t1_render_downstream_test.sh` 的 `MODE=t1b` 草稿（逐页读数表 / stdout 汇总行 / 三态结论 / P-027 注记） |
| `runs/R-002/pack.md` v1.1 §3/§6 @ `agent-bus@7c1ee869`；v1.2 §2/§3/§6 @ `cb827680` | 本节 + 脚本注释（命令清单逐字对应；v1.2 = Ying 22:16 批「①A ②③照建议」） |

> 本仓尚未建 `bus-refs.md`；本节为等价的资产来源登记，后续建该文件时须同步补登。

---

## R-005 Cloud 侧一键取证（`r005_cloud_verify.sh`）

> 真源：`TEMP/bus/runs/R-005/pack.md` v1.0 §1/§8/§9 + `TEMP/bus/runs/R-005/review-01.md` v1.1 §3。
> 骨架沿用 `t1_render_downstream_test.sh`（版本核验 / 判定单一真源 / verdict 草稿 / tar 打包）；自包含 Python 探针，纯 ASCII。

### 用法（Cloud Studio GPU / Linux，在 `scripts/cloud/` 下）

```bash
bash r005_cloud_verify.sh                       # MODE=evidence：全量可自动项取证（默认）
MODE=m1 bash r005_cloud_verify.sh               # M1 直喂落地后追加 V1/V3 schema diff + 50+ 页性能
bash r005_cloud_verify.sh --self-test           # 本机判定逻辑 mock 自测（8/8，不装依赖/不跑 GPU）
REPO_DIR=/path/to/DocuVision bash r005_cloud_verify.sh
EXPECTED_HEAD=d26bfa0 STRICT_HEAD=1 bash r005_cloud_verify.sh   # 正式轮次钉版
```

### 覆盖的 Cloud 测试项

| 项 | 内容 | 归属 |
|---|---|---|
| 版本核验 | venv / HEAD（detached 安全，`AUTO_FF=0`）/ paddle 栈 + `pypdf==3.17.4` 生产 pin 漂移 | 自动 |
| 生产 pin 复核 | P0-5 hex Tr3（`literal-only=0/0` vs `hex-aware=23/19`）、P0-6 `PdfReadError` 层级；V9 加密/损坏/空文件 | 自动 |
| V4 | `fitz Matrix(2,2)` vs `pypdfium2 scale=2.0`；`PADDLE_PDX_PDF_RENDER_SCALE` 官方源码命中（paddlex 不可用**不计命中**） | 自动 |
| V1/V3 | `predict(pdf)` vs 现行 fitz 渲染喂图的字段 schema diff + 50+ 页内存/时延；入口指认留痕；样本不足 50 页时自动造合成件并标 `synthetic=true` | 仅 `MODE=m1` 且 M1 落地 |
| V6 | 预处理链 `file:line` 锚点 + 待裁清单 | 证据，Ying 裁 |
| V10 | GT 断层盘点（generator / bbox / 重建候选） | 证据，Ying 裁，**禁自行重跑 GT** |
| V11 / C0 | 存量规模 + fitz 残留复算（C0 判据范围问题如实登记） | 证据 |
| G5 | `check_e2e_allowlist.py` + `e2e_suite_pin.json`（5 specs/15 用例），两子命令真实 rc | 自动 |

### 需要回传的数据（脚本不自动 push）

产物落 `OUT_DIR`（默认 `test_data/local/r005_cloud/`，gitignore 临时区），一键打包 `r005_artifacts_<HEAD>_<时间戳>.tar.gz`，并生成 **`r005_return_manifest.md`** 逐件列出必回传文件、目标落点与本机 `bus-push.ps1` 命令模板。必回传：`r005_summary.txt`（判定读数）、`r005_verdict_draft.md`（Ying 回填）、env/pins/v4/v6/v10/v11/g5 证据、V1 两件（如有）、`r005_rc.tsv`、`r005_probe.py`。tar.gz 不上 bus（>100KB 二进制 + `.md` 白名单），读数并入 verdict `.md` 后推 bus。

### 纪律

- 本机无 GPU ⇒ 不宣称云端已验证；机检 `EVIDENCE_READY` **不是过闸**，V6/V10/V11 待 Ying 裁、M1 属 R-006。
- 判据预写死；缺证 / 生产 pin 漂移 / 无 GPU / M1 未落地一律 `BLOCKED(7)`，不自愈、不硬凑通过。
- 云端无 `bus-push.sh`（kit 为 PowerShell 本地宿主），脚本只落盘 + 打包 + 生成回传清单，**不自动 push**（红线）。
- 已验证：`bash -n` OK、`--self-test` 8/8、探针 `py_compile` + **5 个纯逻辑子命令**实跑 OK（`env`/`pins`/`v4`/`v10`/`fixture`）；**`v1` 需 GPU，本侧未跑（如实标注）**。端到端 dry-run 如实判 `BLOCKED(7)`（本机缺 3 项生产 pin）。

---

## 统一场景总控（T2）+ 判定器 + 双路取数（2027-01-01，P-063 框架首轮）

> 出处：`TEMP/cloud-test-framework-plan-20270101.md`（local only，Ying 2027-01-01 拍板三项：钉版=(a) 新分支 + scope_guard、COS SDK 本机取回、首轮启用 `DOCUVISION_TRIAL_API_KEY`；归档副本见 `docs/R&D/runs/p-063/cloud-test-framework-plan-20270101.md`）；编排骨架 = `docs/R&D/runs/cloud-test-orchestration-20261231.md` §3。
> 判据单一真源 = `scenario_specs/p063.json`（数据，非代码；判据预写死，不在读数后改）。

### 钉版口径扩展（scope_guard 模式，决议 (a)）

`STRICT_HEAD=1` 不再要求「HEAD == 字面值」，改为 **scope_guard == CLEAN**：

1. `git diff --stat <EXPECTED_HEAD> -- backend packages` 必须为空（框架/脚本 commit 不触被测面）；
2. `git status --porcelain -- backend packages` 必须为空——**未跟踪残留不会进 diff**，必须单独比对
   （2027-01-01 Ying 指令；`--self-test` 含两条未跟踪残留用例）。

`git status --porcelain` 全量脏清单**始终**记入 summary/manifest（非守卫路径的脏不拦截）。

### 用法

```bash
bash scenario_suite_verify.sh                          # 云端：钉 spec 的 pinned_head；临时 key 自动生成；计划阶段打印 ESTIMATE 横幅
EXPECTED_HEAD=2f1ed9e bash scenario_suite_verify.sh    # 显式钉版（spec pinned_head 重锚链 f94a387 -> 0b2f3e6 -> 2f1ed9e，逐次出处见 spec scope_guard.provenance）
RUN_UI=1 bash scenario_suite_verify.sh                 # 云端同跑 UI 腿（默认委托给本机）
TASK_TIMEOUT=1800 SCENARIO_TIMEOUT=900 bash scenario_suite_verify.sh   # 超时覆盖（轮询 / 场景硬预算）
COS_UPLOAD=1 COS_PREFIX=<prefix> bash scenario_suite_verify.sh   # 云侧上行 tarball + ≤3 png（cos_put_verify.py：SDK ETag 或 coscmd 退路；都缺 -> B-NOT-OBTAINED）
SUITE_FAIL_FAST=0 bash scenario_suite_verify.sh        # 可选：FAIL 后继续下一场景（默认 1 = 立即停场）
API_KEY=<key> bash scenario_suite_verify.sh            # 可选：显式 key（否则每轮临时 key，summary 记 api_key_set=ephemeral）
EST_HISTORY=<上轮 summary.txt> bash scenario_suite_verify.sh   # 可选：历史 P90 收紧预估（EST_TAR_MB 调上传余量）
SCENARIO_DRY=1 bash scenario_suite_verify.sh           # 打印计划 + 预估横幅 + summary，不执行（仍写 SUITE_DONE exit=0）
bash scenario_suite_verify.sh --self-test              # 本机 9/9（scope_guard + spec + 临时 key + 四模板 + 嵌套 DRY 含 SUITE_DONE/estimate）

# 判定器（本机可测）
python scripts/cloud/scenario_judge.py --self-test
python scripts/cloud/scenario_judge.py --spec scripts/cloud/scenario_specs/p063.json \
  --scenario S0-default-off-double-run --dir <scenario_dir> --run-id <id> --head <sha>

# 本机取数（A=API 直取 + B=COS 取回 + 对账；key 只经环境变量）
python scripts/cloud/cloud_fetch_verify.py --self-test
python scripts/cloud/cloud_fetch_verify.py --api-base <url> --out-dir <dir> --task-id <id> \
  --manifest <manifest.json> [--cos-archive suite.tar.gz | --cos-bundle-key <object key> \
  | --cos-url <urls.json> | --cos-dir <按 manifest 命名的目录或 .tar.gz>]
python scripts/cloud/cloud_fetch_verify.py --out-dir <dir> --manifest <manifest.json> \
  --cos-archive suite.tar.gz --pointer-only --tarball-sha256 <hex>   # 指针优先（<1MB，无需 --api-base）+ 钉 tarball sha

# 时长预估 / 失败现场（本机可测；triage 可独立跑在拉回的 bundle 上）
python scripts/cloud/cloud_estimate.py --self-test
python scripts/cloud/cloud_estimate.py --spec <spec.json> --banner [--history <上轮 summary.txt>]
python scripts/cloud/cloud_triage.py --self-test
python scripts/cloud/cloud_triage.py --dir <OUT_DIR 或单个场景目录> [--repo-dir <repo>] [--expected-head <sha>] [--no-probe]
python scripts/cloud/cos_put_verify.py --self-test

# T4 UI（本机 Playwright + 活后端）
node scripts/cloud/cloud_ui_verify.mjs --self-test       # 判据纯函数合成 readings，10/10
DOCUVISION_TRIAL_API_KEY=<key> node scripts/cloud/cloud_ui_verify.mjs \
  --base-url <url>/frontend/index.html --out-dir <dir> --expect default-off
```

### 判定口径与退出码

| 层级 | 枚举 | 退出码 |
|---|---|---|
| case（judge / fetch） | `PASS` / `FAIL` / `NOT-OBTAINED`（缺件或不可读，不补造） / `SKIPPED-T0` | — |
| 场景（judge） | `PASS` / `FAIL` / `BLOCKED` / `SKIPPED-T0` | 0 / 1 / 7 / 0 |
| 套件（suite） | 任一 FAIL → 1（默认立即停场；`SUITE_FAIL_FAST=0` 时记录后继续）；任一 BLOCKED → 7（缺件如实记录，继续下一场景）；setup/运输中断 → 1（`ABORTED`）；**鉴权 401/403 → 8**；否则 0 | 0/1/7/**8** |
| UI（mjs） | `PASS` / `FAIL` / `BLOCKED` / `AUTH-DENIED`（任一 `/api/v1/*` 401/403） | 0 / 1 / 7 / **8**（`2`=config） |
| 取数（fetch） | `FAIL` / `BLOCKED`/`NOT-OBTAINED` / **`AUTH-DENIED`（401/403 专项归因）**；优先级 `FAIL > AUTH-DENIED > BLOCKED > PASS`；`--pointer-only` 下非指针条目不参与（A 路无 `--api-base` 记 `SKIPPED-T0`） | 1 / 7 / **8** |
| 上传（put） | `ok`（每件 ETag==MD5）/ `unverified-etag`（coscmd 退路或多段 ETag）/ `upload-failed`（任一失败或 ETag 不符）/ `B-NOT-OBTAINED`（无 SDK 无 coscmd 或无 prefix） | 0 / 0 / 1 / 7（`2`=config） |

- **401 ≠ 服务挂（全链路）**：套件 `/api/v1/engines` 预检、`/api/v1/analyze` 提交、任务轮询、result/proofpack 取件，
  任一 401/403 → 立即 `AUTH-DENIED` exit 8（场景记 `ABORTED (rc=8)`，summary/manifest/tar 仍写出）；取数器 A 路同上，
  且 401 不被缺 COS 的 `BLOCKED` 掩盖；UI 腿任一 `/api/v1/*` 401/403 → `AUTH-DENIED`(8)，judge 侧记 `NOT-OBTAINED`。
  （2027-01-01 Ying 指令；`wait_up` 仍把 200/401 都视为「服务在响应」，预检才做鉴权判定。）
- **5xx 是缺陷不是阻塞**：套件取件与取数器 A 路把 HTTP 5xx 记 `FAIL`（服务端缺陷），传输不可达才记 `BLOCKED`。
- **COS 契约（套件真实产物 = 单个 tarball + ≤3 张截图）**：套件经 `cos_put_verify.py` 上行 `$COS_PREFIX/suite_<run>_<head>_<ts>.tar.gz` 与 `$COS_PREFIX/<截图>.png`，
  结果写 `upload_verify.json` + 旧式 `cos_upload.txt`；云侧密钥仅 PutObject（冒烟 S8）⇒ **不回读**，校验 = PutObject 响应 ETag（单段 PUT = 内容 MD5）对本地 MD5，
  消费者侧仍逐件 sha256 对 manifest（W7 29/29 既有流）；取数器 `--cos-archive` / `--cos-bundle-key` / `--cos-url` 的 `.tar.gz` 条目按 bundle 解包
  （只解 manifest 命中条目，拒绝 `..`/绝对路径），逐名对象需自建父目录；空获取或部分获取一律 `NOT-OBTAINED`，不报 PASS。
- **指针优先**：取数器 `--pointer-only` 只取指针集（<1MB 含 ≤3 张 `ui_*.png` 优先的截图），整包按需不加旗标；`--tarball-sha256` 用生产侧 sha256 钉 tarball。
- **COS SDK 外借包防御**：`load_cos_sdk()` import 后断言 `qcloud_cos.__file__` 落在 `sys.prefix` 内（`commonpath`）——
  全局 `PYTHONPATH` 借来的同名包视为不可用，走降级链（env_audit.py 同口径）。
- **归一化锚**：proofpack `report.json` 剔除 `generated_at|processed_at|task_id|kie_*_ms` 后
  `json.dumps(indent=2, sort_keys=True)` 的 sha256 前 16 位 = `e7bb861a7c64e53b`（本机已复现于
  `TEMP/p1` off 双跑，provenance 在 spec `normalization` 节）。
- 判据预写死；缺件/不可读如实 `NOT-OBTAINED`/`B-NOT-OBTAINED`，不自愈、不硬凑。

### 产物契约

- 场景目录（套件落盘，默认 `OUT=<repo>/test_data/local/scenario_suite/<run_id>`）：
  `<OUT>/<scenario>/fixture<j>_run<r>/{result.json,proofpack.zip,analyze_submit.json,task_status.json}`，
  外加 `server.log` / `readings.json` / `env.set` / `skip_note.txt`（disabled 场景）/ `DELEGATED`（UI 委托时）/
  UI 腿真跑时 `ui_g5_readings.json` + `ui_default_off.png` + `ui_stdout.txt`（含 `WAIT_NOTE`）；
  顶层 `plan.tsv` / `estimate.json` / `summary.txt` / `triage.md` + `triage.json` / `manifest.json` / `suite_*.tar.gz` /
  `upload_verify.json` + `cos_upload.txt`（仅 `COS_UPLOAD=1`）/ `SUITE_DONE`（EXIT trap 最后写，**不在 tar 内**）。
  取件失败时错误体保留为 `result.json.tmp` / `proofpack.zip.tmp`（不落正件）。
- `SUITE_DONE`：`run_id= / exit=<SUITE_EXIT> / ts= / tarball=<名|none> / api_key=<ephemeral|provided|none>`——存在 ⇒ 轮次跑到链末
  （tar 与上传结果已落盘）；缺失 ⇒ 轮次被截断（P2 `cloud_post_run.sh` 读缺 → 退出 7）。
- `manifest.json`：`{head, expected_head, scope_guard, files:[{name,size,sha256}]}`——**在 summary.txt 与 triage 之后生成**（含两者），
  不含 `manifest.json` 自身、`.server.pid` 与 `*.tar.gz`；`upload_verify.json` / `cos_upload.txt` 在 tar 之后写出，不入 manifest。
- `summary.txt`：逐场景判定行按计划顺序**完整**列出（含 `SKIPPED-T0` / `NOT-RUN (dry run)` / `NOT-RUN (stopped earlier)` /
  `ABORTED (rc=N)`）+ `elapsed_seconds:<scenario>=<n>`（下轮预估历史）+ `api_key_set=ephemeral|provided|none` + `fail_fast=` +
  `estimate_total_seconds= / recommended_timer_minutes=` + 全量脏快照 + plan。
- `estimate.json`：`{scenarios:[{name,kind,enabled,est_seconds,source,history_samples}], total_seconds, upload_seconds, margin_seconds,
  estimated_minutes, recommended_timer_minutes, provenance}`（source ∈ spec / kind-default / history-p90 / disabled）。
- `triage.json` / `triage.md`：`{run_id, scenarios, verdicts, tracebacks, task_states, ui, pytest, gpu, fingerprint, pin_diff, scope_guard, hints}`
  ——线索非判定；每行已脱敏；scope_guard 最后复核。
- `upload_verify.json`：`{status, via, prefix, files:[{file, cos_key, size, sha256_local, md5_local, etag, match, status, error}],
  sdk_credentials_present, elapsed_seconds}`；`cos_upload.txt` 为旧式键值（`status=` / 每文件 `object=` / `reason=`）。
- `readings.json`（judge 片段）：`{run_id, pinned_commit, scope_guard, scenario, head, expected_head,
  strict_head, cases:[{id,expected,actual,verdict}], notes, verdict}`（disabled 场景同 schema，`verdict=SKIPPED-T0`）。
- 取数器：`fetch_readings.json` + A 路落盘件（`health.json`/`engines.json`/`result.json`/`proofpack.zip`，平铺命名；
  A 路是独立活样本，不参与 manifest 对账，仅列 `R-extras` 备注）；notes 记 `tarball_sha256= tarball_size=` 与 `pointer_only=`。

### 执行顺序

**W7 首轮（2027-01-01，已被 P1 取代）**：Ying 设 `DOCUVISION_TRIAL_API_KEY` 并重启后端 → CS 终端跑套件 → 本机 A/B 取数 → 归档。

**v4.2 P1 轮（2027-01-02 起，Ying 触发）**：

1. Ying：开机 → **先按横幅建议在平台界面设自动关机时间**（≥ `M` 分钟；容器无关机原语，冒烟 S10）→ 按需 `bash scripts/cloud/cloud_host_bootstrap.sh --check`。
2. CS 终端（无需设 key，套件每轮生成临时 key）：
   `RUN_UI=1 COS_UPLOAD=1 COS_PREFIX=<授权前缀> bash scripts/cloud/scenario_suite_verify.sh` 一条——
   首行 `ESTIMATE:` 横幅 → 逐场景 → `triage.md` → tar → `upload_verify.json` → `SUITE_DONE`。
   可选：先用现场回放 triage：`python scripts/cloud/cloud_triage.py --dir test_data/local/scenario_suite/suite_20270102_000102`
   （期望 hints 含 `missing-import`，tracebacks 抽到 `NameError: name 'cv2' is not defined`）。
3. 本机：`cloud_fetch_verify.py --pointer-only --tarball-sha256 <hex>` 取指针集对账（整包按需）；
   `cloud_ui_verify.mjs --self-test` 不需浏览器；`cloud_triage.py --dir <拉回目录> --no-probe` 本机复看。
4. 归档按设计五类（治理记录 + 指针集入私有侧归档区 <1MB/轮；原始证据留 COS 限期）；
   `upload_verify.status != ok` 或 `SUITE_DONE` 缺 ⇒ **证据未出主机，勿关机**。
