"""Exercise shared notation tools and forwarding a position into analysis."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.test import Client
from playwright.sync_api import sync_playwright
from trainer.models import Node

leaf = Node.objects.filter(children__isnull=True, depth__gte=3).order_by('id').first()
if not leaf:
    raise SystemExit('A repertoire with at least three moves is needed.')
client = Client()
client.force_login(leaf.chapter.repertoire.owner)
session = client.session.session_key
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440, 'height':1050})
        context.add_cookies([{'name':'sessionid', 'value':session, 'domain':'127.0.0.1', 'path':'/'}])
        context.add_init_script('''
            window.moveSoundCount=0;
            window.playedSoundSources=[];
            const nativePlay=HTMLMediaElement.prototype.play;
            HTMLMediaElement.prototype.play=function(...args){
                if(this.src.includes('/lichess-sounds/')){
                    window.moveSoundCount++;
                    this.addEventListener('playing',()=>window.playedSoundSources.push(this.src),{once:true});
                }
                return nativePlay.apply(this,args);
            };
        ''')
        page = context.new_page(); errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        url=f'http://127.0.0.1:8000/repertoire/{leaf.chapter.repertoire_id}/chapter/{leaf.chapter_id}/variation/{leaf.pk}/'
        page.goto(url, wait_until='networkidle')
        assert page.locator('.board-tools [data-tool]').count() == 6
        assert page.locator('[data-tool="bot"]').is_disabled()
        page.locator('[data-tool="settings"]').click()
        page.locator('[data-option="coordinates"]').uncheck()
        assert page.locator('#board .coordinates text').count() == 0
        page.locator('[data-option="coordinates"]').check()
        assert page.locator('#board .coordinates text').count() == 16
        page.locator('[data-tool="settings"]').click()
        page.keyboard.press('ArrowRight')
        page.wait_for_function('moveSoundCount > 0')
        page.wait_for_function('playedSoundSources.some(src=>src.endsWith("/Move.mp3"))')
        page.locator('[data-tool="sound"]').click()
        assert page.locator('[data-tool="sound"]').get_attribute('aria-pressed') == 'false'
        sound_count = page.evaluate('moveSoundCount')
        page.keyboard.press('ArrowRight'); page.wait_for_timeout(100)
        assert page.evaluate('moveSoundCount') == sound_count
        initial_width = page.locator('#board').bounding_box()['width']
        page.locator('[data-tool="zoom"]').click()
        assert page.locator('[data-option="scale"]').get_attribute('max') == '120'
        assert page.locator('[data-tool="zoom"] circle').count() == 0
        page.locator('[data-option="scale"]').evaluate('(el) => {el.value=80;el.dispatchEvent(new Event("input",{bubbles:true}));}')
        page.wait_for_timeout(250)
        assert abs(page.locator('#board').bounding_box()['width'] - initial_width*.8) <= 1
        # Drag across 100% while the notation column moves. The popup and
        # slider must keep their viewport coordinates throughout the gesture.
        popup = page.locator('[data-panel="zoom"]')
        assert popup.evaluate('(el) => el.matches(":popover-open")')
        popup_bounds = popup.bounding_box()
        slider = page.locator('[data-option="scale"]')
        slider_bounds = slider.bounding_box()
        slider_y = slider_bounds['y'] + slider_bounds['height']/2
        start_x = slider_bounds['x'] + 8 + (slider_bounds['width']-16)*.2
        end_x = slider_bounds['x'] + slider_bounds['width']-8
        sidebar_before = page.locator('.study-sidebar').bounding_box()['x']
        page.mouse.move(start_x, slider_y)
        page.mouse.down()
        for step in range(1, 31):
            page.mouse.move(start_x + (end_x-start_x)*step/30, slider_y)
            page.wait_for_timeout(20)
            bounds = popup.bounding_box()
            assert all(abs(bounds[key]-popup_bounds[key]) < .1 for key in ('x','y','width','height')), 'Zoom popup moved while dragging'
        page.mouse.up()
        assert slider.input_value() == '120', 'Dragging did not reach 120%'
        assert page.locator('.study-sidebar').bounding_box()['x'] > sidebar_before
        assert abs(page.locator('#board').bounding_box()['width'] - initial_width*1.2) <= 1
        board_right = page.locator('#board').bounding_box()
        sidebar = page.locator('.study-sidebar').bounding_box()
        assert board_right['x'] + board_right['width'] < sidebar['x'], 'Zoomed board overlaps notation'
        page.keyboard.press('Escape')
        assert popup.is_hidden()
        page.locator('[data-tool="zoom"]').click()
        assert popup.is_visible()
        page.locator('h1').click()
        assert popup.is_hidden()
        page.reload(wait_until='networkidle')
        assert page.locator('[data-tool="sound"]').get_attribute('aria-pressed') == 'false'
        assert abs(page.locator('#board').bounding_box()['width'] - initial_width*1.2) <= 1
        page.keyboard.press('ArrowRight')
        href = page.locator('[data-tool="analysis"]').get_attribute('href')
        from urllib.parse import urlparse, parse_qs
        expected = parse_qs(urlparse(href).query)['fen'][0]
        page.locator('[data-tool="analysis"]').click()
        page.wait_for_selector('#fen')
        page.wait_for_function('(fen) => document.querySelector("#fen").value === fen', arg=expected)
        assert page.locator('#fen').input_value() == expected
        assert page.locator('.board-tools [data-tool]').count() == 5
        page.set_viewport_size({'width':390, 'height':844})
        page.wait_for_timeout(250)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.locator('[data-tool="zoom"]').click()
        mobile_popup = page.locator('[data-panel="zoom"]').bounding_box()
        assert mobile_popup['x'] >= 0 and mobile_popup['x'] + mobile_popup['width'] <= 390
        assert mobile_popup['y'] >= 0 and mobile_popup['y'] + mobile_popup['height'] <= 844
        assert not errors, errors
        print('Board tools passed: stable floating zoom during real drag through 100-120%, dismissal, mobile placement, coordinates, sound, saved preferences, exact analysis FEN.')
        context.close(); browser.close()
finally:
    client.session.delete(session)
