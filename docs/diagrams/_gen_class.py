"""Class diyagramını (class.svg) üretir:  python docs/diagrams/_gen_class.py

Yatay A4'te yaklaşık 9 punto basılacak şekilde sıkı dizilmiştir.
"""
from pathlib import Path

W, RH, HH, FS = 465, 28, 58, 20
C1, C2, C3 = 60, 600, 1140
Y1, Y2, Y3, Y4, Y5 = 10, 212, 386, 588, 930
MODEL, SAVED, SERVICE, MODULE = ("#1d3f7a", "#f6f9ff"), ("#7a4a00", "#fff5e6"), ("#1d5a2b", "#f0f9f1"), ("#6b3fa0", "#f7f1fd")
# ad: (x, y, renk, stereotype, satırlar)
T = {
    "User": (C1, Y1, MODEL, "AbstractUser", ["role: ADMIN | DEPT_HEAD |", "          INSTRUCTOR | STUDENT", "student_number: str  [0..1]"]),
    "Course": (C2, Y1, MODEL, "Model", ["code: str  {unique}", "title: str", "term: str"]),
    "LearningOutcome": (C3, Y1, MODEL, "Model", ["code: str", "description: text"]),
    "Enrollment": (C1, Y2, MODEL, "Model", ["enrolled_at: datetime"]),
    "Assessment": (C2, Y2, MODEL, "Model", ["name: str", "max_score: Decimal"]),
    "LO_PO_Mapping": (C3, Y2, MODEL, "Model", ["weight: int  {1..5}"]),
    "StudentGrade": (C1, Y3, MODEL, "Model", ["score: Decimal  {0..max_score}", "updated_at: datetime"]),
    "Assessment_LO_Mapping": (C2, Y3, MODEL, "Model", ["weight: Decimal  {&gt; 0}"]),
    "ProgramOutcome": (C3, Y3, MODEL, "Model", ["code: str  {PO1..PO11}", "title: str", "description: text"]),
    "StudentPOSnapshot": (C1, Y4 + 60, SAVED, "Model", ["score: Decimal  [0..1]", "calculated_at: datetime"]),
    "POCalculatorService": (C2, Y4, SERVICE, "service", [
        "calculate_lo_scores(student)", "calculate_po_scores(lo_scores)", "calculate_student_profile(student)",
        "recalculate_students(student_ids)", "deferred_recalculation()", "save_grade(student, assessment, score)"]),
    "signals": (C3, Y4 + 60, MODULE, "module", ["when a grade, weight or max_score", "changes: recalculate the students", "it affects"]),
    "PrimaryReplicaRouter": (C1, Y5, MODULE, "replication.py", ["db_for_read(model)", "db_for_write(model)", "read_from_replica(view)"]),
    "grading, csv_import": (C2, Y5, MODULE, "module", ["parse_grade_csv(course, file)", "build_preview(changes)", "apply_grade_changes(changes, seen)"]),
    "CoursePOSummary": (C3, Y5, SAVED, "materialized view", ["course, program_outcome", "average: Decimal", "student_count: int"]),
}


def bot(n):
    return T[n][1] + HH + 8 + len(T[n][4]) * RH + 6


# İlişkiler: (noktalar, çocuk ucu, ebeveyn ucu)
A = [
    ([(C2, Y1 + 40), (C1 + W, Y1 + 40)], "*", "0..1"),
    ([(C3, Y1 + 40), (C2 + W, Y1 + 40)], "*", "1"),
    ([(C1 + 200, Y2), (C1 + 200, bot("User"))], "*", "1"),
    ([(C1 + W, Y2 + 40), (562, Y2 + 40), (562, Y1 + 110), (C2, Y1 + 110)], "*", "1"),
    ([(C2 + 200, Y2), (C2 + 200, bot("Course"))], "*", "1"),
    ([(C3 + 200, Y2), (C3 + 200, bot("LearningOutcome"))], "*", "1"),
    ([(C3 + 200, bot("LO_PO_Mapping")), (C3 + 200, Y3)], "*", "1"),
    ([(C2 + 200, Y3), (C2 + 200, bot("Assessment"))], "*", "1"),
    ([(C2 + W, Y3 + 40), (1102, Y3 + 40), (1102, Y1 + 110), (C3, Y1 + 110)], "*", "1"),
    ([(C1, Y3 + 40), (38, Y3 + 40), (38, Y1 + 100), (C1, Y1 + 100)], "*", "1"),
    ([(C1 + W, Y3 + 40), (562, Y3 + 40), (562, Y2 + 90), (C2, Y2 + 90)], "*", "1"),
    ([(C1, Y4 + 100), (14, Y4 + 100), (14, Y1 + 40), (C1, Y1 + 40)], "*", "1"),
    ([(C1 + 200, Y4 + 60), (C1 + 200, Y4 - 14), (C3 + 120, Y4 - 14), (C3 + 120, bot("ProgramOutcome"))], "*", "1"),
    ([(C3 + W, Y5 + 40), (1628, Y5 + 40), (1628, Y3 + 70), (C3 + W, Y3 + 70)], "*", "1"),
]
# Bağımlılıklar (kesikli): (noktalar, etiket, etiketin yeri)
D = [
    ([(C3, Y4 + 110), (C2 + W, Y4 + 110)], "calls", (1102, Y4 + 100)),
    ([(C2, Y4 + 110), (C1 + W, Y4 + 110)], "writes", (562, Y4 + 100)),
    ([(C2 + 330, Y4), (C2 + 330, bot("Assessment_LO_Mapping"))], "reads", (C2 + 366, Y4 - 54)),
    ([(C2 + 200, Y5), (C2 + 200, bot("POCalculatorService"))], "calls", (C2 + 232, Y5 - 38)),
]

o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1650 1150" font-family="Helvetica, Arial, sans-serif">',
     '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto"><path d="M0 0L10 5L0 10" fill="none" stroke="#333" stroke-width="1.5"/></marker></defs>',
     '<rect width="1650" height="1150" fill="#fff"/>']


def end_label(p, q, label, near, side):
    """p ucundan q yönüne doğru, okun bir yanına (side: 1 sağ/üst, -1 sol/alt) çokluk etiketi yazar."""
    dx, dy = (q[0] > p[0]) - (q[0] < p[0]), (q[1] > p[1]) - (q[1] < p[1])
    x = p[0] + dx * (near + 4 * len(label)) + (14 * side if dy else 0)
    y = p[1] + dy * near + (7 if dy else (-8 if side > 0 else 26))
    o.append(f'<text x="{x}" y="{y}" font-size="20" font-weight="bold" text-anchor="middle" fill="#a61b1b">{label}</text>')


for pts, child, parent in A:
    o.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in pts)}" fill="none" stroke="#333" stroke-width="2" marker-end="url(#a)"/>')
    end_label(pts[0], pts[1], child, 10, -1)
    end_label(pts[-1], pts[-2], parent, 24, 1)
for pts, label, (x, y) in D:
    o.append(f'<polyline points="{" ".join(f"{a},{b}" for a, b in pts)}" fill="none" stroke="#333" stroke-width="2" stroke-dasharray="8 5" marker-end="url(#a)"/>')
    o.append(f'<text x="{x}" y="{y}" font-size="19" font-style="italic" text-anchor="middle" fill="#111">{label}</text>')
for name, (x, y, (head, fill), stereotype, rows) in T.items():
    o.append(f'<rect x="{x}" y="{y}" width="{W}" height="{bot(name)-y}" fill="{fill}" stroke="{head}" stroke-width="2"/>')
    o.append(f'<rect x="{x}" y="{y}" width="{W}" height="{HH}" fill="{head}"/>')
    o.append(f'<text x="{x+W/2}" y="{y+21}" text-anchor="middle" font-size="17" font-style="italic" fill="#fff">«{stereotype}»</text>')
    o.append(f'<text x="{x+W/2}" y="{y+47}" text-anchor="middle" font-size="23" font-weight="bold" fill="#fff">{name}</text>')
    for i, r in enumerate(rows):
        o.append(f'<text x="{x+12}" y="{y + HH + 28 + i*RH}" font-size="{FS}" fill="#111" xml:space="preserve">{r}</text>')
o.append('<text x="60" y="1135" font-size="20" fill="#111">Solid arrow: foreign key (<tspan font-weight="bold" fill="#a61b1b">*</tspan> to <tspan font-weight="bold" fill="#a61b1b">1</tspan>).  Dashed arrow: dependency.</text>')
o.append("</svg>")
Path(__file__).with_name("class.svg").write_text("\n".join(o), encoding="utf-8")
