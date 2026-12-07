# S-001 Windows 演示机性能记录

- 状态：**已验证（CPU + CUDA）**
- 机器：Windows 11 家庭中文版 x64（10.0.26300）
- 记录时间：2026-12-08
- 记录人：Windows agent（Claude Code）

## 1. 机器信息

| 项 | 值 |
|---|---|
| CPU | Intel(R) Core(TM) i7-14700HX，20 物理核 / 28 逻辑核 |
| 内存 | 16,944,848,896 字节（约 15.8 GiB / 16 GB） |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU，8188 MiB，compute capability (8, 9) |
| 驱动 | 616.56（KMD 616.56，CUDA UMD 13.4） |
| CUDA | `torch.cuda.is_available()` = **True**（CUDA 13.0） |
| Python | 3.12.13（uv 安装） |
| torch / torchvision | 2.14.1+cu130 / 0.29.1+cu130（CUDA 版，见第 6 节安装方式） |
| OpenCV | opencv-python-headless 5.1.0.95 |
| uv | 0.11.7 |

## 2. 实测耗时（wall time，每项 3 次，取中位数）

| 实验 | 命令 | 中位数 | 最小 | 最大 |
|---|---|---:|---:|---:|
| classical 融合，10 组 | `python -m nightlens.batch --input … --out … --qc-profile night --no-resume` | **2408 ms** | 2264 | 2428 |
| TarDAL 融合，10 组（CPU） | 同上 + `--weights weights/v1 --backend tardal` | **19498 ms** | 19097 | 19768 |
| YOLOX 检测，10 组，`--device cpu` | `python -m nightlens.candidates --pairs … --out … --device cpu` | **8503 ms** | 8371 | 8521 |
| YOLOX 检测，10 组，`--device cuda` | 同上，`--device cuda` | **5717 ms** | 5644 | 7992 |

峰值显存（`--device cuda` 检测）：**3186 MiB**（nvidia-smi 采样 `memory.used` 最大值）。

## 3. 与 Mac 是否可比

**不可横比。** 机器、CPU 指令集（x86 AVX vs Apple Silicon）、GPU 有无、torch 构建均不同；
本表只记录本机，不作为跨机性能结论。

## 4. 未测项与原因

- **TarDAL CUDA**：后端当前固定 CPU 推理（`TarDALFusion` 无 device 参数），已知限制，未改代码；TarDAL 融合仍为 CPU 19498ms。
- 其余（classical / TarDAL / YOLOX CPU / YOLOX CUDA）均已测。

## 5. 结论

NightLens 在 Windows 原生跑通全链路，功能正确；性能记录含 CPU 与 CUDA 两组基线。
YOLOX 检测在 RTX 4060 Laptop 上 CUDA 比 CPU 快约 1.5×（5717ms vs 8503ms，中位数）。

## 6. CUDA 版 torch 安装方式（复现）

`uv.lock` 仍锁定 PyPI 的 CPU 版 torch（Windows 下为 2.15.0+cpu），`uv sync` 不会装 CUDA 版。
本机按以下方式临时装入项目 venv（**不改 pyproject.toml / uv.lock**）：

```powershell
# 1) 从阿里镜像直接下载 wheel（download.pytorch.org 的国内镜像）
#    torch-2.14.1+cu130-cp312-cp312-win_amd64.whl
#    torchvision-0.29.1+cu130-cp312-cp312-win_amd64.whl
# 2) 本地安装
uv pip install <torch.whl> <torchvision.whl> --index-url https://mirrors.aliyun.com/pypi/simple/
```

注意：aliyun 的 `pytorch-wheels/cu130/` 是扁平目录，不能直接当 `--index-url` 用（uv 解析
不到 `+cu130` 版本）；必须下载 wheel 后本地安装。重新 `uv sync` 会回退到 CPU 版 torch。
