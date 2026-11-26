"""Check chapter countdown using current local templates, without a web server."""
import mimetypes
import os
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from playwright.sync_api import sync_playwright
from trainer.models import Progress
from trainer.services import import_repertoire

user = User.objects.create_user('__review_countdown_' + uuid.uuid4().hex[:8])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'Review countdown', 'white',
        '[Chapter "One"]\n\n1. e4 e5 *\n\n[Chapter "One"]\n\n1. d4 d5 *')
    chapter = rep.chapters.get()
    url = f'/repertoire/{rep.pk}/chapter/{chapter.pk}/'
    cards = Progress.objects.filter(user=user)
    now = timezone.now()
    cards.update(reviews=1, review_level=1, last_reviewed_at=now, due=now+timedelta(hours=4))
    ready = client.get(url).content.decode()
    stamp = re.search(r'data-server-now="([^"]+)"',ready).group(1)
    deadline = (datetime.fromisoformat(stamp)+timedelta(seconds=2)).isoformat()
    expiring = re.sub(r'data-next-review="[^"]+"', f'data-next-review="{deadline}"', ready, count=1)
    first = cards.first()
    Progress.objects.filter(pk=first.pk).update(reviews=0)
    unlearned = client.get(url).content.decode()
    Progress.objects.filter(pk=first.pk).update(reviews=1, due=now-timedelta(seconds=1))
    due = client.get(url).content.decode()
    pages = {'/ready':ready,'/expiring':expiring,'/new':unlearned,'/due':due}
    static_root = (BASE/'trainer'/'static').resolve()
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe',headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000})
        # A wrong local clock must not change a server-based countdown.
        context.add_init_script('const clock=Date.now;Date.now=()=>clock()+864000000;')
        page=context.new_page();errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        def handle(route):
            path=unquote(urlparse(route.request.url).path)
            if path in pages: route.fulfill(body=pages[path],content_type='text/html; charset=utf-8')
            elif path.startswith('/static/'):
                asset=(static_root/path[len('/static/'):]).resolve()
                if asset.is_relative_to(static_root) and asset.is_file():
                    route.fulfill(body=asset.read_bytes(),content_type=mimetypes.guess_type(str(asset))[0] or 'application/octet-stream')
                else: route.fulfill(status=404,body='Not found')
            else: route.fulfill(status=404,body='Not found')
        page.route('**/*',handle)
        page.goto('http://movemind.test/ready',wait_until='networkidle')
        assert page.locator('#chapter-review-wait').is_visible()
        first_text=page.locator('#review-countdown').inner_text()
        assert '\u0447' in first_text
        page.wait_for_timeout(1100)
        assert page.locator('#review-countdown').inner_text()!=first_text
        page.set_viewport_size({'width':390,'height':844})
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.goto('http://movemind.test/expiring',wait_until='networkidle')
        page.wait_for_selector('#review-ready-link:not([hidden])',timeout=4000)
        assert '\u041f\u0440\u0438\u0448\u043b\u043e \u0432\u0440\u0435\u043c\u044f' in page.locator('#review-wait-title').inner_text()
        for path in ['/new','/due']:
            page.goto('http://movemind.test'+path,wait_until='networkidle')
            assert page.locator('#chapter-review-wait').count()==0
        assert not errors,errors
        print('Review countdown passed without a server: visible after all reviews, live seconds, server-clock timing, ready state at zero, hidden for new/overdue work and mobile layout.')
        context.close();browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
