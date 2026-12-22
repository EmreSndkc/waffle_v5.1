from django.core.management.base import BaseCommand

from outcomes.models import User
from outcomes.services import POCalculatorService
from outcomes.summaries import refresh_summaries


class Command(BaseCommand):
    help = (
        'Ders × PO özetini yeniler. --rebuild ile bütün PO snapshot\'larını notlardan sıfırdan kurar '
        '(snapshot tablosu bozulur ya da silinirse kurtarma yolu).'
    )

    def add_arguments(self, parser):
        parser.add_argument('--rebuild', action='store_true', help='Tüm öğrencilerin PO puanlarını yeniden hesapla')

    def handle(self, *args, **options):
        if options['rebuild']:
            students = User.objects.filter(role=User.Role.STUDENT).values_list('pk', flat=True)
            count = POCalculatorService.recalculate_students(students)
            self.stdout.write(f'{count} öğrencinin PO puanları notlardan yeniden hesaplandı.')
        refresh_summaries()
        self.stdout.write(self.style.SUCCESS('Ders × PO özeti yenilendi.'))
