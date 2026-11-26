"""Exercise the real local Stockfish WASM and analysis UI in Chrome."""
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

user = User.objects.first()
if not user:
    raise SystemExit('A local user is required for this manual browser check.')
client = Client()
client.force_login(user)
session = client.session.session_key
try:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1050})
        context.add_cookies([{'name': 'sessionid', 'value': session, 'domain': '127.0.0.1', 'path': '/'}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto('http://127.0.0.1:8000/analysis/', wait_until='networkidle')
        assert page.locator('nav a[href="/analysis/"]').count() == 1
        assert page.locator('#engine-toggle').is_checked()
        assert page.locator('#engine-arrows').is_checked()
        page.wait_for_selector('#board .pieces use')
        def center(square):
            box = page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
            return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        def move(origin, destination):
            page.mouse.move(*center(origin)); page.mouse.down()
            page.mouse.move(*center(destination), steps=6); page.mouse.up()
            page.wait_for_timeout(150)
        assert page.locator('#board .border-type-frame').count() == 1
        bottom_square = page.locator('#board .board .square[data-square="a1"]').bounding_box()
        file_labels = page.locator('#board .coordinates .file')
        assert file_labels.count() == 8
        for label in file_labels.all():
            bounds = label.bounding_box()
            assert bounds['y'] >= bottom_square['y'] + bottom_square['height'] - 1, 'File coordinates overlap the playing squares'
        unchanged_fen = page.locator('#fen').input_value()
        e2 = page.locator('#board .board .square[data-square="e2"]')
        normal_e2_color = e2.evaluate('(el) => getComputedStyle(el).fill')
        page.mouse.move(*center('e2'))
        page.mouse.down()
        assert page.locator('#board .selected-square').get_attribute('data-square') == 'e2'
        assert e2.evaluate('(el) => getComputedStyle(el).fill') != normal_e2_color
        hints = page.locator('#board .legal-move-dot')
        assert hints.count() == 2
        assert sorted(hints.evaluate_all('(els) => els.map(el => el.parentElement.getAttribute("data-square"))')) == ['e3', 'e4']
        assert float(hints.first.evaluate('(el) => getComputedStyle(el).opacity')) <= 0.2
        page.mouse.move(*center('e5'), steps=6)
        page.mouse.up()
        page.wait_for_timeout(150)
        assert page.locator('#fen').input_value() == unchanged_fen
        assert page.locator('#moves button').count() == 0
        assert not page.locator('#analysis-message').inner_text()
        assert hints.count() == 0
        assert page.locator('#board .selected-square').count() == 0
        assert page.locator('#board .last-move-from').count() == 0
        assert e2.evaluate('(el) => getComputedStyle(el).fill') == normal_e2_color
        move('e2', 'e4')
        assert page.locator('#moves button').count() == 1, (errors, page.locator('#analysis-message').inner_text())
        assert page.locator('#board .last-move-from').get_attribute('data-square') == 'e2'
        assert page.locator('#board .last-move-to').get_attribute('data-square') == 'e4'
        assert page.locator('#board .selected-square').count() == 0
        move('e7', 'e5')
        assert page.locator('#moves button').count() == 2
        assert page.locator('#board .last-move-from').get_attribute('data-square') == 'e7'
        assert page.locator('#board .last-move-to').get_attribute('data-square') == 'e5'
        assert e2.evaluate('(el) => getComputedStyle(el).fill') == normal_e2_color
        page.keyboard.press('ArrowLeft')
        assert page.locator('#board .last-move-from').get_attribute('data-square') == 'e2'
        assert page.locator('#board .last-move-to').get_attribute('data-square') == 'e4'
        move('c7', 'c5')
        assert page.locator('#board .last-move-from').get_attribute('data-square') == 'c7'
        assert page.locator('#board .last-move-to').get_attribute('data-square') == 'c5'
        assert page.locator('#moves button').count() == 3
        assert '(' in page.locator('#moves').inner_text()
        try:
            page.wait_for_function('document.querySelectorAll(".engine-line:not([hidden])").length === 3', timeout=120000)
        except Exception:
            print('Engine status:', page.locator('#engine-status').inner_text(), 'Errors:', errors)
            raise
        initial_depth = int(page.locator('.engine-line:not([hidden])').first.get_attribute('data-depth'))
        if initial_depth < 20:
            page.wait_for_function('(depth) => Number(document.querySelector(".engine-line:not([hidden])").dataset.depth) > depth',
                                   arg=initial_depth, timeout=45000)
        assert int(page.locator('.engine-line:not([hidden])').first.get_attribute('data-depth')) <= 20
        assert page.locator('.engine-pv button').count() > 3
        page.wait_for_function('document.querySelectorAll(".engine-arrow").length === 3')
        arrows = page.locator('.engine-arrow')
        widths = [float(page.locator(f'.engine-arrow[data-rank="{rank}"] line').get_attribute('stroke-width')) for rank in range(1, 4)]
        opacities = [float(page.locator(f'.engine-arrow[data-rank="{rank}"]').get_attribute('opacity')) for rank in range(1, 4)]
        assert widths[0] > widths[1] > widths[2]
        assert opacities[0] > opacities[1] > opacities[2]
        page.mouse.move(*center('a4')); page.mouse.down(button='right'); page.mouse.up(button='right')
        assert page.locator('.annotation-circle').count() == 1
        page.locator('#engine-arrows').uncheck()
        assert arrows.count() == 0
        assert page.locator('.engine-line:not([hidden])').count() == 3
        assert page.locator('.annotation-circle').count() == 1
        page.locator('#engine-arrows').check()
        assert arrows.count() == 3
        page.locator('#flip').click()
        page.wait_for_timeout(250)
        assert arrows.count() == 3
        page.locator('#flip').click()
        page.wait_for_timeout(250)
        page.screenshot(path=str(Path(__file__).resolve().parents[1] / 'analysis-preview.png'), full_page=True)
        page.locator('#engine-lines').select_option('5')
        page.wait_for_function('document.querySelectorAll(".engine-line:not([hidden])").length === 5', timeout=30000)
        assert arrows.count() == 5
        page.locator('#engine-lines').select_option('1')
        page.wait_for_function('document.querySelectorAll(".engine-line:not([hidden])").length === 1', timeout=30000)
        assert arrows.count() == 1
        fen_before = page.locator('#fen').input_value()
        page.locator('.engine-pv button').first.click()
        page.wait_for_function('(fen) => document.querySelector("#fen").value !== fen', arg=fen_before)
        # A small endgame reaches the actual engine's depth ceiling quickly.
        page.locator('#fen').fill('8/8/8/8/8/6k1/P7/6K1 w - - 0 1')
        page.locator('#fen-form button').click()
        page.wait_for_function('document.querySelector("#engine-status").textContent === "Расчёт завершён"', timeout=45000)
        assert page.locator('.engine-line:not([hidden])').first.get_attribute('data-depth') == '20'
        assert page.locator('#engine-toggle').is_checked()
        page.locator('#engine-toggle').focus()
        page.keyboard.press('Space')
        assert not page.locator('#engine-toggle').is_checked()
        assert page.locator('.engine-line:not([hidden])').count() == 0
        assert arrows.count() == 0
        page.locator('#fen').fill('7k/P7/8/8/8/8/8/7K w - - 0 1')
        page.locator('#fen-form button').click()
        move('a7', 'a8')
        assert page.locator('#promotion').is_visible()
        page.locator('[data-piece="n"]').click()
        assert '=N' in page.locator('#moves').inner_text()
        preserved = page.locator('#fen').input_value()
        page.locator('#fen').fill('invalid')
        page.locator('#fen-form button').click()
        assert page.locator('#analysis-message').evaluate('(el) => el.classList.contains("error")')
        page.locator('#fen').fill('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1')
        page.locator('#fen-form button').click()
        assert page.locator('#moves button').count() == 0
        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_timeout(300)
        assert page.locator('nav a[href="/analysis/"]').is_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), 'Mobile horizontal overflow'
        assert not errors, errors
        print('Analysis browser check passed: auto-start, real depth-20 ceiling, ranked arrows and independent toggle, 1/3/5 PVs, manual drawings preserved, board flip, notation, moves, FEN, mobile.')
        context.close(); browser.close()
finally:
    client.session.delete(session)
