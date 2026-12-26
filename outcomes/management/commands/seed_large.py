"""
Ölçek verisi:  python manage.py seed_large --students 500

seed_demo'nun üzerine 6 ders (biri planı boş, syllabus denemesi için) ve rastgele (ama her çalıştırmada aynı) öğrenciler ekler.
Üretilen öğrencilerin kullanıcı adı "ogr0001" biçimindedir ve parolaları yoktur (giriş yapamazlar).
Tekrar çalıştırılabilir: var olan kayıtları atlar.
"""
import random
from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from outcomes.models import (
    Assessment,
    Assessment_LO_Mapping,
    Course,
    Enrollment,
    LearningOutcome,
    LO_PO_Mapping,
    ProgramOutcome,
    StudentGrade,
    User,
)
from outcomes.services import POCalculatorService

FIRST_NAMES = ['Ada', 'Ali', 'Arda', 'Aslı', 'Baran', 'Buse', 'Cem', 'Defne', 'Deniz', 'Duru', 'Ece', 'Ege',
               'Eylül', 'Furkan', 'Gizem', 'Hakan', 'İpek', 'Kaan', 'Kerem', 'Lara', 'Melis', 'Mina', 'Naz',
               'Onur', 'Ozan', 'Pelin', 'Sarp', 'Sude', 'Tuna', 'Yiğit']
LAST_NAMES = ['Acar', 'Aksoy', 'Arslan', 'Aslan', 'Bulut', 'Doğan', 'Erdem', 'Güneş', 'Işık', 'Karaca', 'Kılıç',
              'Koç', 'Korkmaz', 'Kurt', 'Öztürk', 'Polat', 'Şahin', 'Taş', 'Tekin', 'Uçar', 'Ünal', 'Yalçın',
              'Yavuz', 'Yıldırım']

# kod, ad, hoca, dersin ortalama notu, LO'lar: (açıklama, {PO: ağırlık})
EXTRA_COURSES = [
    ('CSE 101', 'Introduction to Programming', 'hoca.yazilim', 74, [
        ('Temel programlama yapılarını kullanır.', {'PO1': 3, 'PO4': 4}),
        ('Küçük bir problemi algoritmaya dönüştürür.', {'PO2': 5}),
    ]),
    ('CSE 331', 'Exploratory Data Analysis', 'hoca.veri', 70, [
        ('Veri toplar, temizler ve görselleştirir.', {'PO5': 5, 'PO4': 3}),
        ('Bulguları yazılı ve sözlü olarak sunar.', {'PO7': 4}),
    ]),
    ('CSE 301', 'Computer Architecture', 'hoca.veri', 63, [
        ('İşlemci ve bellek tasarımını açıklar.', {'PO1': 4, 'PO3': 3}),
        ('Performans ölçümü için deney tasarlar.', {'PO5': 4}),
    ]),
    ('BME 220', 'Engineering Ethics', 'hoca.mat', 81, [
        ('Etik ikilemleri mesleki standartlarla değerlendirir.', {'PO9': 5}),
        ('Mühendisliğin toplumsal ve hukuki etkilerini tartışır.', {'PO11': 5, 'PO8': 2}),
    ]),
    ('CSE 405', 'Senior Design Project I', 'hoca.yazilim', 77, [
        ('Projeyi risk ve değişiklik yönetimiyle planlar.', {'PO10': 5, 'PO6': 3}),
        ('Yeni bir teknolojiyi kendi başına öğrenip uygular.', {'PO8': 5, 'PO3': 4}),
    ]),
]
# Planı bilerek boş ders: demoda syllabus yüklenerek kurulur
EMPTY_COURSE = ('CSE 220', 'Web Programming', 'hoca.yazilim')
# Bu derslere seed_demo'daki adı bilinen öğrenciler de yazılır; böylece 11 PO'ları da dolar
DEMO_STUDENT_COURSES = ('CSE 331', 'BME 220', 'CSE 405')
ASSESSMENTS = [('Midterm', 100, '0.35', '0.35'), ('Quiz', 20, '0.15', '0.10'), ('Final', 100, '0.50', '0.55')]
BATCH = 2000


class Command(BaseCommand):
    help = 'Ölçek testi için 5 ek ders ve çok sayıda öğrenci/not üretir (önce seed_demo çalıştırın).'

    def add_arguments(self, parser):
        parser.add_argument('--students', type=int, default=500)

    @transaction.atomic
    def handle(self, *args, **options):
        if not Course.objects.filter(code='CSE 311').exists():
            raise CommandError('Önce "python manage.py seed_demo" çalıştırın.')
        rng = random.Random(2026)
        self._seed_courses()

        unusable = make_password(None)
        User.objects.bulk_create([
            User(username=f'ogr{n:04d}', first_name=rng.choice(FIRST_NAMES), last_name=rng.choice(LAST_NAMES),
                 role=User.Role.STUDENT, student_number=f'2024{n:04d}', password=unusable)
            for n in range(1, options['students'] + 1)
        ], batch_size=BATCH, ignore_conflicts=True)
        students = list(User.objects.filter(username__startswith='ogr').order_by('username')[:options['students']])

        difficulty = {code: mean for code, _, _, mean, _ in EXTRA_COURSES}
        courses = [(c, list(c.assessments.order_by('id'))) for c in Course.objects.order_by('code')]
        courses = [(course, assessments) for course, assessments in courses if assessments]
        # Elif yalnızca CSE 311'de kalır: puanları hocanın örneğiyle aynı olmalı
        named = list(User.objects.filter(enrollments__course__code='CSE 321', student_number__startswith='2023'))
        extra = [(course, assessments) for course, assessments in courses if course.code in DEMO_STUDENT_COURSES]
        enrollments, grades = [], []
        for student in students + named:
            ability = rng.gauss(0, 9)  # öğrencinin genel başarısı tüm derslerine yansır
            chosen = extra if student in named else rng.sample(courses, k=min(rng.randint(4, 6), len(courses)))
            for course, assessments in chosen:
                enrollments.append(Enrollment(student=student, course=course))
                for assessment in assessments:
                    percent = min(max(rng.gauss(difficulty.get(course.code, 71) + ability, 10), 5), 100)
                    score = (Decimal(round(percent)) * assessment.max_score / 100).quantize(Decimal('0.01'))
                    grades.append(StudentGrade(student=student, assessment=assessment, score=score))
        empty_course = Course.objects.get(code=EMPTY_COURSE[0])
        enrollments += [Enrollment(student=student, course=empty_course) for student in named + students[:20]]
        Enrollment.objects.bulk_create(enrollments, batch_size=BATCH, ignore_conflicts=True)
        StudentGrade.objects.bulk_create(grades, batch_size=BATCH, ignore_conflicts=True)

        # bulk_create sinyal göndermez; PO puanları burada toplu hesaplanır
        count = POCalculatorService.recalculate_students(s.pk for s in students + named)
        self.stdout.write(self.style.SUCCESS(
            f'{count} öğrenci hazır. Toplam: {Course.objects.count()} ders, {Enrollment.objects.count()} kayıt, '
            f'{StudentGrade.objects.count()} not.'
        ))

    @staticmethod
    def _seed_courses():
        outcomes = {po.code: po for po in ProgramOutcome.objects.all()}
        for code, title, instructor, _, los in EXTRA_COURSES:
            course, _ = Course.objects.get_or_create(
                code=code, defaults={'title': title, 'instructor': User.objects.get(username=instructor)},
            )
            assessments = [
                (Assessment.objects.get_or_create(course=course, name=name, defaults={'max_score': max_score})[0], weights)
                for name, max_score, *weights in ASSESSMENTS
            ]
            for index, (description, po_weights) in enumerate(los):
                lo, _ = LearningOutcome.objects.get_or_create(
                    course=course, code=f'LO{index + 1}', defaults={'description': description},
                )
                for assessment, weights in assessments:
                    Assessment_LO_Mapping.objects.get_or_create(
                        assessment=assessment, learning_outcome=lo, defaults={'weight': Decimal(weights[index])},
                    )
                for po_code, weight in po_weights.items():
                    LO_PO_Mapping.objects.get_or_create(
                        learning_outcome=lo, program_outcome=outcomes[po_code], defaults={'weight': weight},
                    )
        code, title, instructor = EMPTY_COURSE
        Course.objects.get_or_create(
            code=code, defaults={'title': title, 'instructor': User.objects.get(username=instructor)},
        )
