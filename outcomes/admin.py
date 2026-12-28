from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import (
    Assessment,
    Assessment_LO_Mapping,
    Course,
    Enrollment,
    LearningOutcome,
    LO_PO_Mapping,
    ProgramOutcome,
    StudentGrade,
    StudentPOSnapshot,
    User,
)
from .permissions import courses_visible_to, is_scoped_instructor

admin.site.site_header = 'Waffle'
admin.site.site_title = 'Waffle'
admin.site.index_title = 'Yönetim'
admin.site.enable_nav_sidebar = False  # ana sayfa zaten gruplu; yan menü aynı listeyi tekrarlıyordu


# ------------------------------------------------------------------------------
# Öğretim üyesi kapsamı: hoca admin panelinde yalnızca kendi derslerinin verisini görür
# ------------------------------------------------------------------------------
class InstructorScopedAdmin(admin.ModelAdmin):
    """
    course_path: modelden derse giden alan yolu (Course için '', LO için 'course',
    not için 'assessment__course' ...). Bölüm başkanı ve yönetici tüm veriyi görür.
    """
    course_path = 'course'

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if not is_scoped_instructor(request.user):
            return qs
        prefix = f'{self.course_path}__' if self.course_path else ''
        return qs.filter(**{f'{prefix}instructor': request.user}).distinct()

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if is_scoped_instructor(request.user):
            own = courses_visible_to(request.user)
            if db_field.name == 'course':
                kwargs['queryset'] = own
            elif db_field.name == 'assessment':
                kwargs['queryset'] = Assessment.objects.filter(course__in=own)
            elif db_field.name == 'learning_outcome':
                kwargs['queryset'] = LearningOutcome.objects.filter(course__in=own)
            elif db_field.name == 'student':
                kwargs['queryset'] = User.objects.filter(
                    role=User.Role.STUDENT, enrollments__course__in=own
                ).distinct()
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def get_autocomplete_fields(self, request):
        # Hoca kullanıcı listesini göremez; arama kutusu yerine kendi öğrencilerinden oluşan liste çıkar
        if is_scoped_instructor(request.user):
            return ()
        return super().get_autocomplete_fields(request)


# ------------------------------------------------------------------------------
# Satır içi (inline) düzenleyiciler
# ------------------------------------------------------------------------------
class LearningOutcomeInline(admin.TabularInline):
    model = LearningOutcome
    extra = 0


class AssessmentInline(admin.TabularInline):
    model = Assessment
    extra = 0


class EnrollmentInline(admin.TabularInline):
    model = Enrollment
    extra = 0
    autocomplete_fields = ['student']


class AssessmentLOMappingInline(admin.TabularInline):
    model = Assessment_LO_Mapping
    extra = 0


class LOPOMappingInline(admin.TabularInline):
    model = LO_PO_Mapping
    extra = 0


# ------------------------------------------------------------------------------
# Kullanıcılar
# ------------------------------------------------------------------------------
@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = ('username', 'first_name', 'last_name', 'role', 'student_number', 'is_staff', 'is_active')
    list_filter = ('role', 'is_staff', 'is_active')
    search_fields = ('username', 'first_name', 'last_name', 'email', 'student_number')
    ordering = ('role', 'username')
    fieldsets = DjangoUserAdmin.fieldsets + (
        ('Rol', {'fields': ('role', 'student_number')}),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        ('Rol', {'fields': ('role', 'student_number')}),
    )


# ------------------------------------------------------------------------------
# Program çıktıları, dersler, LO'lar
# ------------------------------------------------------------------------------
@admin.register(ProgramOutcome)
class ProgramOutcomeAdmin(admin.ModelAdmin):
    list_display = ('code', 'title', 'mapped_lo_count')
    search_fields = ('code', 'title', 'description')

    @admin.display(description='Bağlı LO sayısı')
    def mapped_lo_count(self, obj):
        return obj.lo_mappings.count()


@admin.register(Course)
class CourseAdmin(InstructorScopedAdmin):
    course_path = ''
    list_display = ('code', 'title', 'term', 'instructor', 'student_count')
    list_filter = ('term', 'instructor')
    search_fields = ('code', 'title')
    autocomplete_fields = ['instructor']
    inlines = [LearningOutcomeInline, AssessmentInline, EnrollmentInline]

    @admin.display(description='Öğrenci sayısı')
    def student_count(self, obj):
        return obj.enrollments.count()


@admin.register(Enrollment)
class EnrollmentAdmin(InstructorScopedAdmin):
    list_display = ('student', 'course', 'enrolled_at')
    list_filter = ('course',)
    search_fields = ('student__username', 'student__first_name', 'student__last_name', 'student__student_number')
    autocomplete_fields = ['student', 'course']
    list_select_related = ('student', 'course')


@admin.register(LearningOutcome)
class LearningOutcomeAdmin(InstructorScopedAdmin):
    list_display = ('code', 'course', 'description')
    list_filter = ('course',)
    search_fields = ('code', 'description', 'course__code')
    list_select_related = ('course',)
    inlines = [AssessmentLOMappingInline, LOPOMappingInline]


@admin.register(LO_PO_Mapping)
class LOPOMappingAdmin(InstructorScopedAdmin):
    course_path = 'learning_outcome__course'
    list_display = ('learning_outcome', 'program_outcome', 'weight')
    list_editable = ('weight',)
    list_filter = ('program_outcome', 'learning_outcome__course', 'weight')
    search_fields = ('learning_outcome__code', 'program_outcome__code')
    list_select_related = ('learning_outcome__course', 'program_outcome')


# ------------------------------------------------------------------------------
# Değerlendirmeler ve notlar
# ------------------------------------------------------------------------------
@admin.register(Assessment)
class AssessmentAdmin(InstructorScopedAdmin):
    list_display = ('name', 'course', 'max_score', 'grade_count')
    list_filter = ('course',)
    search_fields = ('name', 'course__code')
    list_select_related = ('course',)
    inlines = [AssessmentLOMappingInline]

    @admin.display(description='Girilen not sayısı')
    def grade_count(self, obj):
        return obj.grades.count()


@admin.register(Assessment_LO_Mapping)
class AssessmentLOMappingAdmin(InstructorScopedAdmin):
    course_path = 'assessment__course'
    list_display = ('assessment', 'learning_outcome', 'weight')
    list_editable = ('weight',)
    list_filter = ('assessment__course',)
    search_fields = ('assessment__name', 'learning_outcome__code')
    list_select_related = ('assessment__course', 'learning_outcome__course')


@admin.register(StudentGrade)
class StudentGradeAdmin(InstructorScopedAdmin):
    course_path = 'assessment__course'
    list_display = ('student', 'assessment', 'score', 'updated_at')
    list_editable = ('score',)
    list_filter = ('assessment__course', 'assessment')
    search_fields = ('student__username', 'student__first_name', 'student__last_name', 'student__student_number')
    autocomplete_fields = ['student']
    list_select_related = ('student', 'assessment__course')
    date_hierarchy = 'updated_at'


# ------------------------------------------------------------------------------
# Ön hesaplanmış PO profili: yalnızca okunur, hesaplama servisi yazar
# ------------------------------------------------------------------------------
@admin.register(StudentPOSnapshot)
class StudentPOSnapshotAdmin(InstructorScopedAdmin):
    course_path = 'student__enrollments__course'
    list_display = ('student', 'program_outcome', 'score_display', 'calculated_at')
    list_filter = ('program_outcome',)
    search_fields = ('student__username', 'student__first_name', 'student__last_name', 'student__student_number')
    list_select_related = ('student', 'program_outcome')
    readonly_fields = ('student', 'program_outcome', 'score', 'calculated_at')

    @admin.display(description='Puan', ordering='score')
    def score_display(self, obj):
        return 'veri yok' if obj.score is None else obj.score

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
