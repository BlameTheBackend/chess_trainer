"""Verify actual playback of separate local move/capture recordings."""
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth.models import User
from django.test import Client
from playwright.sync_api import sync_playwright
from trainer.models import Progress, TrainingSession
from trainer.services import import_repertoire

user = User.objects.create_user('__sounds_check_' + uuid.uuid4().hex[:10])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'En passant sound', 'white',
        '[SetUp "1"]\n[FEN "7k/8/8/3pP3/8/8/8/7K w - d6 0 1"]\n\n1. exd6 *')
    session = TrainingSession.objects.create(user=user, repertoire=rep,
        queue=list(Progress.objects.filter(user=user).values_list('node_id', flat=True)))
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440,'height':1050})
        context.add_cookies([{'name':'sessionid','value':cookie,'domain':'127.0.0.1','path':'/'}])
        context.add_init_script('''
            window.soundCalls=[];window.playingSounds=[];window.soundErrors=[];
            const nativePlay=HTMLMediaElement.prototype.play;
            HTMLMediaElement.prototype.play=function(...args){
                if(this.src.includes('/lichess-sounds/')){
                    window.soundCalls.push(this.src.split('/').pop());
                    this.addEventListener('playing',()=>window.playingSounds.push(this.src.split('/').pop()),{once:true});
                }
                const result=nativePlay.apply(this,args);
                result?.catch(error=>window.soundErrors.push(error.name));
                return result;
            };
        ''')
        page = context.new_page()
        errors=[]
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto('http://127.0.0.1:8000/analysis/', wait_until='networkidle')
        page.wait_for_function('document.querySelector("#fen").value.includes("rnbqkbnr")')
        page.locator('#engine-toggle').uncheck()
        def center(square):
            rect=page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
            return rect['x']+rect['width']/2, rect['y']+rect['height']/2
        def move(uci):
            page.mouse.move(*center(uci[:2])); page.mouse.down()
            page.mouse.move(*center(uci[2:]),steps=5); page.mouse.up()
            page.wait_for_timeout(260)
        for uci in ['e2e4','d7d5','e4d5']:
            move(uci)
        page.wait_for_function('playingSounds.includes("Capture.mp3")')
        assert page.evaluate('soundCalls') == ['Move.mp3','Move.mp3','Capture.mp3']
        assert 'Move.mp3' in page.evaluate('playingSounds')
        page.locator('[data-tool="sound"]').click()
        move('g8f6')
        assert page.evaluate('soundCalls') == ['Move.mp3','Move.mp3','Capture.mp3']
        page.locator('[data-tool="sound"]').click()
        page.wait_for_timeout(250)
        assert page.evaluate('soundCalls.at(-1)') == 'Move.mp3'

        page.goto(f'http://127.0.0.1:8000/session/{session.pk}/',wait_until='networkidle')
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        page.locator('#pause-timer').click()
        page.wait_for_selector('#pause-overlay:not([hidden])')
        page.locator('#resume-timer').click()
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        assert page.evaluate('soundCalls') == [], 'Pause/resume must be silent'
        move('e5d6')
        page.wait_for_function('document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")')
        page.wait_for_function('playingSounds.includes("Capture.mp3")')
        assert page.evaluate('soundCalls') == ['Capture.mp3'], 'Optimistic en passant should sound once'
        assert not errors, errors
        assert not page.evaluate('soundErrors'), page.evaluate('soundErrors')
        print('Sounds browser passed: actual local MP3 playback, distinct move/capture recordings, mute, silent pause/resume, exactly one capture sound for optimistic en passant.')
        context.close(); browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
