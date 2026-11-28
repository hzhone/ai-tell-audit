#!/usr/bin/env python3
"""AI 味体检：六个维度打分，指出具体问题句。

用法:
    python ai_tell.py article.md
    python ai_tell.py --json article.md
    cat article.md | python ai_tell.py -
"""

from __future__ import annotations

import json
import re
import statistics
import sys

BANNED_ZH = [
    "赋能", "抓手", "闭环", "生态位", "链路", "沉淀", "深度剖析",
    "值得注意的是", "总而言之", "综上所述", "毋庸置疑", "众所周知",
    "在当今这个", "随着时代的发展", "让我们一起", "未来可期",
    "具有重要意义", "不仅仅是", "更是", "开启新篇章",
]

BANNED_EN = [
    "delve", "landscape", "testament", "navigate the", "realm of",
    "unlock the", "elevate your", "seamless", "robust", "leverage",
    "pivotal", "meticulous", "underscore", "in today's fast-paced",
    "it's not just", "let's dive in", "game-changer",
]

OPINION_MARKERS = ["我认为", "我觉得", "说实话", "坦率地", "我不同意", "我不太信",
                   "i think", "i'd argue", "honestly", "i'm not convinced"]

BULLET_RE = re.compile(r"^\s*([-*+]|\d+[.)])\s+", re.MULTILINE)


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[。！？!?\.])\s*|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) >= 2]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def cv(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = statistics.mean(values)
    return statistics.pstdev(values) / mean if mean else 0.0


def analyze(text: str) -> dict:
    chars = max(1, len(re.sub(r"\s", "", text)))
    lowered = text.lower()

    hits = [(w, text.count(w)) for w in BANNED_ZH if w in text]
    hits += [(w, lowered.count(w)) for w in BANNED_EN if w in lowered]
    banned_count = sum(n for _, n in hits)
    banned_density = banned_count / (chars / 1000)

    sents = sentences(text)
    sent_len = [len(s) for s in sents]
    s_cv = cv(sent_len)
    short_ratio = sum(1 for n in sent_len if n <= 10) / len(sent_len) if sent_len else 0

    paras = paragraphs(text)
    p_cv = cv([len(p) for p in paras])

    bullets = len(BULLET_RE.findall(text))
    lines = max(1, len([ln for ln in text.splitlines() if ln.strip()]))
    list_ratio = bullets / lines

    digits = len(re.findall(r"\d", text))
    proper = len(re.findall(r"[A-Z][a-zA-Z]{2,}", text))
    specificity = (digits + proper) / (chars / 100)

    opinion = sum(lowered.count(m) if m.islower() else text.count(m) for m in OPINION_MARKERS)

    scores = {
        "banned": clamp(banned_density / 4),
        "sentence_uniformity": clamp((0.65 - s_cv) / 0.65),
        "paragraph_uniformity": clamp((0.85 - p_cv) / 0.85),
        "list_overuse": clamp(list_ratio / 0.45),
        "abstraction": clamp(1 - specificity / 1.2),
        "no_opinion": clamp(1 - opinion / 3),
    }
    weights = {
        "banned": 0.28, "sentence_uniformity": 0.18, "paragraph_uniformity": 0.14,
        "list_overuse": 0.12, "abstraction": 0.18, "no_opinion": 0.10,
    }
    total = sum(scores[k] * weights[k] for k in scores)

    return {
        "score": round(total, 3),
        "verdict": "pass" if total < 0.30 else ("review" if total <= 0.50 else "reject"),
        "dimensions": {k: round(v, 3) for k, v in scores.items()},
        "stats": {
            "chars": chars, "sentences": len(sents), "sentence_cv": round(s_cv, 3),
            "short_sentence_ratio": round(short_ratio, 3), "paragraphs": len(paras),
            "paragraph_cv": round(p_cv, 3), "list_ratio": round(list_ratio, 3),
            "specificity": round(specificity, 3), "opinion_markers": opinion,
        },
        "banned_hits": [{"word": w, "count": n} for w, n in sorted(hits, key=lambda x: -x[1])],
        "suspect_sentences": [s for s in sents if any(w in s or w in s.lower() for w in BANNED_ZH + BANNED_EN)][:10],
    }


def render(r: dict) -> str:
    out = [f"AI 味总分: {r['score']:.2f}  ({r['verdict']})", ""]
    names = {
        "banned": "禁用词密度", "sentence_uniformity": "句子长度过于均匀",
        "paragraph_uniformity": "段落长度过于均匀", "list_overuse": "列表滥用",
        "abstraction": "缺乏具体信息", "no_opinion": "没有明确观点",
    }
    for k, v in sorted(r["dimensions"].items(), key=lambda x: -x[1]):
        bar = "█" * int(v * 20)
        out.append(f"  {names[k]:<12} {v:.2f} {bar}")

    st = r["stats"]
    out += ["", f"统计: {st['chars']} 字 / {st['sentences']} 句 / {st['paragraphs']} 段",
            f"      句长波动 {st['sentence_cv']:.2f} / 短句占比 {st['short_sentence_ratio']:.0%}"
            f" / 段落波动 {st['paragraph_cv']:.2f}"]

    if r["banned_hits"]:
        out += ["", "命中禁用词:"]
        out += [f"  - {h['word']} × {h['count']}" for h in r["banned_hits"][:10]]

    if r["suspect_sentences"]:
        out += ["", "可疑句子:"]
        out += [f"  · {s[:60]}" for s in r["suspect_sentences"][:5]]

    return "\n".join(out)


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("--")]
    as_json = "--json" in argv

    if not args:
        print(__doc__)
        return 1

    src = args[0]
    text = sys.stdin.read() if src == "-" else open(src, encoding="utf-8", errors="ignore").read()

    if len(text.strip()) < 80:
        print("文本太短（<80 字），统计意义不足。")
        return 2

    result = analyze(text)
    print(json.dumps(result, ensure_ascii=False, indent=2) if as_json else render(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
