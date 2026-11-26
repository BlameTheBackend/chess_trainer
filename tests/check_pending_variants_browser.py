"""Exercise chapter/course scopes and actual completion-removal animation."""
import os
import sys
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
import django
django.setup()
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from playwright.sync_api import sync_playwright
from trainer.models import Progress
from trainer.services import import_repertoire

user = User.objects.create_user('__pending_check_' + uuid.uuid4().hex[:10])
client = Client()
client.force_login(user)
cookie = client.session.session_key
try:
    rep = import_repertoire(user, 'Pending course', 'white',
        '[Chapter "One"]\n[Lesson "Alpha"]\n\n1. e4 e5 *\n\n'
        '[Chapter "One"]\n[Lesson "Beta"]\n\n1. d4 d5 *\n\n'
        '[Chapter "One"]\n[Lesson "Scheduled"]\n\n1. c4 e5 *\n\n'
        '[Chapter "Two"]\n[Lesson "Gamma"]\n\n1. Nf3 d5 *\n\n'
        '[Chapter "Two"]\n[Lesson "Delta"]\n\n1. g3 d5 *')
    first, second = list(rep.chapters.all())
    alpha = first.nodes.get(parent__uci='e2e4')
    beta = first.nodes.get(parent__uci='d2d4')
    scheduled = first.nodes.get(parent__uci='c2c4')
    Progress.objects.filter(node=scheduled).update(reviews=1, due=timezone.now()+timedelta(days=1))
    response = client.post(f'/repertoire/{rep.pk}/start/', {'variant':alpha.pk})
    single_url = 'http://127.0.0.1:8000'+response.url
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=r'C:\Program Files\Google\Chrome\Application\chrome.exe', headless=True)
        context = browser.new_context(viewport={'width':1440,'height':1050})
        context.add_cookies([{'name':'sessionid','value':cookie,'domain':'127.0.0.1','path':'/'}])
        page = context.new_page()
        errors=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        def ready():
            page.wait_for_selector('#board .pieces use')
            page.wait_for_function('!document.querySelector("#pause-timer").disabled')
        def move(uci):
            def center(square):
                rect=page.locator(f'#board .board .square[data-square="{square}"]').bounding_box()
                return rect['x']+rect['width']/2,rect['y']+rect['height']/2
            page.mouse.move(*center(uci[:2]));page.mouse.down()
            page.mouse.move(*center(uci[2:]),steps=5);page.mouse.up()
        page.goto(single_url,wait_until='networkidle');ready()
        assert page.locator('.pending-chapter').count() == 1
        assert page.locator('.pending-variant').count() == 2
        assert page.locator('#pending-title').inner_text() == 'One'
        active = page.locator(f'.pending-variant[data-variant-id="{alpha.pk}"]')
        assert active.locator('[aria-current="step"]').count() == 1
        original = active.bounding_box()
        board_before = page.locator('#board').bounding_box()
        move('e2e4')
        page.wait_for_selector(f'.pending-variant[data-variant-id="{alpha.pk}"].is-leaving')
        page.wait_for_timeout(100)
        assert active.is_visible(), 'The row should collapse gradually, not be removed immediately'
        assert active.bounding_box()['height'] < original['height']
        assert float(active.evaluate('el=>getComputedStyle(el).opacity')) < 1
        active.wait_for(state='detached')
        assert page.locator('.pending-variant').count() == 1
        assert page.locator(f'.pending-variant[data-variant-id="{beta.pk}"]').is_visible()
        board_after = page.locator('#board').bounding_box()
        assert all(abs(board_before[key]-board_after[key]) <= 1 for key in ('x','y','width','height'))
        page.reload(wait_until='networkidle')
        page.wait_for_selector('.pending-variant')
        assert page.locator('.pending-variant').count() == 1
        assert page.locator('#pending-title').inner_text() == 'One'

        # Starting from the course includes both chapters, without already
        # completed Alpha or Scheduled. Start with a real CSRF-protected POST.
        course_url = page.evaluate('''async rep => {
            const token=document.querySelector('[name=csrfmiddlewaretoken]').value;
            const response=await fetch(`/repertoire/${rep}/start/`,{method:'POST',
                headers:{'X-CSRFToken':token},body:new URLSearchParams({mode:'review'})});
            return response.url;
        }''', rep.pk)
        page.goto(course_url,wait_until='networkidle');ready()
        assert page.locator('.pending-chapter').count() == 2
        assert page.locator('.pending-variant').count() == 3
        assert page.locator('#pending-title').inner_text() == 'Pending course'
        assert page.locator('.pending-chapter h3').all_text_contents() == ['One','Two']
        page.locator('[data-tool="auto-next"]').click()
        move('d2d4')
        page.wait_for_selector(f'.pending-variant[data-variant-id="{beta.pk}"]', state='detached')
        page.wait_for_function('document.querySelector("#chapter-name").textContent === "Two"')
        ready()
        assert page.locator('.pending-variant').count() == 2
        assert page.locator('.pending-chapter').count() == 1
        assert page.locator('.pending-variant-link[aria-current="step"]').count() == 1
        page.locator('#pause-timer').click()
        page.wait_for_selector('#pause-overlay:not([hidden])')
        page.locator('[data-tool="zoom"]').click()
        page.locator('[data-option="scale"]').evaluate('el=>{el.value=120;el.dispatchEvent(new Event("input",{bubbles:true}))}')
        page.wait_for_timeout(200)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.keyboard.press('Escape')
        page.set_viewport_size({'width':390,'height':844})
        page.wait_for_timeout(200)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.locator('#pending-toggle').click()
        page.wait_for_timeout(250)
        assert page.locator('#variant-sidebar').is_visible()
        assert abs(page.locator('#variant-sidebar').bounding_box()['x']) < 1
        assert not errors, errors
        print('Pending sidebar browser passed: whole chapter for a single variation, whole course grouped by chapters, due filtering, current marker, visible collapse animation, stable board, reload, auto-next, 120% scale and mobile.')
        context.close();browser.close()
finally:
    client.session.delete(cookie)
    user.delete()
