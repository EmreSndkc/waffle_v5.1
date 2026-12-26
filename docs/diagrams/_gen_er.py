"""ER diyagramını (er.svg) üretir:  python docs/diagrams/_gen_er.py

Yatay A4'te yaklaşık 9 punto basılacak şekilde sıkı dizilmiştir.
"""
from pathlib import Path

W, RH, HH, FS = 465, 29, 42, 20
C1, C2, C3 = 60, 600, 1140
Y1, Y2, Y3, Y4 = 10, 276, 542, 850
SOURCE, SNAPSHOT, VIEW = ("#1d3f7a", "#f6f9ff"), ("#7a4a00", "#fff5e6"), ("#1d5a2b", "#f0f9f1")
T = {
    "User": (C1, Y1, SOURCE, ["PK id", "UQ username", "   role  (ADMIN … STUDENT)", "UQ student_number  (nullable)", "   first_name, last_name, email", "IX (role)"]),
    "Course": (C2, Y1, SOURCE, ["PK id", "UQ code", "   title", "   term", "FK instructor_id → User  (nullable)"]),
    "LearningOutcome": (C3, Y1, SOURCE, ["PK id", "FK course_id → Course", "   code", "   description", "UQ (course, code)"]),
    "Enrollment": (C1, Y2, SOURCE, ["PK id", "FK student_id → User", "FK course_id → Course", "   enrolled_at", "UQ (student, course)", "IX (course, student)"]),
    "Assessment": (C2, Y2, SOURCE, ["PK id", "FK course_id → Course", "   name", "   max_score  CHECK 0 – 100", "UQ (course, name)"]),
    "LO_PO_Mapping": (C3, Y2, SOURCE, ["PK id", "FK learning_outcome_id", "FK program_outcome_id", "   weight  CHECK 1 – 5", "UQ (learning_outcome, program_outcome)", "IX (program_outcome, learning_outcome)"]),
    "StudentGrade": (C1, Y3, SOURCE, ["PK id", "FK student_id → User", "FK assessment_id → Assessment", "   score  CHECK 0 – 100", "   updated_at", "UQ (student, assessment)", "IX (assessment, student)"]),
    "Assessment_LO_Mapping": (C2, Y3, SOURCE, ["PK id", "FK assessment_id → Assessment", "FK learning_outcome_id", "   weight  CHECK &gt; 0", "UQ (assessment, learning_outcome)", "IX (learning_outcome, assessment)"]),
    "ProgramOutcome": (C3, Y3, SOURCE, ["PK id", "UQ code  (PO1 … PO11)", "   title", "   description"]),
    "StudentPOSnapshot": (C1, Y4, SNAPSHOT, ["PK id", "FK student_id → User", "FK program_outcome_id", "   score  (NULL = no data)", "   calculated_at", "UQ (student, program_outcome)", "IX (program_outcome, score)"]),
    "CoursePOSummary": (C2, Y4, VIEW, ["PK id", "FK course_id → Course", "FK program_outcome_id", "   average", "   student_count"]),
}


def bottom(name):
    return T[name][1] + HH + len(T[name][3]) * RH + 8


# FK okları: çocuk tablo → başvurulan tablo (N → 1)
E = [
    [(C2, Y1 + 80), (C1 + W, Y1 + 80)],
    [(C3, Y1 + 80), (C2 + W, Y1 + 80)],
    [(C1 + 200, Y2), (C1 + 200, bottom("User"))],
    [(C1 + W, Y2 + 110), (550, Y2 + 110), (550, Y1 + 165), (C2, Y1 + 165)],
    [(C2 + 200, Y2), (C2 + 200, bottom("Course"))],
    [(C3 + 200, Y2), (C3 + 200, bottom("LearningOutcome"))],
    [(C3 + 200, bottom("LO_PO_Mapping")), (C3 + 200, Y3)],
    [(C2 + 200, Y3), (C2 + 200, bottom("Assessment"))],
    [(C2 + W, Y3 + 110), (1102, Y3 + 110), (1102, Y1 + 150), (C3, Y1 + 150)],
    [(C1, Y3 + 80), (38, Y3 + 80), (38, Y1 + 120), (C1, Y1 + 120)],
    [(C1 + W, Y3 + 110), (550, Y3 + 110), (550, Y2 + 150), (C2, Y2 + 150)],
    [(C1, Y4 + 80), (16, Y4 + 80), (16, Y1 + 80), (C1, Y1 + 80)],
    [(C1 + 330, Y4), (C1 + 330, Y4 - 20), (C3 + 200, Y4 - 20), (C3 + 200, bottom("ProgramOutcome"))],
    [(C2 + W, Y4 + 110), (C3 + 300, Y4 + 110), (C3 + 300, bottom("ProgramOutcome"))],
    [(C2, Y4 + 80), (576, Y4 + 80), (576, Y1 + 125), (C2, Y1 + 125)],
]

o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1620 1115" font-family="Helvetica, Arial, sans-serif">',
     '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto"><path d="M0 0L10 5L0 10z" fill="#333"/></marker></defs>',
     '<rect width="1620" height="1115" fill="#fff"/>']
for pts in E:
    d = " ".join(f"{x},{y}" for x, y in pts)
    o.append(f'<polyline points="{d}" fill="none" stroke="#333" stroke-width="2" marker-end="url(#a)"/>')
KEYS = {"PK": "#a61b1b", "FK": "#1d5a2b", "UQ": "#6b3fa0", "IX": "#555"}
for name, (x, y, (head, fill), rows) in T.items():
    h = bottom(name) - y
    o.append(f'<rect x="{x}" y="{y}" width="{W}" height="{h}" fill="{fill}" stroke="{head}" stroke-width="2"/>')
    o.append(f'<rect x="{x}" y="{y}" width="{W}" height="{HH}" fill="{head}"/>')
    o.append(f'<text x="{x+W/2}" y="{y+29}" text-anchor="middle" font-size="23" font-weight="bold" fill="#fff">{name}</text>')
    for i, r in enumerate(rows):
        key, rest = r[:2].strip(), r[3:]
        ty = y + HH + 24 + i * RH
        if key:
            o.append(f'<text x="{x+10}" y="{ty}" font-size="{FS-1}" font-weight="bold" fill="{KEYS[key]}">{key}</text>')
        o.append(f'<text x="{x+48}" y="{ty}" font-size="{FS}" fill="#111">{rest}</text>')
legend = [("PK", "primary key"), ("FK", "foreign key; arrow: N → 1"), ("UQ", "unique constraint (B-tree index)"), ("IX", "extra index (B-tree)")]
ly = Y4 + 134
for i, (key, label) in enumerate(legend):
    o.append(f'<text x="{C3}" y="{ly + i*26}" font-size="19"><tspan font-weight="bold" fill="{KEYS[key]}">{key}</tspan></text>')
    o.append(f'<text x="{C3+42}" y="{ly + i*26}" font-size="19" fill="#111">{label}</text>')
o.append(f'<text x="{C3}" y="{ly+106}" font-size="19" fill="#111"><tspan font-weight="bold" fill="{SNAPSHOT[0]}">Orange</tspan> precomputed   <tspan font-weight="bold" fill="{VIEW[0]}">Green</tspan> materialized view</text>')
o.append("</svg>")
Path(__file__).with_name("er.svg").write_text("\n".join(o), encoding="utf-8")
