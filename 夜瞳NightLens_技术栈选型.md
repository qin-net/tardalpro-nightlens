# 夜瞳 NightLens 技术栈选型

> 版本 v1，2026-11-21
> 文档性质：选型决策稿。标「待确认」「待核实」的内容尚未验证，不作为已完成结论。
> 配套文档：《夜瞳NightLens_业务场景与Workflow》

---

## 0. 一句话原则

所有选型围绕一个约束：

> **一台带 NVIDIA 显卡的笔记本、断网、现场 3 分钟内跑完一批图并出简报。**

凡是增加进程数、增加部署环节、增加框架层的东西，一律不选。够用、能讲清、出错能定位，比先进重要。

---

## 1. 四条硬约束（先定，再谈选型）

| 约束 | 说明 | 影响 |
|---|---|---|
| **演示机必须有 NVIDIA 显卡** | 融合、检测、VLM 三项推理都依赖 CUDA | 定 Windows 或 Linux，决定启动脚本和 CUDA 版本 |
| **开发机可以不是** | 当前开发机是 Mac，MPS 跑 TarDAL 不可靠 | Mac 只做前端、API 联调、文档；推理在演示机跑 |
| **现场必须能断网运行** | 云 API 只作备用，不作主路径 | 所有模型本地下载、离线可加载 |
| **匿名评审** | 学校、成员信息不得出现在材料、截图、代码中 | 包名、路径、提交邮箱、README 全要检查 |

> 第一周必须定下「哪台机器是演示机」。这件事不定，后面所有性能指标都无法测。

---

## 2. 总览

| 层 | 选型 | 版本 | 一句话理由 |
|---|---|---|---|
| 语言 | Python | 3.10 | TarDAL 那一代代码在 3.10 最稳 |
| 后端 | FastAPI + uvicorn | 最新稳定版 | pydantic 直接当工具契约；自动出 OpenAPI，Android 对接省事 |
| 任务调度 | 单进程 worker + 线程池 + SQLite 状态表 | 自写，约 150 行 | 只有一张卡，本来就不能并发；不引 Celery |
| 融合 | PyTorch + 现有 TarDAL 推理代码 | torch 2.x + CUDA 11.8 | 原样封装成 `fuse()`，不重写 |
| 检测 | YOLOX-S / YOLOX-M（Apache-2.0） | 官方 repo | 许可证干净，有 COCO 预训练权重 |
| 图像处理 | OpenCV + NumPy | 最新稳定版 | 质检、裁剪、画框 |
| 存储 | SQLite（WAL）+ 本地文件目录 | 内置 | 三张表够用；证据图用内容哈希命名 |
| 前端 | Vue 3 + Vite + Element Plus + Pinia | — | 沿用现有界面，不重做 |
| Android | Kotlin + Jetpack Compose + Retrofit + Coil | JDK 17 | 三屏，不做推理 |
| 打包 | venv + `start.bat` 一键启动 | — | 现场主路径 |
| 大模型 | Qwen2.5-VL-3B-Instruct / Qwen2.5-7B-Instruct | 见第 5 节 | P0 不用，P0.5 起引入 |

---

## 3. 分模块说明

### 3.1 后端：FastAPI，不用现成 Flask 路由

**决定**：新接口全部用 FastAPI，只把现有 Flask 的路由搬过来，**推理代码一行不动**。

理由：

1. 工具需要「固定输入输出 + 校验」，pydantic 模型同时充当**契约文档**和**运行时校验**，比手写 if 判断省事，也便于答辩时展示；
2. 自动生成 OpenAPI，Android 端的 Retrofit 接口可以直接照着写，少对一遍字段；
3. 原生 async，VLM 的 HTTP 调用不阻塞；
4. 进度推送可以用 SSE，前端不用轮询。

迁移原则：

- 只搬路由和请求/响应结构，`pipeline`、模型加载、权重路径不动；
- 现有 Flask 接口如果超过 500 行，允许两套并存，但**新代码一律写在 FastAPI 里**，比赛期间不追求统一。

### 3.2 任务调度：自己写，不上 Celery / Redis

**决定**：单进程 worker + 线程池 + SQLite 状态表。

理由：

- 只有一张显卡，融合和检测**本来就必须串行**，并发调度没有收益；
- Windows 下 Celery + Redis 的部署坑（服务注册、路径、防火墙）会吃掉一整周；
- 断点续跑、部分失败，自己写反而更可控，也更好讲。

表结构草案（三张）：

```sql
-- 一次批量分析
CREATE TABLE jobs (
  id            TEXT PRIMARY KEY,
  batch_id      TEXT NOT NULL,
  status        TEXT NOT NULL,      -- queued / running / partial / done / failed
  config_json   TEXT NOT NULL,      -- RunConfig 快照
  created_at    TEXT NOT NULL,
  started_at    TEXT,
  finished_at   TEXT
);

-- 每个片段在每个节点上的执行状态，断点续跑靠它
CREATE TABLE job_items (
  id            TEXT PRIMARY KEY,
  job_id        TEXT NOT NULL,
  clip_id       TEXT NOT NULL,
  node          TEXT NOT NULL,      -- ingest / check_pair / fuse / detect / ...
  status        TEXT NOT NULL,      -- pending / ok / degraded / skipped / failed
  attempt       INTEGER DEFAULT 0,
  error         TEXT,
  evidence_ids  TEXT                -- JSON 数组
);

-- 证据：只增不改
CREATE TABLE evidence (
  id            TEXT PRIMARY KEY,   -- 内容寻址，见 3.6
  job_id        TEXT NOT NULL,
  clip_id       TEXT,
  kind          TEXT NOT NULL,      -- pair / fused / detect / crop / vlm / rule
  payload_json  TEXT NOT NULL,
  sha256        TEXT NOT NULL,
  tool_ver      TEXT NOT NULL,
  created_at    TEXT NOT NULL
);
```

约束：

- SQLite 开 WAL，**只允许 worker 一个进程写**，API 进程只读；
- `evidence` 表不做 UPDATE，复核结果写 `reviews` 表（追加）；
- 单批次规模按 30–60 个片段设计，超过就分批，不做无限扩展。

### 3.3 融合：封装，不重写

**决定**：把现有 TarDAL 推理代码包成一个函数 `fuse(ir_path, vi_path) -> (fused_path, meta)`，签名固定，内部不动。

- 模型版本、权重哈希、输入尺寸、耗时写入 `meta`，进证据；
- 显存由 worker 独占，融合与检测**顺序执行**，不并发；
- 输出尺寸策略固定一种（原尺寸或固定 256），不要两种混用，否则后面检测的阈值全废。

### 3.4 检测：YOLOX，不用 Ultralytics

**决定**：YOLOX-S 起步，效果不够换 YOLOX-M。

理由：

- Apache-2.0，许可证能直接写进材料；
- Ultralytics 系是 AGPL-3.0，虽然比赛提交源码影响不大，但会牵连「原创性」的解释成本，不值得；
- 轻、快、ONNX 导出成熟，CPU 兜底也可行。

两个必须提前定死的细节（否则后面全乱）：

1. **红外单通道怎么变成三通道**：复制三通道，还是伪彩？二选一，写死，后续不做变更；
2. **每路用自己的置信度阈值**：可见光、融合图、红外三路的分数分布完全不同，不能共用一个阈值。阈值来自校准流程（见配套文档 C），不在代码里硬编码。

第 2 周做一次轻量微调：YOLOX-S 在 LLVIP 训练集上跑 20–30 epoch。这是整条链路里性价比最高的一步投入。

### 3.5 质检：纯 OpenCV，不用模型

| 检查项 | 怎么做 |
|---|---|
| 尺寸一致 | 宽高比与像素尺寸比对 |
| 通道数 | 红外应为单通道或已约定的格式 |
| 过暗 | 灰度均值低于阈值 |
| 过糊 | Laplacian 方差低于阈值 |
| 明显错位 | 相位相关峰值 + ORB 内点率，两者取或 |

输出三档：`ok` / `degraded` / `reject`。

**关键区别**：`degraded` 的图仍然要分析，只是结论封顶在「待确认」；`reject` 才跳过。夜间最难的那批图如果直接扔，产品就只在白天好用。

### 3.6 存储与证据：内容寻址

- 证据图落到 `data/evidence/<sha256 前两位>/<sha256>.jpg`，**用内容哈希当文件名**；
- `evidence.id` 与文件哈希一致，天然去重、天然可校验；
- 每次运行生成 `run_manifest.json`：pipeline 版本、RunConfig、各工具版本、证据 id 列表、总耗时；
- 报告的每条结论只能引用已存在的 `evidence.id`，落库前做一次引用校验。

这一步成本很低，但它让「证据链」从几个外键变成**可独立复核**的东西，是答辩时最实在的差异点。

### 3.7 前端：沿用 Vue 3

Vue 3 + Vite + Element Plus + Pinia。

- 页面只有四个：任务列表 / 简报与告警 / 告警详情（证据对照）/ 复核记录；
- 进度用 SSE 或轮询，不引 WebSocket；
- 不引图表库，除非要展示实验数据（那时再加 ECharts）。

### 3.8 Android：三屏，不做推理

Kotlin + Jetpack Compose + Retrofit + Coil，JDK 17，minSdk 26，target 跟随当前稳定版。

范围：

- 告警列表、告警详情（三路对照 + 裁剪图）、确认/驳回 + 备注；
- 不做推送，用手动刷新或 15 秒轮询，省掉一整套服务端推送设施；
- 不做端侧推理；
- 补拍照片时明确标注「仅可见光」。

### 3.9 打包与部署：演示不用 Docker

**决定**：现场主路径是 `venv + start.bat`（Windows）或 `start.sh`（Linux）。

理由：Windows + GPU 的容器化是现场翻车第一名（WSL2、驱动版本、镜像体积、首次拉取）。Docker Compose 只写进部署文档给评委看，不作为演示路径。

离线包内容清单：

```
/weights      模型权重（TarDAL、YOLOX、VLM）
/data/samples 演示数据集
/venv         已装好的虚拟环境（可选，体积大）
start.bat     一键启动：worker + API + 打开浏览器
```

### 3.10 日志与追踪

- 每个节点写一行 JSONL：`job_id / clip_id / node / status / elapsed_ms / attempt / error`；
- 所有计划、工具调用、结果、规则命中理由都落 `evidence`，出错能回放到具体某一步；
- 不上 OpenTelemetry，不做分布式追踪，单机不需要。

---

## 4. 分阶段引入的依赖

| 阶段 | 需要装的 | 不装的 |
|---|---|---|
| **P0**（1–3 周） | Python、PyTorch+CUDA、YOLOX、OpenCV、FastAPI、SQLite、Vue | **大模型完全不需要** |
| **P0.5**（第 4 周） | Qwen2.5-VL-3B（或 Ollama 量化版） | 文本大模型 |
| **P1** | Qwen2.5-7B-Instruct（q4） | — |

P0 里没有大模型：定级靠规则，简报靠模板。这样前三周不会被模型加载和环境问题拖住，也天然满足「关掉大模型还能跑」。

---

## 5. 显存分支（P0.5 起）

三个模型同时在卡上（TarDAL + YOLOX + 3B VLM）大约需要 10 GB 左右。

| 显存 | 方案 | 说明 |
|---|---|---|
| ≥ 12 GB | transformers 进程内加载 Qwen2.5-VL-3B-Instruct（bf16） | 少一个服务，版本好钉死 |
| 8 GB | Ollama 跑 `qwen2.5-vl:3b`（q4） | 独立服务，HTTP 调用，省显存 |
| 无卡 / 现场兜底 | Ollama CPU + 预先生成缓存结果 | 只演示 5 个样本，其余走缓存 |

**不要**在 8 GB 机器上硬跑 bf16 的 3B 模型，会和融合抢显存，表现为随机 OOM，很难排查。

---

## 6. 许可证清单

| 组件 | 许可证 | 状态 |
|---|---|---|
| YOLOX | Apache-2.0 | 可用 |
| Qwen2.5-VL / Qwen2.5 | Apache-2.0 | 可用 |
| PyTorch | BSD-3 | 可用 |
| OpenCV | Apache-2.0 | 可用 |
| FastAPI / uvicorn | MIT | 可用 |
| Vue / Vite / Element Plus | MIT | 可用 |
| **TarDAL** | **待核实** | 第一周查官方 repo 的 LICENSE 文件 |
| **LLVIP** | **研究用途** | 逐份核对，写进数据说明 |
| **M3FD** | **待核实** | 同上 |

材料里要能一句话说清：**哪些是第三方开源、哪些是旧版已有、哪些是本届新开发。**

---

## 7. 匿名检查清单

- [ ] Android 包名不含学校缩写（用中性名，如 `com.nightlens.app`）
- [ ] 项目路径不含用户名（截图会露，建议放在 `D:\nightlens\`）
- [ ] git 提交邮箱与作者名已改为中性
- [ ] README、代码注释、日志、`about` 页无学校/成员信息
- [ ] 演示视频里的浏览器标签、桌面文件名已清理

---

## 8. 建议目录结构

```
nightlens/
├─ api/                 FastAPI 路由与 pydantic 模型
├─ worker/              任务循环、线程池、断点续跑
├─ tools/               每个能力一个文件，纯函数
│   ├─ ingest.py
│   ├─ check_pair.py
│   ├─ fuse.py          TarDAL 封装
│   ├─ detect.py
│   ├─ associate.py
│   ├─ crop.py
│   ├─ verify.py        VLM 复核（P0.5）
│   ├─ grade.py         规则表
│   ├─ rank.py
│   └─ report.py
├─ core/                evidence、manifest、引用校验
├─ pipeline/pipeline.yaml
├─ config/              RunConfig 与校准阈值 calibration.json
├─ web/                 Vue 3
├─ android/             Kotlin
├─ data/{samples,evidence,runs}
└─ start.bat
```

---

## 9. 待确认（阻塞项）

| # | 事项 | 影响 | 何时要答案 |
|---|---|---|---|
| 1 | 演示机显卡显存多少 | 决定 VLM 走 transformers 还是 Ollama | 第 1 周 |
| 2 | 演示机是 Windows 还是 Linux | 决定启动脚本、CUDA 版本 | 第 1 周 |
| 3 | TarDAL 的 LICENSE | 材料合规，影响能否直接复用 | 第 1 周 |
| 4 | 旧代码能否跑出一张融合图 | 决定整个排期是否成立 | 第 1 周 |
| 5 | LLVIP / M3FD 许可与标注可用性 | 决定实验数据来源 | 第 2 周 |

---

## 10. 版本钉死表（待 9.1 / 9.2 确认后填写）

| 组件 | 版本 | 备注 |
|---|---|---|
| Python | 3.10.x | 以能跑通现有 TarDAL 代码为准 |
| PyTorch | 2.x + CUDA 11.8 | 与演示机驱动匹配 |
| Node.js | 20 LTS | 前端构建 |
| JDK | 17 | Android |
| Android Gradle Plugin | 8.x | — |
| Compose BOM | 当前稳定版 | — |
| Qwen2.5-VL | 3B-Instruct | P0.5，按显存选加载方式 |
| Qwen2.5 | 7B-Instruct q4 | P1 |

> 原则：**不追新版本**。以「现有代码跑得动」为第一优先，版本升级放到比赛之后。
