"""Regression check: deeper PV updates must not move the page or lose focus."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth.models import User
from django.test import Client
from playwright.sync_api import sync_playwright

client = Client()
client.force_login(User.objects.first())
session = client.session.session_key
fake_worker = '''
window.Worker = class {
    constructor() { window.testEngine = this; }
    postMessage(command) {
        if (command === 'uci') setTimeout(() => this.onmessage({data: 'uciok'}), 0);
        if (command === 'isready') setTimeout(() => this.onmessage({data: 'readyok'}), 0);
        if (command === 'stop') setTimeout(() => this.onmessage({data: 'bestmove e2e4'}), 0);
    }
    terminate() {}
};
window.testPV = 'e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f1e1 b7b5 a4b3 d7d6 c2c3 e8g8 h2h3 c6b8 d2d4 b8d7'.split(' ');
window.sendTestInfo = (depth, count, rank) => testEngine.onmessage({data:
    `info depth ${depth} multipv ${rank} score cp ${depth * 3} pv ${testPV.slice(0, count).join(' ')}`});
'''
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        for width in [1440, 390]:
            context = browser.new_context(viewport={'width': width, 'height': 900})
            context.add_cookies([{'name': 'sessionid', 'value': session, 'domain': '127.0.0.1', 'path': '/'}])
            context.add_init_script(fake_worker)
            page = context.new_page()
            page.goto('http://127.0.0.1:8000/analysis/', wait_until='networkidle')
            page.wait_for_function('document.querySelector("#engine-status").textContent === "Анализируем позицию"')
            measure = '''() => ({
                notation: document.querySelector('.notation-panel').getBoundingClientRect().top + scrollY,
                height: document.querySelector('.engine-panel').offsetHeight,
                pageHeight: document.documentElement.scrollHeight,
                scroll: scrollY,
            })'''
            initial = page.evaluate(measure)
            readings = [initial]
            for depth, count in [(1, 1), (2, 5), (4, 20), (6, 2), (10, 18), (16, 3), (20, 20)]:
                for rank in [1, 2, 3]:
                    page.evaluate('([d, n, r]) => sendTestInfo(d, n, r)', [depth, count, rank])
                    page.wait_for_timeout(25)
                    readings.append(page.evaluate(measure))
            shifts = {key: max(r[key] for r in readings) - min(r[key] for r in readings)
                      for key in ['notation', 'height', 'pageHeight']}
            print('Viewport', width, 'layout changes:', shifts, flush=True)
            assert all(value <= 1 for value in shifts.values()), shifts

            button = page.locator('.engine-line[data-rank="1"] .engine-pv button').first
            button.focus()
            page.evaluate('window.focusedMove = document.activeElement')
            for depth in [17, 18, 19, 20]:
                page.evaluate('(d) => sendTestInfo(d, 20, 1)', depth)
                page.wait_for_timeout(25)
            assert page.evaluate('document.activeElement === window.focusedMove'), 'PV update lost keyboard focus'
            page.evaluate('window.scrollTo(0, Math.min(450, document.documentElement.scrollHeight - innerHeight))')
            scroll_before = page.evaluate('scrollY')
            for depth in [19, 20]:
                page.evaluate('(d) => sendTestInfo(d, 20, 2)', depth)
                page.wait_for_timeout(25)
            assert abs(page.evaluate('scrollY') - scroll_before) <= 1, 'PV update moved the viewport'
            page.locator('.engine-line[data-rank="1"] .engine-pv button').last.click()
            assert page.locator('#moves button').count() == 20, 'A later move in a long PV must remain usable'
            context.close()
        browser.close()
        print('Stable analysis layout, scrolling, focus and full PV access verified on desktop and mobile.')
finally:
    client.session.delete(session)
