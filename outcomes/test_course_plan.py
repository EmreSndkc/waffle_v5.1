"""Ders planı ve syllabus okuma testleri. Örnek PDF'ler Bilgi Paketi sayfasının düzenindedir."""
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.urls import reverse

from .course_plan import plan_from_database
from .models import Assessment, Assessment_LO_Mapping, Course, LearningOutcome, LO_PO_Mapping, StudentGrade, User
from .syllabus import Syllabus, SyllabusError, parse_syllabus
from .test_views import SeededTestCase

TESTDATA = Path(__file__).parent / 'testdata'


def pdf(name):
    return SimpleUploadedFile(name, (TESTDATA / name).read_bytes(), content_type='application/pdf')


class SyllabusParserTests(SimpleTestCase):
    def test_english_page(self):
        syllabus = parse_syllabus(pdf('syllabus_en.pdf'))
        self.assertEqual(syllabus.assessments, [('Midterm', 30), ('Project', 40), ('Final Exam', 30)])
        self.assertEqual(len(syllabus.outcomes), 4)
        self.assertTrue(syllabus.mentions('CSE 220'))
        self.assertFalse(syllabus.mentions('CSE 321'))

    def test_turkish_page_ignores_the_quantity_and_the_total(self):
        syllabus = parse_syllabus(pdf('syllabus_tr.pdf'))
        self.assertEqual(syllabus.assessments,
                         [('Ara Sınav', 30), ('Ödev', 20), ('Proje', 20), ('Yarıyıl Sonu Sınavı', 30)])

    def test_wrapped_outcome_is_joined_in_order(self):
        """Numara, üç satıra kayan metnin ortasındadır; satırlar komşu kazanıma karışmamalı."""
        first, second, third, _ = parse_syllabus(pdf('syllabus_en.pdf')).outcomes
        self.assertEqual(first, 'Build page structure and layout with HTML and CSS')
        self.assertTrue(second.startswith('Write JavaScript that reacts'))
        self.assertTrue(second.endswith('loading from the server'))
        self.assertEqual(third, 'Develop a server application with a database behind it')

    def test_empty_cells_of_the_contribution_table_keep_their_column(self):
        weights = parse_syllabus(pdf('syllabus_en.pdf')).po_weights
        self.assertEqual({po: w for (lo, po), w in weights.items() if lo == 2}, {1: 2, 3: 5, 4: 4})
        self.assertEqual({po: w for (lo, po), w in weights.items() if lo == 3}, {6: 4, 7: 2, 10: 3})
        # Türkçe sayfada satırlar C1 değil Ö1 diye başlar
        weights = parse_syllabus(pdf('syllabus_cse220_tr.pdf')).po_weights
        self.assertEqual({po for lo, po in weights if lo == 0}, {1, 2, 3, 4, 6, 10})
        self.assertEqual({po for lo, po in weights if lo == 3}, {4, 6, 7, 10})

    def test_file_that_is_not_a_pdf(self):
        with self.assertRaises(SyllabusError):
            parse_syllabus(SimpleUploadedFile('x.pdf', b'merhaba'))


class CoursePlanTests(SeededTestCase):
    def setUp(self):
        self.new = Course.objects.create(code='CSE 220', title='Web Programming',
                                         instructor=User.objects.get(username='hoca.yazilim'))
        self.course = Course.objects.get(code='CSE 311')
        self.login('hoca.yazilim')

    def url(self, course):
        return reverse('course_plan', args=[course.pk])

    def form(self, course, **changes):
        """Kayıtlı planın form hâli: sayfa hiç değiştirilmeden kaydedilse gönderilecek veri."""
        plan = plan_from_database(course)
        data = {'lo_count': len(plan.outcomes), 'as_count': len(plan.assessments)}
        for i, row in enumerate(plan.outcomes):
            data.update({f'lo-{i}-id': row.pk, f'lo-{i}-code': row.code, f'lo-{i}-text': row.description})
        for j, row in enumerate(plan.assessments):
            data.update({f'as-{j}-id': row.pk, f'as-{j}-name': row.name, f'as-{j}-max': row.max_score})
            data.update({f's-{j}-{i}': share for i, share in row.shares.items()})
        return {**data, **changes}

    def po(self, code, username='elif'):
        return User.objects.get(username=username).po_snapshots.get(program_outcome__code=code).score

    def upload(self, course, name='syllabus_en.pdf'):
        return self.client.post(reverse('syllabus_import', args=[course.pk]), {'file': pdf(name)})

    def test_syllabus_fills_the_form_but_saves_nothing(self):
        response = self.upload(self.new)
        self.assertContains(response, 'henüz hiçbir şey kaydedilmedi')
        self.assertContains(response, 'Final Exam')
        self.assertFalse(self.new.learning_outcomes.exists() or self.new.assessments.exists())

    def test_confirmed_syllabus_sets_up_the_course(self):
        plan = self.upload(self.new).context['plan']
        data = {'lo_count': len(plan.outcomes), 'as_count': len(plan.assessments)}
        for i, row in enumerate(plan.outcomes):
            data.update({f'lo-{i}-code': row.code, f'lo-{i}-text': row.description})
            data.update({f'p-{i}-{po}': weight for po, weight in row.po_weights.items()})
        for j, row in enumerate(plan.assessments):
            data.update({f'as-{j}-name': row.name, f'as-{j}-max': row.max_score})
            data.update({f's-{j}-{i}': share for i, share in row.shares.items()})
        self.assertRedirects(self.client.post(self.url(self.new), data), self.url(self.new))
        self.assertEqual(self.new.learning_outcomes.count(), 4)
        self.assertEqual(Assessment_LO_Mapping.objects.filter(assessment__course=self.new).count(), 12)
        weights = LO_PO_Mapping.objects.filter(learning_outcome__course=self.new, learning_outcome__code='LO3')
        self.assertEqual(dict(weights.values_list('program_outcome__code', 'weight')), {'PO1': 2, 'PO3': 5, 'PO4': 4})

    def test_syllabus_of_another_course_is_flagged(self):
        self.assertContains(self.upload(self.course), 'CSE 311 kodu geçmiyor')

    def test_missing_contribution_table_is_reported(self):
        self.assertNotContains(self.upload(self.new, 'syllabus_cse220_tr.pdf'), 'katkı tablosu okunamadı')
        partial = Syllabus(text='CSE 220', outcomes=['Web uygulaması geliştirir'], assessments=[('Proje', 100)])
        with patch('outcomes.instructor_views.parse_syllabus', return_value=partial):
            self.assertContains(self.upload(self.new), 'katkı tablosu okunamadı')

    def test_unreadable_file_gives_a_message(self):
        response = self.client.post(reverse('syllabus_import', args=[self.new.pk]),
                                    {'file': SimpleUploadedFile('bos.pdf', b'x')}, follow=True)
        self.assertContains(response, 'PDF olarak okunamadı')

    def test_saving_an_unchanged_plan_changes_no_score(self):
        self.client.post(self.url(self.course), self.form(self.course))
        self.assertEqual([str(self.po('PO1')), str(self.po('PO2'))], ['84.95', '82.86'])

    def test_changed_share_recalculates_students(self):
        self.client.post(self.url(self.course), self.form(self.course, **{'s-0-0': '100', 's-1-0': ''}))
        # LO1 artık yalnızca Midterm: 90. PO1 = (2 × 90 + 82,857) ÷ 3
        self.assertEqual(str(self.po('PO1')), '87.62')

    def test_one_error_saves_nothing_and_keeps_the_input(self):
        data = self.form(self.course, **{'lo-0-text': 'Yeni açıklama', 's-0-0': '150'})
        response = self.client.post(self.url(self.course), data)
        self.assertContains(response, 'geçerli bir yüzde değil', status_code=400)
        self.assertContains(response, 'Yeni açıklama', status_code=400)
        self.assertFalse(LearningOutcome.objects.filter(description='Yeni açıklama').exists())

    def test_assessment_with_grades_cannot_be_removed_or_shrunk(self):
        grades = StudentGrade.objects.count()
        for change, message in (({'as-0-remove': 'on'}, 'silinemez'), ({'as-0-max': '50'}, 'tam puan 50 olamaz')):
            with self.subTest(change=change):
                response = self.client.post(self.url(self.course), self.form(self.course, **change))
                self.assertContains(response, message, status_code=400)
        self.assertEqual(StudentGrade.objects.count(), grades)

    def test_removed_outcome_leaves_the_calculation(self):
        self.client.post(self.url(self.course), self.form(self.course, **{'lo-1-remove': 'on'}))
        self.assertEqual(str(self.po('PO1')), '86.00')  # yalnızca LO1 kaldı
        self.assertIsNone(self.po('PO2'))

    def test_add_row_keeps_the_input_without_saving(self):
        response = self.client.post(self.url(self.course), self.form(self.course, add='assessments', **{'as-0-name': 'Vize'}))
        self.assertEqual(len(response.context['plan'].assessments), 3)
        self.assertContains(response, 'value="Vize"')
        self.assertFalse(Assessment.objects.filter(name='Vize').exists())

    def test_row_of_another_course_cannot_be_edited(self):
        other = LearningOutcome.objects.exclude(course=self.course).first()
        before = other.description
        self.client.post(self.url(self.course), self.form(self.course, **{'lo-0-id': other.pk, 'lo-0-code': 'LO9', 'lo-0-text': 'x'}))
        other.refresh_from_db()
        self.assertEqual(other.description, before)

    def test_access_rules(self):
        other = Course.objects.exclude(instructor__username='hoca.yazilim').first()
        for name in ('course_plan', 'syllabus_import'):
            self.assertEqual(self.client.post(reverse(name, args=[other.pk])).status_code, 404)
        self.login('elif')
        self.assertEqual(self.client.get(self.url(self.course)).status_code, 403)
