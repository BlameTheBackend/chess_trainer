"""Manual browser smoke check against the locally running application."""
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
from trainer.models import Node

leaf = Node.objects.filter(children__isnull=True, parent__isnull=False).exclude(comment='').order_by('-depth').first()
if leaf is None:
    raise SystemExit('A repertoire with moves is required for this browser check.')
client = Client()
client.force_login(User.objects.get(pk=leaf.chapter.repertoire.owner_id))
session_key = client.session.session_key
try:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width': 1440, 'height': 1050})
        context.add_cookies([{'name': 'sessionid', 'value': session_key,
                             'domain': '127.0.0.1', 'path': '/'}])
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        url = f'http://127.0.0.1:8000/repertoire/{leaf.chapter.repertoire_id}/chapter/{leaf.chapter_id}/variation/{leaf.pk}/'
        page.goto(url, wait_until='networkidle')
        assert page.locator(f'a[href="/repertoire/{leaf.chapter.repertoire_id}/export/"]').count() == 0
        moves = page.locator('#moves button[data-node-id]')
        assert moves.count() == leaf.depth, (moves.count(), leaf.depth, errors)
        assert page.locator('.notation-comment').count() > 0
        assert not errors, errors
        def board_state():
            return page.locator('#board .pieces').inner_html()
        def current():
            return page.locator('#moves button[aria-current="step"]')
        start = board_state()
        page.keyboard.press('ArrowRight')
        page.wait_for_timeout(250)
        assert current().count() == 1
        assert current().get_attribute('data-node-id') == moves.first.get_attribute('data-node-id')
        assert page.locator('#board .last-move-from').count() == 1
        assert page.locator('#board .last-move-to').count() == 1
        assert board_state() != start, 'Pieces did not move after ArrowRight'
        page.keyboard.press('ArrowLeft')
        page.wait_for_timeout(250)
        assert board_state() == start, 'ArrowLeft did not restore the board'
        assert page.locator('#board .last-move-from').count() == 0
        assert page.locator('#board .last-move-to').count() == 0
        page.keyboard.press('ArrowUp')
        page.wait_for_timeout(250)
        assert current().get_attribute('data-node-id') == str(leaf.pk)
        assert page.locator('#next').is_disabled()
        assert page.locator('#last').is_disabled()
        page.locator('#next').hover()
        assert page.locator('#next').evaluate('(el) => getComputedStyle(el).cursor') == 'default'
        page.keyboard.press('ArrowDown')
        page.wait_for_timeout(250)
        assert board_state() == start
        assert page.locator('#prev').is_disabled()
        assert page.locator('#last').is_enabled()
        page.locator('#last').click()
        assert current().get_attribute('data-node-id') == str(leaf.pk)
        assert page.locator('#next').is_disabled()
        page.keyboard.press('ArrowDown')
        moves.nth(2).click()
        page.wait_for_timeout(250)
        assert current().get_attribute('data-node-id') == moves.nth(2).get_attribute('data-node-id')
        assert board_state() != start
        assert not errors, errors

        # Right-button drawing must update before release and never move pieces.
        def square_center(square):
            box = page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
            return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        pieces_before_annotations = board_state()
        circles = page.locator('#board .annotation-circle')
        arrows = page.locator('#board .annotation-arrow')
        page.mouse.move(*square_center('d4'))
        page.mouse.down(button='right')
        assert circles.count() == 1, 'Circle must appear on right-button down'
        assert arrows.count() == 0
        assert circles.first.evaluate('(el) => getComputedStyle(el).stroke') == 'rgb(36, 141, 67)'
        page.mouse.move(*square_center('d5'), steps=4)
        assert arrows.count() == 1 and circles.count() == 0
        assert arrows.first.get_attribute('data-arrow') == 'd4d5'
        page.mouse.move(*square_center('e5'), steps=4)
        assert arrows.first.get_attribute('data-arrow') == 'd4e5'
        page.mouse.move(*square_center('d4'), steps=4)
        assert circles.count() == 1 and arrows.count() == 0
        page.mouse.move(*square_center('d5'), steps=4)
        page.mouse.up(button='right')
        assert arrows.count() == 1 and arrows.first.get_attribute('data-arrow') == 'd4d5'
        assert arrows.first.locator('.arrow-line').evaluate('(el) => getComputedStyle(el).stroke') == 'rgb(36, 141, 67)'
        page.mouse.move(*square_center('f3'))
        page.mouse.down(button='right')
        page.mouse.up(button='right')
        assert circles.count() == 1 and arrows.count() == 1
        assert board_state() == pieces_before_annotations, 'Annotations must not move chess pieces'
        page.mouse.click(*square_center('a4'))
        assert circles.count() == 0 and arrows.count() == 0

        # Every way of selecting another move clears both committed shapes.
        navigation = [
            lambda: page.keyboard.press('ArrowLeft'),
            lambda: page.keyboard.press('ArrowRight'),
            lambda: page.keyboard.press('ArrowUp'),
            lambda: page.keyboard.press('ArrowDown'),
            lambda: page.locator('#prev').click(),
            lambda: page.locator('#next').click(),
            lambda: page.locator('#first').click(),
            lambda: moves.nth(4).click(),
        ]
        for navigate in navigation:
            moves.nth(2).click()
            page.mouse.move(*square_center('d4'))
            page.mouse.down(button='right')
            page.mouse.move(*square_center('d5'), steps=2)
            page.mouse.up(button='right')
            page.mouse.move(*square_center('f3'))
            page.mouse.down(button='right')
            page.mouse.up(button='right')
            assert circles.count() == 1 and arrows.count() == 1
            navigate()
            assert circles.count() == 0 and arrows.count() == 0, 'Navigation did not clear annotations'

        # Navigation during an unfinished drag must not recreate it on release.
        moves.nth(2).click()
        page.mouse.move(*square_center('d4'))
        page.mouse.down(button='right')
        page.mouse.move(*square_center('d5'), steps=2)
        assert arrows.count() == 1
        page.keyboard.press('ArrowRight')
        page.mouse.up(button='right')
        assert arrows.count() == 0 and circles.count() == 0

        # Circles and arrows remain attached to algebraic squares when flipped.
        page.locator('#flip').click()
        page.wait_for_timeout(250)
        page.mouse.move(*square_center('b2'))
        page.mouse.down(button='right')
        page.mouse.move(*square_center('b7'), steps=5)
        page.mouse.up(button='right')
        assert arrows.first.get_attribute('data-arrow') == 'b2b7'
        page.locator('#flip').click()
        page.wait_for_timeout(250)
        assert arrows.first.get_attribute('data-arrow') == 'b2b7'
        page.mouse.click(*square_center('a4'))

        # A release outside the board commits the last valid destination.
        page.mouse.move(*square_center('e2'))
        page.mouse.down(button='right')
        page.mouse.move(*square_center('e4'), steps=4)
        page.mouse.move(10, 100)
        page.mouse.up(button='right')
        assert arrows.first.get_attribute('data-arrow') == 'e2e4'
        page.mouse.click(*square_center('a4'))
        assert arrows.count() == 0 and circles.count() == 0
        assert not errors, errors
        page.screenshot(path=str(Path(__file__).resolve().parents[1] / 'study-preview.png'), full_page=True)
        # Use a separate temporary board with move input enabled. Drawing must
        # not block the left-button piece movement used by training sessions.
        training = context.new_page()
        training.on('pageerror', lambda error: errors.append(str(error)))
        training.goto('http://127.0.0.1:8000/accounts/login/', wait_until='networkidle')
        training.set_content('<link rel="stylesheet" href="/static/vendor/cm-chessboard/assets/chessboard.css">'
                             '<link rel="stylesheet" href="/static/trainer/board-annotations.css">'
                             '<div id="board" style="width:480px"></div>')
        training.evaluate('''async () => {
            const {makeBoard, INPUT_EVENT_TYPE} = await import('/static/trainer/board.js?v=6');
            window.testMoves = [];
            window.testBoard = makeBoard('white', 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1');
            testBoard.enableMoveInput(event => {
                if (event.type === INPUT_EVENT_TYPE.validateMoveInput) testMoves.push([event.squareFrom, event.squareTo]);
                return true;
            });
        }''')
        def training_center(square):
            box = training.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
            return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
        training.mouse.move(*training_center('e2'))
        training.mouse.down(button='right')
        training.mouse.move(*training_center('e4'), steps=4)
        training.mouse.up(button='right')
        assert training.locator('.annotation-arrow').count() == 1
        assert training.evaluate('testMoves.length') == 0
        training.mouse.click(*training_center('e2'))
        assert training.locator('.annotation-arrow').count() == 0
        training.mouse.click(*training_center('e4'))
        training.wait_for_function('testMoves.length === 1')
        assert training.evaluate('testMoves[0]') == ['e2', 'e4']
        assert not errors, errors
        training.close()
        print(f'Browser check passed: {moves.count()} moves, comments, navigation, pieces; green live circle/arrow, persistence, left-click clearing, flipped board, outside release.')
        context.close()
        browser.close()
finally:
    client.session.delete(session_key)
