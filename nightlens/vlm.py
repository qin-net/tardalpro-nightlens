"""VLM 后端选择与定级接入：只认本地服务，禁止运行时下载。"""

from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from nightlens.crop import CropResult
from nightlens.grade import GradeCandidate, GradeResult, grade
from nightlens.verify import VERIFY_QUESTION, VerifyItem, VerifyResult, VlmClient, verify

OLLAMA_MODEL = "qwen2.5vl:3b"
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
TRANSFORMERS_MIN_VRAM_GB = 12.0
_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CONFIRM_LABELS = frozenset({"person", "vehicle", "animal_or_heat"})


class BackendUnavailableError(RuntimeError):
    """后端不可用；不自动下载、不静默降级。"""


class WeightsMissingError(BackendUnavailableError):
    """本地权重缺失或为空。"""


def choose_backend(vram_gb: float) -> str:
    """显存 ≥ 12 GB 走进程内 bf16，否则走 Ollama q4（D-007 演示机为准）。"""
    return "transformers" if vram_gb >= TRANSFORMERS_MIN_VRAM_GB else "ollama"


def to_vlm_label(results: Sequence[VerifyResult]) -> str:
    """任一张裁剪确认即算确认；否则记 unknown（技术失败与看不清都算）。"""
    if not results:
        return "not_run"
    if any(result.label in CONFIRM_LABELS for result in results):
        return "confirm"
    return "unknown"


def apply_verification(
    candidate: GradeCandidate, results: Sequence[VerifyResult]
) -> GradeCandidate:
    merged = list(candidate.evidence_ids)
    merged.extend(result.evidence_id for result in results)
    return replace(
        candidate,
        vlm=to_vlm_label(results),
        evidence_ids=tuple(dict.fromkeys(merged)),
    )


def verify_and_grade(
    candidate: GradeCandidate,
    crops: Sequence[CropResult],
    client: VlmClient,
    *,
    question: str = VERIFY_QUESTION,
    tool_ver: str = "",
) -> GradeResult | None:
    """裁剪结果 → VLM 一票 → grade()；定级规则仍只来自 grade.py。"""
    items = [
        VerifyItem(candidate_id=candidate.id, crop=crop)
        for crop in crops
    ]
    results = verify(items, client, question=question, tool_ver=tool_ver)
    return grade(apply_verification(candidate, results))


def run_vlm_stage(
    candidates: Sequence[GradeCandidate],
    crops_by_candidate: Mapping[str, Sequence[CropResult]],
    client: VlmClient | None,
    *,
    enabled: bool = True,
    question: str = VERIFY_QUESTION,
    limit: int = 30,
    tool_ver: str = "",
) -> tuple[GradeCandidate, ...]:
    """整批复核阶段；--no-vlm 时强制 not_run，预算按整批候选共享。"""
    if not enabled or client is None:
        return tuple(replace(candidate, vlm="not_run") for candidate in candidates)

    items = [
        VerifyItem(candidate_id=candidate.id, crop=crop)
        for candidate in candidates
        for crop in crops_by_candidate.get(candidate.id, ())
    ]
    results = verify(
        items, client, question=question, limit=limit, tool_ver=tool_ver
    )
    by_candidate: dict[str, list[VerifyResult]] = {}
    for result in results:
        by_candidate.setdefault(result.candidate_id, []).append(result)

    return tuple(
        apply_verification(candidate, by_candidate.get(candidate.id, ()))
        for candidate in candidates
    )


def encode_png(image: np.ndarray) -> str:
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("failed to encode crop as png")
    return base64.b64encode(buffer.tobytes()).decode("ascii")


def build_ollama_request(
    image: np.ndarray, question: str, *, model: str = OLLAMA_MODEL
) -> dict:
    return {
        "model": model,
        "prompt": question,
        "images": [encode_png(image)],
        "stream": False,
        "options": {"temperature": 0},
    }


def parse_ollama_response(payload: dict) -> str:
    response = payload.get("response")
    if not isinstance(response, str) or not response.strip():
        raise ValueError("ollama response missing text")
    return response


def _validate_url(url: str) -> None:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "http" or parsed.hostname not in _ALLOWED_HOSTS:
        raise ValueError(f"VLM service must listen on loopback over http: {url}")


class OllamaClient:
    """8 GB 显存路径：本机 Ollama q4 服务，超时由 HTTP 层截断。"""

    def __init__(
        self,
        *,
        model: str = OLLAMA_MODEL,
        url: str = OLLAMA_URL,
        timeout: float = 10.0,
    ) -> None:
        _validate_url(url)
        self._model = model
        self._url = url
        self._timeout = timeout

    def describe(self, image: np.ndarray, question: str) -> str:
        body = json.dumps(
            build_ollama_request(image, question, model=self._model)
        ).encode("utf-8")
        request = urllib.request.Request(
            self._url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return parse_ollama_response(payload)

    def __call__(self, image: np.ndarray, question: str) -> str:
        return self.describe(image, question)


def _weights_present(weights_dir: Path | None) -> bool:
    if weights_dir is None or not weights_dir.is_dir():
        return False
    return any(path.is_file() for path in weights_dir.rglob("*"))


def make_client(
    backend: str,
    *,
    weights_dir: Path | None = None,
    model: str = OLLAMA_MODEL,
    url: str = OLLAMA_URL,
    timeout: float = 10.0,
) -> VlmClient:
    """构造后端客户端；transformers 路径必须在演示机接好，缺失时明确报错。"""
    if backend == "ollama":
        return OllamaClient(model=model, url=url, timeout=timeout)
    if backend == "transformers":
        if not _weights_present(weights_dir):
            raise WeightsMissingError(
                f"local weights missing or empty: {weights_dir}"
            )
        raise BackendUnavailableError(
            "in-process transformers backend is not wired on this machine; "
            "run on the demo GPU per S-001 or use the Ollama backend"
        )
    raise ValueError(f"unknown VLM backend: {backend!r}")
