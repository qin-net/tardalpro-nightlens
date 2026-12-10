"""融合后端：默认经典 Laplacian 金字塔，TarDAL 为正式算法后端。

经典方法不依赖 torch/GPU/权重，断网也能出图，因此仍做默认。TarDAL
后端在本地存在 ``tardal-dt.pth`` 且装有 torch 时可用，CPU 推理；
缺少任一条件时显式不可用，batch 退出 3，不做静默回退。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from nightlens.manifest import ALPHA


class FusionUnavailable(RuntimeError):
    """请求的融合后端不可用；消息应能直接展示给操作员。"""


class FusionBackend(Protocol):
    name: str

    @property
    def available(self) -> bool: ...

    def fuse(self, ir_path: Path, vi_path: Path) -> np.ndarray: ...


def _read_color(path: Path) -> np.ndarray:
    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"cannot read image: {path}")
    return image


def _laplacian_pyramid(image: np.ndarray, levels: int) -> list[np.ndarray]:
    gaussian = [image]
    for _ in range(levels - 1):
        gaussian.append(cv2.pyrDown(gaussian[-1]))

    pyramid = [gaussian[-1]]
    for index in range(len(gaussian) - 1, 0, -1):
        finer = gaussian[index - 1]
        up = cv2.pyrUp(
            gaussian[index], dstsize=(finer.shape[1], finer.shape[0])
        )
        pyramid.append(finer - up)
    return pyramid


class ClassicalFusion:
    """可见光与红外的 Laplacian 金字塔融合，确定性、无外部权重。"""

    name = "classical-laplacian"
    available = True

    def __init__(self, alpha: float = ALPHA, *, levels: int | None = None) -> None:
        if not 0.0 <= alpha <= 1.0:
            raise ValueError(f"alpha must be within [0, 1], got {alpha}")
        if levels is not None and levels < 1:
            raise ValueError(f"levels must be >= 1, got {levels}")
        self.alpha = alpha
        self.levels = levels

    def _level_count(self, height: int, width: int) -> int:
        if self.levels is not None:
            return self.levels
        # 每层减半，最多 4 层；小图也至少保留顶层。
        return max(1, min(4, int(np.log2(max(1, min(height, width))))))

    def fuse(self, ir_path: Path, vi_path: Path) -> np.ndarray:
        ir = _read_color(ir_path)
        vi = _read_color(vi_path)
        if ir.shape[:2] != vi.shape[:2]:
            ir = cv2.resize(
                ir, (vi.shape[1], vi.shape[0]), interpolation=cv2.INTER_AREA
            )

        ir_f = ir.astype(np.float32)
        vi_f = vi.astype(np.float32)
        levels = self._level_count(vi.shape[0], vi.shape[1])
        ir_pyramid = _laplacian_pyramid(ir_f, levels)
        vi_pyramid = _laplacian_pyramid(vi_f, levels)

        # 顶层按 alpha 偏向可见光；细节层逐像素取绝对值更大的系数。
        fused = [self.alpha * vi_pyramid[0] + (1.0 - self.alpha) * ir_pyramid[0]]
        for ir_detail, vi_detail in zip(ir_pyramid[1:], vi_pyramid[1:]):
            fused.append(
                np.where(
                    np.abs(ir_detail) >= np.abs(vi_detail),
                    ir_detail,
                    vi_detail,
                )
            )

        current = fused[0]
        for detail in fused[1:]:
            up = cv2.pyrUp(
                current, dstsize=(detail.shape[1], detail.shape[0])
            )
            current = up + detail

        return np.clip(np.rint(current), 0, 255).astype(np.uint8)


TARDAL_WEIGHT_NAMES = ("tardal-dt.pth", "tardal.pth")
TARDAL_MAX_SIDE = 1024


def _torch_available() -> bool:
    return importlib.util.find_spec("torch") is not None


def _cuda_available() -> bool:
    if not _torch_available():
        return False
    import torch

    return bool(torch.cuda.is_available())


def _find_tardal_weight(weights_dir: Path | None) -> Path | None:
    """只在本地找 ``tardal-dt.pth``；绝不下载，也绝不从网络补权重。"""
    if weights_dir is not None:
        candidate = Path(weights_dir)
        if candidate.is_file():
            return candidate
        roots = [candidate]
    else:
        roots = [Path(__file__).resolve().parents[1] / "weights"]

    for root in roots:
        for name in TARDAL_WEIGHT_NAMES:
            for path in (root / name, root / "v1" / name):
                if path.is_file():
                    return path
        if root.is_dir():
            for name in TARDAL_WEIGHT_NAMES:
                matches = sorted(root.rglob(name))
                if matches:
                    return matches[0]
    return None


class TarDALFusion:
    """TarDAL-DT 融合：加载本地权重，在 CPU 上推理，结果确定性可复现。

    这是正式算法后端，但不改变默认值：``--backend classical`` 仍是零依赖
    兜底。缺少 torch 或权重时 ``available=False``，batch 会显式退出 3，
    不做静默回退。
    """

    name = "tardal"

    def __init__(
        self,
        weights_dir: Path | None = None,
        *,
        max_side: int = TARDAL_MAX_SIDE,
        device: str = "cpu",
    ) -> None:
        if max_side < 1:
            raise ValueError(f"max_side must be >= 1, got {max_side}")
        if device not in {"cpu", "cuda"}:
            raise ValueError(f"device must be 'cpu' or 'cuda', got {device!r}")
        if device == "cuda" and not _cuda_available():
            raise FusionUnavailable(
                "TarDAL device 'cuda' requested but torch.cuda is not available; "
                "run with --device cpu"
            )
        self.weights_dir = Path(weights_dir) if weights_dir is not None else None
        self.max_side = max_side
        self.device = device
        self._weight_path = _find_tardal_weight(self.weights_dir)
        self._model: Any | None = None
        if self.available:
            self._load()

    @property
    def available(self) -> bool:
        return self._weight_path is not None and _torch_available()

    @property
    def unavailable_reason(self) -> str:
        if self._weight_path is None:
            return (
                "TarDAL weight not found; expected tardal-dt.pth under "
                f"{self.weights_dir or 'weights/'} (offline, no download)"
            )
        if not _torch_available():
            return (
                "TarDAL runtime requires torch; install the optional "
                "detect dependencies before using --backend tardal"
            )
        return ""

    def _load(self) -> None:
        import torch

        from nightlens.tardal_net import TardalGenerator

        assert self._weight_path is not None
        model = TardalGenerator()
        try:
            state = torch.load(
                self._weight_path, map_location=self.device, weights_only=True
            )
        except TypeError:  # pragma: no cover - old torch without weights_only
            state = torch.load(self._weight_path, map_location=self.device)
        except Exception as exc:
            raise FusionUnavailable(
                f"TarDAL checkpoint could not be loaded: {exc}"
            ) from exc

        if isinstance(state, dict) and "fuse" in state:
            state = state["fuse"]
        if not isinstance(state, dict):
            raise FusionUnavailable(
                "TarDAL checkpoint must be a state_dict or contain a 'fuse' state_dict"
            )
        state = {key: value for key, value in state.items() if key != "use_eval"}
        try:
            model.load_state_dict(state)
        except (RuntimeError, TypeError) as exc:
            raise FusionUnavailable(
                f"TarDAL checkpoint is incompatible with the generator: {exc}"
            ) from exc
        model.eval()
        model.to(self.device)
        self._model = model

    def fuse(self, ir_path: Path, vi_path: Path) -> np.ndarray:
        if self._model is None:
            raise FusionUnavailable(self.unavailable_reason)
        import torch

        ir = cv2.imread(str(ir_path), cv2.IMREAD_GRAYSCALE)
        vi = cv2.imread(str(vi_path), cv2.IMREAD_COLOR)
        if ir is None:
            raise ValueError(f"cannot read image: {ir_path}")
        if vi is None:
            raise ValueError(f"cannot read image: {vi_path}")
        if ir.shape[:2] != vi.shape[:2]:
            ir = cv2.resize(
                ir, (vi.shape[1], vi.shape[0]), interpolation=cv2.INTER_AREA
            )

        original_height, original_width = vi.shape[:2]
        resized = False
        height, width = original_height, original_width
        longest = max(height, width)
        if longest > self.max_side:
            scale = self.max_side / longest
            width = max(1, round(width * scale))
            height = max(1, round(height * scale))
            ir = cv2.resize(ir, (width, height), interpolation=cv2.INTER_AREA)
            vi = cv2.resize(vi, (width, height), interpolation=cv2.INTER_AREA)
            resized = True

        # TarDAL 在 YCbCr 空间融合：IR 与 VI 的 Y 通道进网络，色度沿用 VI。
        ycrcb = cv2.cvtColor(vi, cv2.COLOR_BGR2YCrCb)
        ir_tensor = torch.from_numpy(
            np.ascontiguousarray(ir, dtype=np.float32) / 255.0
        )[None, None].to(self.device)
        vi_tensor = torch.from_numpy(
            np.ascontiguousarray(ycrcb[:, :, 0], dtype=np.float32) / 255.0
        )[None, None].to(self.device)
        with torch.inference_mode():
            fused = self._model(ir_tensor, vi_tensor)
        fused_y = (
            fused[0, 0]
            .detach()
            .clamp(0.0, 1.0)
            .cpu()
            .numpy()
        )
        ycrcb_out = np.empty((height, width, 3), dtype=np.uint8)
        ycrcb_out[:, :, 0] = np.clip(np.rint(fused_y * 255.0), 0, 255).astype(
            np.uint8
        )
        ycrcb_out[:, :, 1:] = ycrcb[:, :, 1:]
        result = cv2.cvtColor(ycrcb_out, cv2.COLOR_YCrCb2BGR)

        if resized:
            result = cv2.resize(
                result,
                (original_width, original_height),
                interpolation=cv2.INTER_LINEAR,
            )
        return result


def make_backend(
    name: str, *, weights_dir: Path | None = None, device: str = "cpu"
) -> FusionBackend:
    if name == "classical":
        return ClassicalFusion()
    if name == "tardal":
        return TarDALFusion(weights_dir, device=device)
    raise FusionUnavailable(f"unknown fusion backend: {name!r}")
