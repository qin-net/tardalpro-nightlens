import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import numpy as np
import pytest

from nightlens.crop import CropResult
from nightlens.grade import GradeCandidate
from nightlens.verify import VERIFY_QUESTION, VerifyResult
from nightlens.vlm import (
    BackendUnavailableError,
    OllamaClient,
    WeightsMissingError,
    apply_verification,
    build_ollama_request,
    choose_backend,
    make_client,
    parse_ollama_response,
    to_vlm_label,
    verify_and_grade,
)


def _candidate(*, q_pair: str = "ok") -> GradeCandidate:
    return GradeCandidate(
        id="C1",
        q_pair=q_pair,
        support=frozenset({"ir"}),
        n_independent=1,
        evidence_ids=("E0",),
    )


def _crop(evidence_id: str = "E1") -> CropResult:
    return CropResult(
        evidence_id=evidence_id,
        crop_sha256="0" * 64,
        image=np.zeros((8, 8, 3), dtype=np.uint8),
        box=(0, 0, 8, 8),
        source="ir",
    )


def _result(label: str, evidence_id: str = "E1") -> VerifyResult:
    return VerifyResult(candidate_id="C1", evidence_id=evidence_id, label=label)


def test_backend_thresholds() -> None:
    assert choose_backend(12.0) == "transformers"
    assert choose_backend(11.9) == "ollama"
    assert choose_backend(8.0) == "ollama"


def test_person_label_confirms_and_lifts_one_level() -> None:
    def client(image: np.ndarray, question: str) -> str:
        return "person"

    result = verify_and_grade(_candidate(), [_crop()], client)

    assert result is not None
    assert result.level == "mid"  # R5 待确认 + 确认 = 中
    assert result.rule == "R6"


def test_unclear_label_is_unknown_and_stays_pending() -> None:
    def client(image: np.ndarray, question: str) -> str:
        return "banana"

    result = verify_and_grade(_candidate(), [_crop()], client)

    assert result is not None
    assert result.level == "pending"
    assert result.rule == "R5"


def test_timeout_is_unknown_and_stays_pending() -> None:
    def client(image: np.ndarray, question: str) -> str:
        raise TimeoutError("10s")

    result = verify_and_grade(_candidate(), [_crop()], client)

    assert result is not None
    assert result.level == "pending"


def test_no_crops_means_not_run() -> None:
    updated = apply_verification(_candidate(), ())

    assert updated.vlm == "not_run"


def test_evidence_ids_are_appended_and_deduped() -> None:
    updated = apply_verification(
        _candidate(),
        (_result("unclear", "E1"), _result("person", "E1"), _result("unclear", "E2")),
    )

    assert updated.evidence_ids == ("E0", "E1", "E2")


def test_any_confirm_wins_over_unclear() -> None:
    assert to_vlm_label((_result("unclear", "E1"), _result("person", "E2"))) == "confirm"
    assert to_vlm_label((_result("unclear", "E1"), _result("unknown", "E2"))) == "unknown"


def test_degraded_cap_still_applies_after_confirm() -> None:
    def client(image: np.ndarray, question: str) -> str:
        return "person"

    result = verify_and_grade(_candidate(q_pair="degraded"), [_crop()], client)

    assert result is not None
    assert result.level == "pending"
    assert "quality_degraded" in result.reason_codes


def test_ollama_request_is_greedy_and_carries_png() -> None:
    request = build_ollama_request(_crop().image, VERIFY_QUESTION)

    assert request["prompt"] == VERIFY_QUESTION
    assert request["stream"] is False
    assert request["options"] == {"temperature": 0}
    raw = base64.b64decode(request["images"][0])
    assert raw.startswith(b"\x89PNG")


def test_ollama_response_must_contain_text() -> None:
    assert parse_ollama_response({"response": "person"}) == "person"
    with pytest.raises(ValueError):
        parse_ollama_response({})


_CAPTURED: list[dict] = []


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        length = int(self.headers["Content-Length"])
        _CAPTURED.append(json.loads(self.rfile.read(length)))
        body = json.dumps({"response": "person"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


def test_ollama_client_round_trip() -> None:
    _CAPTURED.clear()
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/api/generate"
        client = OllamaClient(url=url, timeout=2.0)
        text = client.describe(_crop().image, VERIFY_QUESTION)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)

    assert text == "person"
    assert _CAPTURED[0]["prompt"] == VERIFY_QUESTION
    assert _CAPTURED[0]["stream"] is False


def test_ollama_url_must_be_loopback() -> None:
    with pytest.raises(ValueError):
        OllamaClient(url="http://example.com/api/generate")


def test_transformers_requires_local_weights(tmp_path: Path) -> None:
    with pytest.raises(WeightsMissingError):
        make_client("transformers", weights_dir=tmp_path / "missing")


def test_transformers_without_weights_refuses_to_download(tmp_path: Path) -> None:
    weights = tmp_path / "weights"
    weights.mkdir()
    (weights / "model.safetensors").write_bytes(b"not a real model")

    with pytest.raises(BackendUnavailableError):
        make_client("transformers", weights_dir=weights)
