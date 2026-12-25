"""El móvil le pasa sus listas a la tele con el código QR, con los dos emuladores encendidos a la vez."""
import json, os, subprocess, sys, time, urllib.request
from guion import Dev, LINK, OUT, PKG, RESULTS, allow, last, log, prepare

def run(*a): r = subprocess.run(a, capture_output=True); return (r.stdout + r.stderr).decode('utf-8', 'replace').strip()

apk = sys.argv[1]; phone = Dev('emulator-5554', 'movil_'); tv = Dev('emulator-5556', 'tele_')
os.environ['PANTALLA'] = '1080x2316@450'; prepare(phone, apk); os.environ['PANTALLA'] = ''; prepare(tv, apk)

def read_qr(name):
    """Lee el código de la propia foto de la pantalla, como haría la cámara, y deja la tele al alcance del móvil."""
    f = tv.shot(name); text = run('zbarimg', '-q', '--raw', f).splitlines(); log('   código', text); assert text and text[0].startswith('http://10.'), text
    address, key = text[0].split('/#'); port = address.rsplit(':', 1)[1]; log(run('adb', '-s', 'emulator-5556', 'forward', 'tcp:9000', 'tcp:' + port)); return key

try:
    with phone.step('preparar'):
        phone.start(); phone.wait(text='Añadir lista', timeout=60); phone.share(LINK); phone.tap(rid='btnConnect'); phone.wait(has='2M Monde', timeout=60); time.sleep(2)
        for name in ('Al Aoula', 'Medi 1 TV'): phone.hold(last(phone, has=name)); phone.tap(text='Añadir a favoritos'); time.sleep(1)
        phone.shot('favoritos')
    with tv.step('codigo'):
        tv.start('-c android.intent.category.LEANBACK_LAUNCHER'); time.sleep(7); tv.key('KEYCODE_DPAD_CENTER', pause=3); assert tv.top() == 'ReceiveActivity', tv.top(); key = read_qr('codigo')
    with tv.step('pagina_del_movil'):
        page = urllib.request.urlopen('http://localhost:9000/', timeout=15).read().decode(); assert '{{' not in page, 'textos sin poner'
        agent = 'Mozilla/5.0 (Linux; Android 15; SM-S918B) AppleWebKit/537.36 Chrome/140.0 Mobile Safari/537.36'
        log(run('google-chrome', '--headless=new', '--no-sandbox', '--hide-scrollbars', '--user-agent=' + agent, '--window-size=500,900', '--virtual-time-budget=4000', f'--screenshot={OUT}/tele_pagina.png', 'http://localhost:9000/#' + key)[-160:])
        bad = urllib.request.Request('http://localhost:9000/lista', data=json.dumps({'key': 'mala', 'link': LINK}).encode()); reply = json.load(urllib.request.urlopen(bad, timeout=15)); log('   con otra clave:', reply); assert not reply['ok']
        time.sleep(1); tv.shot('visitada')
    with phone.step('enviar'):
        phone.sh(f"am start -W -a android.intent.action.VIEW -c android.intent.category.BROWSABLE -d 'iptvkarachi://enviar?h=10.0.2.2&p=9000&k={key}' {PKG}"); phone.wait(text='Enviar'); phone.shot('confirmar'); phone.tap(text='Enviar'); phone.wait(has='ecibida', timeout=40); phone.shot('enviado')
    with tv.step('recibido'):
        tv.wait(has='Deportes', timeout=60); time.sleep(4); tv.shot('canales'); assert tv.nodes(has='Favoritos'), 'sin favoritos'; log('   foco', tv.focused()); n = [e.get('text') for e in tv.nodes(has='Favoritos')]; log('   ', n)
    with tv.step('lista_escrita'):
        tv.sh(f'pm clear {PKG}'); tv.start('-c android.intent.category.LEANBACK_LAUNCHER'); time.sleep(7); tv.key('KEYCODE_DPAD_CENTER', pause=3); key = read_qr('codigo_2')
        r = urllib.request.Request('http://localhost:9000/lista', data=json.dumps({'key': key, 'link': LINK, 'name': 'Mi casa'}).encode()); reply = json.load(urllib.request.urlopen(r, timeout=60)); log('   respuesta', reply); assert reply['ok'], reply
        tv.wait(has='Mi casa', timeout=40); time.sleep(3); tv.shot('lista_escrita')
finally:
    for d in (phone, tv): open(f'{OUT}/{d.prefix}crash.txt', 'w').write(d.adb('logcat', '-b', 'crash', '-d')[-60000:]); open(f'{OUT}/{d.prefix}logcat.txt', 'w').write('\n'.join(l for l in d.adb('logcat', '-d', timeout=120).splitlines() if 'karachi' in l.lower() or 'AndroidRuntime' in l)[-120000:])
    os.system(f'cat {OUT}/movil_crash.txt {OUT}/tele_crash.txt > {OUT}/crash.txt'); open(f'{OUT}/resultado.txt', 'w').write('\n'.join(('MAL  ' if w else 'bien ') + n + ('  ' + w if w else '') for n, w in RESULTS) + '\n'); print(open(f'{OUT}/resultado.txt').read())
