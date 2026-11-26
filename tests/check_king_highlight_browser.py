"""Check king danger highlighting across shared board contexts."""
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

user = User.objects.create_user('__check_highlight_' + uuid.uuid4().hex[:10])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'King highlight', 'white',
        '[SetUp "1"]\n[FEN "k3r3/8/8/8/8/8/8/4K3 w - - 0 1"]\n\n1. Kf2 *')
    chapter = rep.chapters.get()
    leaf = chapter.nodes.get(uci='e1f2')
    session = TrainingSession.objects.create(user=user, repertoire=rep,
        queue=list(Progress.objects.filter(user=user).values_list('node_id', flat=True)))
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440,'height':1050})
        context.add_cookies([{'name':'sessionid','value':cookie,'domain':'127.0.0.1','path':'/'}])
        page = context.new_page()
        errors=[]
        page.on('pageerror', lambda error: errors.append(str(error)))
        def check(square=None):
            page.wait_for_function('(square)=>{const nodes=[...document.querySelectorAll("#board .king-in-check")];return square?nodes.length===1&&nodes[0].dataset.square===square:nodes.length===0}', arg=square)
            if square:
                assert page.locator('#board .king-in-check').evaluate('el=>getComputedStyle(el).fill') == 'rgb(223, 120, 104)'
        def move(uci):
            def center(square):
                rect=page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
                return rect['x']+rect['width']/2,rect['y']+rect['height']/2
            page.mouse.move(*center(uci[:2]));page.mouse.down()
            page.mouse.move(*center(uci[2:]),steps=5);page.mouse.up()
            page.wait_for_timeout(240)
        page.goto('http://127.0.0.1:8000/analysis/?fen=4k3/8/8/8/8/8/8/K2R4%20w%20-%20-%200%201',wait_until='networkidle')
        page.wait_for_function('document.querySelector("#fen").value.includes("K2R4")')
        page.locator('#engine-toggle').uncheck()
        page.locator('h1').click()
        check()
        move('d1e1');check('e8')
        move('e8f7');check()
        page.keyboard.press('ArrowLeft');check('e8')
        page.locator('#flip').click();check('e8')
        page.keyboard.press('ArrowLeft');check()
        page.locator('#fen').fill('k2r4/8/8/8/8/8/8/4K3 b - - 0 1')
        page.locator('#fen').press('Enter');page.wait_for_timeout(240)
        move('d8e8');check('e1')
        page.locator('#fen').fill('k7/1Q6/2K5/8/8/8/8/8 b - - 0 1')
        page.locator('#fen').press('Enter');check('a8')

        page.goto(f'http://127.0.0.1:8000/repertoire/{rep.pk}/chapter/{chapter.pk}/variation/{leaf.pk}/',wait_until='networkidle')
        check('e1')
        page.keyboard.press('ArrowRight');check()
        page.keyboard.press('ArrowLeft');check('e1')
        page.goto(f'http://127.0.0.1:8000/session/{session.pk}/',wait_until='networkidle')
        check('e1')
        page.locator('#pause-timer').click()
        page.wait_for_selector('#pause-overlay:not([hidden])');check()
        page.locator('#resume-timer').click()
        page.wait_for_function('!document.querySelector("#pause-timer").disabled');check('e1')
        move('e1f2');check()
        assert not errors, errors
        print('King highlight passed: white and black checks, escape, undo, board flip, initial mate, study navigation, training pause/resume and resolving check.')
        context.close();browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
