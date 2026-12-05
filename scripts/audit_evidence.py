"""审计：条款抽取的「证据可搜性」到底有多可靠。

统计 present=true 的条款里：
1. evidence 为空（会绕过校验）
2. evidence 在原文中搜不到（会被误判）
3. 搜不到但 clause_no 能在原文找到（说明条款大概率存在，只是证据抄写不准）

用法：
    python scripts/audit_evidence.py            # 全部 31 份（慢，约 8~10 分钟）
    python scripts/audit_evidence.py --limit 8  # 抽样 8 份
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from src import extract as EX  # noqa: E402
from src.parser import parse  # noqa: E402


def norm(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 份（0=全部）")
    args = ap.parse_args()

    files = sorted(p for p in (ROOT / "data" / "raw").glob("*.docx"))
    if args.limit:
        files = files[: args.limit]

    client = EX.make_client()
    types = EX.load_clause_types()

    total = present = empty_ev = not_found = clause_no_ok = 0
    rows = []
    for i, f in enumerate(files, 1):
        try:
            paragraphs = parse(f)
            clauses, _ = EX.extract(client, paragraphs, types)
        except Exception as e:  # noqa: BLE001
            print(f"[{i}/{len(files)}] {f.name} 失败：{e}")
            continue

        full = norm("\n".join(p["text"] for p in paragraphs))
        c_empty = c_nf = c_no_ok = c_present = 0
        for c in clauses:
            total += 1
            if not c.get("present"):
                continue
            c_present += 1
            present += 1
            ev = norm(c.get("evidence") or "")
            if not ev:
                c_empty += 1
                empty_ev += 1
                continue
            if ev in full:
                continue
            c_nf += 1
            not_found += 1
            no = (c.get("clause_no") or "").strip()
            if no and no in full:
                c_no_ok += 1
                clause_no_ok += 1
        rows.append((f.name, c_present, c_empty, c_nf, c_no_ok))
        print(f"[{i}/{len(files)}] {f.name[:34]:<34} present={c_present:>2} 空证据={c_empty:>2} 搜不到={c_nf:>2} 号可对上={c_no_ok:>2}")

    print("\n==== 汇总 ====")
    print(f"条款总数        : {total}")
    print(f"present=true    : {present}")
    print(f"  证据为空      : {empty_ev}  ({empty_ev / max(present,1):.1%})")
    print(f"  证据搜不到    : {not_found}  ({not_found / max(present,1):.1%})")
    print(f"    其中条款号可在原文找到: {clause_no_ok}")

    if present:
        rate = (present - empty_ev - not_found) / present
        print(f"\n真正通过证据校验: {rate:.1%}")


if __name__ == "__main__":
    main()
