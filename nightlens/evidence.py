"""证据寻址：只允许白名单目录内的 evidence_id 文件，拒绝路径穿越。"""

from __future__ import annotations

from pathlib import Path

from nightlens.crop import is_valid_evidence_id


class EvidenceNotFound(LookupError):
    """证据不存在、id 非法或解析结果逃出白名单目录（统一拒答）。"""


class EvidenceStore:
    """以目录为白名单，按 `{evidence_id}.png` 解析裁剪图。"""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def resolve(self, evidence_id: str) -> Path:
        if not is_valid_evidence_id(evidence_id):
            raise EvidenceNotFound(evidence_id)
        path = (self.root / f"{evidence_id}.png").resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise EvidenceNotFound(evidence_id)
        return path
