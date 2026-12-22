"""
CSV ile toplu not yükleme: dosyayı okur ve doğrular, veritabanına yazmaz.

Beklenen sütunlar: username, assessment, score (fazla sütunlar yok sayılır).
Türkçe Excel'in ürettiği dosyalar da kabul edilir: ayırıcı ';', ondalık virgül,
Windows-1254 karakter kodlaması.
"""
import csv
import io
from dataclasses import dataclass, field
from typing import List

from .grading import GradeChange, parse_score
from .models import User

REQUIRED_COLUMNS = ('username', 'assessment', 'score')
MAX_FILE_SIZE = 1024 * 1024  # 1 MB
MAX_ROWS = 5000


@dataclass
class ParsedCsv:
    changes: List[GradeChange] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    skipped: int = 0  # notu boş bırakılmış satırlar


def _decode(content: bytes) -> str:
    try:
        return content.decode('utf-8-sig')
    except UnicodeDecodeError:
        return content.decode('cp1254', errors='replace')


def _key(name: str) -> str:
    return (name or '').strip().casefold()


def parse_grade_csv(course, uploaded_file) -> ParsedCsv:
    """
    Dosyadaki TÜM hataları satır numarasıyla toplar; hoca dosyayı tek seferde
    düzeltebilir. errors doluysa çağıran taraf hiçbir şey yazmamalıdır.
    """
    parsed = ParsedCsv()
    if uploaded_file.size > MAX_FILE_SIZE:
        parsed.errors.append('Dosya 1 MB sınırını aşıyor.')
        return parsed

    text = _decode(uploaded_file.read())
    header = text.split('\n', 1)[0]
    delimiter = ';' if header.count(';') > header.count(',') else ','
    reader = csv.DictReader(io.StringIO(text, newline=''), delimiter=delimiter, restval='')
    reader.fieldnames = [_key(name) for name in (reader.fieldnames or [])]
    missing = [column for column in REQUIRED_COLUMNS if column not in reader.fieldnames]
    if missing:
        parsed.errors.append(f"Eksik sütun: {', '.join(missing)}. Beklenen: {', '.join(REQUIRED_COLUMNS)}.")
        return parsed

    students = dict(
        User.objects.filter(role=User.Role.STUDENT, enrollments__course=course).values_list('username', 'pk')
    )
    assessments = {_key(a.name): a for a in course.assessments.all()}
    first_line_of = {}

    try:
        for count, row in enumerate(reader, start=1):
            if count > MAX_ROWS:
                parsed.errors.append(f'Dosyada en fazla {MAX_ROWS} satır olabilir.')
                break
            line = reader.line_num
            username, assessment_name = row['username'].strip(), row['assessment'].strip()
            student_id = students.get(username)
            assessment = assessments.get(_key(assessment_name))
            if student_id is None:
                parsed.errors.append(f'Satır {line}: "{username}" bu derse kayıtlı bir öğrenci değil.')
            if assessment is None:
                parsed.errors.append(f'Satır {line}: "{assessment_name}" bu dersin değerlendirmesi değil.')
            if student_id is None or assessment is None:
                continue

            key = (student_id, assessment.pk)
            if key in first_line_of:
                parsed.errors.append(
                    f'Satır {line}: {username} / {assessment.name} zaten satır {first_line_of[key]} içinde var.'
                )
                continue
            first_line_of[key] = line

            try:
                score = parse_score(row['score'], assessment)
            except ValueError as exc:
                parsed.errors.append(f'Satır {line}: {username} / {assessment.name}: {exc}.')
                continue
            if score is None:
                parsed.skipped += 1  # boş not: henüz girilmemiş, mevcut nota dokunma
            else:
                parsed.changes.append(GradeChange(student_id, assessment.pk, score))
    except csv.Error as exc:
        parsed.errors.append(f'Dosya CSV olarak okunamadı (satır {reader.line_num}): {exc}.')

    if not parsed.errors and not parsed.changes:
        parsed.errors.append('Dosyada yüklenecek not bulunamadı.')
    return parsed
