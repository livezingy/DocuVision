# Private deployment setup — Cloud Studio / AI Studio GPU

> Moved out of public HEAD under Catalog tier B (Ying 2026-12-29 ruling): add-on deployment knowledge is not self-service documentation.

## 1. 环境准备（一次性）

Pro GPU 使用独立虚拟环境（`docuvision_env`）。

```bash
cd backend
git pull origin main   # 或当前 feature 分支

# 推荐：一键安装（见 backend/requirements.txt 头注释）
python3 -m venv ~/docuvision_env
source ~/docuvision_env/bin/activate
./install_pro_gpu.sh

# 或手动：requirements.txt → requirements-gpu-torch.txt → Paddle cu129 → requirements-gpu-nvidia.txt
cp -n .env.cloud .env   # 按需改模型路径，勿提交 .env
```

`install_pro_gpu.sh` 会在 venv 激活时自动设置 `LD_LIBRARY_PATH`；`python run.py` 与 pytest 也会自动设置，**通常无需**每次手动 `source env_pro_gpu.sh`。

建议环境变量：

| 变量 | 建议 |
|------|------|
| `DOCUVISION_KIE_WARMUP=1` | 启动后后台预加载 Qwen，减少首单冷启动 |
| `DEBUG_MODE` | 排障时可 `true`，自动写 `backend/debug/{job_id}/` |

显存：**先跑完 PP-StructureV3（layout/table），再跑 KIE**；同一 Job 内编排器已串行。避免并行多 Job 同时加载双模型。

### 1.1 百度 AI Studio（BML CodeLab + V100，已验证）

与腾讯 Cloud Studio 不同：Notebook 通过 **`api_serving/{port}`** 暴露服务，**根路径 `GET /health` 往往无法从浏览器访问**（空白页），但 **`/api/v1/*` 可正常转发**。Pro SPA 与后端 health 检查已对齐为 **`GET /api/v1/health`**（`GET /health` 仍保留，供本机 `:8000` 与 Cloud Studio 直连）。

**环境要求**

| 项 | 说明 |
|----|------|
| GPU | 启动环境时选 **NVIDIA V100**（勿用 Iluvatar/DCU）；与 Pro `install_pro_gpu.sh` 栈一致 |
| Python | 独立 venv `~/docuvision_env`，**勿**把依赖 pip 进 AI Studio `external-libraries` |
| pip | 平台默认 `install.user=true`；安装前设 `PIP_CONFIG_FILE`（见下） |
| `.env` | `cp -n .env.cloud .env`；`DEBUG=false`；`DOCUVISION_KIE_WARMUP=1` 可选（已纳入 Settings） |

**一次性安装（终端）**

```bash
python3 -m venv ~/docuvision_env
source ~/docuvision_env/bin/activate

cat > /tmp/pip-docuvision.conf << 'EOF'
[global]
index-url = http://mirrors.baidubce.com/pypi/simple/

[install]
trusted-host = mirrors.baidubce.com
user = false
EOF
export PIP_CONFIG_FILE=/tmp/pip-docuvision.conf

cd ~/DocuVision/backend
unset LD_LIBRARY_PATH
./install_pro_gpu.sh
cp -n .env.cloud .env
# 建议 .env: DEBUG=false
```

首次启动若 PP-Structure 模型下载超过 worker 120s，日志会出现 `Available layout engines: []`；**预下载或重启** `python run.py` 后再试（见 `layout_service` worker 初始化）。

**启动后端**

```bash
source ~/docuvision_env/bin/activate
cd ~/DocuVision/backend
DEBUG_MODE=false python run.py
```

本机自检（必须通过再开 UI）：

```bash
curl -s http://127.0.0.1:8000/health | python3 -m json.tool | grep -A3 '"layout"'
curl -s http://127.0.0.1:8000/api/v1/health | python3 -m json.tool | head -3
# 期望 layout.ready=true, engines 含 ppstructure
```

**浏览器访问 Pro UI（已验证）**

1. 在 CodeLab 启动 `run.py`（监听 `0.0.0.0:8000`）。
2. 打开（将 `{project_base}` 换为当前项目 URL 中 `/home` 前的部分，端口与 `run.py` 一致）：

   ```text
   {project_base}/api_serving/8000/frontend/index.html
   ```

   示例形态：`https://aistudio.baidu.com/.../user/{uid}/{pid}/api_serving/8000/frontend/index.html`

3. 确认 API 前缀可访问（应返回 JSON，而非空白页）：

   ```text
   {project_base}/api_serving/8000/api/v1/health
   {project_base}/api_serving/8000/api/v1/engines
   ```

   若 `/api/v1/health` 仍空白但 `/api/v1/engines` 正常，前端会在 analyze 前 **自动 fallback 到 engines 探测**（`checkApiReachable`）。

4. **强制刷新** Pro UI（避免缓存旧 `app.js` 仍请求 `/health`）：`Ctrl+Shift+R` / 硬刷新；地址栏应加载 `app.js?v=20260626-health2`。F12 → Network 中 Run Analysis 前应看到 `GET .../api/v1/health` 或 `.../api/v1/engines`，**不应**再出现 `.../api_serving/8000/health`（无 `/api/v1`）。

5. 前端会自动把 API 指到同前缀下的 `/api/v1`（见 `frontend/app.js` 中 `/frontend` 路径推断）。

**已知限制（AI Studio）**

| 限制 | 影响 |
|------|------|
| `api_serving` 不转发 `GET /health` | 已用 `/api/v1/health` 规避 |
| WebSocket `.../tasks/{id}/ws` 常 404 | 进度依赖 HTTP 轮询 `GET /api/v1/tasks/{id}`，功能仍可用 |
| KIE 模型默认路径 | 使用 `~/.cache/modelscope/...`；解析链：configured → `/root`→`~` remap → `MODELSCOPE_CACHE` → `~/.cache` 自动发现；env 键 **`DOCUVISION_KIE_QWEN_MODEL_ID`** / **`KIE_QWEN_MODEL_ID`**（进程 env 优先于 Settings）；启动日志 `KIE model path: ... local_ready=true` |
| KIE `device_map=auto` | 需 **`accelerate`**（`requirements.txt`）；缺包时报 `requires accelerate` → `pip install accelerate` 或重装 `./install_pro_gpu.sh` |
| 首次启动 Layout 空 | PPStructure 子进程默认 120s 内未完成模型下载会超时；`.env` 设 `APP_LAYOUT_WORKER_INIT_TIMEOUT=300`，`DEBUG=false`，预下载或重启 `run.py` |
| 无定时开关机 | 关页约 10 分钟 idle 自动中止；算力需手动启动环境 |
| UI 演示首选 | 腾讯 Cloud Studio 端口预览仍最省事；AI Studio 适合 **延长 GPU 试用 + 本机 curl/pytest** |

**M1 一键验收（Table mapping API + GIF 前检）** — 腾讯 / 百度 **同脚本**，仅需在非标准路径时设 `DOCUVISION_ROOT`：

```bash
# Terminal 1
source ~/docuvision_env/bin/activate
cd "${DOCUVISION_ROOT:-$HOME/DocuVision}/backend"   # Tencent: /workspace/DocuVision
DEBUG=false python run.py

# Terminal 2
cd "${DOCUVISION_ROOT:-$HOME/DocuVision}"           # or cd /workspace/DocuVision
bash test_data/scripts/run_m1_table_mapping_acceptance.sh
```

脚本输出 `CLOUD_PROVIDER=tencent|baidu`、写入 `test_data/local/PhaseV14/M1/*.json`；通过判据：`M1 acceptance PASSED`。详见 [MERGE_MAIN_v1.4 §3](../../test_data/acceptance/MERGE_MAIN_v1.4_CLOUD_CHECKLIST.md#3-map-template-001--pro-table-mapping-single-file) 与 [media/README.md M1](media/README.md).

**无 UI 验收（终端，与 UI 等价）**

```bash
curl -s -X POST "http://127.0.0.1:8000/api/v1/analyze" \
  -F "file=@$HOME/DocuVision/test_data/testfiles/invoices/sample-invoice.png" \
  -F "document_type=invoice" -F "enable_layout=1" -F "enable_table=1" \
  -F "enable_kie=1" -F "kie_pages=1"
# 轮询 GET /api/v1/tasks/{task_id}
```
