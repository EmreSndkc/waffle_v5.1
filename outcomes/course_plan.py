"""
Ders planı: dersin kazanımları (LO), değerlendirmeleri ve değerlendirme → LO yüzdeleri.

Plan üç yerden gelir (veritabanı, form, syllabus) ama hep aynı CoursePlan nesnesine çevrilir;
böylece syllabus önizlemesi ile elle düzenleme aynı sayfayı ve aynı kayıt kodunu kullanır.
"""
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from functools import partial
from typing import Dict, List, Optional

from django.db import transaction
from django.db.models import Max

from .grading import format_score
from .models import Assessment, Assessment_LO_Mapping, LearningOutcome, LO_PO_Mapping, ProgramOutcome
from .services import POCalculatorService

HUNDRED = Decimal('100')
MAX_ROWS = 40


@dataclass
class OutcomeRow:
    pk: Optional[int] = None
    code: str = ''
    description: str = ''
    remove: bool = False
    po_weights: Dict[int, int] = field(default_factory=dict)  # PO id → 0–5; boşsa kayıtlı ağırlıklara dokunulmaz

    @property
    def blank(self):
        return self.pk is None and not self.description


@dataclass
class AssessmentRow:
    pk: Optional[int] = None
    name: str = ''
    max_score: str = '100'
    remove: bool = False
    shares: Dict[int, str] = field(default_factory=dict)  # kazanım satırının sırası → yüzde

    @property
    def blank(self):
        return self.pk is None and not self.name


@dataclass
class CoursePlan:
    outcomes: List[OutcomeRow]
    assessments: List[AssessmentRow]
    errors: List[str] = field(default_factory=list)

    @property
    def has_po_weights(self):
        return any(row.po_weights for row in self.outcomes)

    def add_blank_rows(self, outcomes=0, assessments=0):
        codes = {row.code for row in self.outcomes}
        number = 1
        for _ in range(outcomes):
            while f'LO{number}' in codes:
                number += 1
            codes.add(f'LO{number}')
            self.outcomes.append(OutcomeRow(code=f'LO{number}'))
        self.assessments += [AssessmentRow() for _ in range(assessments)]
        return self


def plan_from_database(course) -> CoursePlan:
    outcomes = [OutcomeRow(lo.pk, lo.code, lo.description) for lo in course.learning_outcomes.order_by('code')]
    index = {row.pk: position for position, row in enumerate(outcomes)}
    assessments = [AssessmentRow(a.pk, a.name, format_score(a.max_score)) for a in course.assessments.order_by('id')]
    by_pk = {row.pk: row for row in assessments}
    for mapping in Assessment_LO_Mapping.objects.filter(assessment__course=course):
        by_pk[mapping.assessment_id].shares[index[mapping.learning_outcome_id]] = format_score(mapping.weight * HUNDRED)
    return CoursePlan(outcomes, assessments)


def plan_from_syllabus(course, syllabus) -> CoursePlan:
    """
    Syllabus'ı kayıtlı planın üstüne koyar: aynı kodlu kazanım ve aynı adlı değerlendirme güncellenir,
    ötekiler eklenir. Hiçbir kayıt silinmez, silmeye hoca karar verir.

    Syllabus hangi sınavın hangi kazanımı ölçtüğünü yazmaz; bu yüzden değerlendirmenin dersteki
    yüzdesi bütün kazanımlara aynı uygulanır. Hoca tablodan ayrıştırabilir.
    """
    plan = plan_from_database(course)
    po_ids = {int(po.code[2:]): po.pk for po in ProgramOutcome.objects.all() if po.code[2:].isdigit()}
    by_code = {row.code.upper(): row for row in plan.outcomes}
    read = []
    for position, description in enumerate(syllabus.outcomes):
        code = f'LO{position + 1}'
        row = by_code.get(code)
        if row is None:
            row = OutcomeRow(code=code)
            plan.outcomes.append(row)
        row.description = description
        if syllabus.po_weights:
            row.po_weights = {pk: syllabus.po_weights.get((position, number), 0) for number, pk in po_ids.items()}
        read.append(row)

    by_name = {row.name.casefold(): row for row in plan.assessments}
    targets = [plan.outcomes.index(row) for row in read] or range(len(plan.outcomes))
    for name, percent in syllabus.assessments:
        row = by_name.get(name.casefold())
        if row is None:
            row = AssessmentRow(name=name)
            plan.assessments.append(row)
        row.shares = {**row.shares, **{target: str(percent) for target in targets}}
    return plan


def _number(raw) -> Decimal:
    value = Decimal(raw.strip().replace(',', '.'))
    if not value.is_finite():
        raise InvalidOperation
    return value


def plan_from_form(course, data) -> CoursePlan:
    """Formu okur ve doğrular. Hatalar plan.errors içinde toplanır; kullanıcının yazdıkları kaybolmaz."""
    def count(name):
        raw = data.get(name, '')
        return min(int(raw), MAX_ROWS) if raw.isdigit() else 0

    def own(raw, allowed):
        return int(raw) if raw.isdigit() and int(raw) in allowed else None

    outcome_ids = set(course.learning_outcomes.values_list('pk', flat=True))
    highest = dict(course.assessments.annotate(top=Max('grades__score')).values_list('pk', 'top'))
    program_outcomes = list(ProgramOutcome.objects.all())
    errors = []

    outcomes = []
    for i in range(count('lo_count')):
        row = OutcomeRow(
            own(data.get(f'lo-{i}-id', ''), outcome_ids), data.get(f'lo-{i}-code', '').strip().upper(),
            data.get(f'lo-{i}-text', '').strip(), f'lo-{i}-remove' in data,
        )
        for po in program_outcomes:
            raw = data.get(f'p-{i}-{po.pk}')
            if raw in {'0', '1', '2', '3', '4', '5'}:
                row.po_weights[po.pk] = int(raw)
            elif raw is not None:
                errors.append(f'{row.code} {po.code}: ağırlık 0 ile 5 arasında olmalı.')
        outcomes.append(row)

    assessments = []
    for j in range(count('as_count')):
        row = AssessmentRow(
            own(data.get(f'as-{j}-id', ''), highest), data.get(f'as-{j}-name', '').strip(),
            data.get(f'as-{j}-max', '').strip(), f'as-{j}-remove' in data,
        )
        row.shares = {i: raw.strip() for i in range(len(outcomes)) if (raw := data.get(f's-{j}-{i}', '')).strip()}
        assessments.append(row)

    kept = [row for row in outcomes if not row.remove and not row.blank]
    for row in kept:
        if not row.description:
            errors.append(f'{row.code or "Kazanım"}: açıklama boş olamaz. Silmek için "sil" kutusunu işaretleyin.')
        if not row.code or len(row.code) > 10:
            errors.append(f'"{row.description[:40]}": kod 1–10 karakter olmalı (örn. LO1).')
    codes = [row.code for row in kept]
    errors += [f'{code} kodu iki kez kullanılmış.' for code in sorted({c for c in codes if c and codes.count(c) > 1})]

    names = [row.name.casefold() for row in assessments if not row.remove and row.name]
    for row in assessments:
        top = highest.get(row.pk)
        if row.remove:
            if top is not None:
                errors.append(f'{row.name}: girilmiş notları olduğu için silinemez.')
            continue
        if row.blank:
            continue
        if not row.name or len(row.name) > 100:
            errors.append('Değerlendirme adı 1–100 karakter olmalı.')
        elif names.count(row.name.casefold()) > 1:
            errors.append(f'{row.name} adı iki kez kullanılmış.')
            names = [name for name in names if name != row.name.casefold()]
        try:
            full = _number(row.max_score)
            if not 0 < full <= 100:
                raise InvalidOperation
            if top is not None and full < top:
                errors.append(f'{row.name}: tam puan {row.max_score} olamaz, {format_score(top)} alan öğrenci var.')
        except InvalidOperation:
            errors.append(f'{row.name}: tam puan 0 ile 100 arasında olmalı.')
        for raw in row.shares.values():
            try:
                if not 0 <= _number(raw) <= 100 or _number(raw) % 1:
                    raise InvalidOperation
            except InvalidOperation:
                errors.append(f'{row.name}: "{raw}" geçerli bir yüzde değil (0–100 arası tam sayı).')
    return CoursePlan(outcomes, assessments, errors)


def _sync(existing, key, weight, create):
    """Ağırlığı istenen değere getirir. Değişmeyen satıra dokunmaz: gereksiz hesaplama tetiklenmesin."""
    mapping = existing.get(key)
    if not weight:
        if mapping:
            mapping.delete()
    elif mapping is None:
        create(weight=weight)
    elif mapping.weight != weight:
        mapping.weight = weight
        mapping.save()


@transaction.atomic
def save_plan(course, plan: CoursePlan):
    """Planı tek transaction'da yazar; etkilenen her öğrencinin PO puanı bir kez yeniden hesaplanır."""
    with POCalculatorService.deferred_recalculation():
        for lo in course.learning_outcomes.filter(pk__in=[row.pk for row in plan.outcomes if row.remove and row.pk]):
            lo.delete()
        # grades=None: form doğrulanırken notu yoktu ama o sırada girilmiş olabilir, notlu olan silinmez
        for assessment in course.assessments.filter(
            pk__in=[row.pk for row in plan.assessments if row.remove and row.pk], grades=None,
        ):
            assessment.delete()

        po_weights = {
            (m.learning_outcome_id, m.program_outcome_id): m
            for m in LO_PO_Mapping.objects.filter(learning_outcome__course=course)
        }
        shares = {
            (m.assessment_id, m.learning_outcome_id): m
            for m in Assessment_LO_Mapping.objects.filter(assessment__course=course)
        }
        outcomes = {}
        for index, row in enumerate(plan.outcomes):
            if row.remove or row.blank:
                continue
            lo, _ = LearningOutcome.objects.update_or_create(
                pk=row.pk, course=course, defaults={'code': row.code, 'description': row.description},
            )
            outcomes[index] = lo
            for po_id, weight in row.po_weights.items():
                _sync(po_weights, (lo.pk, po_id), weight,
                      partial(LO_PO_Mapping.objects.create, learning_outcome=lo, program_outcome_id=po_id))

        for row in plan.assessments:
            if row.remove or row.blank:
                continue
            assessment, _ = Assessment.objects.update_or_create(
                pk=row.pk, course=course, defaults={'name': row.name, 'max_score': _number(row.max_score)},
            )
            for index, lo in outcomes.items():
                _sync(shares, (assessment.pk, lo.pk), _number(row.shares.get(index, '0')) / HUNDRED,
                      partial(Assessment_LO_Mapping.objects.create, assessment=assessment, learning_outcome=lo))
