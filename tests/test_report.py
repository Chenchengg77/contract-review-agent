"""报告渲染：人工调整标记等。"""

from src.report import generate_markdown


def _j(**kw):
    base = {
        "clause": "违约责任",
        "verdict": "偏离",
        "severity": "高",
        "reason": "违约金按日千分之五且未设上限，明显偏高",
        "evidence": "第六条 违约责任",
    }
    base.update(kw)
    return base


CLAUSES = [{"name": "违约责任", "must_contain": [], "red_flags": [], "standard_text": ""}]


def test_report_marks_human_adjusted():
    md = generate_markdown("t.docx", [_j(human_adjusted=True)], CLAUSES)
    assert "人工调整" in md


def test_report_without_adjustment_has_no_mark():
    md = generate_markdown("t.docx", [_j()], CLAUSES)
    assert "人工调整" not in md
