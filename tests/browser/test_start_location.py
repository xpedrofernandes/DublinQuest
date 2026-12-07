"""One-shot planner geolocation: emulated fixes, real guest APIs and no live ORS.

The browser supplies mocked coordinates; this does not verify physical GPS accuracy.
"""
import base64
import os
from playwright.sync_api import sync_playwright
from ui import follow, planning, text_contrast

BASE = os.environ.get('DQ_TEST_URL', 'http://localhost:8001').rstrip('/')
CHROME = os.environ.get('DQ_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
TILE = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
COUNTS = """(() => {
    window.gpsCalls={one:0,watch:0};
    const one=navigator.geolocation.getCurrentPosition.bind(navigator.geolocation);
    const watch=navigator.geolocation.watchPosition.bind(navigator.geolocation);
    navigator.geolocation.getCurrentPosition=(...args)=>{gpsCalls.one++;return one(...args);};
    navigator.geolocation.watchPosition=(...args)=>{gpsCalls.watch++;return watch(...args);};
})();"""


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        for width, height in [(1366, 768), (390, 844)]:
            context = browser.new_context(viewport={'width': width, 'height': height}, permissions=['geolocation'], reduced_motion='reduce')
            context.add_init_script(COUNTS)
            context.route('https://tile.openstreetmap.org/**', lambda r:r.fulfill(content_type='image/png',body=TILE))
            page = context.new_page(); created = []; errors = []; posts = []
            page.on('pageerror', lambda e:errors.append(str(e)))
            page.on('request', lambda r:posts.append(r.url) if r.method=='POST' and r.url.endswith('/api/adventures/') else None)
            def idle():page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            try:
                page.goto(BASE); idle()
                feature = context.request.get(BASE+'/api/places/?search=Thomas%20Moore').json()['features'][0]
                lng, lat = feature['geometry']['coordinates']
                context.set_geolocation({'latitude':lat,'longitude':lng,'accuracy':7})
                assert page.evaluate('gpsCalls') == {'one':0,'watch':0}
                assert page.locator('#fit-map').is_hidden()
                assert 'Locate me or search' in page.locator('#map-start-help').text_content()
                page.locator('#locate-start').click()
                page.wait_for_function("document.querySelector('#start-label').textContent.includes('Current location')")
                start = page.locator('#start-label').inner_text()
                assert f'{lat:.5f}, {lng:.5f}' in start and '±7 m' in start
                assert page.locator('#planning-next').is_enabled()
                assert page.locator('#map .start-pin').count() == 1
                assert page.locator('#fit-map').inner_text() == 'Show start'
                assert 'Start selected' in page.locator('#map-start-help').text_content()
                assert page.evaluate('gpsCalls') == {'one':1,'watch':0}
                page.locator('#locate-start').hover()
                colors=page.locator('#locate-start').evaluate('(e)=>{const s=getComputedStyle(e);return[s.color,s.backgroundColor]}')
                assert text_contrast(colors)>=4.5,colors
                page.screenshot(path=f'/tmp/dq-start-locate-{width}.png')
                page.wait_for_timeout(350)
                if page.locator('#map').is_hidden(): page.locator('#mobile-map').click()
                marker=page.locator('#map .start-pin').bounding_box();bounds=page.locator('#map').bounding_box()
                assert abs(marker['x']+17-bounds['x']-bounds['width']/2)<6
                assert abs(marker['y']+17-bounds['y']-bounds['height']/2)<6
                planning(page,3)
                assert 'Your quest will be saved automatically. No account needed.' in page.locator('#planning-step-3').inner_text()
                assert 'Start selected' in page.locator('#map-start-help').text_content()
                assert 'Current location' in page.locator('#planning-summary').inner_text()
                planning(page,1); assert page.locator('#start-label').inner_text()==start
                assert not posts
                # Pending callbacks cannot overwrite a manually chosen start.
                page.evaluate("() => {window.pending=[];navigator.geolocation.getCurrentPosition=(success,error)=>pending.push({success,error});}")
                page.locator('#locate-start').click()
                assert page.locator('#locate-start').is_disabled()
                assert page.evaluate('pending.length')==1
                assert 'Waiting' in page.locator('#locate-status').inner_text()
                page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
                manual=page.locator('#start-label').inner_text()
                page.evaluate('([lat,lng])=>pending.shift().success({coords:{latitude:lat,longitude:lng,accuracy:7}})',[lat,lng])
                assert page.locator('#start-label').inner_text()==manual
                assert page.locator('#locate-start').is_enabled()
                # Map selection replaces any prior GPS/search/shortcut start.
                page.locator('#locate-start').click()
                page.locator('#choose-start-map').click()
                page.evaluate('pending.shift().success({coords:{latitude:0,longitude:0,accuracy:1}})')
                assert page.locator('#start-label').inner_text()==manual
                page.locator('#map').click(position={'x':120,'y':90})
                assert 'Map selection' in page.locator('#start-label').inner_text()
                assert 'Start selected' in page.locator('#map-start-help').text_content()
                page.locator('#place-search').fill('Thomas Moo')
                page.wait_for_selector('#search-results button')
                page.locator('#place-search').press('ArrowDown');page.locator('#place-search').press('Enter')
                assert 'Thomas Moore' in page.locator('#start-label').inner_text()
                # Restore an emulated GPS fix, then create through the normal form.
                page.locator('#locate-start').click()
                page.evaluate('([lat,lng])=>pending.shift().success({coords:{latitude:lat,longitude:lng,accuracy:7}})',[lat,lng])
                planning(page,3)
                page.locator('#adventure-title').fill(f'Located start {width}')
                with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                    page.locator('#generate').click();idle()
                quest=response.value.json();assert response.value.status==201,quest
                created.append(quest['id'])
                assert abs(quest['start']['coordinates'][0]-lng)<1e-5
                assert abs(quest['start']['coordinates'][1]-lat)<1e-5
                assert len(posts)==1 and page.evaluate('gpsCalls.watch')==0
                if page.locator('#adventure-section').is_hidden(): follow(page)
                page.locator('#edit-quest').click()
                assert f'{lat:.5f}, {lng:.5f}' in page.locator('#start-label').inner_text()
                page.locator('#locate-start').click()
                page.locator('#return-quest').click();idle()
                page.evaluate('pending.shift().success({coords:{latitude:0,longitude:0,accuracy:1}})')
                if page.locator('#adventure-section').is_hidden(): follow(page)
                page.locator('#back-to-planning').click()
                assert page.locator('#planning-next').is_disabled()
                assert page.locator('#fit-map').is_hidden()
                assert 'Locate me or search' in page.locator('#map-start-help').text_content()
                assert context.request.get(BASE+f"/api/adventures/{quest['id']}/").status==200
                page.locator('[data-activity="saved"]').click()
                saved_button = page.locator('#saved-list article button').first
                for state in ('normal', 'hover', 'focus', 'active'):
                    page.mouse.move(0, 0)
                    saved_button.evaluate('(e) => e.blur()')
                    if state == 'hover':
                        saved_button.hover()
                    elif state == 'focus':
                        saved_button.focus()
                    elif state == 'active':
                        saved_button.hover()
                        page.mouse.down()
                    try:
                        colors = saved_button.evaluate('(e) => {const s=getComputedStyle(e); return [s.color,s.backgroundColor]}')
                        assert text_contrast(colors) >= 4.5, (state, colors)
                    finally:
                        if state == 'active':
                            page.mouse.move(0, 0)
                            page.mouse.up()
                assert not errors,errors
            finally:
                token=context.request.get(BASE+'/api/session/').json()['csrfToken']
                for identifier in created:context.request.delete(BASE+f'/api/adventures/{identifier}/',headers={'X-CSRFToken':token})
                context.close()
        # Real browser denial, plus deterministic unavailable/timeout/invalid fixes.
        cases=[('denied',None,'permission denied'),
            ('unavailable',"navigator.geolocation.getCurrentPosition=(s,e)=>e({code:2})",'could not be obtained'),
            ('timeout',"navigator.geolocation.getCurrentPosition=(s,e)=>e({code:3})",'timed out'),
            ('invalid',"navigator.geolocation.getCurrentPosition=s=>s({coords:{latitude:91,longitude:0,accuracy:1}})",'could not be obtained'),
            ('unsupported',"Object.defineProperty(navigator,'geolocation',{value:undefined})",'Location is unavailable')]
        for name,script,message in cases:
            context=browser.new_context(viewport={'width':390,'height':844},permissions=[],reduced_motion='reduce')
            if script:context.add_init_script(script)
            context.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=TILE))
            page=context.new_page();page.goto(BASE)
            page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            page.locator('#locate-start').click()
            page.wait_for_function('(text)=>document.querySelector("#locate-status").textContent.includes(text)',arg=message)
            assert page.locator('#planning-next').is_disabled(),name
            assert page.locator('#locate-start').is_enabled(),name
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            assert page.locator('#planning-next').is_enabled(),name
            assert context.request.get(BASE+'/api/adventures/').json()['count']==0
            context.close()
        browser.close()
        print('PASS: desktop/mobile one-shot location, no tracking/early save, accuracy, stale callbacks, map/search overrides, retained start, creation, Edit/Back, real permission denial and unavailable/timeout/invalid/unsupported fallback')


if __name__=='__main__':main()
