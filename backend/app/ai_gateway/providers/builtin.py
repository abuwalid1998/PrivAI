"""Built-in analyst: exact arithmetic, no AI model. Lets the whole workflow run
on a machine without an LLM, and supplies checked figures to the LLM prompts."""
from __future__ import annotations

import re
import statistics as st
from collections import Counter
from typing import Any

from ...discovery.scanner import TOKEN
from .base import AIProvider, Result


def rows_of(data: Any) -> list[dict] | None:
    if isinstance(data, list) and data and all(isinstance(r, dict) for r in data):
        return data
    if isinstance(data, dict):
        for v in data.values():
            if rows_of(v):
                return rows_of(v)
        if data and all(not isinstance(v, (dict, list)) for v in data.values()):
            return [data]
    return None


def num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*|\s*-?\d+(?:\.\d+)?\s*", v):
        return float(v.replace(",", ""))
    return None


def fmt(x: float) -> str:
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"


def profile(rows: list[dict]) -> dict:
    cols = list(dict.fromkeys(k for r in rows for k in r))
    numeric, label, groups = {}, None, {}
    for c in cols:
        vals = [r.get(c) for r in rows if r.get(c) not in (None, "")]
        nums = [n for n in map(num, vals) if n is not None]
        if vals and len(nums) >= .8 * len(vals):
            numeric[c] = nums
        elif vals and all(isinstance(v, str) for v in vals):
            if label is None and sum(bool(TOKEN.fullmatch(v)) for v in vals) >= .5 * len(vals):
                label = c
            elif 1 < len(set(vals)) <= max(2, min(12, len(vals) // 2)) or (len(set(vals)) == 1 and len(vals) > 1):
                groups[c] = Counter(vals)
    return {"numeric": numeric, "label": label, "groups": groups, "columns": cols}


def outliers(rows: list[dict], c: str) -> list[tuple[int, float]]:
    """Modified z-score on the median absolute deviation; robust to the outliers themselves."""
    pts = [(i, n) for i, r in enumerate(rows) if (n := num(r.get(c))) is not None]
    if len(pts) < 5:
        return []
    med = st.median(n for _, n in pts)
    mad = st.median(abs(n - med) for _, n in pts)
    if mad == 0:
        return [(i, n) for i, n in pts if n != med][:10] if sum(n != med for _, n in pts) <= len(pts) * .05 else []
    return sorted(((i, n) for i, n in pts if abs(.6745 * (n - med) / mad) > 3.5), key=lambda p: -abs(p[1] - med))[:10]


def name_row(row: dict, label: str | None, i: int) -> str:
    return str(row.get(label)) if label and row.get(label) else f"Record {i + 1}"


def report(data: Any, title: str) -> str:
    rows = rows_of(data)
    if not rows:
        text = data if isinstance(data, str) else str(data)
        sents = [s.strip() for s in re.split(r"(?<=[.!?؟])\s+|\n+", text) if len(s.strip()) > 20]
        words = Counter(w.lower() for w in re.findall(r"[^\W\d_]{5,}", TOKEN.sub(" ", text)))
        rank = sorted(range(len(sents)), key=lambda i: -sum(words[w.lower()] for w in re.findall(r"[^\W\d_]{5,}", sents[i])) / (len(sents[i].split()) + 8))
        body = "\n".join(f"- {sents[i]}" for i in sorted(rank[:6])) or "- The document has no full sentences to extract."
        return f"# {title}\n\nThe document has {len(text.split()):,} words in {len(sents)} sentences.\n\n## Key passages\n\n{body}\n"
    p = profile(rows)
    out = [f"# {title}", "", f"This report covers {len(rows):,} record{'s' if len(rows) != 1 else ''}.", ""]
    if p["numeric"]:
        out += ["## Figures", "", "| Measure | Total | Average | Median | Lowest | Highest |", "|---|---|---|---|---|---|"]
        out += [f"| {c} | {fmt(sum(v))} | {fmt(round(st.fmean(v), 2))} | {fmt(st.median(v))} | {fmt(min(v))} | {fmt(max(v))} |" for c, v in p["numeric"].items()]
        out.append("")
        main = max(p["numeric"], key=lambda c: ("balance" in c.lower() or "amount" in c.lower() or "رصيد" in c, len(set(p["numeric"][c]))))
        top = sorted(((num(r.get(main)), i) for i, r in enumerate(rows) if num(r.get(main)) is not None), reverse=True)[:5]
        out += [f"## Highest by {main}", "", f"| Record | {main} |", "|---|---|"] + [f"| {name_row(rows[i], p['label'], i)} | {fmt(v)} |" for v, i in top] + [""]
        for g, counts in list(p["groups"].items())[:2]:
            out += [f"## {main} by {g}", "", f"| {g} | Records | Total {main} | Average |", "|---|---|---|---|"]
            for k, n in counts.most_common(12):
                v = [num(r.get(main)) for r in rows if r.get(g) == k and num(r.get(main)) is not None]
                out.append(f"| {k} | {n} | {fmt(sum(v))} | {fmt(round(st.fmean(v), 2)) if v else '-'} |")
            out.append("")
        out += ["## Unusual values", ""]
        found = False
        for c in p["numeric"]:
            med = st.median(p["numeric"][c])
            for i, v in outliers(rows, c):
                found = True
                out.append(f"- {name_row(rows[i], p['label'], i)}: {c} of {fmt(v)} is far from the median of {fmt(med)}")
        if not found:
            out.append("- No value stands far outside the rest." if len(rows) >= 5 else "- There are too few records to judge what is unusual.")
        out.append("")
    elif p["groups"]:
        for g, counts in list(p["groups"].items())[:4]:
            out += [f"## Records by {g}", "", f"| {g} | Records |", "|---|---|"] + [f"| {k} | {n} |" for k, n in counts.most_common(12)] + [""]
    return "\n".join(out)


class Builtin(AIProvider):
    def models(self) -> list[str]:
        return ["analyst"]

    def generate(self, prompt, context, model_config) -> Result:
        return Result(report(context["data"], context.get("title", "Report")), "analyst")
