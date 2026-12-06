from nightlens.rank import RankItem, rank


def _item(
    item_id: str,
    *,
    level: str = "mid",
    support: tuple[str, ...] = ("vi", "ir"),
    area: float = 100.0,
    ts: str = "2026-01-01T00:00:00",
) -> RankItem:
    return RankItem(
        id=item_id,
        level=level,
        support=frozenset(support),
        box_area=area,
        ts=ts,
    )


def test_level_order_is_high_mid_pending() -> None:
    items = [
        _item("p", level="pending"),
        _item("h", level="high"),
        _item("n", level="normal"),
        _item("m", level="mid"),
    ]

    result = rank(items, budget=20)

    assert [item.id for item in result.queue] == ["h", "m", "p"]
    assert [item.id for item in result.normal] == ["n"]


def test_single_ir_ranks_before_double_source() -> None:
    items = [
        _item("double", support=("vi", "ir")),
        _item("ir_only", support=("ir",)),
        _item("vi_only", support=("vi",)),
    ]

    result = rank(items, budget=20)

    assert [item.id for item in result.queue] == ["ir_only", "double", "vi_only"]


def test_larger_box_ranks_first_within_same_level() -> None:
    items = [
        _item("small", area=10.0),
        _item("large", area=1000.0),
    ]

    result = rank(items, budget=20)

    assert [item.id for item in result.queue] == ["large", "small"]


def test_earlier_timestamp_breaks_tie() -> None:
    items = [
        _item("late", ts="2026-01-01T02:00:00"),
        _item("early", ts="2026-01-01T01:00:00"),
    ]

    result = rank(items, budget=20)

    assert [item.id for item in result.queue] == ["early", "late"]


def test_budget_limits_non_high_items() -> None:
    items = [_item("m1"), _item("m2"), _item("m3")]

    result = rank(items, budget=2)

    assert [item.id for item in result.queue] == ["m1", "m2"]
    assert [item.id for item in result.deferred] == ["m3"]
    assert result.over_budget is False


def test_high_risk_all_enter_queue_even_over_budget() -> None:
    items = [_item(f"h{i:02d}", level="high", ts=f"2026-01-01T00:{i:02d}:00") for i in range(25)]

    result = rank(items, budget=20)

    assert len(result.queue) == 25
    assert result.over_budget is True
    assert result.suggestion is not None
    assert "h00/h01/h02" in result.suggestion


def test_high_risk_consumes_budget_before_mid() -> None:
    items = [
        _item("h1", level="high"),
        _item("h2", level="high"),
        _item("m1"),
        _item("m2"),
        _item("m3"),
    ]

    result = rank(items, budget=3)

    assert [item.id for item in result.queue] == ["h1", "h2", "m1"]
    assert [item.id for item in result.deferred] == ["m2", "m3"]


def test_normal_items_are_not_queued() -> None:
    result = rank([_item("n1", level="normal")], budget=20)

    assert result.queue == ()
    assert [item.id for item in result.normal] == ["n1"]


def test_empty_input_is_not_over_budget() -> None:
    result = rank([], budget=20)

    assert result.queue == ()
    assert result.deferred == ()
    assert result.normal == ()
    assert result.over_budget is False
    assert result.suggestion is None


def test_identical_priority_is_stable_by_id() -> None:
    result = rank([_item("b"), _item("a")], budget=20)

    assert [item.id for item in result.queue] == ["a", "b"]
