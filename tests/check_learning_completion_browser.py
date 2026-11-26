"""Check stay/auto-next completion for information and individually started lines."""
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
from trainer.services import import_repertoire

user = User.objects.create_user('__completion_check_' + uuid.uuid4().hex[:10])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'Learning flow', 'white',
        '[Chapter "One"]\n[Lesson "Intro"]\n\n{Read first.} *\n\n'
        '[Chapter "One"]\n[Lesson "Alpha"]\n\n1. e4 e5 *\n\n'
        '[Chapter "One"]\n[Lesson "Notes"]\n\n{Read next.} *\n\n'
        '[Chapter "One"]\n[Lesson "Beta"]\n\n1. d4 d5 *\n\n'
        '[Chapter "Two"]\n[Lesson "Other chapter"]\n\n1. c4 e5 *')
    chapter = rep.chapters.get(title='One')
    intro, notes = list(chapter.nodes.filter(depth=0,children__isnull=True).order_by('id'))
    alpha, beta = chapter.nodes.get(parent__uci='e2e4'), chapter.nodes.get(parent__uci='d2d4')
    base=f'http://127.0.0.1:8000/repertoire/{rep.pk}/chapter/{chapter.pk}/variation/'
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1050})
        context.add_cookies([{'name':'sessionid','value':cookie,'domain':'127.0.0.1','path':'/'}])
        page=context.new_page();errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        auto=page.locator('[data-tool="auto-next"]')
        complete='document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")'
        def move(uci):
            def center(square):
                box=page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
                return box['x']+box['width']/2,box['y']+box['height']/2
            page.mouse.move(*center(uci[:2]));page.mouse.down()
            page.mouse.move(*center(uci[2:]),steps=5);page.mouse.up()
        page.goto(base+f'{intro.pk}/',wait_until='networkidle')
        assert auto.get_attribute('aria-pressed')=='false'
        page.locator('#information-form button').click()
        page.wait_for_function('document.querySelector("#information-form").dataset.completed === "true"')
        page.wait_for_timeout(900)
        assert page.url==base+f'{intro.pk}/'
        assert page.locator('#information-feedback').inner_text()
        auto.click()
        page.wait_for_url(base+f'{alpha.pk}/')
        page.wait_for_selector('#board .pieces use')
        assert auto.get_attribute('aria-pressed')=='true'
        page.locator('.training-actions button').click()
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        assert page.locator('#timer-track').get_attribute('aria-valuemax')=='30'
        assert page.locator('#complete').count()==0
        move('e2e4')
        page.wait_for_function(complete)
        assert page.locator('#board').is_visible()
        page.wait_for_url(base+f'{notes.pk}/')
        page.wait_for_selector('#information-form')
        assert auto.get_attribute('aria-pressed')=='true'
        page.locator('#information-form button').click()
        page.wait_for_function('document.querySelector("#information-form").dataset.completed === "true"')
        page.wait_for_url(base+f'{beta.pk}/')
        page.wait_for_selector('#board .pieces use')
        page.locator('.training-actions button').click()
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        auto.click()
        assert auto.get_attribute('aria-pressed')=='false'
        move('d2d4')
        page.wait_for_function(complete)
        final_url=page.url
        page.wait_for_timeout(1000)
        assert page.url==final_url and page.locator('#board').is_visible()
        assert page.locator('#continue').is_hidden()
        assert page.locator('#complete').count()==0
        page.reload(wait_until='networkidle')
        page.wait_for_function(complete)
        auto.click()
        page.wait_for_timeout(1000)
        assert page.url==final_url, 'Finishing a chapter must not advance into a different chapter'
        page.goto(base+f'{alpha.pk}/',wait_until='networkidle')
        assert '\u041f\u043e\u0432\u0442\u043e\u0440\u0438\u0442\u044c' in page.locator('.training-actions button').inner_text()
        assert not errors,errors
        print('Learning completion passed: no summary screen, 30-second timer, saved completion and same page by default, shared toggle on preview/training/info, brief confirmation before auto-next, single-line continuation, chapter boundary and reload.')
        context.close();browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
