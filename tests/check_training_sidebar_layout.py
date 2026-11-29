"""Render current templates/assets in Chrome without starting a web server."""
import mimetypes
import os
import sys
import uuid
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth.models import User
from django.test import Client
from playwright.sync_api import sync_playwright
from trainer.models import Progress
from trainer.services import import_repertoire

user = User.objects.create_user('__sidebar_layout_' + uuid.uuid4().hex[:8])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'Layout check', 'white', '\n\n'.join(
        f'[Chapter "Pending chapter"]\n[Lesson "Lesson {i+1}"]\n\n1. e4 e5 *' for i in range(40)))
    leaf = Progress.objects.filter(user=user).first().node_id
    started = client.post(f'/repertoire/{rep.pk}/start/', {'variant':leaf})
    session_url = started.url
    html = client.get(session_url).content.decode()
    state = client.get(session_url+'state/').json()
    static_root = (BASE/'trainer'/'static').resolve()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',headless=True)
        context = browser.new_context(viewport={'width':1440,'height':1050})
        page = context.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        def route_request(route):
            path = unquote(urlparse(route.request.url).path)
            if path == session_url:
                route.fulfill(body=html,content_type='text/html; charset=utf-8')
            elif path == session_url+'state/':
                route.fulfill(json=state)
            elif path.startswith('/static/'):
                asset = (static_root/path[len('/static/'):]).resolve()
                if asset.is_relative_to(static_root) and asset.is_file():
                    route.fulfill(body=asset.read_bytes(),content_type=mimetypes.guess_type(str(asset))[0] or 'application/octet-stream')
                else: route.fulfill(status=404,body='Not found')
            else: route.fulfill(status=404,body='Not found')
        page.route('**/*',route_request)
        page.goto('http://movemind.test'+session_url,wait_until='networkidle')
        page.wait_for_selector("#board .pieces use")
        assert abs(page.locator('#board').bounding_box()['width']-549) < 1
        sidebar=page.locator('#variant-sidebar').bounding_box()
        header=page.locator('.topbar').bounding_box()
        assert sidebar['x'] == 0
        assert abs(sidebar['y']-(header['y']+header['height'])) < 1
        assert sidebar['width'] == 360
        assert page.locator('#variant-sidebar').evaluate('el=>getComputedStyle(el).borderRadius') == '0px'
        assert page.locator('main').bounding_box()['x'] >= sidebar['width']
        assert page.locator('#pending-list').evaluate('el=>el.scrollHeight>el.clientHeight')
        page.locator('#pending-list').evaluate('el=>el.scrollTop=200')
        assert page.evaluate('scrollY') == 0
        board=page.locator('#board').bounding_box()
        notation=page.locator('#session-root>.study-sidebar').bounding_box()
        assert notation['width'] == 360
        assert notation['x'] + notation['width'] == 1440
        assert abs(board['x']+board['width']/2-720) < 1
        assert board['x'] > sidebar['x']+sidebar['width']+24
        assert board['x']+board['width']+24 < notation['x']
        assert page.locator('.training-board-controls, #turn-label').count() == 0
        assert page.locator('.board-tools #flip[data-tool="flip"]').count() == 1
        assert page.locator('#flip svg').count() == 1
        page.locator('#flip').click()
        page.wait_for_function('!document.querySelector("#flip").disabled')
        page.locator('#pause-timer').evaluate('el=>el.disabled=true')
        assert page.locator('#pause-timer').evaluate('el=>getComputedStyle(el).cursor') == 'default'
        page.locator('#pause-timer').evaluate('el=>el.disabled=false')
        page.screenshot(path=str(BASE/'training-sidebar-layout-preview.png'),full_page=True)
        page.locator('[data-tool="zoom"]').click()
        page.locator('[data-option="scale"]').evaluate('el=>{el.value=120;el.dispatchEvent(new Event("input",{bubbles:true}))}')
        page.wait_for_timeout(200)
        assert abs(page.locator('#board').bounding_box()['width']-549*1.2) < 1
        enlarged=page.locator('#board').bounding_box()
        assert abs(enlarged['x']+enlarged['width']/2-720) < 1
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.keyboard.press('Escape')
        page.set_viewport_size({'width':390,'height':844})
        page.wait_for_timeout(250)
        assert page.locator('#variant-sidebar').evaluate('el=>el.inert')
        assert page.locator('#pending-toggle').is_visible()
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.locator('#pending-toggle').click()
        page.wait_for_timeout(250)
        assert abs(page.locator('#variant-sidebar').bounding_box()['x']) < 1
        assert not page.locator('#variant-sidebar').evaluate('el=>el.inert')
        assert page.locator('#pending-backdrop').is_visible()
        page.keyboard.press('Escape')
        assert page.locator('#variant-sidebar').evaluate('el=>el.inert')
        assert page.locator('#pending-toggle').get_attribute('aria-expanded') == 'false'
        assert not errors,errors
        print('Layout passed without a web server: 360px sidebars at both edges, centered board with breathing room, 549px base and 120% zoom, independent scrolling, mobile drawer and no overflow.')
        context.close();browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
