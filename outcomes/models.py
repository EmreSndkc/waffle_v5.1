from decimal import Decimal

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

HUNDRED = Decimal('100')


def normalize_score(score, max_score) -> Decimal:
    """Ham notu 100'lük ölçeğe çevirir: score × 100 ÷ max_score."""
    return Decimal(score) * HUNDRED / Decimal(max_score)


# ==============================================================================
# 1. KULLANICI & ROLLER (RBAC)
# ==============================================================================
class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Sistem Yöneticisi'
        DEPT_HEAD = 'DEPT_HEAD', 'Bölüm Başkanı'
        INSTRUCTOR = 'INSTRUCTOR', 'Öğretim Üyesi'
        STUDENT = 'STUDENT', 'Öğrenci'

    role = models.CharField('rol', max_length=20, choices=Role.choices, default=Role.STUDENT)
    student_number = models.CharField('öğrenci numarası', max_length=20, blank=True, null=True, unique=True)

    class Meta(AbstractUser.Meta):
        verbose_name = 'kullanıcı'
        verbose_name_plural = 'kullanıcılar'
        indexes = [
            # "Tüm öğrenciler / tüm hocalar" listeleri
            models.Index(fields=['role'], name='user_role_idx'),
        ]

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"


# ==============================================================================
# 2. BÖLÜM VE PROGRAM ÇIKTILARI (PO 1..11)
# ==============================================================================
class ProgramOutcome(models.Model):
    code = models.CharField('kod', max_length=10, unique=True)  # Örn: PO1, PO2, ..., PO11
    title = models.CharField('ad', max_length=255)
    description = models.TextField('açıklama')

    class Meta:
        verbose_name = 'program çıktısı'
        verbose_name_plural = 'program çıktıları'
        ordering = ['id']

    def __str__(self):
        return f"{self.code} - {self.title}"


# ==============================================================================
# 3. DERS, KAYIT VE DERS ÇIKTILARI (COURSES, ENROLLMENT & LEARNING OUTCOMES)
# ==============================================================================
class Course(models.Model):
    code = models.CharField('kod', max_length=20, unique=True)  # Örn: CSE 311
    title = models.CharField('ad', max_length=255)
    term = models.CharField('dönem', max_length=50, default='Fall 2026')
    instructor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={'role': User.Role.INSTRUCTOR},
        related_name='courses',
        verbose_name='öğretim üyesi',
    )
    students = models.ManyToManyField(
        User,
        through='Enrollment',
        related_name='enrolled_courses',
        blank=True,
    )

    class Meta:
        verbose_name = 'ders'
        verbose_name_plural = 'dersler'
        ordering = ['code']

    def __str__(self):
        return f"{self.code} - {self.title}"


class Enrollment(models.Model):
    """
    Öğrenci ↔ ders kaydı. Hangi öğrencinin hangi derste olduğunu tutar;
    not girme ekranı ve yeniden hesaplama bu tabloya göre çalışır.
    """
    student = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        limit_choices_to={'role': User.Role.STUDENT},
        related_name='enrollments',
        verbose_name='öğrenci',
    )
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='enrollments', verbose_name='ders')
    enrolled_at = models.DateTimeField('kayıt tarihi', auto_now_add=True)

    class Meta:
        verbose_name = 'ders kaydı'
        verbose_name_plural = 'ders kayıtları'
        constraints = [
            models.UniqueConstraint(fields=['student', 'course'], name='uniq_enrollment_student_course'),
        ]
        indexes = [
            # Bir dersin öğrenci listesi (unique index öğrenci → ders yönünü karşılar)
            models.Index(fields=['course', 'student'], name='enroll_course_student_idx'),
        ]

    def __str__(self):
        return f"{self.student.username} @ {self.course.code}"


class LearningOutcome(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='learning_outcomes', verbose_name='ders')
    code = models.CharField('kod', max_length=10)  # Örn: LO1, LO2
    description = models.TextField('açıklama')

    class Meta:
        verbose_name = 'ders kazanımı'
        verbose_name_plural = 'ders kazanımları'
        ordering = ['course', 'code']
        constraints = [
            models.UniqueConstraint(fields=['course', 'code'], name='uniq_lo_course_code'),
        ]

    def __str__(self):
        return f"{self.course.code} - {self.code}"


class LO_PO_Mapping(models.Model):
    """
    Her dersin Learning Outcome'ı, Program Outcome'a 1-5 arası tam sayı bir ağırlıkla bağlanır.
    """
    learning_outcome = models.ForeignKey(LearningOutcome, on_delete=models.CASCADE, related_name='po_mappings', verbose_name='ders kazanımı')
    program_outcome = models.ForeignKey(ProgramOutcome, on_delete=models.CASCADE, related_name='lo_mappings', verbose_name='program çıktısı')
    weight = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="1 ile 5 arasında tam sayı ağırlık",
        verbose_name='ağırlık',
    )

    class Meta:
        verbose_name = 'kazanım-çıktı ağırlığı'
        verbose_name_plural = 'kazanım-çıktı ağırlıkları'
        constraints = [
            models.UniqueConstraint(fields=['learning_outcome', 'program_outcome'], name='uniq_lo_po'),
            models.CheckConstraint(check=Q(weight__gte=1) & Q(weight__lte=5), name='lo_po_weight_1_5'),
        ]
        indexes = [
            # PO → LO yönü: "bu PO'yu hangi LO'lar besliyor?"
            models.Index(fields=['program_outcome', 'learning_outcome'], name='lo_po_po_lo_idx'),
        ]

    def __str__(self):
        return f"{self.learning_outcome} -> {self.program_outcome.code} (w: {self.weight})"


# ==============================================================================
# 4. DEĞERLENDİRMELER VE NOTLAR (ASSESSMENTS & GRADES)
# ==============================================================================
class Assessment(models.Model):
    """
    Ders içi değerlendirmeler: Midterm, Project, Final, Quiz vb.
    """
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='assessments', verbose_name='ders')
    name = models.CharField('ad', max_length=100)  # Örn: Midterm, Project
    max_score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('100.0'),
        validators=[MinValueValidator(Decimal('0.01')), MaxValueValidator(Decimal('100.00'))],
        help_text="Değerlendirmenin tam puanı (örn. 20 üzerinden quiz için 20). Notlar hesaplamada 100'lük ölçeğe çevrilir.",
        verbose_name='tam puan',
    )

    class Meta:
        verbose_name = 'değerlendirme'
        verbose_name_plural = 'değerlendirmeler'
        ordering = ['course', 'id']
        constraints = [
            models.UniqueConstraint(fields=['course', 'name'], name='uniq_assessment_course_name'),
            models.CheckConstraint(check=Q(max_score__gt=0) & Q(max_score__lte=100), name='assessment_max_score_0_100'),
        ]

    def __str__(self):
        return f"{self.course.code} - {self.name}"


class Assessment_LO_Mapping(models.Model):
    """
    Bir değerlendirmenin hangi LO'yu ne ağırlıkla (yüzde/katsayı) etkilediği.
    Örn: Midterm -> LO1 %60 (0.60), LO2 %40 (0.40)
    """
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='lo_mappings', verbose_name='değerlendirme')
    learning_outcome = models.ForeignKey(LearningOutcome, on_delete=models.CASCADE, related_name='assessment_mappings', verbose_name='ders kazanımı')
    weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
        help_text="Değerlendirmenin LO üzerindeki katsayısı/ağırlığı (Örn: 0.60 veya 1.0)",
        verbose_name='ağırlık',
    )

    class Meta:
        verbose_name = 'değerlendirme yüzdesi'
        verbose_name_plural = 'değerlendirme yüzdeleri'
        constraints = [
            models.UniqueConstraint(fields=['assessment', 'learning_outcome'], name='uniq_assessment_lo'),
            models.CheckConstraint(check=Q(weight__gt=0), name='assessment_lo_weight_positive'),
        ]
        indexes = [
            # LO → değerlendirme yönü: LO puanı hesaplanırken kullanılır
            models.Index(fields=['learning_outcome', 'assessment'], name='assess_lo_lo_assess_idx'),
        ]

    def __str__(self):
        return f"{self.assessment.name} -> {self.learning_outcome.code} (w: {self.weight})"


class StudentGrade(models.Model):
    """
    Öğrencinin bir değerlendirmeden aldığı ham not (0 - 100).
    """
    student = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        limit_choices_to={'role': User.Role.STUDENT},
        related_name='grades',
        verbose_name='öğrenci',
    )
    assessment = models.ForeignKey(Assessment, on_delete=models.CASCADE, related_name='grades', verbose_name='değerlendirme')
    score = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
        verbose_name='not',
    )
    updated_at = models.DateTimeField('son değişiklik', auto_now=True)

    def clean(self):
        super().clean()
        if self.score is not None and self.assessment_id and self.score > self.assessment.max_score:
            raise ValidationError({
                'score': f"Not, değerlendirmenin tam puanını ({self.assessment.max_score}) aşamaz."
            })

    @property
    def normalized_score(self) -> Decimal:
        """Notun 100'lük ölçekteki karşılığı (örn. 20 üzerinden 15 → 75)."""
        return normalize_score(self.score, self.assessment.max_score)

    class Meta:
        verbose_name = 'not'
        verbose_name_plural = 'notlar'
        constraints = [
            models.UniqueConstraint(fields=['student', 'assessment'], name='uniq_grade_student_assessment'),
            models.CheckConstraint(check=Q(score__gte=0) & Q(score__lte=100), name='grade_score_0_100'),
        ]
        indexes = [
            # Bir değerlendirmenin tüm notları (not girme ekranı, sınıf ortalaması)
            models.Index(fields=['assessment', 'student'], name='grade_assess_student_idx'),
        ]

    def __str__(self):
        return f"{self.student.username} - {self.assessment}: {self.score}"


# ==============================================================================
# 5. ÖN HESAPLANMIŞ PO PROFİLİ (CSE 321: PRE-COMPUTATION / CACHING)
# ==============================================================================
class StudentPOSnapshot(models.Model):
    """
    Her istekte devasa hesaplama yapmamak için öğrencinin PO skorlarını tutan snapshot tablosu.
    score = NULL: bu PO için henüz veri yok (0 puan değil).
    """
    student = models.ForeignKey(User, on_delete=models.CASCADE, related_name='po_snapshots', verbose_name='öğrenci')
    program_outcome = models.ForeignKey(ProgramOutcome, on_delete=models.CASCADE, related_name='student_snapshots', verbose_name='program çıktısı')
    score = models.DecimalField('puan', max_digits=5, decimal_places=2, null=True, blank=True)
    calculated_at = models.DateTimeField('hesaplanma zamanı', auto_now=True)

    class Meta:
        verbose_name = 'PO puanı'
        verbose_name_plural = 'PO puanları'
        constraints = [
            models.UniqueConstraint(fields=['student', 'program_outcome'], name='uniq_snapshot_student_po'),
        ]
        indexes = [
            # PO bazlı raporlar: "PO3 ortalaması", "PO3'te eşiğin altındaki öğrenciler"
            models.Index(fields=['program_outcome', 'score'], name='snapshot_po_score_idx'),
        ]

    def __str__(self):
        return f"{self.student.username} - {self.program_outcome.code}: {self.score}"


class CoursePOSummary(models.Model):
    """
    Ders × PO ortalamaları (bölüm başkanının ısı haritası). Salt okunur.
    PostgreSQL'de materialized view, SQLite'ta normal view; SQL'i 0003 migration'ında.
    """
    id = models.CharField(max_length=50, primary_key=True)
    # DO_NOTHING: view'dan satır silinemez; ders silinince ilk yenilemede satır kendiliğinden düşer
    course = models.ForeignKey(Course, on_delete=models.DO_NOTHING, related_name='po_summary')
    program_outcome = models.ForeignKey(ProgramOutcome, on_delete=models.DO_NOTHING, related_name='course_summary')
    average = models.DecimalField(max_digits=5, decimal_places=2)
    student_count = models.PositiveIntegerField()

    class Meta:
        managed = False
        db_table = 'outcomes_course_po_summary'

    def __str__(self):
        return f"{self.course.code} - {self.program_outcome.code}: {self.average}"
