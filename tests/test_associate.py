from nightlens.associate import AssociateConfig, Box, associate


def _box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    cls: str = "person",
    score: float = 0.9,
    source: str = "vi",
) -> Box:
    return Box(box=(x1, y1, x2, y2), score=score, cls=cls, source=source)


def test_double_source_creates_one_candidate() -> None:
    vi = _box(100, 100, 150, 200, source="vi")
    ir = _box(102, 101, 151, 199, source="ir")

    candidates = associate([vi], [ir], [], clip_id="clip01")

    assert len(candidates) == 1
    candidate = candidates[0]
    assert set(candidate.support) == {"vi", "ir"}
    assert candidate.n_independent == 2
    assert candidate.derived == {"fused": False}
    assert candidate.thr_used == {"vi": 0.35, "ir": 0.30}


def test_single_ir_candidate_is_kept() -> None:
    ir = _box(100, 100, 150, 200, source="ir")

    candidates = associate([], [ir], [], clip_id="clip01")

    assert len(candidates) == 1
    assert set(candidates[0].support) == {"ir"}
    assert candidates[0].n_independent == 1


def test_fused_only_does_not_create_candidate() -> None:
    fused = _box(100, 100, 150, 200, source="fused")

    candidates = associate([], [], [fused], clip_id="clip01")

    assert candidates == []


def test_three_way_keeps_two_independent_and_marks_fused() -> None:
    vi = _box(100, 100, 150, 200, source="vi")
    ir = _box(102, 101, 151, 199, source="ir")
    fused = _box(101, 100, 150, 200, source="fused")

    candidates = associate([vi], [ir], [fused], clip_id="clip01")

    assert len(candidates) == 1
    assert candidates[0].n_independent == 2
    assert candidates[0].derived == {"fused": True}


def test_fused_box_marks_single_source_candidate() -> None:
    ir = _box(100, 100, 150, 200, source="ir")
    fused = _box(100, 100, 150, 200, source="fused")

    candidates = associate([], [ir], [fused], clip_id="clip01")

    assert len(candidates) == 1
    assert candidates[0].n_independent == 1
    assert candidates[0].derived == {"fused": True}


def test_class_mismatch_does_not_match() -> None:
    vi = _box(100, 100, 150, 200, cls="person", source="vi")
    ir = _box(100, 100, 150, 200, cls="vehicle", source="ir")

    candidates = associate([vi], [ir], [], clip_id="clip01")

    assert len(candidates) == 2
    assert {c.n_independent for c in candidates} == {1}


def test_far_apart_boxes_do_not_match() -> None:
    vi = _box(0, 0, 20, 40, source="vi")
    ir = _box(200, 200, 220, 240, source="ir")

    candidates = associate([vi], [ir], [], clip_id="clip01")

    assert len(candidates) == 2


def test_small_box_is_dropped() -> None:
    tiny = _box(100, 100, 105, 105, source="vi")
    ir = _box(100, 100, 150, 200, source="ir")

    candidates = associate([tiny], [ir], [], clip_id="clip01")

    assert len(candidates) == 1
    assert set(candidates[0].support) == {"ir"}


def test_config_thresholds_are_used() -> None:
    vi = _box(100, 100, 150, 200, source="vi")
    ir = _box(120, 120, 170, 220, source="ir")  # IoU 约 0.14
    config = AssociateConfig(iou_threshold=0.9, max_center_distance=0.0)

    candidates = associate([vi], [ir], [], clip_id="clip01", config=config)

    assert len(candidates) == 2
    assert {c.n_independent for c in candidates} == {1}
