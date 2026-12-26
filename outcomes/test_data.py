"""Veri tarafı testleri: ders × PO özeti, eşzamanlı not kaydı, kurtarma ve ölçek komutları."""
import threading
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db import connection, connections, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature

from .grading import GradeChange, apply_grade_changes
from .models import Course, CoursePOSummary, StudentGrade, StudentPOSnapshot, User
from .reports import department_po_averages
from .services import POCalculatorService, weighted_average
from .summaries import refresh_summaries
from .test_views import PASSWORD, SeededTestCase


def summary(course_code, po_code):
    return CoursePOSummary.objects.get(course__code=course_code, program_outcome__code=po_code)


class CoursePOSummaryTests(SeededTestCase):
    def test_sql_view_matches_the_python_calculation(self):
        """View'daki SQL ile servisteki formül aynı sonucu vermeli."""
        refresh_summaries()
        self.assertTrue(CoursePOSummary.objects.exists())
        for row in CoursePOSummary.objects.select_related('course', 'program_outcome'):
            scores = []
            for student in User.objects.filter(grades__assessment__course=row.course).distinct():
                lo_scores = POCalculatorService.calculate_lo_scores(student)
                pairs = [
                    (weight, lo_scores[lo]) for lo, weight in row.program_outcome.lo_mappings.filter(
                        learning_outcome__course=row.course, learning_outcome__in=lo_scores,
                    ).values_list('learning_outcome', 'weight')
                ]
                if pairs:
                    scores.append(weighted_average(pairs))
            with self.subTest(row=str(row)):
                self.assertEqual(row.student_count, len(scores))
                self.assertAlmostEqual(row.average, sum(scores) / len(scores), delta=Decimal('0.01'))

    def test_saving_grades_refreshes_summary_and_cache_once(self):
        refresh_summaries()
        before = summary('CSE 311', 'PO1').average
        cached = department_po_averages()
        course = Course.objects.get(code='CSE 311')
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            apply_grade_changes([
                GradeChange(student_id, assessment.pk, Decimal('100'))
                for student_id in course.enrollments.values_list('student', flat=True)
                for assessment in course.assessments.all()
            ])
        self.assertEqual(len(callbacks), 1)
        self.assertNotEqual(before, Decimal('100'))
        self.assertEqual(summary('CSE 311', 'PO1').average, Decimal('100'))
        self.assertNotEqual(department_po_averages(), cached)

    def test_course_can_be_deleted_although_it_is_in_the_summary(self):
        refresh_summaries()
        with self.captureOnCommitCallbacks(execute=True):
            Course.objects.get(code='CSE 311').delete()
        self.assertFalse(CoursePOSummary.objects.filter(course__code='CSE 311').exists())


class CommandTests(SeededTestCase):
    def test_rebuild_restores_lost_snapshots(self):
        """Hata toleransı: snapshot tablosu tamamen silinse bile notlardan aynısı kurulur."""
        def snapshots():
            return list(StudentPOSnapshot.objects.order_by('student', 'program_outcome')
                        .values_list('student', 'program_outcome', 'score'))
        before = snapshots()
        StudentPOSnapshot.objects.all().delete()
        call_command('refresh_summaries', rebuild=True, stdout=StringIO())
        self.assertEqual(snapshots(), before)

    def test_seed_large_is_repeatable_and_keeps_the_demo_student(self):
        call_command('seed_large', students=20, stdout=StringIO())
        grades = StudentGrade.objects.count()
        call_command('seed_large', students=20, stdout=StringIO())
        self.assertEqual(StudentGrade.objects.count(), grades)
        self.assertEqual(User.objects.filter(username__startswith='ogr').count(), 20)
        self.assertEqual(StudentPOSnapshot.objects.filter(student__username__startswith='ogr').count(), 20 * 11)
        elif_po1 = StudentPOSnapshot.objects.get(student__username='elif', program_outcome__code='PO1')
        self.assertEqual(elif_po1.score, Decimal('84.95'))

    def test_seed_large_measures_every_outcome_and_leaves_one_course_to_set_up(self):
        call_command('seed_large', students=5, stdout=StringIO())
        measured = StudentPOSnapshot.objects.filter(student__username='can', score__isnull=False)
        self.assertEqual(measured.count(), 11)
        course = Course.objects.get(code='CSE 220')
        self.assertTrue(course.enrollments.exists())
        self.assertFalse(course.assessments.exists() or course.learning_outcomes.exists())

    @skipUnlessDBFeature('has_select_for_update')
    def test_table_sizes_lists_every_table(self):
        out = StringIO()
        call_command('table_sizes', stdout=out)
        self.assertIn('| outcomes_studentgrade |', out.getvalue())
        self.assertIn('outcomes_course_po_summary', out.getvalue())


@skipUnlessDBFeature('has_select_for_update')
class ConcurrentGradeTests(TransactionTestCase):
    """
    İki hoca aynı öğrencinin notunu aynı anda kaydeder (gerçek iki bağlantı, yalnızca PostgreSQL).
    Satır kilidi olmasa ikinci hesaplama ilk notu görmez ve PO puanı eksik kalırdı (lost update).
    """

    def test_second_writer_waits_and_sees_the_first_grade(self):
        call_command('seed_demo', password=PASSWORD, stdout=StringIO())
        student = User.objects.get(username='can')
        first = Course.objects.get(code='CSE 311').assessments.get(name='Midterm')
        second = Course.objects.get(code='MAT 241').assessments.get(name='Final')
        finished, errors = threading.Event(), []

        def second_instructor():
            try:
                POCalculatorService.save_grade(student, second, 100)
            except Exception as exc:  # iş parçacığındaki hata testi düşürsün
                errors.append(exc)
            finally:
                finished.set()
                connections.close_all()

        thread = threading.Thread(target=second_instructor)
        with transaction.atomic():
            POCalculatorService.save_grade(student, first, 0)
            thread.start()
            self.assertFalse(finished.wait(1), 'İkinci kayıt öğrenci kilidini beklemeliydi')
        thread.join(10)
        self.assertEqual(errors, [])

        expected = POCalculatorService.calculate_po_scores(POCalculatorService.calculate_lo_scores(student))
        stored = dict(student.po_snapshots.values_list('program_outcome', 'score'))
        self.assertEqual(stored, expected)

    def test_isolation_level_is_read_committed(self):
        with connection.cursor() as cursor:
            cursor.execute('SHOW transaction_isolation')
            self.assertEqual(cursor.fetchone()[0], 'read committed')
