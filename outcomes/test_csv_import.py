"""CSV ile toplu not yükleme testleri: doğrulama, ya hep ya hiç, yetki."""
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from .models import Assessment, Course, StudentGrade, StudentPOSnapshot, User
from .test_grading import GradingTestCase


class CsvImportTests(GradingTestCase):
    def setUp(self):
        super().setUp()
        self.first, self.second = self.assessments[:2]
        self.import_url = reverse('grade_import', args=[self.course.pk])
        self.login('hoca.yazilim')

    def upload(self, text, encoding='utf-8'):
        return self.client.post(
            self.import_url, {'file': SimpleUploadedFile('notlar.csv', text.encode(encoding))}
        )

    @staticmethod
    def database_state():
        return (
            list(StudentGrade.objects.order_by('pk').values_list('pk', 'score', 'updated_at')),
            list(StudentPOSnapshot.objects.order_by('pk').values_list('pk', 'score')),
        )

    def test_valid_file_updates_grades(self):
        response = self.upload(
            f'username,assessment,score\nelif,{self.first.name},70\nelif,{self.second.name},60.5\n'
        )
        self.assertRedirects(response, self.url)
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
        self.assertRedirects(response, self.url)
        self.assertEqual(self.score(self.first), Decimal('72.5'))

    def test_blank_score_keeps_existing_grade(self):
        before = self.score(self.first)
        self.upload(f'username,assessment,score\nelif,{self.first.name},\nelif,{self.second.name},33\n')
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
