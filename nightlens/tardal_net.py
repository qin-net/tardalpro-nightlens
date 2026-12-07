"""TarDAL 融合生成器网络（GPL-3.0）。

架构与权重来自 TarDAL（CVPR 2022）：
- 上游：https://github.com/JinyuanLiu-CV/TarDAL
- 本仓库核对来源：https://github.com/NorthBridgeAthlon64/TarDAL-Poss
  commit 402b7c27bbfdf3a5c813e348e583706fb8b36614
- 许可：GNU GPL v3，见 ``vendor/tardal/LICENSE``

这里只保留推理需要的生成器；判别器、训练损失与数据加载不进入运行时。
"""

from __future__ import annotations

from torch import Tensor, cat, nn


class TardalGenerator(nn.Module):
    """红外 + 可见光亮度通道 -> 融合亮度通道（单通道，值域约 [-1, 1]）。"""

    def __init__(self, dim: int = 32, depth: int = 3) -> None:
        super().__init__()
        self.depth = depth

        self.encoder = nn.Sequential(
            nn.Conv2d(2, dim, (3, 3), (1, 1), 1),
            nn.BatchNorm2d(dim),
            nn.ReLU(),
        )

        self.dense = nn.ModuleList(
            [
                nn.Sequential(
                    nn.Conv2d(dim * (index + 1), dim, (3, 3), (1, 1), 1),
                    nn.BatchNorm2d(dim),
                    nn.ReLU(),
                )
                for index in range(depth)
            ]
        )

        self.fuse = nn.Sequential(
            nn.Sequential(
                nn.Conv2d(dim * (depth + 1), dim * 4, (3, 3), (1, 1), 1),
                nn.ReLU(),
            ),
            nn.Sequential(
                nn.Conv2d(dim * 4, dim * 2, (3, 3), (1, 1), 1),
                nn.BatchNorm2d(dim * 2),
                nn.ReLU(),
            ),
            nn.Sequential(
                nn.Conv2d(dim * 2, dim, (3, 3), (1, 1), 1),
                nn.BatchNorm2d(dim),
                nn.ReLU(),
            ),
            nn.Sequential(
                nn.Conv2d(dim, 1, (3, 3), (1, 1), 1),
                nn.Tanh(),
            ),
        )

    def forward(self, ir: Tensor, vi: Tensor) -> Tensor:
        source = cat([ir, vi], dim=1)
        features = self.encoder(source)
        for index in range(self.depth):
            features = cat([features, self.dense[index](features)], dim=1)
        return self.fuse(features)


__all__ = ["TardalGenerator"]
