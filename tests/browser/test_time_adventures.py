"""Time-mode UI against real PostGIS/API and the explicit time_server.py ORS fixture."""
import base64
import os
from playwright.sync_api import sync_playwright
from ui import planning, edit, itinerary, follow, route_info

BASE=os.environ.get('DQ_TEST_URL','http://localhost:8001').rstrip('/')
CHROME=os.environ.get('DQ_CHROME','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def main():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=CHROME,headless=True)
        context=browser.new_context(viewport={'width':1366,'height':768},permissions=['geolocation'],reduced_motion='reduce')
        tile=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
        context.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=tile))
        page=context.new_page(); errors=[]; quests=[]; calls=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('request',lambda r:calls.append(r.url) if '/walking-route/' in r.url else None)
        def idle():page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
        try:
            page.goto(BASE); idle()
            planning(page, 1)
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            planning(page, 2)
            page.locator('#planning-mode').select_option('time')
            assert page.locator('#time-options').is_visible() and not page.locator('#radius-option').is_visible()
            planning(page, 2)
            page.locator('#planning-mode').select_option('distance')
            assert page.locator('#radius-option').is_visible()
            planning(page, 2)
            page.locator('#planning-mode').select_option('time')
            planning(page, 2)
            page.locator('#time-budget').select_option('45'); page.locator('#stop-count').fill('4')
            page.locator('[name=category][value=park]').uncheck()
            with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                planning(page, 3)
                page.locator('#generate').click();idle()
            quest=response.value.json();quests.append(quest['id'])
            assert response.value.status==201,quest
            assert quest['planning']['total_s']<=2700
            assert page.locator('#time-breakdown').is_visible()
            assert '45-minute budget' in page.locator('#time-breakdown').inner_text()
            assert 'min unused' in page.locator('#time-breakdown').inner_text()
            assert quest['planning']['unused_s']==2700-quest['planning']['total_s']
            assert quest['planning']['routing_attempts']<=3
            assert '600' not in page.locator('#time-breakdown').inner_text()
            route_info(page)
            assert page.locator('#isochrone-toggle').is_visible()
            page.locator('#isochrone-toggle').click()
            assert page.locator('#isochrone-toggle').get_attribute('aria-pressed')=='false'
            page.locator('#isochrone-toggle').click()
            page.locator('#route-details > summary').click()
            assert not calls,'Validated route must be reused, not requested twice'
            for width,height,label in [(1366,768,'desktop'),(390,844,'mobile')]:
                page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(200)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                assert page.evaluate('document.documentElement.scrollHeight<=innerHeight+1')
                page.locator('#fit-map').click();page.wait_for_timeout(200)
                assert page.locator('#map .quest-pin').count()==5
                page.screenshot(path=f'/tmp/dq-time-{label}.png')
            page.on('dialog',lambda dialog:dialog.accept())
            first=quest['stops'][0];lng,lat=first['place']['geometry']['coordinates']
            context.set_geolocation({'latitude':lat,'longitude':lng,'accuracy':5})
            follow(page);page.locator('#live-toggle').click()
            page.wait_for_function("!document.querySelector('#live-check-in').disabled")
            page.locator('#live-check-in').click();idle()
            assert '1 of 4' in page.locator('#progress-label').inner_text()
            assert not calls
            itinerary(page);page.locator('#stop-list input').first.uncheck();idle()
            page.locator('#stop-list input').nth(1).check();idle()
            assert '1 of 4' in page.locator('#progress-label').inner_text()
            page.locator('[data-activity=saved]').click()
            page.locator('#saved-list article').filter(has_text=quest['title']).get_by_role('button',name='Open adventure').first.click();idle()
            assert '1 of 4' in page.locator('#progress-label').inner_text()
            assert page.locator('#time-breakdown').is_visible() and not calls
            page.reload();idle()
            page.locator('[data-activity=saved]').click()
            page.locator('#saved-list article').filter(has_text=quest['title']).get_by_role('button',name='Open adventure').first.click();idle()
            assert not calls
            edit(page);assert page.locator('#planning-mode').input_value()=='time'
            planning(page, 2)
            page.locator('#planning-mode').select_option('distance')
            planning(page, 3)
            page.locator('#apply-regenerate').click();idle()
            assert page.locator('#time-breakdown').is_hidden() and page.locator('#isochrone-toggle').is_hidden()
            assert '0 of' in page.locator('#progress-label').inner_text()
            # Errors are explicit; no unverified time quest replaces the current one.
            edit(page);planning(page, 2);page.locator('#planning-mode').select_option('time')
            page.route('**/api/adventures/',lambda r:r.fulfill(status=503,json={'detail':'Time planning unavailable. Choose Explore by Distance.'}) if r.request.method=='POST' else r.continue_())
            planning(page, 3)
            page.locator('#generate').click();idle()
            assert 'Time planning unavailable' in page.locator('#feedback').inner_text()
            assert page.locator('#builder').is_visible()
            assert not errors,errors
            print('PASS: time/distance modes, full estimate, overlay, responsive map, GPS, progress, saved route reuse, regeneration and provider-error UI')
        finally:
            token=context.request.get(BASE+'/api/session/').json()['csrfToken']
            for identifier in quests:context.request.delete(BASE+f'/api/adventures/{identifier}/',headers={'X-CSRFToken':token})
            context.close();browser.close()


if __name__=='__main__':main()
