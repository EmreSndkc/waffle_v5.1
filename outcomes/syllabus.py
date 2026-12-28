"""
Syllabus PDF'inden ders planı okur: kazanımlar, değerlendirme yüzdeleri ve LO→PO katkı tablosu.

Üniversitenin Bilgi Paketi sayfalarının (obs.acibadem.edu.tr/oibs/bologna) Türkçe ve İngilizce
çıktısına göre yazılmıştır. Veritabanına yazmaz: sonuç ders planı sayfasında gösterilir, hoca
düzeltip kaydeder. Tablolar metinden değil kelimelerin sayfadaki yerinden okunur, çünkü katkı
tablosundaki boş hücreler düz metinde kaybolur.
"""
import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

import pdfplumber

logging.getLogger('pdfminer').setLevel(logging.ERROR)  # yazı tipi uyarıları günlüğü doldurmasın

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 20

# Bölüm başlıkları. Sıra önemlidir: "Contribution of Learning Outcomes…" kazanım başlığı değildir.
HEADINGS = [
    ('matrix', ('contribution of learning outcomes', 'dersin program çıktılarına katkısı',
                'öğrenme çıktılarının program', 'contribution to program')),
    ('assessments', ('assessment methods', 'değerlendirme ölçütleri', 'değerlendirme sistemi', 'ölçme ve değerlendirme',
                     'evaluation system', 'assessment', 'grading', 'değerlendirme')),
    ('outcomes', ('course learning outcomes', 'learning outcomes', 'dersin öğrenme çıktıları', 'öğrenme çıktıları',
                  'ders kazanımları', 'öğrenme kazanımları')),
    ('other', ('ects allocated', 'akts hesaplama', 'weekly', 'haftalık', 'ders konuları', 'course category', 'ders yapısı',
               'recommended', 'ders kaynakları', 'planned learning', 'planlanan öğrenme', 'course details', 'textbook',
               'course content', 'course schedule')),
]
# "% 30" ya da "30%". Önce ilki aranır: "Midterm 1 % 30" satırındaki 1 adettir, yüzde değil
PERCENTS = (re.compile(r'%\s*(\d{1,3}(?:[.,]\d+)?)'), re.compile(r'(\d{1,3}(?:[.,]\d+)?)\s*%'))
TOTAL = re.compile(r'^(total|toplam)\b', re.I)
NUMBER = re.compile(r'^(?:LO|CLO|ÖÇ|DÖÇ|Ö|C|Ç)?\s?(\d{1,2})[.):]?$', re.I)
PO_HEADER = re.compile(r'^(?:PO|PÇ|PLO|P)\s?(\d{1,2})$', re.I)
LEVEL_NOTE = re.compile(r'^(additive level|katkı düzeyi|katkı seviyesi)', re.I)


class SyllabusError(Exception):
    """Kullanıcıya gösterilecek okuma hatası."""


@dataclass
class Line:
    y: float
    words: List[dict]

    @property
    def text(self) -> str:
        return ' '.join(word['text'] for word in self.words)


@dataclass
class Syllabus:
    text: str = ''
    outcomes: List[str] = field(default_factory=list)
    assessments: List[Tuple[str, int]] = field(default_factory=list)  # (ad, yüzde)
    po_weights: Dict[Tuple[int, int], int] = field(default_factory=dict)  # (kazanım sırası, PO no) → 1–5

    def mentions(self, course_code: str) -> bool:
        return re.sub(r'\s+', '', course_code).lower() in re.sub(r'\s+', '', self.text).lower()


def _lower(text: str) -> str:
    return text.replace('İ', 'i').replace('I', 'ı').lower()


def _heading(text: str):
    # İngilizce başlıktaki "I" ile Türkçe "ı" karışmasın diye iki biçim de denenir
    forms = {_lower(text), text.lower()}
    for kind, starts in HEADINGS:
        if len(text) < 130 and any(form.startswith(start) for form in forms for start in starts):
            return kind
    return None


def _read_lines(file) -> List[Line]:
    if file.size > MAX_BYTES:
        raise SyllabusError('Dosya 5 MB sınırını aşıyor.')
    try:
        with pdfplumber.open(file) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise SyllabusError(f'Dosya {MAX_PAGES} sayfadan uzun. Yalnızca bu dersin syllabus\'ını yükleyin.')
            lines, offset = [], 0
            for page in pdf.pages:
                rows = []
                for word in sorted(page.extract_words(x_tolerance=1.5), key=lambda w: (w['top'] + w['bottom']) / 2):
                    y = (word['top'] + word['bottom']) / 2
                    if rows and abs(rows[-1].y - offset - y) < 3:
                        rows[-1].words.append(word)
                    else:
                        rows.append(Line(offset + y, [word]))
                for row in rows:
                    row.words.sort(key=lambda w: w['x0'])
                lines += rows
                offset += float(page.height)
    except SyllabusError:
        raise
    except Exception as exc:  # bozuk PDF'te kütüphane çok çeşitli hatalar verebilir
        raise SyllabusError('Bu dosya PDF olarak okunamadı.') from exc
    if not lines:
        raise SyllabusError('PDF\'te yazı bulunamadı; taranmış bir görüntü olabilir. Sayfayı tarayıcıdan "PDF olarak kaydedin".')
    return lines


def _sections(lines):
    sections, current = {}, None
    for line in lines:
        kind = _heading(line.text)
        if kind:
            # Aynı başlık yeniden geçerse (ör. içindekiler) dolu olan ilk bölüm korunur
            current = sections.setdefault(kind, []) if not sections.get(kind) else []
        elif current is not None:
            current.append(line)
    return sections


def _parse_assessments(lines):
    found = {}
    for line in lines:
        match = next(filter(None, (pattern.search(line.text) for pattern in PERCENTS)), None)
        if not match:
            continue
        name = line.text.replace(match[0], '').strip(' :-–|()')
        name = re.sub(r'\s+\d+$', '', name).strip(' :-–|()')  # "Midterm 1 % 25": 1 adet
        percent = round(float(match[1].replace(',', '.')))
        if name and not TOTAL.match(name) and 0 < percent <= 100:
            found.setdefault(name[:100], percent)
    return list(found.items())


def _parse_outcomes(lines):
    """
    Numaralı kazanımlar. Tabloda numara, birden çok satıra kayan metnin ortasında durabilir:
    hangi satırın hangi numaraya ait olduğu satır aralıklarından bulunur.
    """
    rows, numbers = [], []
    for line in lines:
        words, match = line.words, NUMBER.match(line.words[0]['text'])
        if match and int(match[1]) == len(numbers) + 1 and (not numbers or words[0]['x0'] < numbers[0][1] + 12):
            numbers.append((len(rows), words[0]['x0']))
            words = words[1:]
        rows.append((line.y, ' '.join(word['text'] for word in words)))
    if not numbers:
        return []

    outcomes = [[rows[index][1]] for index, _ in numbers]
    # İlk numaradan önceki satırlar: tablo başlığı değilse ilk kazanımın üst satırlarıdır
    if not outcomes[0][0]:
        outcomes[0] = [text for _, text in rows[:numbers[0][0]]] + outcomes[0]
    for position, (index, _) in enumerate(numbers):
        end = numbers[position + 1][0] if position + 1 < len(numbers) else len(rows)
        between = rows[index + 1:end]
        if not between:
            continue
        if position + 1 == len(numbers):
            cut = len(between)
        else:
            ys = [row[0] for row in rows[index:end + 1]]
            gaps = [below - above for above, below in zip(ys, ys[1:])]
            cut = gaps.index(max(gaps)) if max(gaps) > 1.2 * min(gaps) else len(between)
            outcomes[position + 1] = [text for _, text in between[cut:]] + outcomes[position + 1]
        outcomes[position] += [text for _, text in between[:cut]]
    return [text for text in (' '.join(filter(None, parts)).strip() for parts in outcomes) if text]


def _parse_matrix(lines):
    columns, weights = {}, {}
    for line in lines:
        header = {int(m[1]): (w['x0'] + w['x1']) / 2 for w in line.words if (m := PO_HEADER.match(w['text']))}
        if len(header) >= 5:
            columns = header
            continue
        first = NUMBER.match(line.words[0]['text'])
        if not columns or not first or LEVEL_NOTE.match(line.text):
            continue
        for word in line.words[1:]:
            if word['text'] in '12345' and len(word['text']) == 1:
                x = (word['x0'] + word['x1']) / 2
                number = min(columns, key=lambda n: abs(columns[n] - x))
                weights[int(first[1]) - 1, number] = int(word['text'])
    return weights


def parse_syllabus(file) -> Syllabus:
    lines = _read_lines(file)
    sections = _sections(lines)
    syllabus = Syllabus(
        text='\n'.join(line.text for line in lines),
        outcomes=_parse_outcomes(sections.get('outcomes', [])),
        assessments=_parse_assessments(sections.get('assessments', [])),
        po_weights=_parse_matrix(sections.get('matrix', [])),
    )
    if not syllabus.outcomes and not syllabus.assessments:
        raise SyllabusError('Dosyada kazanım ya da değerlendirme tablosu bulunamadı. Planı aşağıdan elle girebilirsiniz.')
    syllabus.po_weights = {
        key: weight for key, weight in syllabus.po_weights.items() if key[0] < len(syllabus.outcomes)
    }
    return syllabus
