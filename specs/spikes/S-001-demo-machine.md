# S-001 Windows 演示机性能记录

- 状态：**已验证（CPU-only）**；CUDA 未测
- 机器：Windows 11 家庭中文版 x64（10.0.26300）
- 记录时间：2026-12-08
- 记录人：Windows agent（Claude Code）

## 1. 机器信息

| 项 | 值 |
|---|---|
| CPU | Intel(R) Core(TM) i7-14700HX，20 物理核 / 28 逻辑核 |
| 内存 | 16,944,848,896 字节（约 15.8 GiB / 16 GB） |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU，8188 MiB |
| 驱动 | 616.56（KMD 616.56，CUDA UMD 13.4） |
| CUDA | `torch.cuda.is_available()` = **False**（torch 为 CPU 版） |
| Python | 3.12.13（uv 安装） |
| torch / torchvision | 2.15.0+cpu / 0.29.2+cpu |
| OpenCV | opencv-python-headless 5.1.0.95 |
| uv | 0.11.7 |

## 2. 实测耗时（wall time，每项 3 次，取中位数）

| 实验 | 命令 | 中位数 | 最小 | 最大 |
|---|---|---:|---:|---:|
| classical 融合，10 组 | `python -m nightlens.batch --input data/llvip10/in --out … --qc-profile night --no-resume` | **2408 ms** | 2264 | 2428 |
| TarDAL 融合，10 组（CPU） | 同上 + `--weights weights/v1 --backend tardal` | **19498 ms** | 19097 | 19768 |
| YOLOX 检测，10 组，`--device cpu` | `python -m nightlens.candidates --pairs … --out … --device cpu` | **8503 ms** | 8371 | 8521 |

峰值显存：**未测**（CPU-only，本次未用 CUDA，GPU 无计算负载）。

## 3. 与 Mac 是否可比

**不可横比。** 机器、CPU 指令集（x86 AVX vs Apple Silicon）、torch 构建（CPU vs 平台默认）均不同；本表只记录本机，不作为跨机性能结论。

## 4. 未测项与原因

- **CUDA 检测**：torch 为 PyPI 默认 CPU 版（`2.15.0+cpu`），`cuda.is_available()=False`。按任务单第 9.4 节，不折腾驱动/CUDA，CPU 结果有效，CUDA 记为未测。
- **峰值显存**：同上，无 CUDA 负载，未采样。
- **TarDAL CUDA**：后端当前固定 CPU 推理（`TarDALFusion` 无 device 参数），已知限制，未改代码。

## 5. 结论

NightLens 在 Windows 原生跑通，全链路（融合/检测/简报/入库/Web）功能正确；性能数据为本机 CPU-only 基线，供后续有 CUDA 构建时对比。
