"""
Ders × PO özeti: bir dersin her PO için öğrenci ortalaması.

PostgreSQL'de MATERIALIZED VIEW: sonuç diskte hazır durur, ısı haritası hesap yapmadan okur;
notlar değişince REFRESH ... CONCURRENTLY ile yenilenir. CONCURRENTLY tekil index ister.
SQLite materialized view desteklemediği için aynı sorgu orada normal VIEW olur.

Not: Kaynak tabloların sütunlarını değiştiren ileriki migration'lar bu view'ı önce kaldırmalıdır.
"""
from django.db import migrations, models

SUMMARY_SQL = """
WITH lo_score AS (
    -- Adım 1: öğrencinin LO puanı = Σ(ağırlık × not) ÷ Σ ağırlık (not 100'lük ölçekte)
    SELECT g.student_id, m.learning_outcome_id,
           SUM(m.weight * g.score * 100.0 / a.max_score) / SUM(m.weight) AS score
    FROM outcomes_studentgrade g
    JOIN outcomes_assessment a ON a.id = g.assessment_id
    JOIN outcomes_assessment_lo_mapping m ON m.assessment_id = a.id
    GROUP BY g.student_id, m.learning_outcome_id
), student_course_po AS (
    -- Adım 2: öğrencinin yalnızca bu dersten gelen PO puanı
    SELECT s.student_id, lo.course_id, p.program_outcome_id,
           SUM(p.weight * s.score) / SUM(p.weight) AS score
    FROM lo_score s
    JOIN outcomes_learningoutcome lo ON lo.id = s.learning_outcome_id
    JOIN outcomes_lo_po_mapping p ON p.learning_outcome_id = lo.id
    GROUP BY s.student_id, lo.course_id, p.program_outcome_id
)
SELECT course_id || '-' || program_outcome_id AS id,
       course_id, program_outcome_id,
       ROUND(AVG(score), 2) AS average,
       COUNT(*) AS student_count
FROM student_course_po
GROUP BY course_id, program_outcome_id
"""


def create_view(apps, schema_editor):
    if schema_editor.connection.vendor == 'postgresql':
        schema_editor.execute(f'CREATE MATERIALIZED VIEW outcomes_course_po_summary AS {SUMMARY_SQL}')
        schema_editor.execute('CREATE UNIQUE INDEX course_po_summary_uniq ON outcomes_course_po_summary (id)')
    else:
        schema_editor.execute(f'CREATE VIEW outcomes_course_po_summary AS {SUMMARY_SQL}')


def drop_view(apps, schema_editor):
    kind = 'MATERIALIZED VIEW' if schema_editor.connection.vendor == 'postgresql' else 'VIEW'
    schema_editor.execute(f'DROP {kind} IF EXISTS outcomes_course_po_summary')


class Migration(migrations.Migration):
    dependencies = [('outcomes', '0002_assessment_max_score_validation')]

    operations = [
        migrations.RunPython(create_view, drop_view),
        migrations.CreateModel(
            name='CoursePOSummary',
            fields=[
                ('id', models.CharField(max_length=50, primary_key=True, serialize=False)),
                ('average', models.DecimalField(decimal_places=2, max_digits=5)),
                ('student_count', models.PositiveIntegerField()),
            ],
            options={'db_table': 'outcomes_course_po_summary', 'managed': False},
        ),
    ]
