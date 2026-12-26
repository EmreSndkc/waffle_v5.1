"""Sistem mimarisi diyagramını (architecture.svg) üretir:  python docs/diagrams/_gen_architecture.py"""
from pathlib import Path

W, H = 1500, 960
o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="Helvetica, Arial, sans-serif">',
     '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="#333"/></marker></defs>',
     f'<rect width="{W}" height="{H}" fill="#fff"/>']


def text(x, y, s, size=19, weight="normal", fill="#222", anchor="middle", style="normal"):
    o.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" font-weight="{weight}" font-style="{style}" fill="{fill}">{s}</text>')


def box(x, y, w, h, title, lines, stroke, fill, size=24):
    o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')
    text(x + w / 2, y + 36, title, size, "bold", stroke)
    for i, line in enumerate(lines):
        text(x + w / 2, y + 66 + i * 26, line, 18.5)


def arrow(points, label=None, at=None, both=False, dashed=False, anchor="middle"):
    pts = " ".join(f"{x},{y}" for x, y in points)
    o.append(f'<polyline points="{pts}" fill="none" stroke="#333" stroke-width="2.6"{" stroke-dasharray=\"9 6\"" if dashed else ""} marker-end="url(#a)"{" marker-start=\"url(#a)\"" if both else ""}/>')
    for i, line in enumerate((label or "").split("|")):
        if line:
            text(at[0], at[1] + i * 23, line, 18, "bold", "#333", anchor)


BLUE, GREEN, AMBER, RED, GREY, VIOLET = ("#1d3f7a", "#eef4ff"), ("#1d5a2b", "#f0f9f1"), ("#7a4a00", "#fff5e6"), ("#8a1f1f", "#fdeeee"), ("#3d4b57", "#eef1f4"), ("#5a2f92", "#f5effc")

box(30, 330, 230, 200, "Browser", ["Department head", "Instructor", "Student", "Administrator"], *BLUE)

o.append(f'<rect x="420" y="60" width="440" height="700" rx="14" fill="{GREEN[1]}" stroke="{GREEN[0]}" stroke-width="2.5"/>')
text(640, 100, "Web app", 26, "bold", GREEN[0])
text(640, 128, "Django 5.2, gunicorn, WhiteNoise", 18.5)
parts = [
    (150, "Roles and pages", ["permissions.py, views.py", "a user opens only what the role allows"]),
    (302, "Course setup and grade entry", ["syllabus.py, grading.py, csv_import.py", "one transaction: all or nothing"]),
    (454, "PO calculation", ["services.py: grade → LO → PO", "score = Σ(weight × score) ÷ Σ weight"]),
    (606, "Read / write routing", ["replication.py", "writes → primary, dashboards → replica"]),
]
for y, title, lines in parts:
    o.append(f'<rect x="445" y="{y}" width="390" height="130" rx="8" fill="#fff" stroke="{GREEN[0]}" stroke-width="1.8"/>')
    text(640, y + 36, title, 21, "bold", "#111")
    for i, line in enumerate(lines):
        text(640, y + 68 + i * 28, line, 18.5)

box(1130, 60, 340, 130, "Redis cache", ["department PO averages", "60 s, cleared when a grade changes"], *RED)
box(1130, 300, 340, 160, "PostgreSQL primary", ["grades, PO snapshots,", "materialized view course × PO", "READ COMMITTED"], *AMBER)
box(1130, 600, 340, 160, "PostgreSQL replica", ["read-only copy", "keeps dashboards open", "REPEATABLE READ"], *AMBER)
box(1130, 850, 340, 90, "Nightly backup", ["pg_dump at 03:00, last 7 days"], *GREY)
box(420, 850, 440, 90, "GitHub Actions → Render", ["tests on every push, deploys main"], *VIOLET)

arrow([(260, 430), (420, 430)], "HTTPS", (340, 415), both=True)
arrow([(860, 125), (1130, 125)], "get / set", (995, 110), both=True)
arrow([(860, 380), (1130, 380)], "grades, weights,|logins: write + read", (995, 341), both=True)
arrow([(1130, 680), (860, 680)], "dashboards: read", (995, 665))
arrow([(1300, 460), (1300, 600)], "WAL stream", (1288, 537), anchor="end")
arrow([(1300, 760), (1300, 850)])
arrow([(640, 850), (640, 760)], "deploy", (652, 812), dashed=True, anchor="start")
o.append("</svg>")
Path(__file__).with_name("architecture.svg").write_text("\n".join(o), encoding="utf-8")
