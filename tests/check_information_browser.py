"""Check first-study labels, information completion and comment spacing."""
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

user = User.objects.create_user('__information_check_' + uuid.uuid4().hex[:10])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'Information check', 'white',
        '[Chapter "Chapter"]\n[Lesson "Introduction"]\n\n{Read the introduction.} *\n\n'
        '[Chapter "Chapter"]\n[Lesson "First moves"]\n\n1. e4 {Control the center.} e5 *')
    chapter = rep.chapters.get()
    info = chapter.nodes.get(depth=0, children__isnull=True)
    leaf = chapter.nodes.get(uci='e7e5')
    base = f'http://127.0.0.1:8000/repertoire/{rep.pk}/chapter/{chapter.pk}/'
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440, 'height':1050})
        context.add_cookies([{'name':'sessionid', 'value':cookie, 'domain':'127.0.0.1', 'path':'/'}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base+f'variation/{info.pk}/', wait_until='networkidle')
        assert page.locator('.training-actions button').inner_text().startswith('\u041f\u0440\u043e\u0434\u043e\u043b\u0436\u0438\u0442\u044c')
        def assert_comment_spacing(selector):
            assert page.locator(selector).first.evaluate('el => {const s=getComputedStyle(el);return s.borderLeftWidth === "0px" && s.paddingLeft === "0px"}')
        assert_comment_spacing('.notation-comment')
        page.locator('.training-actions button').click()
        page.wait_for_function('document.querySelector("#information-form").dataset.completed === "true"')
        assert page.url == base+f'variation/{info.pk}/'
        page.locator('.training-actions button').click()
        page.wait_for_url(base+f'variation/{leaf.pk}/')
        assert page.locator('.training-actions button').inner_text().startswith('\u0418\u0437\u0443\u0447\u0438\u0442\u044c \u0432\u0430\u0440\u0438\u0430\u043d\u0442')
        page.wait_for_selector('#board .pieces use')
        assert_comment_spacing('.notation-comment')
        page.locator('.training-actions button').click()
        page.wait_for_selector('#board .pieces use')
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        def center(square):
            bounds = page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
            return bounds['x']+bounds['width']/2, bounds['y']+bounds['height']/2
        page.mouse.move(*center('e2')); page.mouse.down()
        page.mouse.move(*center('e4'), steps=5); page.mouse.up()
        page.wait_for_function('document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")')
        assert_comment_spacing('.training-comment')
        page.goto(base+f'variation/{leaf.pk}/', wait_until='networkidle')
        assert page.locator('.training-actions button').inner_text().startswith('\u041f\u043e\u0432\u0442\u043e\u0440\u0438\u0442\u044c \u0432\u0430\u0440\u0438\u0430\u043d\u0442')
        page.goto(base, wait_until='networkidle')
        intro_card = page.locator(f'.variation-card[href$="/variation/{info.pk}/"]')
        assert intro_card.locator('[role="progressbar"]').get_attribute('aria-valuenow') == '100'
        assert '\u0418\u0437\u0443\u0447\u0435\u043d\u043e' in intro_card.inner_text()
        assert not errors, errors
        print('Information browser passed: Continue marks read and opens next lesson, first-study label changes after full completion, information card shows 100%, comments have no left border or padding in study and repetition.')
        context.close(); browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
