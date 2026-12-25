"""Recorre la app en un emulador como lo haría una persona y guarda capturas, fallos y tiempos."""
import contextlib, os, re, subprocess, sys, time, traceback, xml.etree.ElementTree as ET

PKG = 'com.karachi.iptvplayer'
OUT = os.environ.get('CAPTURAS', '/tmp/capturas'); os.makedirs(OUT, exist_ok=True)
RESULTS = []

def log(*a): print(time.strftime('%H:%M:%S'), *a, flush=True)

class Dev:
    def __init__(self, serial=None, prefix=''):
        self.base = ['adb'] + (['-s', serial] if serial else []); self.prefix = prefix; self.n = 0; self.crashes = 0
    def adb(self, *a, timeout=90, binary=False):
        r = subprocess.run(self.base + list(a), capture_output=True, timeout=timeout)
        return r.stdout if binary else r.stdout.decode('utf-8', 'replace') + r.stderr.decode('utf-8', 'replace')
    def sh(self, c, timeout=90): return self.adb('shell', c, timeout=timeout)
    # ---- mirar
    def dump(self, tries=6):
        for _ in range(tries):
            self.sh('rm -f /sdcard/u.xml; uiautomator dump /sdcard/u.xml >/dev/null 2>&1')
            t = self.adb('shell', 'cat /sdcard/u.xml')
            i = t.find('<?xml')
            if i >= 0:
                try: return ET.fromstring(t[i:t.rindex('>') + 1].encode())
                except ET.ParseError: pass
            time.sleep(1)
        return None
    def nodes(self, text=None, rid=None, has=None, desc=None, root=None):
        r = root if root is not None else self.dump(); out = []
        for e in ([] if r is None else r.iter('node')):
            t, c, i = e.get('text') or '', e.get('content-desc') or '', (e.get('resource-id') or '').split('/')[-1]
            if text is not None and t != text: continue
            if rid is not None and i != rid: continue
            if has is not None and has.lower() not in (t + ' ' + c).lower(): continue
            if desc is not None and c != desc: continue
            out.append(e)
        return out
    def wait(self, timeout=25, **k):
        end = time.time() + timeout
        while True:
            n = self.nodes(**k)
            if n: return n[0]
            if time.time() > end: raise AssertionError(f'no aparece {k}')
            time.sleep(0.6)
    def gone(self, timeout=25, **k):
        end = time.time() + timeout
        while self.nodes(**k):
            if time.time() > end: raise AssertionError(f'sigue ahí {k}')
            time.sleep(0.6)
    @staticmethod
    def box(e): return [int(x) for x in re.findall(r'-?\d+', e.get('bounds'))]
    def center(self, e): a, b, c, d = self.box(e); return (a + c) // 2, (b + d) // 2
    def tap(self, e=None, timeout=25, **k):
        x, y = self.center(e if e is not None else self.wait(timeout=timeout, **k)); self.sh(f'input tap {x} {y}'); time.sleep(0.8)
    def hold(self, e=None, **k):
        x, y = self.center(e if e is not None else self.wait(**k)); self.sh(f'input swipe {x} {y} {x} {y} 900'); time.sleep(0.8)
    def key(self, *codes, pause=0.35):
        for c in codes: self.sh(f'input keyevent {c}'); time.sleep(pause)
    def shot(self, name):
        self.n += 1; f = f'{OUT}/{self.prefix}{self.n:02d}_{name}.png'
        open(f, 'wb').write(self.adb('exec-out', 'screencap', '-p', binary=True)); return f
    def top(self):
        m = re.search(r'(?:mResumedActivity|topResumedActivity|ResumedActivity)[^\n]*?([\w.]+/[\w.]+)', self.sh('dumpsys activity activities')); return m.group(1).split('.')[-1] if m else '?'
    def playing(self):
        t = self.sh('dumpsys media_session'); i = t.find(PKG); m = re.search(r'state=PlaybackState \{state=(?:\w+\()?(\d)\)?, position=(-?\d+)', t[i:]) if i >= 0 else None
        return (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    def wait_playing(self, timeout=45):
        end = time.time() + timeout; s = (0, 0)
        while time.time() < end:
            s = self.playing()
            if s[0] == 3: return s
            time.sleep(1)
        raise AssertionError(f'no llega a reproducir: estado {s}')
    def focused(self):
        """Qué tiene el foco: su nombre y los textos de dentro."""
        r = self.dump(); best = None
        for e in ([] if r is None else r.iter('node')):
            if e.get('focused') == 'true': best = e
        if best is None: return 'nada'
        rid = (best.get('resource-id') or '').split('/')[-1]; words = [x.get('text') or x.get('content-desc') for x in best.iter('node') if x.get('text') or x.get('content-desc')]
        return f"{rid or best.get('class').split('.')[-1]}: {' / '.join(words)[:80]}"
    def until(self, key, want, most=12, pause=0.45):
        """Pulsa una tecla hasta que el foco esté donde se quiere."""
        path = [self.focused()]
        while want not in path[-1]:
            if len(path) > most: raise AssertionError(f'con {key} no se llega a {want}: {path}')
            self.key(key, pause=pause); path.append(self.focused())
        log('   foco', ' -> '.join(path)); return path[-1]
    def leave_player(self, turned=0):
        # Leer la pantalla (uiautomator) deja el giro fijo como estuviera: con el reproductor abierto, en horizontal.
        self.sh(f'settings put system user_rotation {turned}')
        for _ in range(5):
            if self.top() != 'PlayerActivity': self.sh(f'settings put system user_rotation {turned}'); time.sleep(1); return
            self.key('KEYCODE_BACK', pause=1.2)
        raise AssertionError('no se sale del reproductor')
    def poster(self, title, **k):
        """Toca una carátula por su dibujo: el nombre puede quedar debajo de los botones de Android."""
        end = time.time() + 40
        while True:
            for e in self.nodes(rid='posterRoot'):
                if any((x.get('text') or '') == title for x in e.iter('node')): a, b, c, z = self.box(e); self.sh(f'input tap {(a + c) // 2} {b + (z - b) // 3}'); time.sleep(0.8); return
            if time.time() > end: raise AssertionError(f'no aparece la carátula {title}')
            time.sleep(0.6)
    def service(self): return re.findall(r'isForeground=(\w+)', self.sh(f'dumpsys activity services {PKG}/.PlaybackService'))
    # ---- hacer
    def start(self, extra='-c android.intent.category.LAUNCHER'): return self.sh(f'am start -W -a android.intent.action.MAIN {extra} -f 0x10200000 -n {PKG}/.SplashActivity')
    def share(self, link): return self.sh(f"am start -W -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT '{link}' -n {PKG}/.MainActivity")
    def fell(self):
        t = self.adb('logcat', '-b', 'crash', '-d'); n = len(re.findall(r'FATAL EXCEPTION|Fatal signal', t)); new = n - self.crashes; self.crashes = n
        anr = self.sh('logcat -d -b events | grep am_anr | grep karachi') if new == 0 else ''
        return new, anr.strip()
    @contextlib.contextmanager
    def step(self, name):
        t0 = time.time(); why = ''
        try: yield
        except Exception as e:
            why = f'{type(e).__name__}: {e}'; tb = traceback.extract_tb(e.__traceback__)[-1]; why += f' (línea {[x.lineno for x in traceback.extract_tb(e.__traceback__) if x.filename == __file__][-1:]})'
            try: self.shot('FALLO_' + name)
            except Exception: pass
        new, anr = self.fell()
        if new: why += f' | LA APP SE HA CERRADO ({new})'
        if anr: why += f' | NO RESPONDE {anr[:200]}'
        RESULTS.append((self.prefix + name, why)); log(('MAL ' if why else 'bien'), self.prefix + name, f'{time.time() - t0:.0f}s', why)

HOST = 'http://10.0.2.2:8080'; LINK = HOST + '/get.php?username=ahmed&password=1234&type=m3u_plus&output=ts'

def prepare(d, apk):
    d.adb('wait-for-device', timeout=600)
    end = time.time() + 600
    while d.sh('getprop sys.boot_completed').strip() != '1' and time.time() < end: time.sleep(2)
    for k in ('window_animation_scale', 'transition_animation_scale', 'animator_duration_scale'): d.sh(f'settings put global {k} 0')
    d.sh('settings put system accelerometer_rotation 0; settings put system user_rotation 0; svc power stayon true; input keyevent 82; settings put secure show_ime_with_hard_keyboard 1; settings put secure immersive_mode_confirmations confirmed')
    if os.environ.get('PANTALLA'): d.sh('wm size {}; wm density {}'.format(*os.environ['PANTALLA'].split('@'))); time.sleep(3)
    log(d.sh('getprop ro.build.version.release; wm size; wm density').replace('\n', ' '))
    log(d.adb('install', '-r', apk, timeout=240).strip()[-200:]); d.adb('logcat', '-c'); d.adb('logcat', '-b', 'crash', '-c')

def add_list(d):
    with d.step('anadir_cuenta'):
        d.share(LINK); d.wait(rid='btnConnect'); d.shot('formulario'); d.tap(rid='btnConnect'); d.wait(has='2M Monde', timeout=60); time.sleep(3); d.shot('canales'); log('   foco', d.focused())

def last(d, **k):
    n = d.nodes(**k)
    if not n: raise AssertionError(f'no está {k}')
    return n[-1]

def hide_keyboard(d):
    # Solo una vez: sin teclado, "atrás" borra lo buscado.
    if 'mInputShown=true' in d.sh('dumpsys input_method'): d.key('KEYCODE_BACK', pause=1.2)

def typed(d, words):
    """Escribe en el buscador cuando el teclado ya está listo, y luego lo esconde."""
    for _ in range(3):
        d.tap(rid='searchInput'); time.sleep(1.8); d.sh(f'input text {words}'); time.sleep(1.5); n = d.nodes(rid='searchInput')
        if n and words in (n[0].get('text') or ''): break
    hide_keyboard(d); n = d.nodes(rid='searchInput'); assert n and words in (n[0].get('text') or ''), 'al esconder el teclado se ha borrado lo escrito'

def home(d):
    """A la pantalla de canales, venga de donde venga la prueba anterior."""
    hide_keyboard(d)
    if d.top() == 'PlayerActivity': d.leave_player()
    for _ in range(5):
        if d.top() == 'MainActivity': return
        d.key('KEYCODE_BACK', pause=1)
    d.start(); time.sleep(1)

def find(d, words, name):
    """Busca un canal y lo abre."""
    if d.nodes(rid='btnClearSearch'): d.tap(rid='btnClearSearch')
    typed(d, words); d.tap(last(d, has=name))

def allow(d, *words):
    for t in words:
        n = d.nodes(text=t)
        if n: d.tap(n[-1]); return True
    return False

def phone(d, full=True):
    with d.step('primer_arranque'):
        log(re.findall(r'TotalTime: \d+', d.start())); d.wait(text='Añadir lista', timeout=40); d.shot('inicio_vacio')
    add_list(d)
    with d.step('reproductor_canal'):
        d.tap(has='2M Monde'); d.wait_playing(); time.sleep(3); d.shot('canal_en_directo'); d.sh('input tap 1100 500'); time.sleep(1); d.shot('canal_controles')
        assert d.top() == 'PlayerActivity', d.top()
    with d.step('atras_a_canales'):
        d.leave_player(); d.wait(rid='navVod'); d.shot('canales_con_seguir')
    with d.step('menu_canal_y_aviso'):
        d.hold(last(d, has='2M Monde')); time.sleep(1); d.shot('menu_canal')
        d.tap(text='Qué dan ahora y después'); time.sleep(1.5); d.shot('lo_que_viene')
        d.tap(has='Prueba de aviso'); d.wait(text='Avisarme'); d.shot('programa'); d.tap(text='Avisarme'); time.sleep(1.5); d.shot('permiso_avisos')
        allow(d, 'Allow', 'ALLOW', 'Permitir'); time.sleep(1); a = d.sh(f'dumpsys alarm | grep -c {PKG}'); log('alarmas de la app:', a.strip()); d.key('KEYCODE_BACK')
    with d.step('guia'):
        d.start() if d.top() != 'MainActivity' else None; d.tap(rid='navGuide'); time.sleep(4); d.shot('guia'); assert d.top() == 'EpgGridActivity', d.top()
        d.sh('input swipe 800 1200 300 1200 300'); time.sleep(1); d.shot('guia_despues'); d.key('KEYCODE_BACK', pause=1)
    with d.step('cine_peliculas'):
        d.tap(rid='navVod'); d.wait(has='La casa del mar', timeout=40); time.sleep(3); d.shot('cine_peliculas'); assert d.top() == 'VodActivity', d.top()
    with d.step('cine_ficha'):
        d.poster('La casa del mar'); d.wait(rid='btnPlay'); d.wait(rid='detailPlot'); time.sleep(3); d.shot('ficha_pelicula'); log('   foco', d.focused())
        t, h = d.box(d.wait(rid='detailTitle')), d.box(d.wait(rid='btnBack')); assert t[1] > h[3], f'la ficha se abre desplazada: título {t}, volver {h}'
    with d.step('cine_ver'):
        d.tap(rid='btnPlay'); d.wait_playing(); time.sleep(3); d.shot('pelicula_viendose'); d.key('KEYCODE_MEDIA_FAST_FORWARD', 'KEYCODE_MEDIA_FAST_FORWARD', pause=1.5); time.sleep(2); d.shot('pelicula_controles'); s = d.wait_playing(); log('posición', s); assert s[1] > 60000, s
        time.sleep(4); d.leave_player(); d.wait(rid='progressRow'); d.shot('ficha_a_medias')
    with d.step('cine_seguir'):
        d.tap(rid='btnPlay'); s = d.wait_playing(); log('sigue en', s); assert s[1] > 50000, s
        d.leave_player(); d.key('KEYCODE_BACK', pause=1.5); d.wait(rid='tabSeries'); time.sleep(1); d.shot('cine_seguir_viendo'); assert d.nodes(has='Seguir viendo'), 'sin fila Seguir viendo'
    with d.step('series'):
        d.tap(rid='tabSeries'); d.wait(has='Sombras de Fez', timeout=40); time.sleep(2); d.shot('cine_series'); assert not d.nodes(has='La casa del mar'), 'una película en Series'; d.poster('Sombras de Fez'); d.wait(rid='seasonRecycler', timeout=40); time.sleep(3); d.shot('ficha_serie')
    with d.step('capitulo_siguiente'):
        d.tap(rid='btnPlay'); d.wait_playing(); d.shot('capitulo'); end = time.time() + 45
        while time.time() < end and not d.nodes(rid='btnUpNextPlay', root=d.dump(tries=1)): time.sleep(0.5)
        d.shot('capitulo_siguiente'); time.sleep(11); s = d.wait_playing(); d.sh('input tap 1100 500'); time.sleep(0.8); d.shot('capitulo_dos'); log('segundo capítulo', s)
        d.leave_player(); time.sleep(1.5); d.shot('ficha_serie_vista')
    with d.step('cine_buscar'):
        d.key('KEYCODE_BACK', pause=1.5); d.tap(rid='tabMovies'); typed(d, 'casa'); d.shot('cine_buscar')
        for _ in range(4):
            if d.top() == 'MainActivity': break
            d.key('KEYCODE_BACK', pause=1)
    with d.step('listas'):
        d.tap(rid='navLists'); time.sleep(1.5); d.shot('listas'); d.wait(has='Traer de otro móvil'); d.tap(has='Traer de otro móvil'); time.sleep(3); d.shot('traer_qr'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1)
    with d.step('ajustes'):
        d.tap(rid='navSettings'); time.sleep(1.5); d.shot('ajustes'); d.sh('input swipe 500 1800 500 400 400'); time.sleep(1); d.shot('ajustes_2'); d.sh('input swipe 500 1800 500 300 400'); time.sleep(1); d.shot('ajustes_3'); d.key('KEYCODE_BACK', pause=1)
    with d.step('buscar_canal'):
        home(d); d.tap(rid='searchInput'); time.sleep(1.5); d.shot('buscar_teclado'); d.key('KEYCODE_BACK', pause=1.5); f = d.focused(); log('   sin teclado', f); d.shot('buscar_sin_teclado'); assert 'searchInput' not in f, f
        typed(d, 'medi'); d.shot('buscar_canal'); assert d.nodes(has='Medi 1 TV'), 'no lo encuentra'; log('   foco', d.focused()); d.tap(rid='btnClearSearch') if d.nodes(rid='btnClearSearch') else None
    with d.step('modo_radio'):
        def radio(): d.sh('input tap 1100 500'); d.tap(rid='actionMore'); d.tap(text='Modo radio'); time.sleep(1.5)
        home(d); d.tap(last(d, has='Al Aoula')); d.wait_playing(); time.sleep(5); radio(); d.shot('radio'); log('   servicio', d.service()); d.key('KEYCODE_HOME', pause=6); s = d.playing(); log('   en segundo plano', s, d.service()); assert s[0] == 3 and 'true' in d.service(), (s, d.service())
        d.sh('cmd statusbar expand-notifications'); time.sleep(2); d.shot('radio_aviso'); d.sh('cmd statusbar collapse'); time.sleep(1); d.start(); time.sleep(2); assert d.top() == 'PlayerActivity', d.top()
        d.tap(rid='actionMore'); d.tap(text='Modo radio'); time.sleep(8); d.shot('radio_quitado'); log('   quitado', d.playing(), d.service()); assert not d.service() and d.playing()[0] == 3, d.service()
        radio(); d.leave_player(); time.sleep(6); log('   al salir', d.playing(), d.service()); assert not d.service(), d.service(); d.shot('tras_radio')
    with d.step('emisora'):
        home(d); find(d, 'radio', 'Radio Atlas'); d.wait_playing(); time.sleep(3); d.shot('emisora'); log('   servicio', d.service()); assert 'true' in d.service(), 'no se ha puesto en modo radio'
        d.key('KEYCODE_SLEEP', pause=8); s = d.playing(); log('   con la pantalla apagada', s, d.service()); assert s[0] == 3, s
        d.key('KEYCODE_WAKEUP', 'KEYCODE_MENU', pause=1.5); time.sleep(1); d.shot('emisora_al_encender'); d.key('KEYCODE_MEDIA_PREVIOUS', pause=8); d.wait_playing(); d.shot('de_emisora_a_canal'); log('   en un canal con imagen', d.service()); assert not d.service(), d.service(); d.leave_player()
    with d.step('imagen_que_no_se_puede'):
        home(d); find(d, 'antigua', 'Señal antigua'); d.wait_playing(); time.sleep(2); d.shot('sin_imagen'); time.sleep(6); d.shot('sin_imagen_sin_mandos')
        d.key('KEYCODE_MENU', pause=1); d.shot('sin_imagen_menu'); d.tap(text='Abrir con otra app'); time.sleep(3); d.shot('abrir_con_otra'); log('   ', d.top()); d.key('KEYCODE_BACK', pause=1.5); assert d.top() == 'PlayerActivity', d.top(); d.leave_player()
        if d.nodes(rid='btnClearSearch'): d.tap(rid='btnClearSearch')
    if full:
        with d.step('ventana_flotante'):
            home(d); d.tap(last(d, has='Al Aoula')); d.wait_playing(); time.sleep(2); d.key('KEYCODE_HOME', pause=3); d.shot('flotante'); p = d.sh('dumpsys activity activities | grep -c -i "mode=pinned"'); log('flotantes:', p.strip())
            d.start(); time.sleep(3); d.shot('flotante_y_app'); assert d.top() == 'MainActivity', d.top()
            d.tap(last(d, has='Medi 1 TV')); time.sleep(4); d.wait_playing(); d.shot('flotante_a_otro_canal'); assert d.top() == 'PlayerActivity', d.top(); d.leave_player(); time.sleep(1); d.shot('flotante_cerrada')
        with d.step('poner_en_inicio'):
            home(d); d.hold(last(d, has='Al Aoula')); d.tap(text='Poner en la pantalla de inicio'); time.sleep(2.5); d.shot('poner_en_inicio')
            allow(d, 'Add to home screen', 'ADD TO HOME SCREEN', 'Add automatically', 'ADD AUTOMATICALLY', 'Add', 'ADD')
            time.sleep(1.5); d.key('KEYCODE_HOME'); time.sleep(2); d.shot('pantalla_de_inicio')
            n = d.nodes(has='Al Aoula')
            if not n: raise AssertionError('el canal no sale en la pantalla de inicio')
            d.tap(n[-1]); d.wait_playing(); time.sleep(2); d.shot('abierto_desde_inicio'); d.leave_player()
        with d.step('canal_roto'):
            home(d); find(d, 'roto', 'Canal roto'); d.wait(rid='errorTitle', timeout=90); d.shot('canal_roto'); d.leave_player()
            if d.nodes(rid='btnClearSearch'): d.tap(rid='btnClearSearch')
        with d.step('apaisado'):
            home(d); d.sh('settings put system user_rotation 1'); time.sleep(3); d.shot('canales_apaisado'); d.tap(rid='navVod'); d.wait(has='La casa del mar'); time.sleep(2); d.shot('cine_apaisado'); d.sh('input swipe 1200 800 1200 150 500'); time.sleep(1.2); d.sh('input swipe 1200 800 1200 500 500'); time.sleep(1.2); d.shot('cine_apaisado_abajo'); d.poster('Zoco'); d.wait(rid='btnPlay'); time.sleep(2); d.shot('ficha_apaisada'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1); d.tap(rid='navGuide'); time.sleep(3); d.shot('guia_apaisada'); d.key('KEYCODE_BACK', pause=1); d.tap(rid='navLists'); time.sleep(1.5); d.shot('listas_apaisada'); d.key('KEYCODE_BACK', pause=1)
            d.sh('settings put system user_rotation 0'); time.sleep(3); d.shot('ficha_al_girar'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1)
        with d.step('movil_pequeno_letra_grande'):
            home(d); d.sh('wm size 1080x2160; wm density 480; settings put system font_scale 1.3'); time.sleep(5); d.start(); time.sleep(3); d.shot('pequeno_canales'); d.tap(rid='navVod'); d.wait(has='La casa del mar'); time.sleep(2); d.shot('pequeno_cine'); d.poster('Zoco'); d.wait(rid='btnPlay'); time.sleep(2); d.shot('pequeno_ficha'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1)
            d.tap(rid='navLists'); time.sleep(1.5); d.shot('pequeno_listas'); d.key('KEYCODE_BACK', pause=1); d.sh('settings put system user_rotation 1'); time.sleep(3); d.shot('pequeno_apaisado'); d.tap(rid='resumeCard'); d.wait_playing(); d.sh('input tap 1000 500'); time.sleep(1); d.shot('pequeno_reproductor'); d.leave_player()
        d.sh('settings put system user_rotation 0; settings put system font_scale 1.0; wm size {}; wm density {}'.format(*(os.environ.get('PANTALLA') or 'reset@reset').split('@'))); time.sleep(5)
        with d.step('arabe'):
            d.start(); time.sleep(2); home(d); d.tap(rid='navSettings'); time.sleep(1.5)
            for _ in range(8):
                if d.nodes(text='Idioma de la app'): break
                d.sh('input swipe 500 1700 500 700 400'); time.sleep(1)
            d.tap(text='Idioma de la app'); time.sleep(1); d.shot('elegir_idioma'); d.tap(text='العربية'); time.sleep(4); d.shot('ar_ajustes'); d.key('KEYCODE_BACK', pause=1.5); d.shot('ar_canales'); d.tap(rid='navVod'); time.sleep(3); d.shot('ar_cine')
            d.poster('Zoco'); time.sleep(3); d.shot('ar_ficha'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1); d.tap(rid='navGuide'); time.sleep(3); d.shot('ar_guia'); d.key('KEYCODE_BACK', pause=1); d.tap(rid='navLists'); time.sleep(1.5); d.shot('ar_listas'); d.key('KEYCODE_BACK', pause=1)
            d.tap(last(d, has='2M Monde')); d.wait_playing(); d.sh('input tap 1100 500'); time.sleep(1); d.shot('ar_reproductor'); d.leave_player()
        d.sh(f'cmd locale set-app-locales {PKG} --user 0 --locales es'); time.sleep(2)
    with d.step('proceso_cerrado_por_android'):
        d.start(); time.sleep(2); home(d); d.tap(rid='navVod'); time.sleep(3); d.poster('Zoco'); time.sleep(3); d.key('KEYCODE_HOME', pause=2); d.sh(f'am kill {PKG}'); time.sleep(1); log('proceso:', d.sh(f'pidof {PKG}').strip() or 'cerrado')
        d.sh(f'monkey -p {PKG} -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1'); time.sleep(6); d.shot('vuelve_tras_cierre'); log('pantalla:', d.top())
    with d.step('aviso_llega'):
        end = time.time() + 1000; got = ''
        while time.time() < end:
            t = d.sh('dumpsys notification --noredact')
            if 'Prueba de aviso' in t: got = 'sí'; break
            time.sleep(5)
        d.sh('cmd statusbar expand-notifications'); time.sleep(2); d.shot('aviso'); d.sh('cmd statusbar collapse'); assert got, 'la notificación no ha llegado'

def extras(d):
    """Lo que el recorrido normal no toca: canales gratis de verdad, una lista M3U, ver hacia atrás, perfiles, vista y ayuda."""
    d.sh('cmd overlay enable-exclusive com.android.internal.systemui.navbar.threebutton || cmd overlay enable com.android.internal.systemui.navbar.threebutton'); time.sleep(4)
    with d.step('canales_gratis'):
        d.start(); d.tap(text='Ver canales gratis', timeout=60); time.sleep(3); d.shot('catalogo'); d.tap(has='Marruecos'); d.wait(rid='channelRoot', timeout=90); time.sleep(8); d.shot('marruecos'); log('   ', [e.get('text') for e in d.nodes(rid='playlistInfo')], [e.get('text') for e in d.nodes(rid='channelName')][:12])
    with d.step('canal_de_verdad'):
        got = []
        for name in ('2M', '2M Monde', '2M Monde +1', 'Al Maghribia', 'Chada TV', 'CNA (Algeria)', 'Arryadia', 'Aflam TV'):
            e = next((x for x in d.nodes(rid='channelRoot') if any((y.get('text') or '') == name for y in x.iter('node'))), None)
            if e is None: got.append(f'{name}: no está'); continue
            d.adb('logcat', '-c'); d.tap(e); t = time.time(); tag = re.sub(r'\W+', '_', name); s = (0, 0); error = []
            while time.time() < t + 45 and s[0] != 3 and not error:
                s = d.playing(); error = [x.get('text') for x in d.nodes(rid='errorText', root=d.dump(tries=1))]; time.sleep(0.5)
            got.append(f"{name}: {f'{time.time() - t:.0f}s' if s[0] == 3 else error or 'no arranca'}"); time.sleep(6); d.shot('real_' + tag)
            if s[0] == 3:
                d.key('KEYCODE_MENU', pause=1); d.sh('input swipe 1100 900 1100 300 300'); time.sleep(0.8)
                if d.nodes(text='Datos técnicos'): d.tap(text='Datos técnicos'); time.sleep(3); d.shot('datos_' + tag)
            open(f'{OUT}/log_{re.sub(chr(92) + "W+", "_", name)}.txt', 'w').write('\n'.join(l for l in d.adb('logcat', '-d', timeout=60).splitlines() if re.search(r'ExoPlayer|MediaCodec|CCodec|Codec2|karachi|OMX|EventLogger|HlsChunk|Playback', l))[:150000]); d.leave_player()
            top = d.nodes(rid='resumeCard'); log('   ', got[-1], [x.get('text') for x in d.nodes(rid='resumeName')])
        log('   ', got)
    with d.step('radio_de_verdad'):
        home(d); d.tap(rid='navLists'); d.tap(text='Canales gratis'); time.sleep(2); d.tap(has='Radios de España'); time.sleep(3); d.wait(rid='channelRoot', timeout=90); time.sleep(8); d.shot('radios'); got = []
        for e in d.nodes(rid='channelRoot')[:4]:
            name = [x.get('text') for x in e.iter('node') if (x.get('resource-id') or '').endswith('channelName')][:1]; d.tap(e); t = time.time(); s = (0, 0); error = []
            while time.time() < t + 40 and s[0] != 3 and not error:
                s = d.playing(); error = [x.get('text') for x in d.nodes(rid='errorText', root=d.dump(tries=1))]; time.sleep(0.5)
            time.sleep(2); d.shot('radio_real'); got.append((name, s, error, d.service())); d.leave_player()
        log('   ', got)
    with d.step('lista_m3u'):
        d.share(HOST + '/lista.m3u'); d.wait(rid='btnConnect'); d.tap(rid='btnConnect'); d.wait(has='2M Monde', timeout=60); time.sleep(2); d.shot('m3u_canales'); d.tap(rid='navVod'); d.wait(rid='posterRoot', timeout=40); time.sleep(3); d.shot('m3u_cine'); d.poster('Zoco'); d.wait(rid='btnPlay'); time.sleep(1.5); d.shot('m3u_ficha'); d.tap(rid='btnPlay'); d.wait_playing(); d.leave_player(); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1)
    add_list(d)
    with d.step('ver_hacia_atras'):
        d.hold(last(d, has='2M Monde')); d.tap(text='Ver hacia atrás'); time.sleep(4); d.shot('hacia_atras'); n = [e for e in d.nodes(rid='actionText') or d.nodes(has='El tiempo') or d.nodes(has='Dibujos')]; log('   ', len(n)); d.sh('input tap 500 1500'); time.sleep(6); d.shot('hacia_atras_viendo'); log('   ', d.top(), d.playing())
        if d.top() == 'PlayerActivity': d.leave_player()
        else: d.key('KEYCODE_BACK')
    with d.step('vista_y_orden'):
        d.tap(rid='btnViewOptions'); time.sleep(1); d.shot('vista'); d.tap(text='Lista con programas'); time.sleep(1.5); d.shot('vista_lista'); d.tap(rid='btnViewOptions'); d.tap(text='Cuadrícula'); time.sleep(1); d.hold(last(d, has='2M Monde')); d.tap(text='Seleccionar varios'); time.sleep(1); d.shot('seleccionar'); d.key('KEYCODE_BACK', pause=1)
    with d.step('cambiar_de_lista'):
        d.tap(rid='playlistButton'); time.sleep(1); d.shot('mis_listas'); d.key('KEYCODE_BACK', pause=1)
    with d.step('perfiles'):
        d.tap(rid='profileButton'); time.sleep(1); d.shot('perfiles'); d.tap(text='Perfil nuevo'); time.sleep(1); d.sh('input text Ninos'); time.sleep(1); d.shot('perfil_nuevo'); d.tap(text='Crear'); time.sleep(2); d.shot('perfil_creado')
    with d.step('ayuda'):
        d.tap(rid='navSettings'); time.sleep(1.5)
        for _ in range(9):
            if d.nodes(text='Ayuda'): break
            d.sh('input swipe 500 1500 500 600 400'); time.sleep(1)
        d.sh('input swipe 500 1500 500 1000 400'); time.sleep(1); d.shot('ajustes_final'); d.tap(text='Ayuda'); time.sleep(1.5); d.shot('ayuda'); d.tap(rid='messageInput'); d.sh('input text el%scanal%sse%scorta'); d.tap(rid='btnSend'); time.sleep(1.5); d.shot('ayuda_respuesta'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', 'KEYCODE_BACK', pause=1)
    with d.step('franja_de_botones'):
        d.start(); d.tap(rid='navVod'); d.wait(rid='posterRoot', timeout=40); time.sleep(2); d.shot('franja_cine'); d.poster('La casa del mar'); d.wait(rid='btnPlay'); time.sleep(2); d.shot('franja_ficha'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1); d.tap(rid='navSettings'); time.sleep(1.5); d.shot('franja_ajustes'); d.key('KEYCODE_BACK', pause=1); d.tap(rid='navGuide'); time.sleep(3); d.shot('franja_guia'); d.key('KEYCODE_BACK', pause=1)

def update(d, old):
    """Una versión vieja avisa de la nueva, la baja de Releases y se la pasa al instalador de Android."""
    with d.step('version_nueva'):
        version = lambda: re.findall(r'versionName=(\S+)', d.sh(f'dumpsys package {PKG}'))[:1]
        d.sh(f'settings put system user_rotation 0; am force-stop {PKG}'); d.adb('uninstall', PKG); log(d.adb('install', old, timeout=240).strip()[-80:], version()); d.sh(f'appops set {PKG} REQUEST_INSTALL_PACKAGES allow'); d.start()
        try: d.wait(text='Instalar', timeout=40)
        except AssertionError:
            d.shot('sin_aviso_solo'); d.tap(rid='navSettings'); time.sleep(1.5)
            for _ in range(8):
                if d.nodes(text='Buscar actualizaciones'): break
                d.sh('input swipe 500 1700 500 700 400'); time.sleep(1)
            d.tap(text='Buscar actualizaciones'); d.wait(text='Instalar', timeout=30)
        d.shot('version_nueva'); d.tap(text='Instalar'); time.sleep(2); d.shot('version_descargando'); end = time.time() + 120
        while time.time() < end and not (d.nodes(text='Update') or d.nodes(text='Install') or d.nodes(text='UPDATE')): time.sleep(1)
        d.shot('version_instalador'); allow(d, 'Update', 'UPDATE', 'Install'); time.sleep(20); d.shot('version_instalada'); log('instalada', version()); assert version() != ['3.1.1'], 'no se ha instalado'

NAV = ['navChannels', 'navGuide', 'navVod', 'navLists', 'navSettings']
def rail(d, rid):
    """Con el mando: al menú lateral y a esa entrada."""
    for _ in range(4):
        if d.top() == 'MainActivity': break
        d.key('KEYCODE_BACK', pause=1.2)
    here = d.until('KEYCODE_DPAD_LEFT', 'nav', most=10).split(':')[0]; d.until('KEYCODE_DPAD_DOWN' if NAV.index(here) < NAV.index(rid) else 'KEYCODE_DPAD_UP', rid, most=6); d.key('KEYCODE_DPAD_CENTER', pause=1.5)

def tv(d):
    """Todo con las teclas del mando: si se toca la pantalla, Android cambia de modo y el foco ya no es el de una tele."""
    def walk(*keys, pause=0.5):
        path = [d.focused()]
        for k in keys: d.key('KEYCODE_DPAD_' + k, pause=pause); path.append(f'{k}={d.focused()}')
        log('   ' + ' | '.join(path)); return path
    with d.step('primer_arranque'):
        log(re.findall(r'TotalTime: \d+', d.start('-c android.intent.category.LEANBACK_LAUNCHER'))); time.sleep(6); d.shot('inicio_vacio'); f = d.focused(); log('   foco', f); assert 'Traer del móvil' in f, f
    with d.step('qr'):
        d.key('KEYCODE_DPAD_CENTER', pause=3); d.shot('traer_del_movil'); assert d.top() == 'ReceiveActivity', d.top(); d.key('KEYCODE_BACK', pause=1.5)
    with d.step('formulario'):
        rail(d, 'navLists'); time.sleep(1); f = d.focused(); log('   listas', f); assert 'Traer del móvil' in f, f; walk('DOWN', 'RIGHT'); d.key('KEYCODE_DPAD_CENTER', pause=2); f = d.focused(); log('   cuenta', f); d.shot('formulario_cuenta'); assert 'serverField' in f, f; d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1.2)
    with d.step('anadir_cuenta'):
        d.share(LINK); d.wait(rid='btnConnect'); time.sleep(1); f = d.focused(); log('   enlace', f); assert 'btnConnect' in f, f; d.shot('formulario'); d.key('KEYCODE_DPAD_CENTER'); d.wait(has='Deportes', timeout=60); time.sleep(4); d.shot('canales'); f = d.focused(); log('   foco', f); assert 'Arryadia' in f, f
    with d.step('moverse'):
        walk('RIGHT', 'DOWN', 'LEFT', 'DOWN', 'UP', 'UP', 'UP', 'UP', 'RIGHT', 'DOWN', 'DOWN', 'DOWN', 'DOWN'); d.shot('canales_foco')
    with d.step('canal'):
        d.key('KEYCODE_DPAD_CENTER'); d.wait_playing(); time.sleep(8); d.shot('canal_limpio'); d.key('KEYCODE_DPAD_CENTER', pause=1.5); d.shot('canal_lista'); log('   lista', d.focused()); d.key('KEYCODE_BACK', pause=1)
        d.key('KEYCODE_DPAD_UP', pause=1); d.shot('canal_mandos'); p = walk('RIGHT', 'RIGHT', 'RIGHT', 'LEFT', 'LEFT', 'LEFT', 'LEFT', 'DOWN', 'RIGHT', 'RIGHT', pause=0.4); assert 'btnNext' in p[2] and 'btnNext' in p[3], p[:4]
        d.shot('canal_acciones'); before = d.playing(); d.leave_player(); time.sleep(1.5); f = d.focused(); log('   al volver', f); d.shot('canales_al_volver'); assert 'Al Aoula' in f, f
    with d.step('emisora'):
        d.until('KEYCODE_DPAD_RIGHT', 'Radio Atlas', most=8); d.key('KEYCODE_DPAD_CENTER'); d.wait_playing(); time.sleep(1); d.shot('emisora_mandos'); time.sleep(8); d.shot('emisora'); log('   servicio', d.service()); assert not d.service(), 'en la tele no hace falta'; d.leave_player(); time.sleep(1)
        d.until('KEYCODE_DPAD_DOWN', 'channelRoot', most=2); d.key('KEYCODE_DPAD_DOWN', pause=0.6); d.until('KEYCODE_DPAD_RIGHT', 'antigua', most=8); d.key('KEYCODE_DPAD_CENTER'); d.wait_playing(); time.sleep(9); d.shot('senal_antigua'); d.leave_player(); time.sleep(1); log('   al volver', d.focused())
    with d.step('guia'):
        rail(d, 'navGuide'); time.sleep(4); d.shot('guia'); f = d.focused(); log('   foco', f); assert f.startswith('guide'), f
        d.key('KEYCODE_DPAD_RIGHT', 'KEYCODE_DPAD_DOWN', 'KEYCODE_DPAD_DOWN', pause=0.5); d.shot('guia_foco'); d.key('KEYCODE_DPAD_CENTER', pause=1.5); f = d.focused(); d.shot('guia_programa'); log('   ventana', f); assert 'button1' in f, f; d.key('KEYCODE_BACK', pause=1)
        d.key('KEYCODE_DPAD_UP', 'KEYCODE_DPAD_UP', 'KEYCODE_DPAD_UP', pause=0.4); log('   arriba del todo', d.focused()); d.key('KEYCODE_BACK', pause=1)
    with d.step('cine'):
        rail(d, 'navVod'); d.wait(has='La casa del mar', timeout=40); time.sleep(3); f = d.focused(); log('   foco', f); d.shot('cine'); assert 'La casa del mar' in f, f; walk('RIGHT', 'RIGHT', 'DOWN', 'UP', 'LEFT', 'LEFT'); d.shot('cine_foco')
        d.key('KEYCODE_DPAD_CENTER', pause=4); d.shot('ficha'); assert d.top() == 'VodDetailActivity', d.top(); f = d.focused(); log('   foco', f); assert 'btnPlay' in f, f
        d.key('KEYCODE_DPAD_DOWN', pause=1.5); log('   abajo', d.focused()); d.shot('ficha_abajo'); d.key('KEYCODE_DPAD_UP', pause=1.5); log('   arriba', d.focused()); d.shot('ficha_arriba'); assert d.nodes(rid='detailTitle') and d.box(d.nodes(rid='detailTitle')[0])[1] > 60, 'el título no vuelve'
    with d.step('pelicula'):
        d.until('KEYCODE_DPAD_LEFT', 'btnPlay', most=4) if 'btnPlay' not in d.focused() else None
        d.key('KEYCODE_DPAD_CENTER'); d.wait_playing(); time.sleep(8); d.shot('pelicula'); d.key('KEYCODE_DPAD_RIGHT', pause=0.7); d.shot('pelicula_avanzar'); log('   una', d.playing()); d.key('KEYCODE_DPAD_RIGHT', 'KEYCODE_DPAD_RIGHT', pause=0.5); d.shot('pelicula_avanzar_mas'); log('   tres', d.playing()); d.key('KEYCODE_DPAD_UP', pause=0.5); d.shot('pelicula_arriba')
        d.key('KEYCODE_DPAD_RIGHT', 'KEYCODE_DPAD_RIGHT', 'KEYCODE_DPAD_RIGHT', pause=0.4); d.shot('pelicula_derecha'); s = d.playing(); assert s[1] > 30000, s; time.sleep(3); d.leave_player(); time.sleep(1.5); d.shot('ficha_a_medias'); log('   foco', d.focused()); d.wait(rid='progressRow'); d.key('KEYCODE_BACK', pause=1.5); f = d.focused(); log('   al volver', f); d.shot('cine_al_volver'); assert 'La casa del mar' in f, f
    with d.step('series'):
        d.until('KEYCODE_DPAD_UP', 'btnBack', most=10) if 'btnBack' not in d.focused() else None
        d.until('KEYCODE_DPAD_RIGHT', 'tabSeries', most=4)
        d.key('KEYCODE_DPAD_CENTER'); d.wait(has='Sombras de Fez', timeout=40); time.sleep(2); log('   foco', d.focused()); d.until('KEYCODE_DPAD_DOWN', 'posterRoot', most=4); d.until('KEYCODE_DPAD_LEFT', 'Sombras de Fez', most=4) if 'Sombras' not in d.focused() else None; d.key('KEYCODE_DPAD_CENTER', pause=4); d.shot('serie'); p = walk('DOWN', 'DOWN', 'DOWN', 'UP', 'UP', 'UP', pause=0.6); assert 'btnPlay' in p[0] and 'Temporada 1' in p[1] and 'puerta azul' in p[2], p[:3]; d.shot('serie_foco')
    with d.step('capitulo_siguiente'):
        d.until('KEYCODE_DPAD_LEFT', 'btnPlay', most=5) if 'btnPlay' not in d.focused() else None
        d.key('KEYCODE_DPAD_CENTER'); d.wait_playing(); end = time.time() + 45
        while time.time() < end and not d.nodes(rid='btnUpNextPlay', root=d.dump(tries=1)): time.sleep(0.5)
        d.shot('capitulo_siguiente'); log('   foco', d.focused()); d.key('KEYCODE_DPAD_CENTER', pause=3); s = d.wait_playing(); log('segundo capítulo', s); d.key('KEYCODE_DPAD_UP', pause=1); d.shot('capitulo_dos'); d.leave_player(); time.sleep(1); d.shot('serie_vista'); d.key('KEYCODE_BACK', pause=1.5)
    with d.step('listas'):
        rail(d, 'navLists'); time.sleep(1); d.shot('listas'); p = walk('DOWN', 'DOWN', 'DOWN', 'RIGHT'); assert 'Traer del móvil' in p[0], p[0]; d.shot('listas_foco')
    with d.step('ajustes'):
        rail(d, 'navSettings'); time.sleep(1); d.shot('ajustes'); p = walk('DOWN', 'DOWN', 'CENTER', pause=0.7); assert 'Arranque' in p[0], p[0]; d.shot('ajustes_opcion'); d.key('KEYCODE_BACK', 'KEYCODE_BACK', pause=1)

BARS = [(255, 0, 0), (0, 255, 0), (255, 255, 0), (0, 0, 255), (255, 0, 255), (0, 255, 255)]
def look(d, name):
    """Captura y mide la imagen de prueba: dónde está, qué forma tiene y si cada barra sale de su color."""
    from PIL import Image
    im = Image.open(d.shot(name)).convert('RGB'); w, h = im.size; small = im.resize((w // 4, h // 4)); px = small.load(); W, H = small.size
    cols = [x for x in range(W) if sum(max(px[x, y]) > 60 for y in range(0, H, 3)) > H / 3 * 0.3]; rows = [y for y in range(H) if sum(max(px[x, y]) > 60 for x in range(0, W, 3)) > W / 3 * 0.3]
    if not cols or not rows: return None
    a, b, c, e = cols[0] * 4, rows[0] * 4, cols[-1] * 4 + 4, rows[-1] * 4 + 4
    bars = [im.getpixel((int(a + (c - a) * (k + 0.5) / 6), int(b + (e - b) * 0.95))) for k in range(6)]
    return dict(box=(a, b, c, e), ratio=round((c - a) / max(1, e - b), 2), good=sum(all(abs(p - q) < 45 for p, q in zip(x, y)) for x, y in zip(bars, BARS)), bars=bars)

def moves(one, two):
    from PIL import Image, ImageChops
    return ImageChops.difference(Image.open(one).convert('L'), Image.open(two).convert('L')).point(lambda v: 255 if v > 40 else 0).getbbox()

def picture(d, real):
    """Lo nuevo de la 3.2: los canales en MPEG-2 se ven dentro de la app aunque el aparato no traiga su descodificador."""
    def good(name, ratio=1.78, wait=7):
        time.sleep(wait); r = look(d, name); log('   ', name, r); assert r, 'no se ve nada'; assert r['good'] >= 5, f'colores raros: {r}'
        if ratio: assert abs(r['ratio'] - ratio) < 0.06, f"forma {r['ratio']}"
    def tech(name, wait=20):
        d.key('KEYCODE_MENU', pause=1)
        for _ in range(3):
            if d.nodes(text='Datos técnicos'): break
            d.sh('input swipe 900 800 900 300 300'); time.sleep(0.8)
        d.tap(text='Datos técnicos'); time.sleep(wait); d.shot('datos_' + name); log('    datos', name, [x.get('text') for x in d.nodes(rid='techInfo')]); log('    procesador', [l.strip() for l in d.sh(f'top -b -n 1 | grep karachi').splitlines()][:2])
    memory = lambda: re.findall(r'(Java Heap|Native Heap|Graphics|TOTAL PSS|TOTAL):\s+(\d+)', d.sh(f'dumpsys meminfo {PKG}'))
    which = lambda: log('    descodificador', re.findall(r'(?:karachi\.mpeg2|c2\.[\w.]+|OMX\.[\w.]+)', d.sh('logcat -d | grep -iE "decoderInit|Mpeg2VideoRenderer|Codec2Client|Created component|allocate\\(" | tail -20'))[-3:])
    with d.step('lista'):
        d.share(HOST + '/imagen.m3u'); d.wait(rid='btnConnect', timeout=60); d.tap(rid='btnConnect'); d.wait(has='Señal antigua', timeout=60); time.sleep(2); d.shot('canales')
    with d.step('senal_antigua'):
        d.tap(last(d, has='Señal antigua')); d.wait_playing(); good('antigua'); one = d.shot('antigua_a'); time.sleep(1); two = d.shot('antigua_b'); assert moves(one, two), 'la imagen no se mueve'; which()
    with d.step('datos'): tech('antigua'); log('    memoria', memory())
    with d.step('cambiar_de_canal'):
        for k in range(4):
            d.key('KEYCODE_MEDIA_NEXT', pause=1); d.wait_playing(); good(f'normal_{k}'); d.key('KEYCODE_MEDIA_PREVIOUS', pause=1); d.wait_playing(); good(f'antigua_{k}')
        log('    memoria', memory())
    with d.step('pausa_y_ajuste'):
        d.key('KEYCODE_MEDIA_PAUSE', pause=1.5); one = d.shot('pausa'); 
        for k in range(3):
            if not d.nodes(rid='actionAspect'): d.sh('input tap 900 300'); time.sleep(0.7)
            d.tap(rid='actionAspect'); time.sleep(1.2); d.shot(f'pausa_ajuste_{k}')
        d.key('KEYCODE_MEDIA_PLAY', pause=1); d.wait_playing(); good('tras_pausa', ratio=None)
    with d.step('apagar_y_encender'):
        d.key('KEYCODE_SLEEP', pause=6); d.key('KEYCODE_WAKEUP', 'KEYCODE_MENU', pause=1.5); d.wait_playing(); good('al_encender', ratio=None)
    with d.step('senal_hd'):
        d.key('KEYCODE_MEDIA_NEXT', pause=2); d.key('KEYCODE_MEDIA_NEXT', pause=1); d.wait_playing(); good('hd', wait=10); which(); log('    datos hd', [x.get('text') for x in d.nodes(rid='techInfo')]); log('    procesador', [l.strip() for l in d.sh(f'top -b -n 1 | grep karachi').splitlines()][:2])
    with d.step('senal_con_cortes'):
        d.key('KEYCODE_MEDIA_NEXT', pause=1); d.wait_playing()
        for k in range(4): time.sleep(5); log('   ', look(d, f'cortes_{k}'))
        assert d.playing()[0] == 3, d.playing()
    with d.step('ventana_flotante'):
        d.key('KEYCODE_MEDIA_NEXT', pause=1); d.wait_playing(); time.sleep(5); d.key('KEYCODE_HOME', pause=5); d.shot('flotante'); log('    flotantes', d.sh('dumpsys activity activities | grep -c -i "mode=pinned"').strip())
        d.start(); time.sleep(3); home(d); d.tap(last(d, has='Señal antigua')); d.wait_playing(); good('de_la_ventana_a_entera', ratio=None); log('    memoria', memory()); d.leave_player(); time.sleep(2); log('    memoria al salir', memory())
    if real:
        with d.step('canales_de_verdad'):
            home(d); d.tap(rid='navLists'); d.tap(text='Canales gratis'); time.sleep(2); d.tap(has='Marruecos'); time.sleep(3); d.wait(rid='channelRoot', timeout=90); time.sleep(8); got = []
            for name in ('2M', 'Arryadia', '2M Monde', 'Al Maghribia'):
                e = next((x for x in d.nodes(rid='channelRoot') if any((y.get('text') or '') == name for y in x.iter('node'))), None)
                if e is None: got.append(f'{name}: no está'); continue
                d.adb('logcat', '-c'); d.tap(e); t = time.time(); s = (0, 0); error = []
                while time.time() < t + 45 and s[0] != 3 and not error: s = d.playing(); error = [x.get('text') for x in d.nodes(rid='errorText', root=d.dump(tries=1))]; time.sleep(0.5)
                got.append(f"{name}: {f'{time.time() - t:.0f}s' if s[0] == 3 else error or 'no arranca'}"); tag = re.sub(r'\W+', '_', name); time.sleep(9); d.shot('real_' + tag); which()
                if s[0] == 3:
                    if not d.nodes(rid='techInfo'): tech(tag, wait=25)
                    else: time.sleep(25); d.shot('datos_' + tag); log('    datos', [x.get('text') for x in d.nodes(rid='techInfo')])
                open(f'{OUT}/log_{tag}.txt', 'w').write('\n'.join(l for l in d.adb('logcat', '-d', timeout=60).splitlines() if re.search(r'ExoPlayer|MediaCodec|CCodec|Codec2|karachi|EGL|OMX|Playback', l))[:150000]); d.leave_player()
            log('   ', got)

def shake(d, events):
    with d.step('toques_al_azar'):
        d.start(); time.sleep(2); t = d.sh(f'monkey -p {PKG} --pct-syskeys 0 --pct-appswitch 4 --pct-anyevent 0 --throttle 90 -s 77 -v {events}', timeout=1500); open(f'{OUT}/{d.prefix}monkey.txt', 'w').write(t[-6000:])
        assert 'Monkey finished' in t, 'se ha parado: ' + ' '.join(re.findall(r'// (?:CRASH|NOT RESPONDING)[^\n]*|// (?:Short|Long) Msg[^\n]*', t))[:400]
        d.shot('tras_toques')

if __name__ == '__main__':
    kind, apk = sys.argv[1], sys.argv[2]; d = Dev(); prepare(d, apk)
    try:
        if os.environ.get('MODO') == 'imagen': picture(d, real=(kind == 'movil'))
        elif kind == 'tele': tv(d)
        elif kind == 'medio': extras(d)
        else: phone(d, full=(kind == 'movil'))
        if os.environ.get('MODO') != 'imagen': shake(d, int(os.environ.get('TOQUES', '2500')))
        if os.environ.get('MODO') != 'imagen' and kind == 'movil' and len(sys.argv) > 3: update(d, sys.argv[3])
    finally:
        open(f'{OUT}/crash.txt', 'w').write(d.adb('logcat', '-b', 'crash', '-d')[-60000:]); t = d.adb('logcat', '-d', timeout=120); pid = d.sh(f'pidof {PKG}').strip()
        open(f'{OUT}/logcat.txt', 'w').write('\n'.join(l for l in t.splitlines() if (pid and f' {pid} ' in l) or 'karachi' in l.lower() or 'AndroidRuntime' in l)[-250000:])
        open(f'{OUT}/resultado.txt', 'w').write('\n'.join(('MAL  ' if w else 'bien ') + n + ('  ' + w if w else '') for n, w in RESULTS) + '\n'); print(open(f'{OUT}/resultado.txt').read())
