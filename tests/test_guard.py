"""护栏：双信号（关键词分 + 语义分）判定，不需要真实大模型。"""

from src.guard import VEC_HIGH, VEC_LOW, check_scope


class _Boom:
    """一旦被调用就报错——用来证明某些分支不会调模型。"""

    class chat:  # noqa: N801
        class completions:  # noqa: N801
            @staticmethod
            def create(**kwargs):
                raise AssertionError("这个分支不应该调用大模型")


def test_vector_high_passes_without_llm():
    """口语问法：关键词分很低，但语义高 → 直接放行（这是之前漏掉的场景）。"""
    ok, why = check_scope("东西坏了怎么办", [{"score": 3.4}], _Boom(), vector_score=VEC_HIGH)
    assert ok is True
    assert "语义" in why


def test_both_weak_refused_without_llm():
    """关键词弱 + 语义也弱 → 直接拒答，不调模型。"""
    ok, why = check_scope("今天天气怎么样", [{"score": 3.0}], _Boom(), vector_score=VEC_LOW - 0.01)
    assert ok is False
    assert "偏低" in why


def test_keyword_high_passes():
    ok, _ = check_scope("这个怎么算", [{"score": 9.5}], _Boom(), vector_score=0.0)
    assert ok is True


def test_scope_keyword_passes():
    ok, why = check_scope("违约金怎么计算", [], _Boom(), vector_score=0.0)
    assert ok is True
    assert "关键词" in why


def test_no_vector_signal_keeps_old_behavior():
    """没传语义分时（例如未开启向量检索），退化为纯阈值判断。"""
    ok, why = check_scope("这个怎么算", [{"score": 2.0}], _Boom())
    assert ok is False
    assert "偏低" in why
