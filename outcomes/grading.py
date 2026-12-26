"""
Toplu not işlemleri: not tablosu (tek form) ve CSV yükleme aynı kuralları kullanır.

Akış: önce tüm girdiler doğrulanır → hata yoksa değişikliklerin hepsi TEK
transaction içinde yazılır (ya hepsi ya hiçbiri) → etkilenen her öğrencinin
PO puanı bir kez yeniden hesaplanır.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Dict, Iterable, Optional, Tuple

from django.db import transaction

from .models import Assessment, StudentGrade
from .services import POCalculatorService


class StaleGradesError(Exception):
    """Hocanın önizlemede gördüğü not, onaylayana kadar değişmiş."""


@dataclass(frozen=True)
class GradeChange:
    student_id: int
    assessment_id: int
    score: Optional[Decimal]  # None → not silinir


# Önizlemedeki eski notlar: {(öğrenci, değerlendirme): not ya da None}
SeenScores = Dict[Tuple[int, int], Optional[Decimal]]


@dataclass
class ApplyResult:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    students: int = 0  # PO puanı yeniden hesaplanan öğrenci

    @property
    def total(self) -> int:
        return self.created + self.updated + self.deleted

    def summary(self) -> str:
        parts = []
        if self.created:
            parts.append(f'{self.created} yeni not')
        if self.updated:
            parts.append(f'{self.updated} güncelleme')
        if self.deleted:
            parts.append(f'{self.deleted} silme')
        text = ', '.join(parts) or 'değişiklik yok'
        return f'{text}. {recalculated(self.students)}'.strip()


def recalculated(count: int) -> str:
    return f'{count} öğrencinin PO puanları güncellendi.' if count else ''


def parse_score(raw: str, assessment: Assessment) -> Optional[Decimal]:
    """
    Metinden not üretir; boşsa None. Ondalık ayırıcı olarak nokta da virgül de kabul
    edilir (Türkçe Excel "85,5" yazar). Geçersizse anlaşılır mesajla ValueError verir.
    """
    text = (raw or '').strip().replace(',', '.')
    if not text:
        return None
    try:
        score = Decimal(text)
    except InvalidOperation:
        raise ValueError(f'"{raw.strip()}" bir sayı değil')
    if not score.is_finite():
        raise ValueError(f'"{raw.strip()}" geçerli bir not değil')
    if score < 0:
        raise ValueError('not negatif olamaz')
    if score > assessment.max_score:
        raise ValueError(f'not, tam puanı ({float(assessment.max_score):g}) aşamaz')
    if -score.as_tuple().exponent > 2:
        raise ValueError('en fazla iki ondalık basamak girilebilir')
    return score


def format_score(score):
    """66.00 → "66", 72.50 → "72,5" (ekrandaki yazım)"""
    return '' if score is None else f'{score.normalize():f}'.replace('.', ',')


@transaction.atomic
def apply_grade_changes(changes: Iterable[GradeChange], seen: Optional[SeenScores] = None) -> ApplyResult:
    """
    Değişiklikleri tek transaction içinde uygular; herhangi biri hata verirse hepsi geri alınır.

    seen verilirse her not, kilitlendikten sonra önizlemede görülen değerle karşılaştırılır.
    Biri bile değişmişse StaleGradesError (optimistic concurrency control): önizleme ile onay
    arasında dakikalar geçebilir, o süre boyunca satırlar kilitli tutulmaz.
    """
    result = ApplyResult()
    # Satırlar sabit sırada kilitlenir: aynı anda yüklenen iki dosya birbirini kilitlemez (deadlock)
    changes = sorted(changes, key=lambda change: (change.student_id, change.assessment_id))
    with POCalculatorService.deferred_recalculation() as affected:
        for change in changes:
            grade = (
                StudentGrade.objects.select_for_update()
                .filter(student_id=change.student_id, assessment_id=change.assessment_id)
                .first()
            )
            if seen is not None and seen[change.student_id, change.assessment_id] != (grade and grade.score):
                raise StaleGradesError
            if change.score is None:
                if grade:
                    grade.delete()
                    result.deleted += 1
                continue
            if grade is None:
                grade = StudentGrade(student_id=change.student_id, assessment_id=change.assessment_id)
                result.created += 1
            elif grade.score == change.score:
                continue
            else:
                result.updated += 1
            grade.score = change.score
            grade.full_clean()
            grade.save()
    result.students = len(affected)
    return result
