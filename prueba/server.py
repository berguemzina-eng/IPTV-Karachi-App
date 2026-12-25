"""Panel Xtream de mentira para probar la app: canales, guía, películas y series inventadas."""
import base64, json, os, subprocess, sys, time, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
MEDIA = sys.argv[2] if len(sys.argv) > 2 else HERE + '/media'
START = time.time()
FILMS = json.load(open(HERE + '/peliculas.json', encoding='utf-8'))
LOG = open('/tmp/servidor.log', 'a', buffering=1)

CATS = [('1', 'MA| Marruecos'), ('2', 'Noticias'), ('3', 'Deportes'), ('4', 'Infantil'), ('9', 'XXX Adultos')]
LIVE = [(101, '2M Monde (1080p)', '1', '2m'), (102, 'Al Aoula', '1', 'aoula'), (103, 'Medi 1 TV', '1', 'medi1'), (104, 'Arryadia', '3', 'arryadia'),
        (105, 'Al Maghribia', '2', 'maghribia'), (106, 'Assadissa', '1', 'assadissa'), (107, 'Tamazight TV', '1', 'tamazight'), (108, 'Euronews Español', '2', 'euronews'),
        (109, 'Teledeporte', '3', 'tdp'), (110, 'Clan', '4', 'clan'), (114, 'Radio Atlas', '1', None), (111, 'قناة الأطفال', '4', None), (112, 'Canal roto', '2', None), (113, 'Solo mayores', '9', None),
        (115, 'Señal antigua', '2', None)]
FILES = {'114': 'radio.ts', '115': 'antigua.ts'}
# Para la prueba de los canales en MPEG-2
PICTURES = [(201, 'Señal antigua', 'antigua.ts'), (202, 'Canal normal', 'normal.ts'), (203, 'Señal HD', 'hd.ts'), (204, 'Señal con cortes', 'cortes.ts')]
FILES.update({str(i): f for i, _, f in PICTURES})
VCATS = [('20', 'Drama'), ('21', 'Acción'), ('22', 'Comedia'), ('29', 'XXX +18')]
SHOWS = ['Al Akhbar', 'Rachid Show', 'Kan ya ma kan', 'Taghtia', 'Lalla Laâroussa', 'El tiempo', 'Cine de tarde', 'Documental: el Atlas', 'Fútbol: Raja - Wydad', 'Dibujos', 'Música andalusí']

def programmes(key):
    base = datetime.fromtimestamp(START, timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=3)
    out, t, n = [], base, sum(map(ord, key))
    while t < base + timedelta(hours=30):
        length = (30, 60, 45, 90)[(n + len(out)) % 4]
        out.append((t, t + timedelta(minutes=length), SHOWS[(n + len(out)) % len(SHOWS)])); t = out[-1][1]
    if key == '2m':  # uno que empieza enseguida, para probar el recordatorio
        soon = datetime.fromtimestamp(START, timezone.utc).replace(second=0, microsecond=0) + timedelta(minutes=int(os.environ.get('PRONTO', '16')))
        out = [p for p in out if p[1] <= soon - timedelta(minutes=1) or p[0] >= soon + timedelta(minutes=30)]
        last = max([p for p in out if p[1] <= soon], key=lambda p: p[1])
        out += [(last[1], soon, 'Antes de la prueba'), (soon, soon + timedelta(minutes=30), 'Prueba de aviso')]; out.sort()
    return out

def xmltv():
    f = lambda d: d.strftime('%Y%m%d%H%M%S +0000')
    x = ['<?xml version="1.0" encoding="UTF-8"?><tv>']
    for _, name, _, key in LIVE:
        if key: x.append(f'<channel id="{key}"><display-name>{name}</display-name></channel>')
    for _, _, _, key in LIVE:
        if key:
            for a, b, t in programmes(key): x.append(f'<programme start="{f(a)}" stop="{f(b)}" channel="{key}"><title>{t}</title><desc>Descripción de prueba de {t}.</desc></programme>')
    return ''.join(x) + '</tv>'

def panel(q, host):
    pic = lambda i: f'http://{host}/posters/{i}.jpg' if i is not None else ''
    a = q.get('action', [''])[0]
    if a == '': return {'user_info': {'auth': 1, 'status': 'Active', 'username': 'ahmed', 'exp_date': str(int(START) + 86400 * 90), 'active_cons': '0', 'max_connections': '1'}, 'server_info': {'timezone': 'UTC', 'url': host}}
    if a == 'get_live_categories': return [{'category_id': i, 'category_name': n, 'parent_id': 0} for i, n in CATS]
    if a == 'get_live_streams': return [{'num': k + 1, 'name': n, 'stream_type': 'live', 'stream_id': i, 'stream_icon': '', 'epg_channel_id': e, 'category_id': c, 'tv_archive': 1 if i in (101, 104) else 0, 'tv_archive_duration': '2'} for k, (i, n, c, e) in enumerate(LIVE)]
    if a == 'get_vod_categories': return [{'category_id': i, 'category_name': n, 'parent_id': 0} for i, n in VCATS]
    if a == 'get_vod_streams':
        r = [{'num': k + 1, 'name': f'{t} ({y})' + (f' {quality}' if quality else ''), 'stream_type': 'movie', 'stream_id': 500 + k, 'stream_icon': pic(p), 'rating': n.replace(',', '.'), 'rating_5based': 3, 'added': str(int(START) - k * 90000), 'category_id': VCATS[k % 3][0], 'container_extension': 'mp4'} for k, (t, y, n, p, quality) in enumerate(FILMS)]
        r += [{'num': 100 + k, 'name': f'Película de relleno {k}', 'stream_id': 900 + k, 'stream_icon': f'http://{host}/posters/no-{k}.jpg' if k % 3 == 0 else '', 'rating': '', 'added': '1600000000', 'category_id': VCATS[k % 3][0], 'container_extension': 'mp4'} for k in range(60)]
        return r + [{'num': 999, 'name': 'Prohibida', 'stream_id': 999, 'stream_icon': '', 'category_id': '29', 'container_extension': 'mp4'}]
    if a == 'get_vod_info':
        k = int(q['vod_id'][0]) - 500; f = FILMS[k] if 0 <= k < len(FILMS) else ['Relleno', '', '', None, None]
        return {'info': {'plot': 'Al volver a la casa de su infancia, en un pueblo de pescadores, Salma encuentra las cartas que su padre nunca envió. Cada una lleva un nombre distinto, y todas hablan de la misma noche.', 'genre': 'Drama, Misterio', 'cast': 'Hind Alaoui, Omar Tazi, Lucía Ferrer', 'director': 'Nadia Benslimane', 'releasedate': f'{f[1]}-03-01' if f[1] else '', 'rating': f[2].replace(',', '.'), 'duration_secs': 600, 'backdrop_path': [f'http://{host}/posters/fondo0.jpg'] if k == 0 else [], 'youtube_trailer': 'dQw4w9WgXcQ' if k == 0 else '', 'movie_image': pic(f[3])}, 'movie_data': {'stream_id': 500 + k, 'container_extension': 'mp4'}}
    if a == 'get_series_categories': return [{'category_id': '30', 'category_name': 'Series árabes', 'parent_id': 0}, {'category_id': '31', 'category_name': 'Series en español', 'parent_id': 0}]
    if a == 'get_series': return [{'num': 1, 'name': 'Sombras de Fez', 'series_id': 700, 'cover': pic(11), 'plot': 'x', 'rating': '8.0', 'releaseDate': '2019-01-01', 'last_modified': str(int(START)), 'category_id': '30', 'backdrop_path': []},
                                  {'num': 2, 'name': 'بيت الزعفران', 'series_id': 701, 'cover': pic(6), 'rating': '7.9', 'releaseDate': '2023', 'last_modified': str(int(START) - 9), 'category_id': '30'}, {'num': 3, 'name': 'Los hijos del viento', 'series_id': 702, 'cover': pic(10), 'rating': '7.1', 'releaseDate': '2025', 'last_modified': '1', 'category_id': '31'}]
    if a == 'get_series_info':
        names = ['La puerta azul', 'El tintorero', 'Agua de azahar', 'Bajo la medina', 'El plano']
        ep = lambda s, n, t: {'id': str(7000 + s * 100 + n), 'episode_num': n, 'title': f'Sombras de Fez - S{s:02d}E{n:02d} - {t}', 'container_extension': 'mp4', 'season': s, 'info': {'duration_secs': 25, 'plot': f'Capítulo {n}: Yasmina sigue la pista de un mapa que nadie quiere enseñarle.', 'movie_image': pic(n) if s == 1 else ''}}
        return {'seasons': [], 'info': {'name': 'Sombras de Fez', 'plot': 'Una restauradora descubre bajo el yeso de una vieja casa de Fez el plano de una ciudad que no existe.', 'genre': 'Misterio', 'cast': 'Yasmina Idrissi, Karim Alami', 'director': '', 'releaseDate': '2019-01-01', 'rating': '8.0', 'cover': pic(11), 'backdrop_path': [f'http://{host}/posters/fondo11.jpg'], 'youtube_trailer': ''}, 'episodes': {'1': [ep(1, i + 1, t) for i, t in enumerate(names)], '2': [ep(2, i + 1, t) for i, t in enumerate(names[:3])]}}
    if a in ('get_simple_data_table', 'get_short_epg'):
        key = next((e for i, _, _, e in LIVE if str(i) == q.get('stream_id', [''])[0]), None); e = lambda s: base64.b64encode(s.encode()).decode()
        return {'epg_listings': [{'title': e(t), 'description': e('Descripción'), 'start_timestamp': str(int(x.timestamp())), 'stop_timestamp': str(int(y.timestamp()))} for x, y, t in (programmes(key) if key else [])]}
    return []

class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, f, *a): LOG.write(time.strftime('%H:%M:%S ') + f % a + '\n')
    def send(self, code, body, kind='application/json; charset=utf-8', extra=()):
        self.send_response(code); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(body)))
        for k, v in extra: self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD': self.wfile.write(body)
    def file(self, path, kind):
        size = os.path.getsize(path); a, b, r = 0, size - 1, self.headers.get('Range')
        if r and r.startswith('bytes='):
            x, _, y = r[6:].partition('-'); a = int(x or 0); b = min(int(y) if y else size - 1, size - 1)
            if a >= size: return self.send(416, b'', kind, [('Content-Range', f'bytes */{size}')])
        self.send_response(206 if r else 200); self.send_header('Content-Type', kind); self.send_header('Accept-Ranges', 'bytes'); self.send_header('Content-Length', str(b - a + 1))
        if r: self.send_header('Content-Range', f'bytes {a}-{b}/{size}')
        self.end_headers()
        if self.command == 'HEAD': return
        with open(path, 'rb') as f:
            f.seek(a); left = b - a + 1
            while left > 0:
                d = f.read(min(65536, left)); left -= len(d)
                if not d: break
                self.wfile.write(d)
    def live(self, name='canal.ts'):
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-re', '-stream_loop', '-1', '-i', f'{MEDIA}/{name}', '-map', '0', '-c', 'copy', '-f', 'mpegts', '-'], stdout=subprocess.PIPE)
        try:
            self.send_response(200); self.send_header('Content-Type', 'video/mp2t'); self.send_header('Connection', 'close'); self.end_headers(); self.close_connection = True
            while True:
                d = p.stdout.read(16384)
                if not d: break
                self.wfile.write(d)
        finally: p.kill()
    def do_HEAD(self): self.do_GET()
    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query); parts = u.path.strip('/').split('/'); host = self.headers.get('Host', '10.0.2.2:8080')
        try:
            if u.path in ('/player_api.php', '/xmltv.php', '/get.php') and (q.get('username'), q.get('password')) != (['ahmed'], ['1234']): return self.send(200, b'{"user_info":{"auth":0}}')
            if u.path == '/player_api.php': return self.send(200, json.dumps(panel(q, host), ensure_ascii=False).encode())
            if u.path == '/xmltv.php': return self.send(200, xmltv().encode(), 'application/xml')
            if u.path == '/imagen.m3u': return self.send(200, ('#EXTM3U\n' + ''.join(f'#EXTINF:-1 group-title="Pruebas",{n}\nhttp://{host}/live/ahmed/1234/{i}.ts\n' for i, n, _ in PICTURES)).encode(), 'audio/x-mpegurl')
            if u.path == '/lista.m3u':
                t = f'#EXTM3U\n' + ''.join(f'#EXTINF:-1 tvg-id="{e or ""}" group-title="{dict(CATS)[c]}",{n}\nhttp://{host}/live/ahmed/1234/{i}.ts\n' for i, n, c, e in LIVE)
                t += ''.join(f'#EXTINF:-1 tvg-logo="http://{host}/posters/{p}.jpg" group-title="Películas",{n} ({y})\nhttp://{host}/movie/ahmed/1234/{500+k}.mp4\n' for k, (n, y, _, p, _) in enumerate(FILMS))
                t += ''.join(f'#EXTINF:-1 group-title="Series",Sombras de Fez S01 E{n:02d}\nhttp://{host}/series/ahmed/1234/{7100+n}.mp4\n' for n in range(1, 6)); return self.send(200, t.encode(), 'audio/x-mpegurl')
            if parts[0] == 'posters': 
                f = HERE + '/posters/' + os.path.basename(u.path); return self.file(f, 'image/jpeg') if os.path.exists(f) else self.send(404, b'no')
            if parts[0] == 'live' or (len(parts) == 3 and parts[0] == 'ahmed'):
                i = parts[-1].split('.')[0]
                if i == '112' or i not in {str(x[0]) for x in LIVE} | set(FILES): return self.send(404, b'no')
                return self.send(404, b'no') if parts[-1].endswith('.m3u8') else self.live(FILES.get(i, 'canal.ts'))
            if parts[0] == 'timeshift': return self.file(MEDIA + '/canal.ts', 'video/mp2t')
            if parts[0] == 'movie': return self.file(MEDIA + '/pelicula.mp4', 'video/mp4')
            if parts[0] == 'series': return self.file(MEDIA + '/capitulo.mp4', 'video/mp4')
            self.send(404, b'no')
        except (BrokenPipeError, ConnectionResetError): pass

if __name__ == '__main__': ThreadingHTTPServer(('0.0.0.0', int(sys.argv[1]) if len(sys.argv) > 1 else 8080), H).serve_forever()
