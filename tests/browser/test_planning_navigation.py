"""Back navigation changes local presentation only; use a populated disposable DB.

The time_server fixture mocks ORS; this script also mocks tiles/walking overlays.
Saved quest assertions use the real session-owned Django API.
"""
import base64
import os
from playwright.sync_api import sync_playwright
from ui import follow, planning, edit, itinerary, walking_ready

BASE = os.environ.get('DQ_TEST_URL', 'http://localhost:8001').rstrip('/')
CHROME = os.environ.get('DQ_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        for width, height, mode in [(1366,768,'distance'), (390,844,'time')]:
            context = browser.new_context(viewport={'width':width,'height':height}, reduced_motion='reduce', permissions=['geolocation'])
            tile = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
            context.route('https://tile.openstreetmap.org/**', lambda r:r.fulfill(content_type='image/png',body=tile))
            page = context.new_page(); created=[]; errors=[]; mutations=[]; route_calls=[]; pending=[]
            hold={'value':False}
            page.on('pageerror', lambda e:errors.append(str(e)))
            page.on('request',lambda r:mutations.append((r.method,r.url)) if '/api/adventures/' in r.url and r.method in ('POST','PATCH','DELETE') else None)
            def walking(r):
                route_calls.append(r.request.url)
                data=context.request.get(r.request.url.replace('walking-route/','')).json()
                response={'status':'available','route':data['path'],'way_points':list(range(len(data['path']['coordinates']))),
                    'distance_m':1400,'duration_s':600,'warnings':[],'waypoints':[{'displacement_m':0}], 'notice':'Mock walking path'}
                if hold['value']:pending.append((r,response))
                else:r.fulfill(json=response)
            page.route('**/walking-route/',walking)
            def idle():page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            def back():
                before=len(mutations)
                if page.locator('#adventure-section').is_hidden(): follow(page)
                page.locator('#back-to-planning').click()
                assert page.locator('#builder').is_visible()
                assert page.locator('#builder').evaluate('(e)=>e===document.activeElement')
                assert page.locator('#adventure-section').is_hidden()
                assert page.locator('#map-route-summary').is_hidden()
                assert page.locator('#stop-list li').count()==0
                assert page.locator('#map .quest-pin').count()==0
                assert page.locator('#map .leaflet-overlay-pane path').count()==0
                assert page.locator('#adventure-title').input_value()==''
                assert page.locator('#start-label').inner_text()=='No location selected'
                assert page.locator('#return-quest').is_hidden()
                assert page.locator('#apply-regenerate').is_hidden()
                assert page.locator('#generate').is_disabled()
                assert len(mutations)==before,'Back navigation must not mutate saved quests'
            def generate(title, planning_mode='distance'):
                planning(page, 1)
                page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
                planning(page, 2)
                page.locator('#planning-mode').select_option(planning_mode)
                planning(page, 3)
                page.locator('#adventure-title').fill(title)
                with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                    planning(page, 3)
                    page.locator('#generate').click();idle()
                data=response.value.json();assert response.value.status==201,data
                created.append(data['id']);return data
            try:
                page.goto(BASE);idle()
                for selector in ('.category-option','.category-option input','#planning-mode','#planning-mode option'):
                    assert all(e.evaluate('(e)=>getComputedStyle(e).cursor')=='pointer' for e in page.locator(selector).all())
                quest=generate(f'Navigation {width}', mode)
                walking_ready(page)
                follow(page)
                button=page.locator('#back-to-planning')
                assert button.is_visible()
                assert button.bounding_box()['y']+button.bounding_box()['height']<=page.locator('#quest-overview').bounding_box()['y']+1
                itinerary(page);page.locator('#stop-list input').first.check();idle()
                before=context.request.get(BASE+f"/api/adventures/{quest['id']}/").json()
                edit(page)
                assert page.locator('#return-quest').is_visible()
                planning(page, 3)
                assert page.locator('#apply-regenerate').is_visible()
                assert page.locator('#adventure-title').input_value()==quest['title']
                page.locator('#return-quest').click();idle()
                lng,lat=quest['start']['coordinates']
                context.set_geolocation({'latitude':lat,'longitude':lng,'accuracy':5})
                if page.locator('#live-toggle').is_hidden(): follow(page)
                page.locator('#live-toggle').click()
                page.wait_for_function("document.querySelector('#live-toggle').textContent==='Stop tracking'")
                back()
                assert context.request.get(BASE+f"/api/adventures/{quest['id']}/").json()==before
                calls=len(route_calls)
                page.locator('[data-activity=saved]').click()
                page.locator('#saved-list article').filter(has_text=quest['title']).get_by_role('button',name='Open adventure').click();idle()
                walking_ready(page)
                follow(page)
                assert page.locator('#back-to-planning').is_visible()
                assert '1 of' in page.locator('#progress-label').inner_text()
                assert page.locator('#live-toggle').inner_text()=='Start tracking'
                assert len(route_calls)==calls,'Reopening must reuse its cached route'
                back()
                # A new quest is a POST, leaving the previous quest/progress intact.
                hold['value']=True
                new=generate(f'New navigation {width}')
                assert new['id']!=quest['id']
                page.wait_for_function("!document.querySelector('#walking-spinner').hidden")
                back()
                for route,response in pending:route.fulfill(json=response)
                pending.clear();page.wait_for_timeout(150)
                assert page.locator('#map-route-summary').is_hidden()
                assert page.locator('#map .leaflet-overlay-pane path').count()==0
                assert context.request.get(BASE+f"/api/adventures/{quest['id']}/").json()==before
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
                page.screenshot(path=f'/tmp/dq-planning-{width}.png')
                assert not errors,errors
            finally:
                for route,_ in pending:route.abort()
                token=context.request.get(BASE+'/api/session/').json()['csrfToken']
                for identifier in created:context.request.delete(BASE+f'/api/adventures/{identifier}/',headers={'X-CSRFToken':token})
                context.close()
        browser.close()
        print('PASS: desktop/mobile back navigation, saved progress, Edit quest, new quest, route/isochrone clearing, late responses, pointer cursors and cache reuse')


if __name__=='__main__':main()
