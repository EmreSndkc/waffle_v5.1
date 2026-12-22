"""
Toplu not işlemleri: not tablosu (tek form) ve CSV yükleme aynı kuralları kullanır.

Akış: önce tüm girdiler doğrulanır → hata yoksa değişikliklerin hepsi TEK
transaction içinde yazılır (ya hepsi ya hiçbiri) → etkilenen her öğrencinin
PO puanı bir kez yeniden hesaplanır.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Iterable, Optional

from django.db import transaction

from .models import Assessment, StudentGrade
from .services import POCalculatorService


@dataclass(frozen=True)
class GradeChange:
    student_id: int
    assessment_id: int
    score: Optional[Decimal]  # None → not silinir


@dataclass
class ApplyResult:
    created: int = 0
    updated: int = 0
    deleted: int = 0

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
        return ', '.join(parts) or 'değişiklik yok'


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


@transaction.atomic
def apply_grade_changes(changes: Iterable[GradeChange]) -> ApplyResult:
    """Değişiklikleri tek transaction içinde uygular; herhangi biri hata verirse hepsi geri alınır."""
    result = ApplyResult()
    # Satırlar sabit sırada kilitlenir: aynı anda yüklenen iki dosya birbirini kilitlemez (deadlock)
    changes = sorted(changes, key=lambda change: (change.student_id, change.assessment_id))
    with POCalculatorService.deferred_recalculation():
        for change in changes:
            grade = (
                StudentGrade.objects.select_for_update()
                .filter(student_id=change.student_id, assessment_id=change.assessment_id)
                .first()
            )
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
    return result
