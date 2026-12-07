"""Verify viewport navigation and reachable actions using the real local API.

External tiles and walking geometry are mocked. Use a disposable populated test
DB; no simulated controls are added to the application.
"""
import base64
import os
from playwright.sync_api import sync_playwright
from ui import planning, itinerary, follow, walking_ready

BASE = os.environ.get('DQ_TEST_URL', 'http://localhost:8000').rstrip('/')
CHROME = os.environ.get('DQ_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(viewport={'width':1440,'height':900}, reduced_motion='reduce')
        tile = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
        context.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=tile))
        page = context.new_page(); errors, calls, quest = [], [], None
        page.on('pageerror',lambda e:errors.append(str(e)))
        def routing(r):
            calls.append(r.request.url)
            data = context.request.get(r.request.url.replace('walking-route/','')).json()
            r.fulfill(json={'status':'available','route':data['path'],'way_points':list(range(len(data['path']['coordinates']))),
                'distance_m':1600,'duration_s':1200,'warnings':[],'waypoints':[{'displacement_m':1}], 'notice':'Mock pedestrian route.'})
        page.route('**/walking-route/',routing)
        def idle():page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
        def reachable(selector):
            assert page.locator(selector).evaluate('''element => {
                const b=element.getBoundingClientRect();
                if (!b.width || !b.height || b.top<0 || b.left<0 || b.bottom>innerHeight+1 || b.right>innerWidth+1) return false;
                const top=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);
                return top && (element.contains(top)||top.contains(element));
            }'''), (selector,page.viewport_size,page.locator(selector).bounding_box(),page.evaluate('document.elementFromPoint(innerWidth/2,innerHeight/2)?.outerHTML.slice(0,100)'))
        try:
            page.goto(BASE);idle();reachable('#planning-next')
            page.screenshot(path='/tmp/dq-app-initial.png')
            planning(page, 1)
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                planning(page, 3)
                page.locator('#generate').click();idle()
            quest=response.value.json();walking_ready(page)
            for width,height,label in [(1440,900,'desktop'),(1366,768,'laptop'),(768,1024,'tablet'),(390,844,'mobile'),(375,667,'small-mobile'),(844,390,'landscape'),(960,600,'zoom-sized')]:
                page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(200)
                page.locator('[data-activity="explore"]').click();follow(page)
                assert page.evaluate('document.documentElement.scrollHeight<=innerHeight+1'),label
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),label
                for link in page.locator('#main-navigation a').all():
                    assert link.bounding_box()['y']>=0
                    link.evaluate('(e)=>e.focus({preventScroll:true})')
                    assert link.evaluate('(e)=>e===document.activeElement')
                for selector in ('#live-toggle','#quick-visit', '#journey-link' if width<=700 else '#itinerary-view'):
                    reachable(selector)
                if height>=700 and width>700:
                    reachable('#next-name');reachable('#progress-label')
                page.screenshot(path='/tmp/dq-app-check.png')
                reachable('#next-name')
                if page.locator('#map').is_hidden(): page.locator('#mobile-map').click()
                page.locator('#fit-map').click();page.wait_for_timeout(250)
                assert page.evaluate('''() => {
                    const map=document.querySelector('#map').getBoundingClientRect();
                    return [...document.querySelectorAll('#map .quest-pin')].every(e=>{
                        const b=e.getBoundingClientRect();
                        return b.left>=map.left && b.right<=map.right && b.top>=map.top && b.bottom<=map.bottom;
                    });
                }'''),label
                page.screenshot(path=f'/tmp/dq-app-{label}.png')
                if width<=700:
                    page.locator('#mobile-map').click();reachable('#fit-map')
                    assert page.locator('#map').evaluate('(e)=>e===document.activeElement')
                    assert page.locator('#map').bounding_box()['height']>=240
                    page.locator('#mobile-follow').click();reachable('#live-toggle')
                    assert page.locator('#next-name').is_visible()
                itinerary(page)
                assert page.locator('#journey-details').is_visible()
                assert page.locator('#stop-list li').count()==5
                reachable('#journey-link' if width<=700 else '#itinerary-view')
            page.set_viewport_size({'width':1366,'height':768});follow(page)
            itinerary(page);page.locator('#stop-list input').first.check();idle()
            assert '1 of 5' in page.locator('#progress-label').inner_text()
            page.screenshot(path='/tmp/dq-app-itinerary.png')
            follow(page);assert page.locator('#next-label').inner_text()=='UP NEXT · STOP 02'
            page.locator('[data-activity="discoveries"]').click()
            page.locator('#rewards-panel').evaluate('(e)=>e.scrollTop=300')
            page.locator('[data-activity="saved"]').click()
            page.locator('[data-activity="discoveries"]').click()
            assert page.locator('#rewards-panel').evaluate('(e)=>e.scrollTop')==0
            page.screenshot(path='/tmp/dq-app-discoveries.png')
            page.locator('[data-activity="spatial"]').click()
            page.locator('#nearby').click();idle()
            assert page.locator('#spatial-list article').count()>100
            page.screenshot(path='/tmp/dq-app-spatial.png')
            page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(200)
            page.locator('#mobile-map').click()
            assert page.locator('#map').bounding_box()['height']>=240
            assert page.locator('#spatial-section').evaluate('(e)=>e.scrollHeight>e.clientHeight')
            page.screenshot(path='/tmp/dq-app-spatial-mobile.png')
            page.set_viewport_size({'width':1366,'height':768});page.wait_for_timeout(200)
            page.locator('#about-open').click()
            assert page.locator('#about-dialog').is_visible()
            assert page.locator('#about-data p').first.is_visible()
            page.keyboard.press('Escape');assert page.locator('#about-dialog').is_hidden()
            page.locator('[data-activity="saved"]').click()
            page.locator('#saved-list button').click();idle()
            assert '1 of 5' in page.locator('#progress-label').inner_text()
            assert len(calls)==1
            assert not errors,errors
            print('PASS: viewport workspace, persistent navigation, visible primary actions, mobile map/details, itinerary, scroll reset, spatial tools, modal attribution and route-cache preservation.')
        finally:
            if quest:
                token=context.request.get(BASE+'/api/session/').json()['csrfToken']
                assert context.request.delete(f"{BASE}/api/adventures/{quest['id']}/",headers={'X-CSRFToken':token}).status==204
            context.close();browser.close()


if __name__=='__main__':main()
