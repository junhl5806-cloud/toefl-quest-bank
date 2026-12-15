#!/usr/bin/env python3
"""Validate a TOEFL Quest bank set (bank/YYYY-MM-DD.json).

Usage: python3 tools/validate.py bank/2026-11-18.json [--print-blind OUT.json]

Exit code 0 = valid. Errors are printed one per line.
--print-blind writes a copy with every answer key removed (for the blind-solve check).
"""
import json, re, sys

LEVELS = ["3.5", "4.5", "5.5"]
TEMPLATE = [  # key, step, allowed kinds
    ("R0", "R", {"ctw"}), ("R1", "R", {"daily"}), ("R2", "R", {"academic"}),
    ("L0", "L", {"choose"}), ("L1", "L", {"conversation"}), ("L2", "L", {"talk", "announcement"}),
    ("W0", "W", {"build"}), ("W1", "W", {"email", "discussion"}),
    ("S0", "S", {"repeat"}), ("S1", "S", {"interview"}),
]
MCQ_COUNT = {"daily": 3, "academic": 5, "conversation": 3, "announcement": 3, "talk": 4}
VOCAB_RE = re.compile(r"(?:word|phrase)\s+[\"“'‘]([^\"”'’]+)[\"”'’]\s+in\s+(?:the\s+)?(?:passage|paragraph|text)", re.I)

errors = []
def err(where, msg): errors.append(f"{where}: {msg}")

def check_mcq(where, qs, n, text=None):
    if not isinstance(qs, list) or len(qs) != n:
        err(where, f"needs exactly {n} questions"); return
    for i, q in enumerate(qs):
        w = f"{where}.q{i}"
        if not isinstance(q, dict) or not str(q.get("q", "")).strip(): err(w, "missing q"); continue
        o = q.get("options")
        if not isinstance(o, list) or len(o) != 4 or any(not str(x).strip() for x in o): err(w, "needs 4 non-empty options"); continue
        if len({str(x).strip().lower() for x in o}) != 4: err(w, "duplicate options")
        a = q.get("answer")
        if not isinstance(a, int) or not 0 <= a <= 3: err(w, "answer must be 0-3")
        m = VOCAB_RE.search(q["q"])
        if m and text is not None and not re.search(r"\b" + re.escape(m.group(1)) + r"\b", text, re.I):
            err(w, f'vocab word "{m.group(1)}" not found in passage')

def check_words(wd):
    """Optional daily warm-up words: {"3.5":[6],"4.5":[6],"5.5":[6]} each {w,pos,ko,ex}."""
    if not isinstance(wd, dict): err("words", "must be an object keyed by level"); return
    for lv in LEVELS:
        ws = wd.get(lv)
        if not isinstance(ws, list) or len(ws) != 6: err(f"words[{lv}]", "needs exactly 6 words"); continue
        seen = set()
        for i, x in enumerate(ws):
            w = f"words[{lv}].{i}"
            if not isinstance(x, dict) or not all(str(x.get(k, "")).strip() for k in ("w", "pos", "ko", "ex")): err(w, "needs w, pos, ko, ex"); continue
            if not re.fullmatch(r"[A-Za-z][A-Za-z' -]*", x["w"]): err(w, "w must be an English word or phrase")
            if x["w"].lower() in seen: err(w, "duplicate word")
            seen.add(x["w"].lower())
            if not re.search(r"\b" + re.escape(x["w"].split()[0][:4]), x["ex"], re.I): err(w, "example sentence should use the word")

STOP = set("because between through another however although during before after should would could people students student which there their about these those other often while where whether".split())
def content_words(t): return set(w for w in re.findall(r"[a-z]+", t.lower()) if len(w) >= 6 and w not in STOP)

def check_topics(s):
    """Every task needs its own topic: two texts sharing many content words are flagged (Jaccard > 0.15)."""
    texts = {}
    for t in s.get("tasks") or []:
        d = {**(t.get("shared") or {}), **((t.get("byLevel") or {}).get("4.5") or {})}
        if t.get("kind") == "ctw": texts[t["key"]] = re.sub(r"\{([^|}]+)\|([^}]+)\}", r"\1\2", d.get("paragraph", ""))
        elif t.get("kind") == "conversation": texts[t["key"]] = " ".join(l.get("text", "") for l in d.get("lines", []))
        elif d.get("text"): texts[t["key"]] = d["text"]
    keys = list(texts)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            a, b = content_words(texts[keys[i]]), content_words(texts[keys[j]])
            if a and b and len(a & b) / len(a | b) > 0.15:
                err(f"{keys[i]}+{keys[j]}", "same topic in two tasks (shared words: " + ", ".join(sorted(a & b)[:8]) + "); give each task its own topic")

PRON = {"woman": re.compile(r"\b(she|her|hers|herself)\b", re.I), "man": re.compile(r"\b(he|him|his|himself)\b", re.I)}
def check_speakers(where, kind, d, date):
    if kind == "conversation":
        sp = {str(l.get("speaker")) for l in d.get("lines", [])}
        if sp != {"Woman", "Man"}: err(where, 'conversation speakers must be exactly "Woman" and "Man"')
    if kind in ("talk", "announcement"):
        g = d.get("gender")
        if g is None and date >= "2026-12-16": err(where, 'needs "gender": "woman" or "man" for the speaker (sets the voice)')
        elif g is not None and g not in ("woman", "man"): err(where, 'gender must be "woman" or "man"')
        elif g:
            wrong = PRON["man" if g == "woman" else "woman"]
            for i, q in enumerate(d.get("questions") or []):
                o = q.get("options") or []; a = q.get("answer")
                txt = str(q.get("q", "")) + " " + (str(o[a]) if isinstance(a, int) and 0 <= a < len(o) else "")
                if re.search(r"\b(professor|speaker|lecturer)\b", txt, re.I) and wrong.search(txt):
                    err(f"{where}.q{i}", f"pronoun does not match the speaker's gender ({g})")

def validate(s):
    for k in ("id", "date", "levels", "tasks"):
        if k not in s: err("set", f"missing {k}")
    if s.get("levels") != LEVELS: err("set", f"levels must be {LEVELS}")
    if "words" in s: check_words(s["words"])
    check_topics(s)
    tasks = s.get("tasks") or []
    if [t.get("key") for t in tasks] != [k for k, _, _ in TEMPLATE]:
        err("set", "tasks must be in order " + ",".join(k for k, _, _ in TEMPLATE)); return
    for t, (key, step, kinds) in zip(tasks, TEMPLATE):
        kind = t.get("kind"); sh = t.get("shared") or {}; bl = t.get("byLevel") or {}
        if t.get("step") != step: err(key, f"step must be {step}")
        if kind not in kinds: err(key, f"kind must be one of {sorted(kinds)}"); continue
        for lv in LEVELS:
            if lv not in bl: err(key, f"byLevel missing {lv}")
        for lv in LEVELS:
            d = {**sh, **(bl.get(lv) or {})}; w = f"{key}[{lv}]"
            check_speakers(w, kind, d, str(s.get("date", "")))
            if kind == "ctw":
                p = d.get("paragraph", "")
                blanks = re.findall(r"\{([^|}]+)\|([^}]+)\}", p)
                if len(blanks) != 10: err(w, f"ctw needs 10 blanks, has {len(blanks)}")
                for a, b in blanks:
                    if not re.fullmatch(r"[A-Za-z]+", a + b): err(w, f"blank {{{a}|{b}}} must be letters only")
                if re.search(r"\{[^}]*\{", p): err(w, "nested braces")
            elif kind in MCQ_COUNT:
                text = d.get("text") if kind != "conversation" else " ".join(l.get("text", "") for l in d.get("lines", []))
                if not str(text or "").strip(): err(w, "missing text/lines")
                if kind == "conversation" and len(d.get("lines", [])) < 6: err(w, "conversation needs 6+ lines")
                check_mcq(w, d.get("questions"), MCQ_COUNT[kind], text)
            elif kind == "choose":
                its = d.get("items")
                if not isinstance(its, list) or len(its) != 5: err(w, "choose needs 5 items"); continue
                check_mcq(w, [{"q": i.get("prompt"), "options": i.get("options"), "answer": i.get("answer")} for i in its], 5)
            elif kind == "build":
                its = d.get("items")
                if not isinstance(its, list) or len(its) != 4: err(w, "build needs 4 items"); continue
                for i, it in enumerate(its):
                    a = str(it.get("answer", ""))
                    if not it.get("context") or not a: err(f"{w}.i{i}", "missing context/answer")
                    if re.search(r"[.,!?;:]", a): err(f"{w}.i{i}", "answer must have no punctuation")
                    if not 6 <= len(a.split()) <= 13: err(f"{w}.i{i}", "answer should be 7-12 words")
                    dis = str(it.get("distractor", "")).strip()
                    if not dis or dis.lower() in [x.lower() for x in a.split()]: err(f"{w}.i{i}", "distractor missing or inside answer")
            elif kind == "email":
                if not d.get("scenario") or not d.get("recipient") or len(d.get("points") or []) != 3: err(w, "email needs scenario, recipient, 3 points")
            elif kind == "discussion":
                if not d.get("question") or not d.get("professor") or len(d.get("posts") or []) != 2: err(w, "discussion needs professor, question, 2 posts")
            elif kind == "repeat":
                if len(d.get("sentences") or []) < 5: err(w, "repeat needs 5+ sentences")
            elif kind == "interview":
                if len(d.get("questions") or []) != 3: err(w, "interview needs 3 questions")

def blind_copy(s):
    """Same set with every answer hidden: MCQ keys removed, ctw blanks shown as underscores,
    build sentences given as shuffled word lists (incl. the distractor)."""
    import random
    rnd = random.Random(7)
    b = json.loads(json.dumps(s))
    for t in b["tasks"]:
        for lv in b["levels"]:
            d = t["byLevel"].get(lv) or {}
            for q in d.get("questions") or []:
                if isinstance(q, dict): q.pop("answer", None)
            if t["kind"] == "ctw" and "paragraph" in d:
                d["paragraph"] = re.sub(r"\{([^|}]+)\|([^}]+)\}", lambda m: m.group(1) + "_" * len(m.group(2)), d["paragraph"])
            if t["kind"] == "build":
                new = []
                for it in d.get("items") or []:
                    words = str(it.get("answer", "")).split() + [it.get("distractor", "")]
                    rnd.shuffle(words)
                    new.append({"context": it.get("context"), "words": words})
                d["items"] = new
            elif t["kind"] == "choose":
                for it in d.get("items") or []: it.pop("answer", None)
    return b

if __name__ == "__main__":
    path = sys.argv[1]
    s = json.load(open(path, encoding="utf-8"))
    validate(s)
    if "--print-blind" in sys.argv:
        out = sys.argv[sys.argv.index("--print-blind") + 1]
        json.dump(blind_copy(s), open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if errors:
        print("\n".join(errors)); sys.exit(1)
    print(f"OK {s.get('id')}: {len(s['tasks'])} tasks x {len(LEVELS)} levels, {len(json.dumps(s))//1024} KB")
