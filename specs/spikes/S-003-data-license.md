# S-003 数据集与第三方许可

- 状态：**已核实**（2026-12-06；来源与结论见第 4 节，最终以赛事规则为准）
- 阻塞谁：001 的演示数据、全部材料的数据说明

## 1. 要回答的问题

LLVIP、M3FD 能不能用于比赛材料与演示？TarDAL、YOLOX、Qwen2.5-VL 的许可证能不能写进材料而不留把柄？

## 2. 待核实清单

| 组件 | 已知 | 要确认 |
|---|---|---|
| TarDAL（本仓库） | GPL-3.0 | 官方 repo 与本 fork 是否同一许可；材料怎么写 |
| YOLOX | Apache-2.0 | 预训练权重的来源与许可 |
| Qwen2.5-VL | Apache-2.0 | 3B 权重的分发条款 |
| LLVIP | 研究用途（待核） | 是否允许用于竞赛演示；标注格式与类别 |
| M3FD | 待核 | 同上；是否要求引用 |

## 3. 判据

- 每个组件有一行「许可证 + 来源 URL + 使用方式」，能直接贴进材料；
- 数据集能给出「允许用于非商业竞赛演示」的原文或明确标注为研究用途；
- 拿不到的，降级为「仅本地实验，不进入提交包」。

## 4. 结论（待填）

| 组件 | 许可证 | 结论 | 备注 |
|---|---|---|---|
| TarDAL 代码 | GPL-3.0 | 可用 | 官方仓库与本地 fork 的 `LICENSE` 均为 GPL-3.0；对外分发衍生部分需遵循 GPL，材料单列。来源：<https://github.com/JinyuanLiu-CV/TarDAL> |
| TarDAL 权重 | 随仓库 GPL-3.0（未见单独条款） | 可用 | 权重从 Releases 获取，仓库未另附权重许可；按同一许可处理，离线包内保留 LICENSE。 |
| YOLOX | Apache-2.0 | 可用 | 代码仓库标注 Apache-2.0，预训练权重未见单独条款；保留 NOTICE 与许可证副本。来源：<https://github.com/Megvii-BaseDetection/YOLOX> |
| Qwen2.5-VL-3B-Instruct | Qwen Research License（仅非商业） | 仅非商业演示 | HF 模型卡 `license_name=qwen-research`；许可正文限“FOR NON-COMMERCIAL PURPOSES ONLY”，商用需向阿里申请。非商业比赛可用，提交包必须附许可与「Built with Qwen」声明；若赛事要求商用授权，改用 7B（Apache-2.0）或取得授权。来源：<https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct> |
| Qwen2.5-VL-7B-Instruct | Apache-2.0 | 可用 | HF API `license=apache-2.0`；显存需求高于 3B，作为商用备选。来源：<https://huggingface.co/Qwen/Qwen2.5-VL-7B-Instruct> |
| LLVIP | 非商业研究许可 | 可用于非商业演示 | 仅限 academic / non-academic 的 non-commercial 用途；使用需引用 LLVIP 论文并接受其 Term of Use；禁止商用与识别个人。来源：<https://github.com/bupt-ai-cz/LLVIP> |
| M3FD | **未找到明确数据集许可** | 仅本地实验 | TarDAL README 只给下载链接与联系方式，未声明数据许可；不满足“只用有明确许可的公开数据集”，不进入提交包，除非作者书面授权。来源：<https://github.com/JinyuanLiu-CV/TarDAL#m3fd-dataset> |

## 5. 后果

- 演示数据固定用 LLVIP；提交材料加引用与「非商业用途」说明，不再使用 M3FD。
- Qwen2.5-VL-3B 的研究许可与 8 GB Ollama 路径绑定：只对非商业赛事成立。若规则要求商用授权，切 7B（Apache-2.0）或走官方授权，显存与耗时结论需重测。
- TarDAL 的 GPL-3.0 已由 D-001 覆盖；YOLOX 只需保留 Apache-2.0 许可证与 NOTICE。
- 以上是工程合规核对，不构成法律意见；最终由赛事规则与组委会答复确认。

