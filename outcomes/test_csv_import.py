"""CSV ile toplu not yükleme testleri: doğrulama, ya hep ya hiç, yetki."""
from decimal import Decimal
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from .models import Assessment, Course, StudentGrade, StudentPOSnapshot, User
from .test_grading import GradingTestCase


class CsvTestCase(GradingTestCase):
    def setUp(self):
        super().setUp()
        self.first, self.second = self.assessments[:2]
        self.import_url = reverse('grade_import', args=[self.course.pk])
        self.login('hoca.yazilim')

    def upload(self, text, encoding='utf-8'):
        return self.client.post(
            self.import_url, {'file': SimpleUploadedFile('notlar.csv', text.encode(encoding))}
        )

    def confirm(self, preview, **data):
        return self.client.post(
            reverse('grade_import_confirm', args=[self.course.pk]),
            {'token': preview.context['token'], **data}, follow=True,
        )

    @staticmethod
    def database_state():
        return (
            list(StudentGrade.objects.order_by('pk').values_list('pk', 'score', 'updated_at')),
            list(StudentPOSnapshot.objects.order_by('pk').values_list('pk', 'score')),
        )


class CsvImportTests(CsvTestCase):
    def test_valid_file_is_written_only_after_confirmation(self):
        before = self.database_state()
        preview = self.upload(
            f'username,assessment,score\nelif,{self.first.name},70\nelif,{self.second.name},60.5\n'
        )
        self.assertEqual(self.database_state(), before)
        self.assertRedirects(self.confirm(preview), self.url)
        self.assertEqual(self.score(self.first), Decimal('70'))
        self.assertEqual(self.score(self.second), Decimal('60.5'))

    def test_one_bad_row_writes_nothing(self):
        before = self.database_state()
        response = self.upload(
            f'username,assessment,score\nelif,{self.first.name},70\nelif,{self.second.name},101\n'
        )
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, 'Satır 3', status_code=400)
        self.assertEqual(self.database_state(), before)

    def test_all_errors_are_reported_together(self):
        foreign = Assessment.objects.exclude(course=self.course).exclude(
            name__in=[a.name for a in self.assessments]
        ).first()
        foreign_name = foreign.name if foreign else 'Yok Böyle Sınav'
        response = self.upload(
            'username,assessment,score\n'
            f'yok.boyle,{self.first.name},70\n'
            f'elif,{foreign_name},70\n'
            f'elif,{self.first.name},abc\n'
            f'elif,{self.first.name},50\n'
        )
        errors = response.context['errors']
        self.assertEqual([e.split(':')[0] for e in errors], ['Satır 2', 'Satır 3', 'Satır 4', 'Satır 5'])

    def test_student_not_enrolled_in_course_is_rejected(self):
        User.objects.create_user('misafir', password='x', role=User.Role.STUDENT)
        response = self.upload(f'username,assessment,score\nmisafir,{self.first.name},70\n')
        self.assertEqual(response.status_code, 400)

    def test_turkish_excel_format(self):
        response = self.upload(
            f'Username;Assessment;Score;Açıklama\r\nelif;{self.first.name};72,5;geçti\r\n', encoding='cp1254'
        )
        self.confirm(response)
        self.assertEqual(self.score(self.first), Decimal('72.5'))

    def test_blank_score_keeps_existing_grade(self):
        before = self.score(self.first)
        self.confirm(self.upload(f'username,assessment,score\nelif,{self.first.name},\nelif,{self.second.name},33\n'))
        self.assertEqual(self.score(self.first), before)
        self.assertEqual(self.score(self.second), Decimal('33'))

    def test_missing_column_and_empty_file(self):
        self.assertContains(self.upload('username,score\nelif,5\n'), 'Eksik sütun', status_code=400)
        self.assertEqual(self.upload('').status_code, 400)

    def test_template_can_be_uploaded_back_unchanged(self):
        before = self.database_state()
        template = self.client.get(reverse('grade_template', args=[self.course.pk]))
        self.assertRedirects(self.upload(template.content.decode('utf-8')), self.url)
        self.assertEqual(self.database_state(), before)

    def test_only_the_course_instructor_can_upload(self):
        other = Course.objects.exclude(instructor__username='hoca.yazilim').first()
        self.assertEqual(self.client.post(reverse('grade_import', args=[other.pk])).status_code, 404)
        self.assertEqual(self.client.get(self.import_url).status_code, 405)
        self.login('elif')
        self.assertEqual(self.upload('username,assessment,score\n').status_code, 403)
        self.assertEqual(
            self.client.post(reverse('grade_import_confirm', args=[self.course.pk])).status_code, 403
        )


class CsvPreviewTests(CsvTestCase):
    """Önizleme neyi gösterir, onay neyi reddeder?"""

    def preview(self):
        return self.upload(f'username,assessment,score\nelif,{self.first.name},70\nelif,{self.second.name},60.5\n')

    def test_overwritten_grades_come_first_with_old_and_new_values(self):
        StudentGrade.objects.filter(student=self.elif_, assessment=self.first).delete()
        preview = self.preview()
        self.assertEqual([(row.old, row.new) for row in preview.context['rows']],
                         [(Decimal('80'), Decimal('60.5')), (None, Decimal('70'))])
        self.assertEqual((preview.context['overwritten'], preview.context['added']), (1, 1))

    def test_grade_changed_after_the_preview_stops_everything(self):
        preview = self.preview()
        StudentGrade.objects.get(student=self.elif_, assessment=self.second).delete()
        response = self.confirm(preview)
        self.assertContains(response, 'notları değişti')
        self.assertEqual(self.score(self.first), Decimal('90'))
        self.assertIsNone(self.score(self.second))

    def test_same_confirmation_sent_twice_changes_nothing(self):
        preview = self.preview()
        self.confirm(preview)
        after = self.database_state()
        self.assertContains(self.confirm(preview), 'Hiçbir not yazılmadı')
        self.assertEqual(self.database_state(), after)

    def test_max_score_lowered_after_the_preview_stops_everything(self):
        preview = self.preview()
        Assessment.objects.filter(pk=self.first.pk).update(max_score=50)
        self.assertContains(self.confirm(preview), 'Hiçbir not yazılmadı')
        self.assertEqual(self.score(self.second), Decimal('80'))

    def test_tampered_or_expired_confirmation_is_rejected(self):
        preview = self.preview()
        before = self.database_state()
        self.assertContains(self.confirm(preview, token=preview.context['token'] + 'x'), 'geçersiz')
        with patch('outcomes.csv_import.PREVIEW_MAX_AGE', -1):
            self.assertContains(self.confirm(preview), 'süresi doldu')
        self.assertEqual(self.database_state(), before)

    def test_preview_of_another_course_cannot_be_confirmed_here(self):
        preview = self.preview()
        other = Course.objects.create(code='CSE 999', title='Başka', instructor=self.course.instructor)
        response = self.client.post(
            reverse('grade_import_confirm', args=[other.pk]), {'token': preview.context['token']}, follow=True,
        )
        self.assertContains(response, 'geçersiz')
        self.assertEqual(self.score(self.first), Decimal('90'))
