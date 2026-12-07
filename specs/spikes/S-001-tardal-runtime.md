# S-001 TarDAL 在演示机上的可复现性

- 状态：**阻塞**（未做；2026-12-07 已按第 5 节先启用 classical 融合，TarDAL 入口保留）
- 阻塞谁：001 切片的完成定义
- 判定人：谁跑谁知道，结果贴第 4 节

## 1. 要回答的问题

`pipeline/fuse.py` 在演示机上能不能稳定产出融合图？版本组合是哪一套？断网时会不会静默降级？

## 2. 已知事实（来自仓库，未实测）

| 项 | 现状 | 风险 |
|---|---|---|
| 许可证 | `LICENSE` = GPL-3.0 | 见 D-001 |
| 设备 | `fuse.py` 只判 `cuda` / `cpu`，无 `mps` | Mac 上落 CPU，耗时无参考价值 |
| 权重 | 缺失时从 GitHub Releases 下载 `tardal-dt.pth`、`mask-u2.pth` | **断网必挂**，见 D-002 |
| 依赖 | `torch>=1.9`、`kornia>=0.6.8`、`opencv-python`、`PyYAML` | 下限太宽，必须钉版本 |
| 融合实现 | TarDAL 输出后与可见光按显著性 mask 做二次混合，`alpha=0.8` 硬编码 | 结果不是纯 TarDAL，材料要写清 |
| 后端 | Flask 单请求内同步跑两模型 | 见 D-004 / D-005 |

## 3. 怎么做

1. 在演示机建干净 venv，按 `requirements.txt` 装，记录 `pip freeze`。
2. 预置权重到 `weights/v1/`，记录两个 `.pth` 的 sha256。
3. 断网（关掉网络或不给外网），跑 `python infer.py --cfg config/official/infer/tardal-dt.yaml`，用 LLVIP 单对 640×512。
4. 连跑 5 次，记录每张耗时、显存峰值、输出 sha256。
5. 再跑一次「删掉权重」的情况，确认报错是明确的而不是超时。

## 4. 结论（待填）

| 项 | 实测值 |
|---|---|
| 机器 / 显卡 / 显存 | |
| 驱动 / CUDA / torch | |
| 单张耗时（5 次中位数） | |
| 显存峰值 | |
| 5 次输出 sha256 是否一致 | |
| 断网 + 缺权重时的表现 | |
| 结论 | 已验证 / 未验证 |

## 5. 不通过的替代路径

改用经典融合（Laplacian 金字塔或加权融合），链路不变。写进 D-001 的补充记录，材料改为「融合使用经典方法，重点在可信复核」。**不要花第二周去调 TarDAL。**

> 2026-12-07 已执行：D-012 + `nightlens/fuse.py` 的 `classical-laplacian` 默认后端；TarDAL 保留 `TarDALFusion` 入口。S-001 仍需在演示机补齐 TarDAL 的耗时/显存/一致性，供正式后端切换。

