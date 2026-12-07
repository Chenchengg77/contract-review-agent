"""LangGraph 接口的权限与生命周期（不调用大模型）。"""

from conftest import unique

from src.workflow import new_app


def test_graph_has_revise_and_confirm_nodes():
    """主链路节点齐全：抽取→判定→修订→确认→报告。"""
    g = new_app().get_graph()
    nodes = set(g.nodes.keys())
    for name in ("parse", "extract", "assess", "revise", "confirm", "report"):
        assert name in nodes, f"缺少节点 {name}"


def _mk(client, prefix="g"):
    name = unique(prefix)
    r = client.post("/api/auth/register", json={"username": name, "password": "pass1234"})
    body = r.json()
    return {"Authorization": f"Bearer {body['token']}"}, body["user"]["id"]


def test_resume_requires_explicit_action(client, new_user):
    """fail-open 防护：不传 action 不能默认「批准」。"""
    headers, _, uid = new_user
    r = client.post(
        "/api/review_graph/resume",
        json={"thread_id": f"rg-{uid}-whatever"},
        headers=headers,
    )
    assert r.status_code == 400
    assert "action" in r.json()["detail"]


def test_resume_rejects_unknown_action(client, new_user):
    headers, _, uid = new_user
    r = client.post(
        "/api/review_graph/resume",
        json={"thread_id": f"rg-{uid}-whatever", "action": "yes"},
        headers=headers,
    )
    assert r.status_code == 400


def test_edit_requires_full_object(client, new_user):
    """改判定必须给完整对象：只传 severity 会造出「低风险 + 高风险理由」的矛盾。"""
    headers, _, uid = new_user
    r = client.post(
        "/api/review_graph/resume",
        json={
            "thread_id": f"rg-{uid}-whatever",
            "action": "edit",
            "changes": {"违约责任": {"severity": "低"}},
        },
        headers=headers,
    )
    assert r.status_code == 400
    assert "完整对象" in r.json()["detail"]


def test_edit_requires_non_empty_reason(client, new_user):
    headers, _, uid = new_user
    r = client.post(
        "/api/review_graph/resume",
        json={
            "thread_id": f"rg-{uid}-whatever",
            "action": "edit",
            "changes": {"违约责任": {"verdict": "偏离", "severity": "低", "reason": "  "}},
        },
        headers=headers,
    )
    assert r.status_code == 400


def test_edit_with_full_object_passes_validation(client, new_user):
    """完整对象应通过校验（线程不存在 → 404，说明是校验之后才失败）。"""
    headers, _, uid = new_user
    r = client.post(
        "/api/review_graph/resume",
        json={
            "thread_id": f"rg-{uid}-notexist",
            "action": "edit",
            "changes": {
                "违约责任": {"verdict": "偏离", "severity": "低", "reason": "人工复核后认为可接受"}
            },
        },
        headers=headers,
    )
    assert r.status_code == 404


def test_resume_rejects_other_users_thread(client):
    headers, _ = _mk(client, "ga")
    _, other_id = _mk(client, "gb")
    r = client.post(
        "/api/review_graph/resume",
        json={"thread_id": f"rg-{other_id}-abcdef12", "action": "approve"},
        headers=headers,
    )
    assert r.status_code == 403


def test_resume_unknown_thread_returns_404(client):
    headers, uid = _mk(client, "gc")
    r = client.post(
        "/api/review_graph/resume",
        json={"thread_id": f"rg-{uid}-notexist", "action": "approve"},
        headers=headers,
    )
    assert r.status_code == 404


def test_review_graph_rejects_missing_contract(client, new_user):
    headers, _, _ = new_user
    r = client.post("/api/review_graph", data={"name": "不存在的合同.docx"}, headers=headers)
    assert r.status_code == 404


def test_review_graph_requires_login(client):
    r = client.post("/api/review_graph", data={"name": "x.docx"})
    assert r.status_code == 401
