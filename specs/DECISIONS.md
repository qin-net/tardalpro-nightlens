# 决策记录

格式固定：**背景 → 决定 → 后果**。决定里要写清拒绝了哪条捷径。

---

## D-001 保留 GPL-3.0 的 TarDAL，不重写融合

- **背景**：`TarDAL-Poss` 仓库 LICENSE 为 GNU GPL v3。融合部分（`pipeline/fuse.py`、`module/fuse/`）来自 CVPR 2022 的公开工作，团队既有代码已在其基础上封装。
- **决定**：不复写融合算法，直接以 GPL-3.0 组件引入，在材料与 README 中单列许可证。拒绝「改名换皮当自研」——那既违反许可，也经不起评委追问。
- **后果**：作品若对外分发，衍生部分需遵循 GPL；比赛材料必须有一句「融合模块基于 GPL-3.0 的公开实现」。若组委会要求闭源交付，需在 S-003 复核后重新评估。

---

## D-002 权重离线化，禁止运行时下载

- **背景**：`pipeline/fuse.py` 与 `config/official/infer/tardal-dt.yaml` 在权重缺失时会从 `github.com/JinyuanLiu-CV/TarDAL/releases` 下载 `tardal-dt.pth`、`mask-u2.pth`。现场断网即失败，且下载失败的表现是随机超时，不是明确报错。
- **决定**：权重预置到 `weights/v1/`，启动时校验 sha256；配置里 `pretrained` 改为本地路径；下载分支保留但默认关闭，仅在显式 `--allow-download` 时启用。
- **后果**：离线包体积增加约数百 MB；换机器要重新拷贝权重。拒绝「第一次联网预热一下」——演示现场不可控。

---

## D-003 删除 `detection_improvement` 指标，不再对外展示

- **背景**：`backend/app.py` 的 `calculate_detection_improvement()` 用梯度强度估算「检测提升」，异常分支直接 `return 15 + np.random.random() * 15`。这个数字进了 `/api/process` 的响应和界面。
- **决定**：删除该函数与对应字段。检测效果只用 B0/B1 对照的 precision/recall 表达，未实测就不写数字。拒绝「估算值也能说明趋势」——它是随机数，会把整份材料的可信度拖下水。
- **后果**：前端指标卡少一行；材料里所有「提升 X%」必须来自实验脚本输出。

---

## D-004 后端用 FastAPI 重写现有 5 个 Flask 接口，路径与字段不变

- **背景**：现有 `backend/app.py` 为 Flask，638 行，接口为 `/api/health`、`/api/upload`、`/api/process`、`/api/result/<filename>`、`/api/cleanup/<session_id>`。前端已按这套契约写好。Flask 的 `threaded=True` 单请求内同步跑两个模型，无队列、无进度、无断点。
- **决定**：FastAPI 重写，**保留原路径与响应字段**，前端不改；新增接口另起 `/api/v1/`。「重写」指路由与校验层，`pipeline/` 下的推理代码一行不动。拒绝「两套并存跑一段时间」——两套状态机会互相覆盖上传目录。
- **后果**：需要一次前端回归（4 个页面点一遍）。若时间不足，允许先只迁 `/api/upload` 与 `/api/process`，其余保持 Flask 兼容直到 003 切片。

---

## D-005 单进程 worker + 线程池 + SQLite，不引 Celery / Redis

- **背景**：演示机只有一张卡，融合与检测本来就必须串行；Windows 下 Celery + Redis 的部署成本会吃掉一周。
- **决定**：自写 worker（约 150 行）轮询 `job_items` 状态表，SQLite 开 WAL。拒绝「用现成队列框架显得工程化」——单卡并发没有收益，只增加故障面。
- **后果**：并发上限为 1；多个批次排队。P1 若要并行，需改 worker，不改表结构。

---

## D-006 一致性只在 VI 与 IR 之间计算，融合图为派生视图

- **背景**：融合图 = f(VI, IR)。同一检测器在融合图上再跑一遍，不构成独立证据。原方案用「三路一致」做交叉核验，统计上不成立。
- **决定**：候选字段拆成 `support{vi, ir}` 与 `derived{fused}`；`grade()` 入口加断言，`derived` 不得参与定级（R5 除外，且 R5 只升到「中」）。拒绝「三票更稳」——那是同一个证人问三遍。
- **后果**：答辩口径改为「三个视图、两个独立传感器」。原「三路交叉核验」表述在材料中全部替换。

---

## D-007 演示机必须有 NVIDIA；Mac 只做前端与接口联调

- **背景**：`pipeline/fuse.py` 只判断 `torch.cuda.is_available()`，没有 MPS 分支；Mac 上会落到 CPU，单张耗时不可用于性能结论。团队开发机为 Mac。
- **决定**：性能与实验只在演示机上测；Mac 上跑通接口与前端即可，任何耗时数字都标注测量机器。拒绝「用 CPU 跑小图也能估个大概」——估出来的数字进材料就是错的。
- **后果**：演示机型号、显存、CUDA 版本必须在 S-001 中固定并写进 `run_manifest`。

---

## D-008 不做视频抽帧，P0 输入为现成配对图

- **背景**：真实设备产出告警视频片段，需要抽帧才得到配对图。抽帧规则（时间戳对齐、丢帧处理）是一块独立工作量。
- **决定**：P0 直接吃配对图目录，抽帧作为 NL-01 的后续版本。材料中如实说明「演示数据由公开数据集合成，入口为配对关键帧」。拒绝「假装输入就是视频」——演示里放一段视频但实际传图片，一问就穿。
- **后果**：真实数据接入要补一层；不影响 P0 验收。

---

## D-009 用 uv 建本地 venv，钉住测试与图像依赖

- **背景**：开发机为 Mac，系统 Python 3.9，且没有 pytest / numpy / opencv；`scripts/check.sh` 因此长期跳过测试与静态检查，门禁只能空转。S-001 未跑，但不能让“没有测试”变成常态。
- **决定**：用 `uv` 建 `.venv`（CPython 3.12.16），依赖写进 `pyproject.toml`：运行期 `numpy 2.5.5`、`opencv-python-headless 5.1.0.95`、`Pillow 13.0.0`、`PyYAML 6.0.4`；开发组 `pytest 9.2.0`、`ruff 0.17.6`、`mypy 2.4.1`。`check.sh` 优先使用 `.venv/bin/*`。拒绝“测试只在作者机器上能跑”——解释器不统一，红绿都不可信。
- **后果**：仓库多一个 `.venv`（已 gitignore，不入库）和 `uv.lock`；换机器先 `uv sync`。`opencv-python-headless` 不带 GUI，适合 CI；若后续要做可视化，需换 `opencv-python`，二者不能同时装。许可证：numpy BSD-3、OpenCV Apache-2.0、Pillow HPND、PyYAML MIT、pytest/ruff/mypy 均 MIT。

---

## D-010 数据只用 LLVIP；Qwen2.5-VL-3B 按非商业研究许可使用

- **背景**：S-003 核对官方来源后确认：TarDAL 为 GPL-3.0、YOLOX 为 Apache-2.0；LLVIP 为非商业研究许可并要求引用；M3FD 仓库未声明数据集许可；Qwen2.5-VL-3B-Instruct 的 HF 许可为 `qwen-research`（仅非商业），7B 才为 Apache-2.0。原规格把 3B 写成 Apache-2.0，会留合规缺口。
- **决定**：提交包与演示只使用 LLVIP，材料附论文引用与非商业声明；M3FD 仅本地实验，取得作者书面授权前不进入提交包；3B 仅用于非商业赛事，提交包附 Qwen Research License 与“Built with Qwen”声明；若赛事要求商用授权，改用 7B（Apache-2.0）或取得官方授权，并重测显存/耗时。拒绝“仓库没写许可就当能用”，也拒绝“先用了再补授权”。
- **后果**：S-002 的模型结论需注明许可前提；8 GB 路径与 3B 绑定，商用备选 7B 的显存门槛更高；`需求文档.md` 的“只用有明确许可的数据集”约束继续有效。以上为工程合规核对，不构成法律意见。详见 `specs/spikes/S-003-data-license.md`。


---

## D-011 前端用静态页 + 原生 JS，不引构建链

- **背景**：`NL-14` 需要四个页面（列表、简报、详情、复核记录）。可选方案是 Vite + React，或 `web/` 下静态文件由 FastAPI `StaticFiles` 同源挂载。演示现场断网、只有一台演示机，团队 4 人里只有 C 有前端经验且同时背 Android。
- **决定**：静态页 + 原生 JS，零 npm 依赖，零构建。展示逻辑抽成 `web/logic.js` 纯函数，用 Node 内置 `node --test` 覆盖；`check.sh` 在没有 node 时 skip 并打印原因。前端只允许调用 `005` 第 3.1 节列出的 7 个接口，禁止直接读 SQLite 或文件。拒绝 React/Vite——多一条 `npm install` 就多一个断网失败点，也把「跑起来」额外绑定到 Node 版本上。
- **后果**：没有组件复用，页面切换靠 `pathname` 手写；状态管理靠模块级变量，单页应用常见的复杂度被换成了更少的活动部件。若 P1 需要复杂交互（如批量标注），再评估引入框架并重写本决策。

---

## D-012 融合后端可插拔：先经典 Laplacian，TarDAL 保留正式入口

- **背景**：S-001 依赖演示机、torch/CUDA 与 TarDAL 权重，当前无法关闭；001 任务 3–5 与真实跑批因此停住。S-001 第 5 节已允许改走经典融合，但必须写清口径。
- **决定**：新增 `nightlens/fuse.py` 的 `FusionBackend` 协议。默认 `classical-laplacian`：OpenCV Laplacian 金字塔，顶层按 `alpha=0.8` 偏向可见光，细节层逐像素取绝对值更大的系数；不联网、不依赖权重或 GPU。`--backend tardal` 是正式算法入口，当前显式返回 `model_unavailable`，**不做静默回退**。`pairs.jsonl` 与 manifest 的 `fusion` 字段记录实际方法。拒绝「用经典结果冒充 TarDAL」。
- **后果**：材料必须写「融合为经典 Laplacian 方法，重点在可信复核」；TarDAL 接入时只实现 `TarDALFusion`，batch/API/manifest 选择逻辑不变。S-001 仍负责补齐 TarDAL 的耗时、显存与一致性证据。

---

## D-013 夜间质检单独一档，不把低照度当缺陷

- **背景**：LLVIP 10 组真实夜图用默认阈值跑，10/10 `degraded`：可见光亮度 5.15–6.49（阈值 20）、VI 清晰度 5.86–9.0、IR 清晰度 12.6–23.9（阈值 30）、跨模态相位峰 0–0.09（阈值 0.2）。这些是夜间成像与异源成像的正常特征，不是缺路/糊图/错位。
- **决定**：新增显式 `--qc-profile night`。IR 仍要求亮度 ≥20、清晰度 ≥5；VI 亮度 ≥1、清晰度 ≥5；跨模态相位峰不再作为否决条件，只保留位移 >64 px 的粗检。默认档位不变，**不自动按数据切换**；manifest 记录 `qc_profile`。拒绝「把夜间低亮度一律标降级」。
- **后果**：同一批 LLVIP 10 组从 10/10 `degraded` 变为 9 `ok` + 1 `degraded`（190302 的相位位移估计 −424 px，按粗检保留告警）。64 px 与 1.0/5.0 仍需更多真实夜图复核；数据不足时不继续放宽。

---

## D-014 检测后端可插拔，YOLOX 未接入前显式失败

- **背景**：002 的 `detect()` 依赖 YOLOX 权重与运行时，S-001 未关闭；但候选装配（接 001 `pairs.jsonl`、三路检测、关联）可以先实现并用注入后端验证。若为了「先跑通」临时塞一个经典检测或随机框，产物会看起来像检测结果，后续所有一致性/定级结论都会被污染。
- **决定**：新增 `Detector` 协议与 `nightlens/detect.py`。默认 `yolox` 入口 `available=False`，`detect()`/`run_candidates` 显式返回 `detector_unavailable`（CLI 退出 3，不写半批产物）；`detector=` 参数只用于测试或显式换后端，生产 CLI 不提供「假检测」开关。校准文件缺失时默认阈值 + `calibrated=False`，只有显式 `"calibrated": true` 才算校准过。
- **后果**：`candidates.jsonl` 在 YOLOX 接入前不会产出；材料不得引用任何候选/一致性数字。接入时只实现 `YoloXDetector.detect`，candidates/associate/校准选择逻辑不变。S-001 负责补齐权重、耗时与显存证据。


---

## D-015 YOLOX 官方实现 vendored，权重离线放置，只做 Mac CPU 跑通验证

- **背景**：D-014 留出的 `YoloXDetector` 需要真实推理。仓库原有 `pipeline/detect.py` 面向训练/评估，且无现成权重；官方 YOLOX 为 Apache-2.0，和 TarDAL 的 GPL-3.0 隔离。演示机未就绪（S-001），但 Mac CPU 可以先验证预处理、后处理、类别映射与候选装配是否真实闭环。
- **决定**：把官方 YOLOX（commit `6ddff4824372906469a7fae2dc3206c7aa4bbaee`）的 `yolox/` 包与 `exps/default/yolox_s.py` 原样放入 `vendor/yolox/`，保留 `LICENSE` 与 `SOURCE_COMMIT`；权重 `yolox_s.pth`（72,089,125 字节，sha256 `f55ded7181e1b0c13285c56e7790b8f0e8f8db590fe4edb37f0b7f345c913a30`）放 `weights/v1/` 且 gitignore，运行时**不下载**。预处理在 `nightlens/detect.py` 本地实现（BGR、letterbox 114、CHW float32、比例还原），不导入 `yolox.data`（会拉 pycocotools）；COCO 80 类名复制到本仓库。torch/torchvision 等只在 `detect` 可选依赖组，缺失时后端显式不可用。
- **后果**：Mac CPU 上 10 组 LLVIP 已跑通（50 候选，单源 41 / 双源 9），但**不记录/不引用性能结论**——耗时、显存与召回只在 S-001 演示机或 B1 对照实验里给。若后续升级 YOLOX 版本，必须同步 `SOURCE_COMMIT`、权重 hash 与类别顺序；任何离线权重缺失都必须继续退出 3，不得静默换模型。

---

## D-016 手机端走局域网 + 一次性 token，不做公网部署

- **背景**：`NL-15` 要求手机完成一次复核，但后端 `validate_host()` 只允许回环，手机物理上无法访问。可选：公网部署、局域网 + token、导出离线证据包。推理依赖演示机 GPU（D-007），公网服务器没有显卡；且公网会让原图离开本机，与「全部本地」冲突，现场断网也会直接失效。
- **决定**：局域网拓扑。`--host 0.0.0.0` 必须与 `--token` 同时出现，缺一拒绝启动；默认仍是 `127.0.0.1` 且免 token，现有行为与测试不变。token 只授予读批次、读证据、提交复核，不授予 `POST /grade`。拒绝公网部署，也拒绝在手机上跑推理。拒绝一开始就上 Capacitor——先让手机浏览器能打开，壳最后再加。
- **后果**：材料必须主动声明「演示时原图在同一热点内的本团队设备间传输，模型与数据不出演示机」，这是本决策唯一的实质性妥协；赛区若禁止自建热点，需要降级为录屏演示。Capacitor 加壳随时可补，但首次构建需联网拉 Gradle，演示机必须提前预热。

---

## D-017 TarDAL-DT 在 Mac CPU 上接入，默认仍 classical

- **背景**：D-007 与 D-012 把 TarDAL 正式后端留给演示机，理由是 CUDA。但 TarDAL-Poss 的 `pipeline/fuse.py` 已显式回退到 CPU，生成器只是普通 Conv/BatchNorm/ReLU/Tanh，权重仅 1.1 MB；Mac 上缺的是接线，不是算力可行性。若继续把 TarDAL 当作「只有演示机才能碰」，真实融合质量在开发期无法验证。
- **决定**：只把 TarDAL 推理生成器（`module/fuse/generator.py`）按 GPL-3.0 适配到 `nightlens/tardal_net.py`，推理逻辑写在 `TarDALFusion`：本地 `tardal-dt.pth`、torch CPU、YCbCr 融合、最长边 1024、输出回原尺寸。权重离线放 `weights/v1/`，运行时禁止下载；`--backend tardal` 在 torch/权重缺失或权重损坏时继续退出 3。默认仍是 `classical-laplacian`，不改变零依赖兜底。
- **证据**：Mac CPU 真实 LLVIP 10 组 10/10 fused，两次 evidence 逐字节一致；`model-load` 64×64 约 8 ms。权重 sha256 `887b12bd9928ee87c17cbc3cbaef5079778a678e437cba91d607b1fa66856834`，来源与许可见 `vendor/tardal/SOURCE.md`。
- **后果**：Mac 从此能验证 TarDAL 的功能正确性，但**性能、显存、跨机器一致性仍只在 S-001 演示机上出数**，D-007 未被推翻。GPL 只覆盖 TarDAL 路径；分发必须携带 `vendor/tardal/LICENSE`。最长边 1024 是 CPU 内存/耗时的折中，演示机若需全分辨率，需在 S-001 中单独评估。

---

## D-018 定级只用检测证据，VLM 只做一档加减

- **背景**：旧规则把「高」绑在 `vlm=confirm` 上（旧 R2/R4）。真实 LLVIP 10 组跑完，`high 0 / mid 31 / pending 19`——**没有大模型就永远出不了高危**。而 VLM 的夜间判别力（S-002）从未验证，等于把作品的最高等级压在一个没跑过的假设上。同时 LLVIP 是行人检测数据集，没有高危事件的 ground truth，无法验证「高危」判得准不准。
- **决定**：定级只用检测证据。双源框 `IoU ≥ 0.5` → 高（R2）；双源但不对齐或缺框 → 中（R3）；单源 + 派生 → 中（R4）；单源无派生 → 待确认（R5）。VLM 与人工复核只在基础等级上加减一档（R6/R7），最高「高」、最低「正常」，且受 `q_pair=degraded` 封顶。单源无论是否确认，都不得越级到「高」。缺框按未对齐处理，**不允许假设对齐**。拒绝两种捷径：① 用 VI/IR 的置信度分数比大小——002 已论证两源分布不可比；② 保留旧 R4「单源 + VLM 确认 → 高」——那等于让一个未验证的模型单点决定最高等级。
- **后果**：`--no-vlm` 的真实批次会正常产出高危，降级演示不再是一片中危；S-002 从「P0 阻塞」降为「锦上添花」，不通过也只影响描述文案，不影响等级；LLVIP 没有高危标签，因此材料只能写「人工复核命中率」，不能写「高危识别准确率」；`grade()` 需要框坐标，`CandidateRecord` 与 `pipeline` 必须把 `support_meta.box` 透传，缺坐标不会静默当作对齐。

---

## D-019 研判 agent 只读、只选工具和模板，事实由渲染器生成

- **背景**：评委偏好 agent 叙事，但 D-018 已证明让未验证模型决定结论风险高；工作流的可审计性（规则码、`evidence_id`、版本只追加）是当前主要卖点。需要一种既能讲 agent 又不破坏证据链的形态。
- **决定**：在确定性工作流之上加一层有边界的研判 agent（spec 009）：固定 6 个只读工具，最多 4 步工具调用、10 s 预算；本机 Ollama 文本模型只输出「调哪个工具」或「用 A1–A5 哪个模板 + 引用哪些 id」的 JSON，事实句由确定性渲染器从工具结果生成；所有 ref 必须来自本次工具结果，否则丢弃并降级；模型不可用或输出非法时回退 008 固定问答，能映射到三类固定问题则按固定问题回答，否则拒答。agent 不提供任何写操作，等级、复核、报告版本不受影响；每次调用追加写入 `agent_traces` 审计表。
- **后果**：`/ask` 与主链路零改动，008 成为降级路径与回归基线；模型名可配置、缺失不自动拉取（D-002）；新增自由输入注入面由「无写工具 + refs 校验 + 参数白名单」收敛；演示机需额外抽样真实模型 JSON 遵循率与延迟，不达标只影响是否启用 agent，不影响主流程。
