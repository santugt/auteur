"""Continuity: a fact ledger checked by code, not by hoping the LLM remembers.

Catches what slipped through the AI film analysed in docs/: "12 years ago" in one scene vs
"16 years ago" in eight others, and name drift (Talu / Taru / Tallu).

Layers:
 1. deterministic number facts ("N years ago", "N years old", "N men") from every scene text
 2. optional LLM fact extraction (subject/key/value) stored in scene.facts
 3. alias drift: near-duplicate proper names that are not declared aliases
 4. cast count: bible characters never mentioned, frequent names missing from the bible
 5. shot references: unknown characters/locations/props/stages/camera parents
"""
from __future__ import annotations

import difflib
import re
from collections import Counter, defaultdict

from .project import Project
from .providers import Registry
from .util import extract_json

NUM_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
NUM_WORDS.update({"thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "hundred": 100, "a hundred": 100})
NUM = r"(\d+|" + "|".join(sorted(NUM_WORDS, key=len, reverse=True)) + r")"

PATTERNS = [
    ("years_ago", re.compile(rf"\b{NUM}\s+years?\s+ago\b", re.I)),
    ("years_since", re.compile(rf"\b(?:for|in)\s+{NUM}\s+years\b", re.I)),
    ("age", re.compile(rf"\b{NUM}\s+years?\s+old\b", re.I)),
    ("years_span", re.compile(rf"\b{NUM}\s+years\b(?!\s+(?:ago|old))", re.I)),
]

COMMON_CAPS = set("""I A The And But Or So Yes No Oh Okay Ok Well Then What Why Who Where When How This That
These Those It He She They We You My Your Our His Her Their Its Mr Mrs Ms Dr Sir Lord Lady Father Mother
Int Ext Day Night Morning Evening Later Continuous Cut Fade Scene Act Come Go Stop Look Wait Please Thank
Don't Let Now Here There Not Do Did Is Are Was Were Be Have Has Had Can Could Would Should Will Just Still
Music Laughter Screaming Panting Uh Um Hey Hmm Ah God""".split())


def _num(s: str) -> int | None:
    s = s.lower()
    if s.isdigit():
        return int(s)
    return NUM_WORDS.get(s)


def number_facts(text: str, where: str) -> list[dict]:
    out = []
    taken: list[tuple[int, int]] = []
    for key, pat in PATTERNS:
        for m in pat.finditer(text):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            v = _num(m.group(1))
            if v is None:
                continue
            ctx = text[max(0, m.start() - 70): m.end() + 40].replace("\n", " ").strip()
            out.append({"key": key, "value": v, "quote": ctx, "where": where})
    return out


def _proper_names(text: str) -> Counter:
    """Capitalised words that behave like names: seen mid-sentence at least once, never in lowercase."""
    lower_counts = Counter(re.findall(r"\b[a-z]{3,}\b", text))
    c, mid = Counter(), set()
    for m in re.finditer(r"\b[A-Z][a-z]{2,}\b", text):
        w = m.group(0)
        if w in COMMON_CAPS:
            continue
        c[w] += 1
        before = text[max(0, m.start() - 3): m.start()]
        if not re.search(r"(^|[.!?:\n\"]\s*|>>\s*)$", before) and m.start() > 0:
            mid.add(w)
    return Counter({w: n for w, n in c.items()
                    if (w in mid or n >= 3) and lower_counts.get(w.lower(), 0) < max(1, n)})


def alias_drift(names: Counter, declared: dict[str, set[str]], min_ratio: float = 0.75) -> list[dict]:
    """Near-duplicate names (Talu/Taru/Tallu) that are not declared as aliases of one entity."""
    issues = []
    words = [w for w, n in names.items() if n >= 1]
    alias_of = {a.lower(): cid for cid, s in declared.items() for a in s}
    seen = set()
    for i, a in enumerate(words):
        for b in words[i + 1:]:
            if a[0].lower() != b[0].lower() or (a, b) in seen:
                continue
            r = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
            if r >= min_ratio and a.lower() != b.lower():
                ca, cb = alias_of.get(a.lower()), alias_of.get(b.lower())
                if ca and ca == cb:
                    continue
                seen.add((a, b))
                major, minor = (a, b) if names[a] >= names[b] else (b, a)
                issues.append({"severity": "warn", "kind": "name_drift",
                               "message": f"'{minor}' ({names[minor]}x) looks like a misspelling of '{major}' "
                                          f"({names[major]}x). Fix the text, or declare it as an alias.",
                               "refs": [major, minor]})
    return issues


def check(proj: Project, reg: Registry | None = None, use_llm: bool = False, extra_text: str | None = None) -> dict:
    scenes = proj.list("scene")
    issues: list[dict] = []
    chars, locs, props = proj.characters(), proj.locations(), proj.props()

    # 1. deterministic number facts
    facts = []
    corpus = []
    for s in scenes:
        facts += number_facts(s.get("text", ""), s["id"])
        corpus.append(s.get("text", ""))
    if extra_text:
        facts += number_facts(extra_text, "extra")
        corpus.append(extra_text)
    by_key = defaultdict(list)
    for f in facts:
        by_key[f["key"]].append(f)
    for key, fs in by_key.items():
        if key in ("years_ago",):
            vals = Counter(f["value"] for f in fs)
            if len(vals) > 1:
                majority, mcount = vals.most_common(1)[0]
                for f in fs:
                    if f["value"] != majority and mcount >= 2:
                        issues.append({"severity": "error", "kind": "number_conflict",
                                       "message": f"'{f['value']} years ago' contradicts '{majority} years ago' "
                                                  f"(used {mcount}x). Check which event each refers to.",
                                       "refs": [f["where"]], "quote": f["quote"]})

    # 2. LLM facts (subject/key/value)
    if use_llm and reg is not None:
        llm = reg.for_role(proj.film, "llm")
        for s in scenes:
            out = llm.complete(f"SCENE {s['id']}:\n{s.get('text', '')}\n\nList every checkable fact "
                               '(ages, years, counts, kinship, names, injuries, objects held). JSON: '
                               '{"facts":[{"subject":"","key":"","value":"","quote":""}]}',
                               system="TASK: facts\nYou are a script supervisor.", json_mode=True)
            try:
                s["facts"] = extract_json(out).get("facts", [])
            except Exception:
                s["facts"] = []
            proj.put("scene", s)
    ledger = defaultdict(list)
    for s in proj.list("scene"):
        for f in s.get("facts") or []:
            k = (str(f.get("subject", "")).lower().strip(), str(f.get("key", "")).lower().strip())
            if k[1] and k[1] != "speaks":
                ledger[k].append((str(f.get("value", "")).lower().strip(), s["id"], f.get("quote", "")))
    for (subj, key), vals in ledger.items():
        distinct = {v for v, _, _ in vals}
        if len(distinct) > 1:
            issues.append({"severity": "error", "kind": "fact_conflict",
                           "message": f"{subj}: '{key}' has conflicting values {sorted(distinct)}",
                           "refs": sorted({w for _, w, _ in vals})})

    # 3. alias drift + 4. cast count
    text = "\n".join(corpus)
    names = _proper_names(text)
    declared = {cid: {c["name"], *(c.get("aliases") or [])} for cid, c in chars.items()}
    issues += alias_drift(names, declared)
    for cid, c in chars.items():
        variants = [c["name"]] + list(c.get("aliases") or [])
        n = sum(len(re.findall(rf"\b{re.escape(v)}\b", text, re.I)) for v in variants if v)
        if n == 0 and text.strip():
            issues.append({"severity": "warn", "kind": "cast_unused",
                           "message": f"character {c['name']} ({cid}) is never mentioned in the script",
                           "refs": [cid]})
    known = {v.lower() for s in declared.values() for v in s if v} | {l["name"].lower() for l in locs.values()}
    for w, n in names.most_common(15):
        if n >= 4 and w.lower() not in known and not any(w.lower() in k for k in known):
            issues.append({"severity": "info", "kind": "cast_missing",
                           "message": f"'{w}' appears {n}x but is not in the bible (character? place?)",
                           "refs": [w]})

    # 5. shot references
    shots = proj.list("shot")
    ids = {s["id"] for s in shots}
    for sh in shots:
        for c in sh.get("characters") or []:
            if c not in chars:
                issues.append({"severity": "error", "kind": "bad_ref", "message": f"{sh['id']}: unknown character {c}", "refs": [sh["id"]]})
            elif (sh.get("stage") or {}).get(c):
                st = sh["stage"][c]
                if st not in {x.get("id") for x in chars[c].get("stages") or []}:
                    issues.append({"severity": "error", "kind": "bad_stage", "message": f"{sh['id']}: {c} has no stage '{st}'", "refs": [sh["id"]]})
        if sh.get("location") and sh["location"] not in locs:
            issues.append({"severity": "error", "kind": "bad_ref", "message": f"{sh['id']}: unknown location {sh['location']}", "refs": [sh["id"]]})
        for p in sh.get("props") or []:
            if p not in props:
                issues.append({"severity": "warn", "kind": "bad_ref", "message": f"{sh['id']}: unknown prop {p}", "refs": [sh["id"]]})
        if sh.get("camera_parent") and sh["camera_parent"] not in ids:
            issues.append({"severity": "warn", "kind": "bad_ref", "message": f"{sh['id']}: camera_parent {sh['camera_parent']} not found", "refs": [sh["id"]]})
        for d in sh.get("dialogue") or []:
            if d.get("speaker") and d["speaker"] not in chars:
                issues.append({"severity": "warn", "kind": "bad_ref", "message": f"{sh['id']}: speaker {d['speaker']} is not a bible character", "refs": [sh["id"]]})

    report = {"issues": issues, "number_facts": facts,
              "counts": {k: sum(1 for i in issues if i["severity"] == k) for k in ("error", "warn", "info")}}
    proj.log("continuity", **report["counts"])
    return report
