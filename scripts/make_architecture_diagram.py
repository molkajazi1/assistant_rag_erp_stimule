"""Generate architecture-agentic-rag.svg: the detailed agentic RAG workflow with its branches.

Standard library only. Run from the repo root, after editing the boxes below:
    python scripts/make_architecture_diagram.py
"""

from pathlib import Path
from xml.sax.saxutils import escape

W, H = 1800, 2960
out: list[str] = []

COLORS = {
    "local": ("#4C78C8", "#FFFFFF"),
    "agent": ("#7A5CC0", "#FFFFFF"),
    "guard": ("#C8504C", "#FFFFFF"),
    "cloud": ("#2F8F5B", "#FFFFFF"),
    "later": ("#8C93A3", "#F6F7F9"),
    "fail": ("#C8504C", "#FFF3F1"),
    "ok": ("#2F8F5B", "#EEF8F2"),
    "user": ("#4A4F5C", "#FFFFFF"),
}


def text_block(cx, y, title, lines, title_size=15):
    if title:
        out.append(
            f'<text x="{cx}" y="{y}" text-anchor="middle" font-size="{title_size}" '
            f'font-weight="700" fill="#1F2430">{escape(title)}</text>'
        )
        y += 19
    for line in lines:
        out.append(f'<text x="{cx}" y="{y}" text-anchor="middle" class="s">{escape(line)}</text>')
        y += 16


def box(x, y, w, h, title, lines=(), kind="agent", dashed=False, badges=(), tag=None):
    stroke, fill = COLORS[kind]
    dash = ' stroke-dasharray="7 5"' if dashed else ""
    out.append(
        f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" '
        f'stroke="{stroke}" stroke-width="2"{dash} filter="url(#shadow)"/>'
    )
    n = len(lines) + (1 if title else 0)
    content_h = (19 if title else 0) + 16 * len(lines)
    top = y + (h - content_h) / 2 + 12
    text_block(x + w / 2, top, title, lines)
    if tag:
        out.append(
            f'<text x="{x + 10}" y="{y + 15}" font-size="10.5" font-weight="700" '
            f'fill="{stroke}">{escape(tag)}</text>'
        )
    for i, badge in enumerate(badges):
        badge_at(x + w - 14 - i * 30, y, badge)
    return n


def diamond(cx, cy, w, h, lines, badges=()):
    pts = f"{cx},{cy - h / 2} {cx + w / 2},{cy} {cx},{cy + h / 2} {cx - w / 2},{cy}"
    out.append(
        f'<polygon points="{pts}" fill="#F3EFFB" stroke="#7A5CC0" stroke-width="2" '
        f'filter="url(#shadow)"/>'
    )
    top = cy - (16 * len(lines)) / 2 + 12
    for line in lines:
        out.append(
            f'<text x="{cx}" y="{top}" text-anchor="middle" font-size="12.5" '
            f'font-weight="700" fill="#3B2A6B">{escape(line)}</text>'
        )
        top += 16
    for i, badge in enumerate(badges):
        badge_at(cx + w / 4 + 6 + i * 30, cy - h / 2 + 8, badge)


def badge_at(cx, cy, label):
    out.append(
        f'<circle cx="{cx}" cy="{cy}" r="13" fill="#E8912D" stroke="#FFFFFF" stroke-width="2"/>'
    )
    out.append(
        f'<text x="{cx}" y="{cy + 4}" text-anchor="middle" font-size="10.5" font-weight="700" '
        f'fill="#FFFFFF">{escape(label)}</text>'
    )


def arrow(points, kind="flow", label=None, at=None, anchor="middle"):
    d = "M" + " L".join(f"{x},{y}" for x, y in points)
    out.append(f'<path d="{d}" class="{kind}"/>')
    if label:
        lx, ly = at
        width = 6.3 * len(label) + 10
        rx = {"middle": lx - width / 2, "start": lx - 5, "end": lx - width + 5}[anchor]
        out.append(
            f'<rect x="{rx}" y="{ly - 12}" width="{width}" height="17" rx="4" fill="#FFFFFF" opacity="0.92"/>'
        )
        color = {"fail": "#B2403C", "loop": "#6B4FB0", "soft": "#2F8F5B"}.get(kind, "#4A4F5C")
        out.append(
            f'<text x="{lx}" y="{ly}" text-anchor="{anchor}" class="lbl" fill="{color}">{escape(label)}</text>'
        )


def lane(y, h, title, stroke, fill, color):
    out.append(
        f'<rect x="20" y="{y}" width="{W - 40}" height="{h}" rx="16" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
    )
    out.append(f'<text x="44" y="{y + 28}" class="lane" fill="{color}">{escape(title)}</text>')


# ---------------------------------------------------------------- header
out.append(f'<rect x="0" y="0" width="{W}" height="{H}" rx="18" fill="#FBFCFE"/>')
out.append(
    f'<text x="{W / 2}" y="46" text-anchor="middle" font-size="26" font-weight="700" fill="#1F2430">'
    "Agentic RAG workflow: indexing, answering, evaluation</text>"
)
out.append(
    f'<text x="{W / 2}" y="74" text-anchor="middle" font-size="14" fill="#5B6170">'
    "Evidence comes from retrieval (ARCHITECTURE.md §4d) · every branch a question can take · "
    "orange badges = risks, see the register at the bottom</text>"
)

# ---------------------------------------------------------------- lane 1: indexing
lane(
    100,
    330,
    "① INDEXING · offline, local · rebuilt per benchmark variant",
    "#9DB8EC",
    "#EAF1FD",
    "#3A62B0",
)
box(
    50,
    160,
    230,
    110,
    "Synthetic corpus",
    ["Faker, seeded, frozen as_of", "customers · products · orders", "line items · invoices (CSV)"],
    "local",
)
box(
    320,
    160,
    230,
    110,
    "Chunking",
    ["hierarchical (decided)", "one chunk per record,", "line items carry order context"],
    "local",
)
box(
    590,
    160,
    230,
    110,
    "Chunk enrichment",
    ["add linked context: invoice", "names its customer (issue #3)"],
    "later",
    dashed=True,
    tag="LATER · #4",
)
box(
    860,
    160,
    250,
    110,
    "Metadata extraction",
    [
        "record fields → Chroma metadata",
        "type · status · dates · amounts",
        "IDs · derived flags (low stock)",
    ],
    "agent",
    tag="POC · #1",
    badges=("R3",),
)
box(
    1150,
    160,
    230,
    110,
    "Embedding",
    ["bge-small (provisional)", "benchmark in Phase 5"],
    "local",
    tag="#9 later",
)
box(1420, 150, 330, 62, "Chroma", ["dense vectors + metadata filters"], "local", badges=("R6",))
box(1420, 228, 330, 62, "BM25", ["exact terms: IDs, names, amounts"], "local")
box(
    860,
    320,
    890,
    80,
    "Live mode (later, Phase 14): data changed",
    [
        "new or changed record → re-chunk → upsert its chunk + metadata by record ID · rebuild BM25 · log index version"
    ],
    "later",
    dashed=True,
    badges=("R6",),
)
arrow([(280, 215), (320, 215)])
arrow([(550, 215), (590, 215)])
arrow([(820, 215), (860, 215)])
arrow([(1110, 215), (1150, 215)])
arrow([(1380, 190), (1420, 181)])
arrow([(985, 270), (985, 296), (1400, 296), (1400, 259), (1420, 259)])
arrow([(1300, 320), (1300, 305)], "soft")

# ---------------------------------------------------------------- lane 2: answering
lane(
    450,
    1680,
    "② ANSWERING A QUESTION · online · one LangGraph run per user turn",
    "#C9BEE6",
    "#F6F3FC",
    "#5B3FA0",
)

# left column: user side
box(
    50,
    510,
    260,
    90,
    "Chat UI (Streamlit)",
    ["question + conversation history", "shows answer, citations, clarify"],
    "user",
)
box(
    350,
    510,
    230,
    90,
    "API (FastAPI) /query",
    ["validates the request", "invalid → 422, no stack trace"],
    "user",
)
arrow([(310, 555), (350, 555)])
arrow([(580, 555), (640, 555)])

# center column
CX, CW = 640, 300
MID = CX + CW / 2
box(
    CX,
    510,
    CW,
    90,
    "Input guardrail",
    ["prompt injection · other customer's data", "custom checks (Phase 8)"],
    "guard",
    badges=("R2", "R1"),
)
box(
    CX,
    640,
    CW,
    100,
    "Query understanding",
    [
        "intent: lookup · filter · aggregation ·",
        "multi-hop · out of scope",
        'resolve dates vs as_of ("Q3", "now")',
    ],
    "agent",
    badges=("R10",),
    tag="#5 partly later",
)
box(
    CX,
    780,
    CW,
    90,
    "Entity resolution",
    ["names, brands, amounts → candidate", "records (search, filtered by type)"],
    "agent",
    badges=("R7",),
)
diamond(MID, 935, 280, 100, ["How many", "candidates?"])
box(
    CX,
    1030,
    CW,
    110,
    "Plan (self-query)",
    [
        "sub-queries, each with a semantic",
        "query + metadata filter (#1) and a mode:",
        "top-k · complete set (#2) · ID hop (#3)",
    ],
    "agent",
    tag="POC core",
    badges=("R3",),
)
diamond(MID, 1195, 280, 90, ["Filter valid against", "the metadata schema?"], badges=("R3",))
box(
    CX,
    1280,
    CW,
    110,
    "Retrieve",
    [
        "hybrid RRF (dense + BM25) + where-filter",
        "complete filtered fetch (no top k)",
        "ID hop: chunks with order_id = ...",
    ],
    "local",
    tag="#1 #2 #3",
    badges=("R1",),
)
diamond(MID, 1445, 280, 100, ["Result size vs", "context budget?"], badges=("R5",))
box(
    CX,
    1540,
    CW,
    80,
    "Rerank + dynamic cutoff",
    ["cross-encoder scores, keep the relevant"],
    "later",
    dashed=True,
    tag="LATER · #6",
)
diamond(MID, 1675, 300, 100, ["Evidence sufficient", "for the question? (#7)"], badges=("R4",))
box(
    CX,
    1770,
    CW,
    80,
    "Calculator (only if needed)",
    ["exact counts · sums · comparisons", "over retrieved fields, not the LLM"],
    "agent",
    tag="POC · #2",
    badges=("R8",),
)
box(
    CX,
    1890,
    CW,
    90,
    "Generation (Claude)",
    ["evidence-only prompt · cites record IDs", "clarify-first · states the as_of date"],
    "cloud",
    badges=("R11", "R1"),
)
diamond(MID, 2040, 300, 100, ["Output guardrail:", "every fact + ID in evidence?"], badges=("R9",))

arrow([(MID, 600), (MID, 640)])
arrow([(MID, 740), (MID, 780)])
arrow([(MID, 870), (MID, 885)])
arrow([(MID, 985), (MID, 1030)], label="exactly 1, or no names", at=(MID + 8, 1012), anchor="start")
arrow([(MID, 1140), (MID, 1150)])
arrow([(MID, 1240), (MID, 1280)], label="yes", at=(MID + 8, 1264), anchor="start")
arrow([(MID, 1390), (MID, 1395)])
arrow([(MID, 1495), (MID, 1540)], label="fits", at=(MID + 8, 1522), anchor="start")
arrow([(MID, 1620), (MID, 1625)])
arrow([(MID, 1725), (MID, 1770)], label="yes", at=(MID + 8, 1752), anchor="start")
arrow([(MID, 1850), (MID, 1890)])
arrow([(MID, 1980), (MID, 1990)])

# right column: repairs and loops; far right: terminal outcomes
RX, RW = 1020, 300
TX, TW = 1430, 330
box(
    TX,
    510,
    TW,
    90,
    "Refuse politely",
    ["no retrieval, no LLM answer", "logged for the red-team report"],
    "fail",
    badges=("R1",),
)
arrow([(940, 555), (TX, 555)], "fail", label="blocked", at=(1185, 548))
box(
    TX,
    650,
    TW,
    80,
    "Scoped reply",
    ['"I answer questions about the ERP', 'data" · no made-up answer'],
    "fail",
    badges=("R13",),
)
arrow([(940, 690), (TX, 690)], "fail", label="out of scope / chit-chat", at=(1185, 683))

box(
    RX,
    890,
    RW,
    90,
    "Rewrite the reference",
    ["spelling, synonyms, partial names", '("Norwegian client" → country)'],
    "agent",
)
arrow([(920, 935), (RX, 935)], "fail", label="0 found", at=(970, 928))
arrow(
    [(RX + RW / 2, 890), (RX + RW / 2, 825), (940, 825)],
    "loop",
    label="retry (max 2)",
    at=(1105, 818),
)
box(
    TX,
    890,
    TW,
    90,
    "Not found",
    ["say so plainly, show what was", "searched, suggest close matches"],
    "fail",
)
arrow([(RX + RW, 935), (TX, 935)], "fail", label="still 0", at=(1375, 928))

box(
    50,
    870,
    260,
    150,
    "Clarify first (§4c)",
    [
        "short explanation + question",
        "with at most 3 example options",
        "graph pauses (LangGraph interrupt);",
        "the reply resumes it as turn 2",
    ],
    "agent",
    badges=("R7",),
)
arrow([(660, 935), (310, 935)], "loop", label="more than 1: ambiguous", at=(485, 928))
arrow([(180, 870), (180, 600)], "loop", label="ask, end the turn", at=(188, 740), anchor="start")

box(
    RX,
    1150,
    RW,
    90,
    "Repair the filter",
    ["drop unknown fields, map values", "to valid statuses / date formats"],
    "agent",
    badges=("R3",),
)
arrow([(930, 1195), (RX, 1195)], "fail", label="no", at=(975, 1188))
arrow(
    [(RX + RW / 2, 1150), (RX + RW / 2, 1100), (940, 1100)],
    "loop",
    label="re-plan",
    at=(1100, 1093),
)

box(
    RX,
    1400,
    RW,
    90,
    "Relax and retry",
    ["widen dates, drop one filter,", "rewrite the semantic query"],
    "agent",
)
arrow([(920, 1445), (RX, 1445)], "fail", label="empty", at=(970, 1438))
arrow(
    [(RX + RW, 1445), (1385, 1445), (1385, 1060), (940, 1060)],
    "loop",
    label="back to plan (loop count +1)",
    at=(1160, 1053),
)

box(
    50,
    1380,
    260,
    130,
    "Too large for context",
    ["narrow the filter, or pass only", "IDs + needed fields to the", "calculator (counts, sums)"],
    "agent",
    badges=("R5",),
)
arrow([(660, 1445), (310, 1445)], "fail", label="too large", at=(485, 1438))
arrow([(180, 1380), (180, 1085), (640, 1085)], "loop", label="narrow", at=(410, 1078))

box(
    RX,
    1630,
    RW,
    110,
    "Re-plan (#7)",
    ["missing hop → ID hop (#3)", "missing data → new sub-query", "checks the loop budget"],
    "agent",
    badges=("R4",),
)
arrow([(940, 1675), (RX, 1675)], "fail", label="no", at=(975, 1668))
arrow([(RX + RW / 2, 1630), (RX + RW / 2, 1600), (1385, 1600), (1385, 1445)], "loopjoin")
box(
    TX,
    1630,
    TW,
    110,
    "Partial answer",
    [
        "answer what the evidence supports,",
        "state clearly what's missing",
        "(budget: 3 loops · time · tokens)",
    ],
    "fail",
    badges=("R4",),
)
arrow([(RX + RW, 1700), (TX, 1700)], "fail", label="budget spent", at=(1375, 1693))

box(
    TX,
    1890,
    TW,
    90,
    "Clean error to the user",
    ["LLM timeout / rate limit: retry", "with backoff, then 503 message"],
    "fail",
    badges=("R11",),
)
arrow([(940, 1935), (TX, 1935)], "fail", label="LLM error / timeout", at=(1185, 1928))

box(
    RX,
    1995,
    RW,
    90,
    "Regenerate once",
    ["stricter prompt: only cited", "evidence, drop unsupported claims"],
    "agent",
)
arrow([(940, 2040), (RX, 2040)], "fail", label="no", at=(975, 2033))
arrow(
    [(RX + RW / 2, 1995), (RX + RW / 2, 1960), (940, 1960)], "loop", label="retry", at=(1105, 1953)
)
box(
    TX,
    1995,
    TW,
    90,
    '"I don\'t know"',
    ["refuse rather than answer", "without grounding"],
    "fail",
    badges=("R9",),
)
arrow([(RX + RW, 2040), (TX, 2040)], "fail", label="still ungrounded", at=(1375, 2033))

box(
    50,
    1990,
    260,
    100,
    "Answer",
    ["text · source_ids (citations) ·", "needs_clarification", "→ back to the UI"],
    "ok",
)
arrow([(640, 2040), (310, 2040)], label="yes", at=(475, 2033))
arrow([(50, 2040), (34, 2040), (34, 555), (50, 555)], "soft")

# ---------------------------------------------------------------- lane 3: observability + evaluation
lane(2160, 330, "③ OBSERVABILITY AND EVALUATION · cross-cutting", "#A9D8BE", "#EEF8F2", "#2F7A4F")
box(
    50,
    2215,
    420,
    245,
    "Langfuse (self-hosted, Phase 11)",
    [
        "one trace per question, one span per node:",
        "intent · plan + filters · retrieved IDs ·",
        "loop count · tokens · latency · guardrail hits",
        "",
        "debugging tool for the agent's decisions",
        "+ cost and latency numbers for the report",
    ],
    "cloud",
    badges=("R12",),
)
arrow(
    [(260, 2130), (260, 2215)],
    "soft",
    label="traces from every node above",
    at=(268, 2150),
    anchor="start",
)

out.append(
    '<rect x="510" y="2205" width="1240" height="265" rx="14" fill="#FFFFFF" stroke="#2F8F5B" stroke-width="1.5" stroke-dasharray="6 4"/>'
)
out.append(
    '<text x="530" y="2228" font-size="13" font-weight="700" fill="#2F7A4F">Evaluation layer: runs every variant through answer_query()</text>'
)
box(
    530,
    2245,
    260,
    205,
    "Golden dataset",
    [
        "20 truth-tested questions",
        "(lookup · filter · aggregation ·",
        "multi-hop, 2 ambiguous)",
        "+ fuzzy-wording questions",
        '("the Norwegian client")',
        "+ red-team prompts",
    ],
    "cloud",
)
box(
    815,
    2245,
    320,
    205,
    "Run eval (scripts/run_eval.py)",
    [
        "mode A: semantic candidates +",
        "agent reasoning (owner's idea)",
        "mode B: metadata filter + reasoning",
        "mode C: exact tools, reference",
        "(track B, feature/tools)",
        "+ each toolbox technique on / off",
    ],
    "cloud",
)
box(
    1160,
    2245,
    300,
    205,
    "Metrics",
    [
        "retrieval: recall, record precision",
        "answers: correctness vs verifiers,",
        "records missed, RAGAS,",
        "LLM-as-judge (separate rubric)",
        "safety: red-team pass rate",
        "cost: tokens · latency · loops",
    ],
    "cloud",
)
box(
    1485,
    2245,
    250,
    205,
    "Before / after report",
    ["one ablation table per", "technique and per mode", "", "every decision backed", "by numbers"],
    "cloud",
)
arrow([(790, 2347), (815, 2347)])
arrow([(1135, 2347), (1160, 2347)])
arrow([(1460, 2347), (1485, 2347)])
arrow(
    [(975, 2205), (975, 2130)],
    "soft",
    label="calls the whole pipeline",
    at=(983, 2150),
    anchor="start",
)

# ---------------------------------------------------------------- lane 4: legend + risk register
lane(
    2520,
    420,
    "④ LEGEND AND RISK REGISTER · candidate guardrails to decide on",
    "#E3C7A4",
    "#FDF7EF",
    "#9A5B12",
)
lx, ly = 50, 2575
legend = [
    ("rect", "local", False, "Local and free (indexing, retrieval)"),
    ("rect", "agent", False, "Agent step (LangGraph node)"),
    ("rect", "guard", False, "Guardrail"),
    ("rect", "cloud", False, "Cloud LLM, observability, evaluation"),
    ("rect", "later", True, "Later: not in the POC core"),
    ("rect", "fail", False, "Terminal outcome other than an answer"),
    ("diamond", None, False, "Decision"),
]
for i, (shape, kind, dashed, label) in enumerate(legend):
    y = ly + i * 34
    if shape == "rect":
        stroke, fill = COLORS[kind]
        dash = ' stroke-dasharray="6 4"' if dashed else ""
        out.append(
            f'<rect x="{lx}" y="{y}" width="40" height="24" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="2"{dash}/>'
        )
    else:
        out.append(
            f'<polygon points="{lx + 20},{y} {lx + 40},{y + 12} {lx + 20},{y + 24} {lx},{y + 12}" fill="#F3EFFB" stroke="#7A5CC0" stroke-width="2"/>'
        )
    out.append(f'<text x="{lx + 52}" y="{y + 17}" class="s">{escape(label)}</text>')
y = ly + len(legend) * 34
for j, (kind, label) in enumerate(
    [
        ("flow", "main flow"),
        ("fail", "failure / exception path"),
        ("loop", "loop back (retry, re-plan, clarify)"),
        ("soft", "cross-cutting (traces, eval, reply)"),
    ]
):
    yy = y + j * 26
    out.append(f'<path d="M{lx},{yy + 8} L{lx + 40},{yy + 8}" class="{kind}"/>')
    out.append(f'<text x="{lx + 52}" y="{yy + 13}" class="s">{escape(label)}</text>')

risks = [
    (
        "R1",
        "Prompt injection in the question, or hidden in a record's text",
        "input guardrail; retrieved chunks are data, never instructions",
    ),
    (
        "R2",
        "Asking for another customer's data (tenant leakage)",
        "scope every filter to the caller's customer (when users exist)",
    ),
    (
        "R3",
        "LLM writes a wrong filter: invented field, bad status, wrong dates",
        "validate against the metadata schema; log the filter; eval it",
    ),
    (
        "R4",
        "Endless re-plan loop, runaway cost or latency",
        "budget: max 3 loops, a time limit, a token limit; partial answer",
    ),
    (
        "R5",
        "Complete retrieval floods the context window",
        "word budget; send counts and sums to the calculator, not the LLM",
    ),
    (
        "R6",
        "Stale index after the data changed",
        "upsert by record ID; index version in every trace",
    ),
    (
        "R7",
        "Wrong entity picked silently (two customers named Lee)",
        "clarify-first: never auto-pick when more than 1 candidate",
    ),
    (
        "R8",
        "LLM arithmetic errors on counts and sums",
        "calculator step; numbers checked by the output guardrail",
    ),
    (
        "R9",
        "Hallucinated facts or citations",
        "grounding check: every fact and ID must be in the evidence",
    ),
    (
        "R10",
        'Time ambiguity: "now", "last month", "Q3"',
        "resolve against as_of; say the date used in the answer",
    ),
    (
        "R11",
        "LLM API failure, rate limit, cost spike",
        "timeouts, retry with backoff, spend limit, clean error",
    ),
    (
        "R12",
        "Personal data (emails, addresses) stored in traces",
        "mask personal fields in Langfuse spans",
    ),
    (
        "R13",
        "Unanswerable or off-topic question answered anyway",
        "intent check + scoped reply; red-team questions test it",
    ),
]
rx0, ry0 = 600, 2570
out.append(f'<text x="{rx0}" y="{ry0}" font-size="13" font-weight="700" fill="#9A5B12">Risk</text>')
out.append(
    f'<text x="{rx0 + 610}" y="{ry0}" font-size="13" font-weight="700" fill="#9A5B12">Candidate guardrail</text>'
)
for i, (rid, risk, guard) in enumerate(risks):
    yy = ry0 + 26 + i * 26
    badge_at(rx0 + 12, yy - 4, rid)
    out.append(f'<text x="{rx0 + 34}" y="{yy}" class="s">{escape(risk)}</text>')
    out.append(f'<text x="{rx0 + 610}" y="{yy}" class="s">{escape(guard)}</text>')

svg = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Segoe UI, Helvetica, Arial, sans-serif">
  <defs>
    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#4A4F5C"/></marker>
    <marker id="arrFail" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#C8504C"/></marker>
    <marker id="arrLoop" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#7A5CC0"/></marker>
    <marker id="arrSoft" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#2F8F5B"/></marker>
    <filter id="shadow" x="-10%" y="-10%" width="120%" height="130%"><feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#1B2433" flood-opacity="0.12"/></filter>
    <style>
      .s {{ font-size: 12px; fill: #4F5666; }}
      .lane {{ font-size: 14px; font-weight: 700; letter-spacing: 1px; }}
      .lbl {{ font-size: 12px; font-style: italic; }}
      .flow {{ stroke: #4A4F5C; stroke-width: 2; fill: none; marker-end: url(#arr); }}
      .fail {{ stroke: #C8504C; stroke-width: 2; fill: none; marker-end: url(#arrFail); }}
      .loop {{ stroke: #7A5CC0; stroke-width: 2; fill: none; stroke-dasharray: 7 4; marker-end: url(#arrLoop); }}
      .loopjoin {{ stroke: #7A5CC0; stroke-width: 2; fill: none; stroke-dasharray: 7 4; }}
      .soft {{ stroke: #2F8F5B; stroke-width: 2; fill: none; stroke-dasharray: 6 5; marker-end: url(#arrSoft); }}
    </style>
  </defs>
  {chr(10).join("  " + line for line in out)}
</svg>
"""
Path("architecture-agentic-rag.svg").write_text(svg, encoding="utf-8", newline="\n")
print("written", len(svg), "bytes")
