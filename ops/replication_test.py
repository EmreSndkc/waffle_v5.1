#!/usr/bin/env python3
"""
Replikasyonu gerçek sunucularla dener: sunucuları durdurur, sayfaların ne yaptığına bakar.

    docker compose up --build --wait
    python3 ops/replication_test.py              # hepsi, sunumda da kullanılabilir
    python3 ops/replication_test.py --failover   # sonunda primary'yi kapatıp replikayı yükseltir
                                                 # (sonra: docker compose down -v)

Yalnızca Python standart kütüphanesini kullanır. Docker dışında denemek için WAFFLE_* ortam
değişkenleriyle komutlar değiştirilebilir.
"""
import http.cookiejar
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

URL = os.environ.get('WAFFLE_URL', 'http://localhost:8000')
PASSWORD = 'replikasyon-testi-2026'
COMMANDS = {
    'manage': 'docker compose exec -T web python manage.py',
    'primary_sql': 'docker compose exec -T db-primary psql -U waffle -d waffle -qtAc',
    'replica_sql': 'docker compose exec -T db-replica psql -U waffle -d waffle -qtAc',
    'stop_primary': 'docker compose stop db-primary',
    'start_primary': 'docker compose start db-primary',
    'stop_replica': 'docker compose stop db-replica',
    'start_replica': 'docker compose start db-replica',
}


def run(name, *args):
    command = os.environ.get(f'WAFFLE_{name.upper()}', COMMANDS[name]).split() + list(args)
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"Komut başarısız: {' '.join(command)}\n{done.stdout}{done.stderr}")
    return done.stdout.strip()


def sql(server, query):
    return run(f'{server}_sql', query)


class Browser:
    """Oturum çerezlerini taşıyan basit istemci; (durum kodu, okunan veritabanı, HTML) döner."""

    def __init__(self, username):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
        )
        status, _, html = self.post('/giris/', {'username': username, 'password': PASSWORD})
        assert status == 200 and 'Çıkış yap' in html, f'{username} giriş yapamadı ({status})'

    def request(self, path, data=None):
        body = urllib.parse.urlencode(data).encode() if data else None
        request = urllib.request.Request(URL + path, body, {'Referer': URL + path})
        try:
            response = self.opener.open(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        return response.status, response.headers.get('X-Database'), response.read().decode()

    def get(self, path):
        return self.request(path)

    def post(self, path, data, token=None):
        token = token or self.csrf_token(path)
        return self.request(path, {**data, 'csrfmiddlewaretoken': token})

    def csrf_token(self, path):
        return re.search(r'name="csrfmiddlewaretoken" value="(\w+)"', self.get(path)[2])[1]


def check(text, condition, detail=''):
    print(f"  {'TAMAM' if condition else 'HATA '}  {text}" + (f'  [{detail}]' if detail else ''), flush=True)
    if not condition:
        sys.exit(1)


def wait_for(text, condition, seconds=60):
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        try:
            if condition():
                return check(text, True, f'{time.monotonic() - start:.1f} sn')
        except (OSError, SystemExit):
            pass
        time.sleep(0.2)
    check(text, False, f'{seconds} sn içinde olmadı')


run('manage', 'seed_demo', '--password', PASSWORD)
course = sql('primary', "SELECT id FROM outcomes_course WHERE code='CSE 311'")
student = sql('primary', "SELECT id FROM outcomes_user WHERE username='elif'")
midterm = sql('primary', f"SELECT id FROM outcomes_assessment WHERE name='Midterm' AND course_id={course}")
GRADES, FIELD = f'/hoca/ders/{course}/notlar/', f'g-{student}-{midterm}'
SCORE = f'SELECT score FROM outcomes_studentgrade WHERE student_id={student} AND assessment_id={midterm}'
instructor, head = Browser('hoca.yazilim'), Browser('baskan')

print('1. Normal çalışma')
wait_for('Bölüm özeti replikadan okunuyor', lambda: head.get('/bolum/')[:2] == (200, 'replica'))
check('Not kaydı primary\'ye yazıldı', instructor.post(GRADES, {FIELD: '71'})[0] == 200
      and sql('primary', SCORE) == '71.00')
wait_for('Aynı not replikaya ulaştı', lambda: sql('replica', SCORE) == '71.00')
refused = subprocess.run(
    os.environ.get('WAFFLE_REPLICA_SQL', COMMANDS['replica_sql']).split() + ['DELETE FROM outcomes_studentgrade'],
    capture_output=True, text=True,
)
check('Replika doğrudan yazmayı reddediyor', 'read-only transaction' in refused.stderr)

print('2. Replika gecikince (WAL uygulaması bilerek durduruldu)')
sql('replica', 'SELECT pg_wal_replay_pause()')
instructor.post(GRADES, {FIELD: '72'})
check('Replikada hâlâ eski not var', sql('replica', SCORE) == '71.00')
check('Notu giren hoca kendi yazdığını görüyor: primary\'den okuyor', instructor.get('/hoca/')[:2] == (200, 'primary'))
check('Yazmayan kullanıcı replikadan okumaya devam ediyor', head.get('/bolum/')[1] == 'replica')
sql('replica', 'SELECT pg_wal_replay_resume()')
wait_for('Replika yetişince hoca da replikaya döndü', lambda: instructor.get('/hoca/')[1] == 'replica')

print('3. Replika çökünce')
run('stop_replica')
check('Bölüm özeti primary\'den açılıyor', head.get('/bolum/')[:2] == (200, 'primary'))
check('Not kaydı çalışıyor', instructor.post(GRADES, {FIELD: '73'})[0] == 200 and sql('primary', SCORE) == '73.00')
run('start_replica')
wait_for('Geri gelen replika kaçırdığı notu aldı', lambda: sql('replica', SCORE) == '73.00')
wait_for('Okumalar kendiliğinden replikaya döndü', lambda: head.get('/bolum/')[1] == 'replica')

print('4. Primary çökünce')
token = instructor.csrf_token(GRADES)
run('stop_primary')
for name, browser, path in (('Bölüm özeti', head, '/bolum/'), ('Öğrenci listesi', head, '/bolum/ogrenciler/'),
                            ('Hocanın ders listesi', instructor, '/hoca/')):
    check(f'{name} replikadan açılıyor', browser.get(path)[:2] == (200, 'replica'))
status, _, html = instructor.post(GRADES, {FIELD: '10'}, token)
check('Not kaydı açık bir mesajla reddediliyor', status == 503 and 'kayıt yapılamıyor' in html, str(status))
if '--failover' in sys.argv:
    print('5. Devralma: replika yeni primary oluyor')
    sql('replica', 'SELECT pg_promote()')
    check('Yeni primary yazma kabul ediyor', sql('replica', f"""UPDATE outcomes_studentgrade SET score=74
        WHERE student_id={student} AND assessment_id={midterm} RETURNING score""") == '74.00')
else:
    run('start_primary')
    wait_for('Primary dönünce kayıt yeniden çalışıyor', lambda: instructor.post(GRADES, {FIELD: '90'})[0] == 200)
    wait_for('Replika yeniden bağlandı ve son notu aldı', lambda: sql('replica', SCORE) == '90.00')
    print(run('manage', 'replication_status'))
print('Bütün senaryolar geçti.')
