"""Exercise full-line repetition, automatic replies, timers and concealed pause."""
import os
import sys
import uuid
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from playwright.sync_api import sync_playwright
from trainer.models import Progress, TrainingSession
from trainer.services import import_repertoire

user = User.objects.create_user('__training_check_' + uuid.uuid4().hex[:10])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'Timer browser check', 'white', '1. e4 e5 2. Nf3 Nc6 3. Bb5 *\n\n1. d4 d5 *')
    session = TrainingSession.objects.create(user=user, repertoire=rep,
        queue=list(Progress.objects.filter(user=user).order_by('node_id').values_list('node_id', flat=True)))
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440, 'height':1050})
        context.add_cookies([{'name':'sessionid', 'value':cookie, 'domain':'127.0.0.1', 'path':'/'}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'http://127.0.0.1:8000/session/{session.pk}/', wait_until='networkidle')
        page.wait_for_selector('#board .pieces use')
        assert page.locator('#timer-panel').is_visible()
        assert page.locator('#timer-track').get_attribute('aria-valuemax') == '30'
        timer_bounds = page.locator('#timer-panel').bounding_box()
        board_bounds = page.locator('#training-board').bounding_box()
        assert abs(timer_bounds['width'] - board_bounds['width']) <= 1
        assert timer_bounds['y'] >= board_bounds['y'] + board_bounds['height']
        assert page.locator('.board-tools [data-tool]').count() == 6
        auto_next = page.locator('[data-tool="auto-next"]')
        assert page.locator('[data-tool="sound"] + [data-tool="auto-next"]').count() == 1
        assert auto_next.get_attribute('aria-pressed') == 'false'
        assert auto_next.locator('[data-auto-next-off]').is_visible()
        assert auto_next.locator('[data-auto-next-on]').is_hidden()
        assert page.locator('[data-tool="bot"]').is_disabled()
        def state():
            return page.evaluate('''async () => {
                const url=document.querySelector('#session-root').dataset.url;
                return await (await fetch(url,{cache:'no-store'})).json();
            }''')
        initial = state()['remaining_ms']
        page.wait_for_timeout(1100)
        assert state()['remaining_ms'] < initial - 900
        page.locator('#pause-timer').click()
        page.wait_for_selector('#pause-overlay:not([hidden])')
        page.wait_for_function('document.querySelectorAll("#board .pieces use").length === 0')
        paused = state()
        assert paused['paused']
        assert 'grayscale(1)' in page.locator('#board').evaluate('(el) => getComputedStyle(el).filter')
        assert page.locator('#resume-timer').is_visible()
        page.wait_for_timeout(1200)
        assert state()['remaining_ms'] == paused['remaining_ms']
        page.reload(wait_until='networkidle')
        page.wait_for_selector('#pause-overlay:not([hidden])')
        assert page.locator('#board .pieces use').count() == 0
        assert state()['remaining_ms'] == paused['remaining_ms']
        page.screenshot(path=str(Path(__file__).resolve().parents[1]/'training-pause-preview.png'), full_page=True)
        page.locator('#resume-timer').click()
        page.wait_for_function('document.querySelectorAll("#board .pieces use").length === 32')
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        assert not state()['paused']
        assert state()['remaining_ms'] <= paused['remaining_ms']

        def center(square):
            bounds = page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
            return bounds['x'] + bounds['width']/2, bounds['y'] + bounds['height']/2
        for index, move in enumerate(['d2d4', 'g1f3', 'c2c4']):
            page.mouse.move(*center(move[:2])); page.mouse.down()
            page.mouse.move(*center(move[2:]), steps=5); page.mouse.up()
            page.wait_for_function('document.querySelector("#board").dataset.wrongPreview === "true"')
            started = time.monotonic()
            assert page.locator(f'#board .pieces g[data-square="{move[2:]}"]').count() == 1
            page.wait_for_timeout(400)
            assert page.locator(f'#board .pieces g[data-square="{move[2:]}"]').count() == 1
            page.wait_for_function('!document.querySelector("#board").dataset.wrongPreview')
            assert time.monotonic() - started >= 0.9, 'Incorrect move did not remain visible for one second'
            page.wait_for_function('(selector) => !document.querySelector(selector).disabled',
                                   arg='#continue' if index == 2 else '#pause-timer')
            page.wait_for_function('(left) => document.querySelector("#attempts-left").textContent.includes(`: ${left} из`)', arg=2-index)
            if index < 2:
                assert page.locator('#feedback').inner_text() == 'Неверный ход, попробуйте еще раз.'
                assert page.locator('#answers').count() == 0
                assert 'answers' not in state()
                assert page.locator(f'#board .pieces g[data-square="{move[:2]}"]').count() == 1
                assert page.locator(f'#board .pieces g[data-square="{move[2:]}"]').count() == 0
        assert state()['reveal_reason'] == 'attempts'
        assert state()['played']['uci'] == 'e2e4'
        assert page.locator('#answers').count() == 0
        assert 'e4' in page.locator('#history').inner_text()
        assert page.locator('#history .training-move.is-current').count() == 1
        page.locator('#continue').click()
        page.wait_for_function('document.querySelector("#history").textContent.includes("e5")')
        next_task = state()
        assert next_task['attempts_left'] == 3
        assert next_task['remaining_ms'] > 29000
        assert next_task['cursor'] == 0 and next_task['line_index'] == 2
        assert next_task['failed'], 'Early error must remain part of whole-line result'
        # A shorter stored budget exercises the real browser expiration path.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: TrainingSession.objects.filter(pk=session.pk).update(
                time_remaining_ms=900, timer_started_at=timezone.now())).result()
        page.reload(wait_until='networkidle')
        page.wait_for_function('document.querySelector("#feedback").textContent.includes("Время вышло")', timeout=5000)
        assert state()['remaining_ms'] == 0
        assert state()['played']['uci'] == 'g1f3'
        assert page.locator('#answers').count() == 0
        assert 'Nf3' in page.locator('#history').inner_text()
        page.wait_for_function('Number(getComputedStyle(document.querySelector("#timer-fill")).transform.slice(7).split(",")[0]) < 0.001')
        page.locator('#continue').click()
        page.wait_for_function('document.querySelector("#history").textContent.includes("Nc6")')
        page.set_viewport_size({'width':390, 'height':844})
        page.locator('#pause-timer').click()
        page.wait_for_selector('#pause-overlay:not([hidden])')
        page.wait_for_function('document.querySelectorAll("#board .pieces use").length === 0')
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.locator('#resume-timer').click()
        page.wait_for_function('document.querySelectorAll("#board .pieces use").length === 32')
        page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        page.locator('#board').scroll_into_view_if_needed()
        page.mouse.move(*center('f1')); page.mouse.down()
        page.mouse.move(*center('b5'), steps=5); page.mouse.up()
        page.wait_for_function('document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")')
        completed = state()
        assert completed['variant_complete'] and completed['cursor'] == 0
        assert page.locator('#timer-panel').is_hidden()
        page.wait_for_timeout(1300)
        assert state()['node'] == completed['node']
        page.reload(wait_until='networkidle')
        page.wait_for_function('document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")')
        assert state()['node'] == completed['node']
        assert auto_next.get_attribute('aria-pressed') == 'false'
        page.locator('#continue').click()
        page.wait_for_function('document.querySelector("#task-title").textContent === "Ваш ход" && !document.querySelector("#pause-timer").disabled')
        assert state()['remaining_ms'] > 28500
        page.locator('#board').scroll_into_view_if_needed()
        page.mouse.move(*center('d2')); page.mouse.down()
        page.mouse.move(*center('d4'), steps=5); page.mouse.up()
        page.wait_for_function('document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")')
        final_url = page.url
        page.wait_for_timeout(1000)
        assert state()['variant_complete']
        assert page.url == final_url and page.locator('#board').is_visible()
        assert page.locator('#continue').is_hidden()
        assert page.locator('#complete').count() == 0
        assert page.locator('[data-rating]').count() == 0
        assert state()['next_due']

        # A clean line advances after each user move without a single button.
        with ThreadPoolExecutor(max_workers=1) as pool:
            def make_clean_session():
                clean_rep = import_repertoire(user, 'Clean browser check', 'white', '1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *')
                return TrainingSession.objects.create(user=user, repertoire=clean_rep,
                    queue=list(Progress.objects.filter(user=user, node__chapter__repertoire=clean_rep).values_list('node_id', flat=True)))
            clean_session = pool.submit(make_clean_session).result()
        page.set_viewport_size({'width':1440, 'height':1050})
        page.goto(f'http://127.0.0.1:8000/session/{clean_session.pk}/', wait_until='networkidle')
        page.wait_for_selector('#board .pieces use')
        auto_next.click()
        assert auto_next.get_attribute('aria-pressed') == 'true'
        assert auto_next.locator('[data-auto-next-on]').is_visible()
        assert auto_next.locator('[data-auto-next-off]').is_hidden()
        page.reload(wait_until='networkidle')
        page.wait_for_selector('#board .pieces use')
        assert auto_next.get_attribute('aria-pressed') == 'true'
        for move, reply, index in [('e2e4','e5',2), ('g1f3','c6',4), ('f1b5','a6',6)]:
            started = time.monotonic()
            page.mouse.move(*center(move[:2])); page.mouse.down()
            page.mouse.move(*center(move[2:]), steps=5); page.mouse.up()
            page.wait_for_selector(f'#board .pieces g[data-square="{reply}"]', state='attached', timeout=2000)
            assert time.monotonic()-started < 1.5, 'Opponent response is too slow'
            if index < 6:
                page.wait_for_function('!document.querySelector("#pause-timer").disabled')
                clean_state = state()
                assert clean_state['line_index'] == index and not clean_state['answered']
                assert clean_state['remaining_ms'] > 28500
                assert page.locator('#continue').is_hidden()
        page.wait_for_function('document.querySelector("#task-title").textContent.includes("Вариант изучен и повторён")')
        page.wait_for_timeout(1000)
        assert state()['variant_complete'] and not state()['failed']
        assert page.locator('#board').is_visible()
        assert page.locator('#complete').count() == 0
        assert not errors, errors
        print('Training browser passed: default stop on final position across reload, manual next variant with fresh timer, toggle order and changing icons, saved auto-advance, automatic replies, scheduling, errors, timeout, pause, mobile.')
        context.close(); browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
