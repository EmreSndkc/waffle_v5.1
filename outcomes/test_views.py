"""Giriş, rol bazlı yönlendirme ve yetki testleri (seed_demo verisiyle)."""
from decimal import Decimal

from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.urls import reverse

from .models import Course, StudentGrade, User
from .reports import MIN_CLASS_SIZE, student_assessments

PASSWORD = 'test-pass-2026'


class SeededTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('seed_demo', password=PASSWORD, stdout=open('/dev/null', 'w'))

    def _pre_setup(self):
        super()._pre_setup()
        # Test transaction'ı geri alınır ama cache alınmaz; önceki testin ortalaması kalmasın
        cache.clear()
        # seed_demo'nun commit sonrası işi test transaction'ında hiç çalışmaz; listede beklemesin
        connection.run_on_commit = []

    def login(self, username):
        self.assertTrue(self.client.login(username=username, password=PASSWORD))


class LoginRedirectTests(SeededTestCase):
    def test_anonymous_user_is_sent_to_login(self):
        response = self.client.get(reverse('home'))
        self.assertRedirects(response, f"{reverse('login')}?next=/")

    def test_login_page_renders(self):
        self.assertContains(self.client.get(reverse('login')), 'Giriş yap')

    def test_each_role_lands_on_its_own_dashboard(self):
        cases = {
            'elif': 'student_dashboard',
            'hoca.yazilim': 'instructor_dashboard',
            'baskan': 'department_dashboard',
        }
        for username, url_name in cases.items():
            with self.subTest(username=username):
                self.login(username)
                self.assertRedirects(self.client.get(reverse('home')), reverse(url_name))
                self.client.logout()

    def test_admin_lands_on_admin_panel(self):
        self.login('admin')
        self.assertRedirects(self.client.get(reverse('home')), reverse('admin:index'))

    def test_logout_requires_post_and_returns_to_login(self):
        self.login('elif')
        self.assertRedirects(self.client.post(reverse('logout')), reverse('login'))
        self.assertRedirects(self.client.get(reverse('student_dashboard')),
                             f"{reverse('login')}?next={reverse('student_dashboard')}")


class RoleAccessTests(SeededTestCase):
    def test_student_cannot_open_other_dashboards(self):
        self.login('elif')
        for url_name in ('instructor_dashboard', 'department_dashboard'):
            with self.subTest(url_name=url_name):
                self.assertEqual(self.client.get(reverse(url_name)).status_code, 403)

    def test_instructor_cannot_open_department_dashboard(self):
        self.login('hoca.yazilim')
        self.assertEqual(self.client.get(reverse('department_dashboard')).status_code, 403)

    def test_student_cannot_enter_admin(self):
        self.login('elif')
        response = self.client.get(reverse('admin:index'))
        self.assertEqual(response.status_code, 302)  # admin giriş sayfasına yollar


class DashboardContentTests(SeededTestCase):
    def test_student_sees_own_po_scores_from_instructor_example(self):
        self.login('elif')
        response = self.client.get(reverse('student_dashboard'))
        # Hocanın örneği: PO1 = 85.0, PO2 = 82.9 (Türkçe yerel ayarda ondalık virgül)
        self.assertContains(response, '85,0')
        self.assertContains(response, '82,9')
        self.assertContains(response, 'veri yok')  # PO3..PO11

    def test_student_sees_only_own_grades(self):
        self.login('elif')
        by_course = self.client.get(reverse('student_dashboard')).context['grades_by_course']
        grades = [grade for _, course_grades in by_course for grade in course_grades]
        self.assertTrue(grades)
        self.assertTrue(all(g.student.username == 'elif' for g in grades))

    def test_profile_explains_where_a_score_comes_from(self):
        self.login('elif')
        profile = self.client.get(reverse('student_dashboard')).context['profile']
        po1 = next(row for row in profile if row['po'].code == 'PO1')
        self.assertEqual([(s['lo'].code, s['weight'], round(s['score'], 1)) for s in po1['sources']],
                         [('LO1', 2, Decimal('86.0')), ('LO2', 1, Decimal('82.9'))])

    def test_profile_shows_how_much_of_a_score_each_course_gave(self):
        self.login('can')
        profile = self.client.get(reverse('student_dashboard')).context['profile']
        several = [row for row in profile if len(row['shares']) > 1]
        self.assertTrue(several)
        for row in profile:
            if row['score'] is not None:
                self.assertEqual(sum(share['percent'] for share in row['shares']), 100, row['po'].code)

    def test_empty_course_offers_the_syllabus_upload(self):
        course = Course.objects.create(code='CSE 999', title='Yeni', instructor=User.objects.get(username='hoca.yazilim'))
        self.login('hoca.yazilim')
        self.assertContains(self.client.get(reverse('instructor_dashboard')), reverse('syllabus_import', args=[course.pk]))

    def test_student_course_pages_show_only_own_courses(self):
        self.login('can')
        student = User.objects.get(username='can')
        own = student.enrolled_courses.first()
        other = Course.objects.create(code='CSE 998', title='Başka ders')
        page = self.client.get(reverse('student_courses'))
        self.assertContains(page, own.code)
        self.assertNotContains(page, other.code)
        self.assertEqual(self.client.get(reverse('student_course', args=[own.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('student_course', args=[other.pk])).status_code, 404)
        self.assertContains(self.client.get(reverse('student_info')), student.student_number)

    def test_student_course_pages_are_closed_to_other_roles(self):
        course = Course.objects.first()
        for username in ('hoca.yazilim', 'baskan'):
            self.login(username)
            for url in (reverse('student_courses'), reverse('student_info'), reverse('student_course', args=[course.pk])):
                self.assertEqual(self.client.get(url).status_code, 403, (username, url))

    def test_class_average_is_hidden_in_a_small_class(self):
        course = Course.objects.create(code='CSE 997', title='Küçük sınıf')
        exam = course.assessments.create(name='Midterm')
        student = User.objects.get(username='can')
        for number in range(MIN_CLASS_SIZE):
            classmate = User.objects.create_user(f'sinif{number}', role=User.Role.STUDENT) if number else student
            course.enrollments.create(student=classmate)
            exam.grades.create(student=classmate, score=80)
            average = student_assessments(student, [course])[course.pk][0].class_average
            self.assertEqual(average, 80 if number + 1 == MIN_CLASS_SIZE else None)

    def test_admin_home_groups_the_records_each_role_may_see(self):
        for username, sees_people in (('admin', True), ('hoca.yazilim', False)):
            self.login(username)
            page = self.client.get(reverse('admin:index'))
            self.assertContains(page, 'Hesabın ayrıntıları')
            self.assertEqual('Yeni dönem nasıl açılır?' in page.content.decode(), sees_people, username)

    def test_student_without_grades_sees_an_empty_profile(self):
        User.objects.create_user('yeni', password=PASSWORD, role=User.Role.STUDENT)
        self.login('yeni')
        self.assertContains(self.client.get(reverse('student_dashboard')), 'Notlarınız girildikçe')

    def test_instructor_sees_only_own_courses(self):
        self.login('hoca.yazilim')
        courses = list(self.client.get(reverse('instructor_dashboard')).context['courses'])
        self.assertEqual([c.code for c in courses], ['CSE 311'])

    def test_department_head_sees_all_courses(self):
        self.login('baskan')
        response = self.client.get(reverse('department_dashboard'))
        self.assertEqual(len(response.context['heatmap']), Course.objects.count())
        self.assertEqual(len(response.context['overview']), 11)


class InstructorAdminScopeTests(SeededTestCase):
    """Admin panelinde hoca yalnızca kendi dersinin kayıtlarını görür."""

    def test_course_list_is_scoped(self):
        self.login('hoca.yazilim')
        response = self.client.get(reverse('admin:outcomes_course_changelist'))
        self.assertEqual([c.code for c in response.context['cl'].queryset], ['CSE 311'])

    def test_grade_list_is_scoped(self):
        self.login('hoca.yazilim')
        response = self.client.get(reverse('admin:outcomes_studentgrade_changelist'))
        codes = {g.assessment.course.code for g in response.context['cl'].queryset}
        self.assertEqual(codes, {'CSE 311'})

    def test_other_courses_grade_cannot_be_opened(self):
        other = StudentGrade.objects.filter(assessment__course__code='CSE 321').first()
        self.login('hoca.yazilim')
        response = self.client.get(reverse('admin:outcomes_studentgrade_change', args=[other.pk]))
        self.assertNotEqual(response.status_code, 200)

    def test_department_head_sees_every_course(self):
        self.login('baskan')
        response = self.client.get(reverse('admin:outcomes_course_changelist'))
        self.assertEqual(response.context['cl'].queryset.count(), Course.objects.count())
