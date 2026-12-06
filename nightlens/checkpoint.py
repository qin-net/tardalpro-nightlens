"""断点续跑：JSONL 追加、截断尾行恢复与原子 manifest 写入。"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class CheckpointError(RuntimeError):
    """日志中间出现坏行；最后一行坏行视为 kill 导致的截断。"""


def read_jsonl(path: Path) -> tuple[dict[str, Any], ...]:
    """读取 JSONL；中间坏行报错，末尾坏行（写入中断）直接忽略。"""
    if not path.exists():
        return ()

    lines = path.read_text(encoding="utf-8").splitlines()
    indexes = [index for index, line in enumerate(lines) if line.strip()]
    last = indexes[-1] if indexes else None
    records: list[dict[str, Any]] = []
    for index in indexes:
        try:
            payload = json.loads(lines[index])
        except json.JSONDecodeError as exc:
            if index == last:
                continue
            raise CheckpointError(f"{path}:{index + 1}: invalid JSON") from exc
        if not isinstance(payload, dict):
            if index == last:
                continue
            raise CheckpointError(f"{path}:{index + 1}: expected a JSON object")
        records.append(payload)
    return tuple(records)


def _drop_partial_tail(path: Path) -> None:
    """若上次写入停在半行，截掉最后一个换行符之后的内容。"""
    if not path.exists() or path.stat().st_size == 0:
        return
    with path.open("rb+") as handle:
        handle.seek(0, os.SEEK_END)
        position = handle.tell()
        while position > 0:
            position -= 1
            handle.seek(position)
            if handle.read(1) == b"\n":
                handle.truncate(position + 1)
                return
        handle.truncate(0)


def append_jsonl(path: Path, record: Mapping[str, Any]) -> None:
    """先修复半行，再追加一条并 fsync，保证 kill 后仍可续跑。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    _drop_partial_tail(path)
    line = json.dumps(dict(record), ensure_ascii=False, sort_keys=True) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def write_json_atomic(path: Path, payload: Any) -> None:
    """同目录临时文件 + os.replace；中途失败不留下半个 manifest。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)


class ResumeLog:
    """按业务主键判断已完成项；重复追加默认跳过。"""

    def __init__(self, path: Path, *, key: str = "clip_id") -> None:
        self.path = path
        self.key = key
        self._completed = {
            str(record[key]) for record in read_jsonl(path) if key in record
        }

    @property
    def completed(self) -> frozenset[str]:
        return frozenset(self._completed)

    def is_done(self, value: str) -> bool:
        return str(value) in self._completed

    def append(self, record: Mapping[str, Any]) -> None:
        if self.key not in record:
            raise KeyError(self.key)
        append_jsonl(self.path, record)
        self._completed.add(str(record[self.key]))

    def append_unique(self, record: Mapping[str, Any]) -> bool:
        if self.key not in record:
            raise KeyError(self.key)
        if self.is_done(str(record[self.key])):
            return False
        self.append(record)
        return True
