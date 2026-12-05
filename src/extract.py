"""条款抽取模块。

从 parser 的结构化段落里，用 LLM 抽出 13 类条款，并强制输出原文引用（evidence），
抽取后做「原文可搜」校验，防止模型编造条款位置。

对应 Day2 结构化输出 + Day4 引用校验。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from openai import OpenAI

import config

PLAYBOOK_PATH = config.DATA_DIR / "playbook" / "clauses.json"

# 每类条款的「识别关键词」，用于 prompt 提示 LLM 该找什么（比 standard_text 更直接）
HINTS = {
    "付款条款": "付款、结算、价款、租金、报酬、费用支付",
    "违约金": "违约责任、违约金、逾期",
    "争议解决": "争议、纠纷、仲裁、诉讼",
    "保密条款": "保密、商业秘密",
    "知识产权": "知识产权、著作权、专利",
    "合同终止": "解除、终止、提前通知",
    "责任上限": "责任上限、赔偿上限、间接损失",
    "验收条款": "验收、检验标准、异议期限",
    "交付条款": "交付、交货、交（提）货、移交",
    "发票条款": "发票、税率、开票",
    "竞业限制": "竞业、同业竞争",
    "数据合规": "数据、个人信息、信息安全",
    "不可抗力": "不可抗力、免责",
}


def load_clause_types() -> list[dict]:
    """从 playbook 加载 13 类条款定义（name + standard_text）。"""
    data = json.loads(PLAYBOOK_PATH.read_text(encoding="utf-8"))
    return data["clause_types"]


def make_client(timeout: float = 180) -> OpenAI:
    """按 config 构造 OpenAI 兼容客户端（DeepSeek）。timeout 秒，可由管理员配置。"""
    return OpenAI(
        api_key=config.require_api_key(),
        base_url=config.DEEPSEEK_BASE_URL,
        timeout=timeout,
    )


def _normalize(s: str) -> str:
    """去掉所有空白，用于「原文可搜」子串比对。"""
    return re.sub(r"\s+", "", s or "")


def _format_contract(paragraphs: list[dict], max_chars: int = 12000) -> str:
    """把结构化段落格式化成带【序号】的文本块；超长时截断（条款标题优先保留）。"""
    lines = []
    total = 0
    for p in paragraphs:
        text = p["text"]
        # 有条款号的段落是标题，保留更长的内容；正文段落截短
        keep = 120 if p["clause_no"] else 80
        line = f"【{p['id']}】{text[:keep]}"
        if total + len(line) > max_chars:
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def build_prompt(paragraphs: list[dict], clause_types: list[dict]) -> str:
    """构造抽取 prompt：13 类定义 + 合同全文 + JSON 输出要求。"""
    type_desc = "\n".join(
        f"{i + 1}. {t['name']}（找：{HINTS.get(t['name'], t['name'])}）"
        for i, t in enumerate(clause_types)
    )
    contract_text = _format_contract(paragraphs)
    return f"""你是合同审查助手。请判断下面这份合同中，以下 {len(clause_types)} 类条款是否存在，并逐字引用原文。

【条款类型】
{type_desc}

【合同文本】（每行以【序号】开头）
{contract_text}

请只返回 JSON（不要任何解释文字），格式如下：
{{"clauses":[{{"type":"违约金","present":true,"clause_no":"第十条","evidence":"第十条 违约责任","confidence":0.9}}]}}

要求：
1. type 必须使用上面【条款类型】里的名称，一个字都不能改；
2. present=true 表示「合同里出现了这类条款的标题」，即使标题后面内容是空白的、留空待填的，也照样算 present=true（留空只是待当事人填写，条款本身仍然存在）；
   只有整份合同完全找不到这类条款的标题时，present 才为 false；
3. present=true 时，evidence 必须是**逐字摘自合同原文的正文片段**（条款号之后那段话，20~120 字）；
   **只抄标题不算证据**。如果该条款只有标题、正文是空白待填的（例如「第六条 违约责任：____」），
   则 evidence 抄标题原文，并额外返回 "body_empty": true；
   evidence 里不要出现换行符，多段内容用空格连接；
4. present=false 时，clause_no 和 evidence 都留空字符串 ""；
5. confidence 是 0~1 之间的小数，表示你对 present 判断的把握；
6. {len(clause_types)} 类都要返回，一个不能少。"""


def _parse_json(text: str) -> dict:
    """稳健解析 LLM 返回的 JSON。

    `strict=False`：允许字符串里出现裸换行/制表符——要求模型抄正文后，
    证据里常带 \n\t，严格模式会直接报 "Invalid control character" 导致整份失败。
    """
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        # 兜底：把字符串内的裸控制字符转义后再试一次
        cleaned = re.sub(r"(?<!\\)[\x00-\x1f]", " ", text)
        return json.loads(cleaned, strict=False)


def extract(client: OpenAI, paragraphs: list[dict], clause_types: list[dict]):
    """调用 LLM 抽取 13 类条款，返回 (clauses, usage)。"""
    prompt = build_prompt(paragraphs, clause_types)
    resp = client.chat.completions.create(
        model=config.MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        response_format={"type": "json_object"},
    )
    data = _parse_json(resp.choices[0].message.content)
    usage = {
        "prompt_tokens": resp.usage.prompt_tokens,
        "completion_tokens": resp.usage.completion_tokens,
        "total_tokens": resp.usage.total_tokens,
    }
    return data.get("clauses", []), usage


def _clause_body(paragraphs: list[dict], clause_no: str, limit: int = 400) -> str:
    """取某条款号之后的正文（直到下一个条款号），用于核实"正文是否真的空白"。"""
    if not clause_no:
        return ""
    idx = None
    for i, p in enumerate(paragraphs):
        if (p.get("text") or "").strip().startswith(clause_no):
            idx = i
            break
    if idx is None:
        return ""
    parts: list[str] = []
    for p in paragraphs[idx + 1:]:
        if p.get("clause_no"):
            break
        t = (p.get("text") or "").strip()
        if t:
            parts.append(t)
        if sum(len(x) for x in parts) >= limit:
            break
    return "\n".join(parts)[:limit]


def validate(paragraphs: list[dict], clauses: list[dict]) -> list[dict]:
    """后置校验：把「证据」变成硬约束（抗幻觉的关键一环）。

    判定规则：
    1. present=true 但没有 evidence        → 视为编造，present=False
    2. present=true 但 evidence 搜不到      → 视为编造，present=False
    3. evidence 太短（<20 字，多为标题）    → 用**结构化原文**核实该条款是否真的没正文：
       - 真没正文（空白待填）→ 通过
       - 有正文却没抄      → 保留 present，但置信度降到 0.3，标 `weak_evidence`
    """
    full = _normalize("\n".join(p["text"] for p in paragraphs))
    for c in clauses:
        if not c.get("present"):
            c["_evidence_ok"] = True
            continue

        ev = _normalize(c.get("evidence") or "")
        if not ev:
            c["present"] = False
            c["_evidence_ok"] = False
            c["_evidence_issue"] = "empty"
            c["confidence"] = 0.0
            continue

        if ev not in full:
            c["present"] = False
            c["_evidence_ok"] = False
            c["_evidence_issue"] = "not_found"
            c["confidence"] = 0.0
            continue

        if len(ev) < 20:
            body = _normalize(_clause_body(paragraphs, c.get("clause_no") or ""))
            if len(body) >= 15:
                # 有正文却没抄 → 证据偏弱（不翻转 present，只在报告里标注）
                c["_evidence_ok"] = False
                c["_evidence_issue"] = "title_only"
                c["weak_evidence"] = True
                c["confidence"] = min(float(c.get("confidence") or 0.5), 0.3)
            else:
                c["_evidence_ok"] = True
                c["_evidence_issue"] = "body_empty"
        else:
            c["_evidence_ok"] = True
    return clauses
