"""Exercise the sequential planner through public controls against time_server.py.

Tiles and ORS are fixtures; quest creation and saved progress use real PostGIS.
"""
import base64
import os
from playwright.sync_api import sync_playwright
from ui import follow, planning

BASE = os.environ.get('DQ_TEST_URL', 'http://localhost:8001').rstrip('/')
CHROME = os.environ.get('DQ_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        for width, height in [(1366, 768), (820, 1180), (390, 844), (375, 667), (844, 390)]:
            context = browser.new_context(viewport={'width': width, 'height': height}, reduced_motion='reduce')
            tile = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
            context.route('https://tile.openstreetmap.org/**', lambda r: r.fulfill(content_type='image/png', body=tile))
            page = context.new_page(); errors = []; created = []; posts = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.on('request', lambda r: posts.append(r.url) if r.method == 'POST' and r.url.endswith('/api/adventures/') else None)
            def idle():
                page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            def check_step(number):
                assert page.locator('#planning-steps [aria-current=step]').inner_text().startswith(str(number))
                assert page.locator('#planning-steps .completed').count() == number - 1
                for i in range(1, 4):
                    assert page.locator(f'#planning-step-{i}').is_visible() == (number == i)
                for selector in ('#planning-next' if number < 3 else '#generate',):
                    assert page.locator(selector).evaluate('''e => {
                        const b=e.getBoundingClientRect();const top=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
                        return b.top>=0 && b.bottom<=innerHeight+1 && top && (e.contains(top)||top.contains(e));
                    }''')
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                assert page.evaluate('document.documentElement.scrollHeight <= innerHeight+1')
            try:
                page.goto(BASE); idle(); check_step(1)
                assert page.locator('#planning-next').is_disabled()
                assert page.locator('#generate').is_hidden()
                page.screenshot(path=f'/tmp/dq-retro-start-{width}.png')
                page.get_by_role('button', name='Trinity College Dublin', exact=True).click()
                page.locator('#planning-next').focus(); page.keyboard.press('Enter')
                check_step(2)
                assert page.locator('#discoveries-step-heading').evaluate('(e)=>e===document.activeElement')
                for checkbox in page.locator('[name=category]').all(): checkbox.uncheck()
                page.locator('#planning-next').click(); check_step(2)
                assert 'at least one category' in page.locator('#feedback').inner_text()
                page.locator('[name=category][value=heritage]').check()
                page.locator('#stop-count').fill('0')
                page.locator('#planning-next').click(); check_step(2)
                assert not posts
                page.locator('#stop-count').fill('3')
                assert page.locator('#planning-mode').evaluate('(e)=>getComputedStyle(e).backgroundImage') != 'none'
                page.locator('#planning-mode').focus()
                page.keyboard.press('t'); page.keyboard.press('Tab')
                assert page.locator('#planning-mode').input_value() == 'time'
                page.locator('#time-budget').select_option('30')
                page.screenshot(path=f'/tmp/dq-retro-discoveries-{width}.png')
                planning(page, 3); check_step(3)
                assert 'Trinity College Dublin' in page.locator('#planning-summary').inner_text()
                assert 'Heritage' in page.locator('#planning-summary').inner_text()
                assert '30 minutes' in page.locator('#planning-summary').inner_text()
                assert 'Up to 3' in page.locator('#planning-summary').inner_text()
                page.locator('#adventure-title').fill(f'Step planner {width}')
                planning(page, 1); check_step(1)
                assert 'Trinity College' in page.locator('#start-label').inner_text()
                page.locator('#clear-start').click()
                assert page.locator('#planning-next').is_disabled()
                page.get_by_role('button', name='Temple Bar', exact=True).click()
                planning(page, 2)
                assert page.locator('#planning-mode').input_value() == 'time'
                assert page.locator('#time-budget').input_value() == '30'
                assert page.locator('#stop-count').input_value() == '3'
                # Enter from a Step 2 field advances to review, never creates a quest.
                page.locator('#stop-count').press('Enter'); check_step(3)
                assert not posts
                assert page.locator('#adventure-title').input_value() == f'Step planner {width}'
                assert 'Temple Bar' in page.locator('#planning-summary').inner_text()
                # Native validation on a hidden field must reveal it before focus.
                page.locator('#stop-count').evaluate('(e)=>e.value=0')
                page.locator('#generate').click(); check_step(2)
                assert not posts
                page.locator('#stop-count').fill('3')
                page.locator('#planning-mode').select_option('distance')
                planning(page, 3); check_step(3)
                page.screenshot(path=f'/tmp/dq-retro-review-{width}.png')
                with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                    page.locator('#generate').click(); idle()
                quest = response.value.json(); assert response.value.status == 201, quest
                created.append(quest['id']); assert len(posts) == 1
                if page.locator('#adventure-section').is_hidden(): follow(page)
                page.locator('#edit-quest').click(); check_step(1)
                planning(page, 3)
                assert page.locator('#adventure-title').input_value() == quest['title']
                assert page.locator('#apply-regenerate').is_visible()
                page.locator('#return-quest').click(); idle()
                if page.locator('#adventure-section').is_hidden(): follow(page)
                page.locator('#back-to-planning').click(); check_step(1)
                assert page.locator('#planning-next').is_disabled()
                assert context.request.get(BASE+f"/api/adventures/{quest['id']}/").status == 200
                assert not errors, errors
            finally:
                token = context.request.get(BASE+'/api/session/').json()['csrfToken']
                for identifier in created:
                    context.request.delete(BASE+f'/api/adventures/{identifier}/', headers={'X-CSRFToken':token})
                context.close()
        browser.close()
        print('PASS: five planner viewports, keyboard/focus, summary, retained values, validation, no early POST, creation, Edit quest and Back to planning')


if __name__ == '__main__':
    main()
