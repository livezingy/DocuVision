# 待决决策清单（PENDING，公开脱敏索引）

> 每次会话开始时检查本文件——可见"有 N 条结论待确认"。
> 结论确认后：晋升 `docs/architecture/`，然后从本清单移除。

## 待确认（本区共 **23** 条）

- **机检索引（勿手改）**：`P-008` `P-011` `P-015` `P-017` `P-018` `P-020` `P-023` `P-024` `P-025` `P-026` `P-027` `P-033` `P-034` `P-035` `P-036` `P-037` `P-038` `P-047` `P-048` `P-049` `P-054` `P-061` `P-062` `R-004-L1`
- **状态是单一事实源**：每条标题下首行的 `> status: <open|decided|landed|retained> · since: YYYY-MM-DD`。
  状态计数与 90 天滞留 WARN 由 `scripts/audit_agent_ops.py`（门禁 **DOC-3**）输出——**本抬头不再手写统计副本**
  （P-019 单源化教训（该条已结并移除，见上行历史）：数字副本必漂，清账前此处曾把 5 条已结条目计在"待裁决"）。
- **状态语义**：`open` = 未裁决 ｜ `decided` = 已裁决、尚有未完成动作或待验证 ｜ `landed` = 已落地、结论待晋升审视
  （`since` 起超 90 天 = WARN，提示晋升 `docs/architecture/` 或改列 `retained`）｜ `retained` = 已结且**有意**保留在清单
  （保留理由必须写在条目内）。
- **晋升检查点**：写本文件或 CHANGELOG 时必须回答一轮「本轮有无条目达到可晋升/可移除标准」，并在 commit message /
  PR 正文留下 `Promotion-check: <n> eligible … -> promoted|deferred`（零条也写）——规则见 kernel `doc-sync.md`。
> 本公开文件仅保留 DOC-3 门禁所需的编号、标题与状态元数据；正文（含客户/内部验收细节）已移出公开仓，本地决策日志见 `.local/PENDING.md`。

### P-008 · v1.9 候选：孤儿模块与悬空测试的巡检门禁（2026-09-16，FRONT-C1 走查衍生）
> status: retained · since: 2026-09-26
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-011 · CI 触发分支仍只覆盖 main（2026-09-17 登记；2026-09-25 清账批次改列已结保留记录）
> status: retained · since: 2026-09-20
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-015 · 大文件与 Git LFS 取舍（2026-09-17，治理批次评估）
> status: retained · since: 2026-09-17
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-017 · F1 500 行预算是否调整（按域差异化预算 vs 上调预算）（2026-09-20，v1.9 S2-5 暴露）
> status: retained · since: 2026-09-20
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-018 · GT 工厂立项：评测 harness（P0）与 born-digital 弱 GT 合成（P1）（2026-09-21，投标竞争力分析产出）
> status: retained · since: 2026-09-25
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-020 · OCR 质量测量 harness M1+M2 落地（P-018 P0/P1 实施，2026-09-22 四轮讨论定稿）
> status: retained · since: 2026-09-24
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-023 · 测试 stub 作用域无规则：模块级 `sys.modules` 占位会**伪造「本机已装 Paddle」**（2026-09-25，P-021 首次 CI 运行产出；同日裁决并落地 R1–R3）
> status: retained · since: 2026-09-25
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-024 · 长对话/压缩后的「开新对话」提议**无触发点**：判据存在却从不被调用（2026-09-25，用户追问产出；登记待裁决）
> status: retained · since: 2026-09-25
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-025 · R&D 晋升与滞留**只靠人记**：义务存在、触发点与机检都不存在（2026-09-26，用户追问产出；同日裁决并落地 (a)+(b)）
> status: retained · since: 2026-09-26
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-026 · 质量叙事组装：P-021 闭环公开案例文档（2026-09-26）
> status: retained · since: 2026-09-26
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-027 · RF 频率分配表 fixture 簇：内容面表格 GT 触发（2026-09-30 Agent U 立项包；10-02 Ying 裁决立项）
> status: retained · since: 2026-10-02
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-033 · 测试夹具可复现哨兵：生成器 `--check` 进 CI（2026-10-08）
> status: retained · since: 2026-10-08
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-034 · KIE text-first 通道泛化到 coi（2026-10-09 立项；兑现原 P-030 `carrier` park 的真修）
> status: landed · since: 2026-10-27
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-035 · 分岔 C：RF / 监管真实需求信号出现时的 P-027 优先级重排（2026-10-16，自 P-027 迁出）
> status: open · since: 2026-10-16
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-036 · CI 触发范围与 paths 的重收窄（仓库转私有计费 / audit 变慢时）（2026-10-16，自 P-008 · P-011 合并迁出）
> status: open · since: 2026-10-16
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-037 · services 结构门禁 S1 落地与冻结边还债（2026-10-24，runs/split 批 0 启动时登记）
> status: retained · since: 2026-10-24
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-038 · I-1 共享叶登记制 `shared_leaf_modules`（S1+1 增量；L1 强度已裁决 A）（2026-10-24，自 runs/split 03 §4 立项登记）
> status: retained · since: 2026-10-24
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-047 · R-005 云测 V4 RENDER_SCALE 预期项无源——已结 retained（幻影锚判例）（2026-11-15 立项，同日结案）
> status: retained · since: 2026-11-15
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-048 · KIE carrier 兜底样板句与 P-034 X2 验收口径不一致——归因待查（2026-11-15，自批次③ cloud_round 立项）
> status: open · since: 2026-11-15
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-049 · kie_template_id 键无 document_type 门禁即激活 schema 表格映射——v1.5 KIE 接线时复核（2026-11-16 立项，R-003 审查触发式）
> status: open · since: 2026-11-16
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-054 · 会计导出摄取适配器：四类 CSV/XLSX → 统一规范化 schema（2026-12-17 立项并裁决）
> status: decided · since: 2026-12-17
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-061 · Sheets Push 在 Invoice/Receipt KIE 结果上恒写 0 行（假成功）——已修复落地（2026-12-27 发现，2026-12-28 修复合 main）
> status: landed · since: 2026-12-28
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

### P-062 · docs tooling: rules sync audit runs locally only (CI skips when the profile is not in checkout)（2026-12-30 登记，PR #156 落地同日改列 retained）
> status: retained · since: 2026-12-30
> 正文已移出公开仓（DOC-3 元数据骨架；完整决策日志见本地 `.local/PENDING.md`）。

