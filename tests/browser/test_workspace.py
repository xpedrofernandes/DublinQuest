# Check map/journey usability and responsive progress controls without external provider traffic.
"""Focused workspace usability checks. Uses the same optional Playwright setup as
FRONTEND_TESTING.md; all routing and OSM tiles are mocked, never prefetched.
"""
import base64
import os
from playwright.sync_api import sync_playwright
from ui import planning, itinerary, follow, walking_ready

BASE = os.environ.get('DQ_TEST_URL', 'http://localhost:8000')
CHROME = os.environ.get('DQ_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        # Compare settled geometry, not an arbitrary frame of smooth scrolling.
        # The main browser suite still exercises the normal motion preference.
        context = browser.new_context(viewport={'width':1440, 'height':1050}, reduced_motion='reduce')
        tile = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
        context.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=tile))
        page = context.new_page()
        errors, calls, created = [], [], None
        page.on('pageerror',lambda e:errors.append(str(e)))
        def route(r):
            calls.append(r.request.url)
            quest = context.request.get(r.request.url.replace('walking-route/','')).json()
            r.fulfill(json={'status':'available','route':quest['path'],'way_points':list(range(len(quest['path']['coordinates']))),'distance_m':1608.1,'duration_s':1157.8,
                'notice':'Mock route estimate; entrances not verified.','warnings':[],'waypoints':[{'displacement_m':2.99}]})
        page.route('**/walking-route/',route)
        def idle(): page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
        try:
            page.goto(BASE); idle()
            # Each activity has one contextual panel. Navigation is keyboard
            # accessible and keeps the existing map DOM rather than recreating it.
            page.evaluate("window.testMapElement = document.querySelector('#map')")
            for activity,panel in [('saved','saved-section'),('discoveries','rewards-panel'),('spatial','spatial-tools')]:
                link = page.locator(f'[data-activity="{activity}"]')
                link.focus(); link.press('Enter')
                assert link.get_attribute('aria-current')=='page'
                assert page.locator(f'#{panel}').is_visible()
                assert page.locator(f'#{panel}').evaluate('(e)=>e===document.activeElement')
                assert page.locator('#builder').is_hidden()
                assert page.locator('#map').is_visible()
                assert page.evaluate("window.testMapElement===document.querySelector('#map')")
            assert page.locator('#nearby').is_disabled()
            page.locator('#tools-edit').click()
            planning(page, 1)
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                planning(page, 3)
                page.locator('#generate').click(); idle()
            created = response.value.json()['id']
            walking_ready(page)
            assert page.locator('#builder').is_hidden()
            for activity in ('saved','discoveries','spatial','explore'):
                page.locator(f'[data-activity="{activity}"]').click()
            assert len(calls)==1  # Activity switches do not request routing again.
            assert page.locator('#adventure-section').is_visible()
            page.wait_for_timeout(300)
            before = page.locator('#map').bounding_box()
            itinerary(page)
            page.locator('#stop-list input').last.check(); idle()
            after = page.locator('#map').bounding_box()
            assert abs(before['y']-after['y']) < 5, {'before':before,'after':after,'windowScroll':page.evaluate('scrollY'),'panel':page.locator('#adventure-section').bounding_box()}
            assert after['y'] >= 0 and after['y']+after['height'] <= 1050
            page.locator('#stop-list li').first.focus()
            page.locator('#stop-list li').first.press('Enter')
            assert page.locator('.focused-pin').count()==1
            assert page.locator('.leaflet-popup').is_visible()
            page.locator('.leaflet-popup-close-button').click()
            page.locator('#map-edit').click()
            planning(page, 2)
            page.locator('#radius').select_option('1000')
            page.once('dialog',lambda d:d.accept())
            planning(page, 3)
            page.locator('#apply-regenerate').click();idle()
            walking_ready(page)
            assert page.locator('#builder').is_hidden()
            assert len(calls)==2
            for width,height,label in [(1440,1050,'desktop'),(820,1180,'tablet'),(390,844,'mobile')]:
                page.set_viewport_size({'width':width,'height':height})
                page.wait_for_timeout(300)
                follow(page)
                assert page.evaluate('document.documentElement.scrollHeight<=innerHeight+1'),label
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),label
                if width > 700:
                    # Visually hidden status text must not escape the scrolling
                    # journey and create a large blank area below the workspace.
                    assert page.evaluate('document.documentElement.scrollHeight < innerHeight + 250'),label
                if page.locator('#map').is_hidden(): page.locator('#mobile-map').click()
                page.locator('#fit-map').click()
                page.wait_for_timeout(300)  # Leaflet's fitBounds animation.
                assert page.evaluate("""() => {
                    const map = document.querySelector('#map').getBoundingClientRect();
                    return [...document.querySelectorAll('#map .quest-pin')].every(marker => {
                        const box = marker.getBoundingClientRect();
                        return box.left >= map.left && box.right <= map.right
                            && box.top >= map.top && box.bottom <= map.bottom;
                    });
                }"""),label
                page.locator('#map-panel').scroll_into_view_if_needed()
                page.screenshot(path=f'/tmp/dq-workspace-{label}.png',full_page=True)
            page.locator('[data-activity="discoveries"]').click()
            assert page.locator('#map').is_hidden()
            assert page.locator('#rewards-panel').is_visible()
            page.locator('[data-activity="explore"]').click()
            assert page.locator('#map').is_hidden()
            follow(page)
            assert page.locator('#quest-content #next-discovery').is_visible()
            assert page.locator('#quest-guidance').count()==1
            assert page.locator('#journey-details').is_hidden()
            next_name = page.locator('#next-name').inner_text()
            map_box = page.locator('#map').bounding_box()
            page.locator('#mobile-map').click()
            assert page.locator('#map').bounding_box()['height'] >= 320
            follow(page)
            assert page.locator('#map').is_hidden()  # Next stop occupies the mobile workspace.
            quick_box = page.locator('#quick-visit').bounding_box()
            assert quick_box['height']>=44
            # Reachable in the viewport, above bottom navigation, with no page scroll.
            assert quick_box['y']+quick_box['height'] <= page.locator('#main-navigation').bounding_box()['y']
            assert page.evaluate('document.documentElement.scrollHeight<=innerHeight+1')
            page.locator('#quick-visit').click();idle()
            assert '1 of 5' in page.locator('#progress-label').inner_text()
            assert page.locator('#quick-visit').evaluate('(e)=>e===document.activeElement')
            assert page.locator('#next-name').inner_text()!=next_name
            page.locator('#quick-undo').click();idle()
            assert '0 of 5' in page.locator('#progress-label').inner_text()
            assert page.locator('#next-name').inner_text()==next_name
            itinerary(page)
            assert page.locator('#journey-details').evaluate('(e)=>e.open')
            page.locator('#stop-list input').first.check();idle()
            assert len(calls)==2
            page.locator('[data-activity="saved"]').click()
            page.locator('#saved-list button').click();idle()
            assert '1 of 5' in page.locator('#progress-label').inner_text()
            assert len(calls)==2
            assert not errors,errors
            print('PASS: desktop scroll keeps map visible; card keyboard focus; editor regeneration; mobile quick visit/undo/full journey; saved progress/cache; responsive widths.')
        finally:
            if created:
                token=context.request.get(BASE+'/api/session/').json()['csrfToken']
                assert context.request.delete(f'{BASE}/api/adventures/{created}/',headers={'X-CSRFToken':token}).status==204
            context.close();browser.close()


if __name__=='__main__':
    main()
