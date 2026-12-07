"""Indoor GPS demonstration against real Django/PostGIS, with provider traffic mocked.

Playwright supplies location/permissions only in its disposable browser context.
No simulation controls or test coordinates are added to the application.
"""

from playwright.sync_api import sync_playwright
from ui import CHROME, TILE, disposable_base, idle, planning, itinerary, follow, edit

BASE = disposable_base()

# Instrument the real API to count active watches; simulated errors stay test-only.
WATCH_COUNTS = """(() => {
  const geo = navigator.geolocation;
  const watch = geo.watchPosition.bind(geo), clear = geo.clearWatch.bind(geo);
  const stats = window.__gps = {active: new Set(), starts: 0, maxActive: 0};
  geo.watchPosition = (success, error, options) => {
    stats.error = error; stats.success = success;
    const id = watch(success, error, options);
    stats.starts++; stats.active.add(id);
    stats.maxActive = Math.max(stats.maxActive, stats.active.size);
    return id;
  };
  geo.clearWatch = id => { stats.active.delete(id); clear(id); };
})();"""


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(viewport={'width':390,'height':844}, has_touch=True,
            is_mobile=True, reduced_motion='reduce', permissions=['geolocation'])
        context.add_init_script(WATCH_COUNTS)
        context.route('https://tile.openstreetmap.org/**', lambda r:r.fulfill(content_type='image/png',body=TILE))
        page = context.new_page()
        errors, route_calls, created, check_in_responses = [], [], [], []
        page.on('pageerror', lambda e:errors.append(str(e)))
        page.on('response', lambda r:check_in_responses.append(r.from_service_worker)
            if '/check-in/' in r.url else None)

        def walking(route):
            route_calls.append(route.request.url)
            route.fulfill(json={'status':'unavailable','detail':'Test fallback: routing is unavailable.'})

        page.route('**/walking-route/', walking)

        def data():
            return context.request.get(f'{BASE}/api/adventures/{created[0]}/').json()

        def move(stop, accuracy=5):
            lng, lat = stop['place']['geometry']['coordinates']
            context.set_geolocation({'latitude':lat,'longitude':lng,'accuracy':accuracy})

        def open_saved(quest_id):
            # Select by the stable href-free API ID via the known title in our own list.
            title = context.request.get(f'{BASE}/api/adventures/{quest_id}/').json()['title']
            page.locator('[data-activity="saved"]').click()
            page.locator('#saved-list article').filter(has_text=title).get_by_role('button',name='Open adventure').click()
            idle(page)

        try:
            page.goto(BASE)
            idle(page)
            page.evaluate('navigator.serviceWorker.ready')
            page.wait_for_function('navigator.serviceWorker.controller !== null')
            planning(page, 1)
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            planning(page, 3)
            page.locator('#adventure-title').fill('Live GPS browser test — temporary')
            with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                planning(page, 3)
                page.locator('#generate').click()
                idle(page)
            quest = response.value.json()
            created.append(quest['id'])
            assert len(quest['stops']) == 5
            page.wait_for_function("document.querySelector('#route-type').textContent === 'Straight-line sequence'")
            assert page.evaluate('window.__gps.starts') == 0  # Permission isn't used until requested.

            # A distant fix from another real imported attraction is outside 50 m.
            far = max(quest['stops'], key=lambda s:s['distance_from_start_m'])
            first = quest['stops'][0]
            move(far)
            if page.locator('#live-toggle').is_hidden(): follow(page)
            page.locator('#live-toggle').click()
            page.wait_for_function("document.querySelector('#live-distance').textContent.includes('reported accuracy')")
            assert page.locator('#live-check-in').is_disabled()
            distant_distance = page.locator('#live-distance').inner_text()
            page.locator('#mobile-map').click()
            page.locator('#fit-map').click()
            page.wait_for_timeout(300)
            old_marker = page.locator('path[fill="#126b9a"][stroke="#ffffff"]').get_attribute('d')
            token = context.request.get(BASE+'/api/session/').json()['csrfToken']
            stop_url = f"{BASE}/api/adventures/{quest['id']}/stops/{first['id']}/check-in/"
            lng,lat = far['place']['geometry']['coordinates']
            distant = context.request.post(stop_url, data={'lat':lat,'lng':lng,'accuracy_m':5},headers={'X-CSRFToken':token})
            assert distant.status == 400 and distant.json()['code'] == 'outside_check_in_radius'
            assert context.request.post(stop_url,data={'lat':lat,'lng':lng,'accuracy_m':5}).status == 403
            assert data()['progress']['visited'] == 0

            move(first, accuracy=80)
            page.wait_for_function("document.querySelector('#live-status').textContent.includes('too poor')")
            assert page.locator('#live-check-in').is_disabled()
            lng,lat = first['place']['geometry']['coordinates']
            payload = {'lat':lat,'lng':lng,'accuracy_m':5}
            poor = context.request.post(stop_url,data={**payload,'accuracy_m':80},headers={'X-CSRFToken':token})
            assert poor.status == 400
            invalid = context.request.post(stop_url,data={**payload,'lat':91},headers={'X-CSRFToken':token})
            assert invalid.status == 400
            outsider = p.request.new_context()
            other_token = outsider.get(BASE+'/api/session/').json()['csrfToken']
            assert outsider.post(stop_url,data=payload,headers={'X-CSRFToken':other_token}).status == 404
            outsider.dispose()

            move(first)
            page.wait_for_function("!document.querySelector('#live-check-in').disabled")
            page.wait_for_function("old => document.querySelector('path[fill=\"#126b9a\"][stroke=\"#ffffff\"]').getAttribute('d') !== old",arg=old_marker)
            page.locator('#mobile-follow').click()
            page.locator('#quest-guidance').screenshot(path='/tmp/dq-refined-live.png')
            assert page.locator('#live-distance').inner_text() != distant_distance
            assert page.evaluate('window.__gps.active.size') == 1
            if page.locator('#live-toggle').is_hidden(): follow(page)
            page.locator('#live-toggle').click()
            assert page.evaluate('window.__gps.active.size') == 0
            assert page.locator('path[fill="#126b9a"][stroke="#ffffff"]').count() == 0
            if page.locator('#live-toggle').is_hidden(): follow(page)
            page.locator('#live-toggle').click()
            page.wait_for_function("!document.querySelector('#live-check-in').disabled")
            assert page.evaluate('window.__gps.maxActive') == 1
            page.locator('#live-recenter').click()
            assert len(route_calls) == 1
            # A stale callback uses the real destination but must not enable saving.
            page.evaluate("""fix => window.__gps.success({coords:{latitude:fix.lat,
                longitude:fix.lng,accuracy:5},timestamp:Date.now()-31000})""", payload)
            assert 'stale' in page.locator('#live-status').inner_text()
            assert page.locator('#live-check-in').is_disabled()
            page.evaluate("""fix => window.__gps.success({coords:{latitude:fix.lat,
                longitude:fix.lng,accuracy:5},timestamp:Date.now()})""", payload)
            assert page.locator('#live-check-in').is_enabled()
            page.locator('#mobile-map').click()
            page.locator('#map-panel').screenshot(path='/tmp/dq-live-map-mobile.png')
            page.locator('#mobile-follow').click()

            # Real browser unavailable-position event, plus deterministic timeout callback.
            context.set_geolocation(None)
            page.wait_for_function("document.querySelector('#live-status').textContent.includes('unavailable')")
            assert page.locator('#live-check-in').is_disabled()
            page.evaluate('window.__gps.error({code:3})')
            assert 'timed out' in page.locator('#live-status').inner_text()
            move(first)
            page.wait_for_function("!document.querySelector('#live-check-in').disabled")
            page.once('dialog',lambda d:d.dismiss())
            page.locator('#live-check-in').click()
            assert data()['progress']['visited'] == 0
            pending_check_in = []
            page.route('**/check-in/', lambda route:pending_check_in.append(route))
            page.once('dialog',lambda d:d.accept())
            page.locator('#live-check-in').click()
            page.wait_for_function("document.querySelector('main').hasAttribute('aria-busy')")
            assert page.locator('#live-toggle').is_enabled()
            if page.locator('#live-toggle').is_hidden(): follow(page)
            page.locator('#live-toggle').click()
            assert page.evaluate('window.__gps.active.size') == 0
            assert pending_check_in
            pending_check_in.pop().continue_()
            idle(page)
            page.unroute('**/check-in/')
            assert data()['progress']['visited'] == 1
            assert page.locator('#next-label').inner_text() == 'UP NEXT · STOP 02'
            assert 'Next unvisited stop' in page.locator('#next-description').inner_text()
            assert data()['stops'][0]['gps_checked_in']
            itinerary(page)
            assert 'GPS-assisted check-in' in page.locator('#stop-list li').first.inner_text()
            assert 'Manual / earlier visit' not in page.locator('#stop-list li').first.inner_text()
            assert page.locator('.quest-pin.visited-pin').count() == 1
            timestamp = data()['stops'][0]['visited_at']
            repeat = context.request.post(stop_url,data=payload,headers={'X-CSRFToken':token})
            assert repeat.status == 200 and not repeat.json()['check_in']['recorded']
            assert repeat.json()['adventure']['stops'][0]['visited_at'] == timestamp
            assert len(route_calls) == 1
            if page.locator('#live-toggle').is_hidden(): follow(page)
            page.locator('#live-toggle').click()
            page.wait_for_function('window.__gps.active.size === 1')

            # Out-of-order manual marking/undo updates the same live next destination.
            itinerary(page)
            page.locator('#stop-list input').last.check()
            idle(page)
            assert data()['progress']['visited'] == 2
            page.locator('#stop-list input').last.uncheck()
            idle(page)
            assert data()['progress']['visited'] == 1
            for index, stop in enumerate(quest['stops'][1:],2):
                follow(page)
                move(stop)
                page.wait_for_function("!document.querySelector('#live-check-in').disabled")
                page.once('dialog',lambda d:d.accept())
                page.locator('#live-check-in').click()
                idle(page)
                assert data()['progress']['visited'] == index
            assert data()['progress']['complete']
            assert check_in_responses and not any(check_in_responses)
            assert 'All stops marked visited' in page.locator('#live-destination').inner_text()
            follow(page)
            assert page.locator('#completion').is_visible()
            assert page.locator('#quick-visit').is_hidden()
            assert '5 GPS-assisted check-ins' in page.locator('#completion-detail').inner_text()
            assert page.locator('#next-discovery').is_hidden()
            assert len(route_calls) == 1
            print('PASS: emulated movement, accuracy/errors, one watcher, PostGIS rejection/acceptance, CSRF/ownership, complete real-data quest and no rerouting',flush=True)

            page.reload()
            idle(page)
            open_saved(quest['id'])
            itinerary(page)
            assert 'GPS-assisted check-in' in page.locator('#stop-list li').first.inner_text()
            assert '5 GPS-assisted check-ins' in page.locator('#completion-detail').inner_text()
            assert page.locator('#next-discovery').is_hidden()
            assert '5 / 5 visited' in page.locator('#live-progress').inner_text()
            assert page.evaluate('window.__gps.active.size') == 0
            if page.locator('#live-toggle').is_hidden(): follow(page)
            move(first); page.locator('#live-toggle').click()
            page.wait_for_function('window.__gps.active.size === 1')
            # Editing/regenerating stops tracking, and new stops have no old fixes.
            edit(page)
            assert page.evaluate('window.__gps.active.size') == 0
            page.once('dialog',lambda d:d.accept())
            planning(page, 3)
            page.locator('#apply-regenerate').click()
            idle(page)
            assert '0 / 5 visited' in page.locator('#live-progress').inner_text()
            assert page.locator('#live-check-in').is_disabled()
            assert data()['stops'][0]['id'] != first['id']

            # Another saved quest must not inherit the previous location/watcher.
            second = context.request.post(BASE+'/api/adventures/',data={
                'title':'Other live browser test — temporary','lat':quest['start']['coordinates'][1],
                'lng':quest['start']['coordinates'][0], 'categories':quest['categories']},
                headers={'X-CSRFToken':token})
            assert second.status == 201
            second_id = second.json()['id']; created.append(second_id)
            page.locator('[data-activity="saved"]').click()
            page.locator('#refresh-saved').click()
            idle(page)
            page.locator('[data-activity="explore"]').click()
            if page.locator('#live-toggle').is_hidden(): follow(page)
            move(data()['stops'][0]); page.locator('#live-toggle').click()
            page.wait_for_function('window.__gps.active.size === 1')
            open_saved(second_id)
            assert page.evaluate('window.__gps.active.size') == 0
            assert page.locator('#live-check-in').is_disabled()
            assert page.locator('#next-label').inner_text() == 'UP NEXT · STOP 01'
            assert page.locator('#stop-list .visit-method').count() == 0
            for width,height in [(1440,1050),(820,1180),(390,844),(320,740)]:
                page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(200)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                if page.locator('#mobile-map').is_visible(): page.locator('#mobile-map').click()
                assert page.locator('#map').bounding_box()['height'] >= 240
                follow(page)
                assert page.locator('#live-toggle').bounding_box()['height'] >= 44
                page.locator('#live-adventure').screenshot(path=f'/tmp/dq-live-{width}.png')
            print('PASS: refresh persistence, regeneration/switch cleanup and desktop/tablet/mobile controls',flush=True)

            # Deny real browser permission in a separate guest context.
            denied = browser.new_context(permissions=[],viewport={'width':390,'height':844},reduced_motion='reduce')
            denied.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=TILE))
            # Reuse our test session, not a production bypass or a new adventure.
            denied.add_cookies(context.cookies())
            deny_page = denied.new_page()
            deny_page.route('**/walking-route/',walking)
            deny_page.goto(BASE)
            deny_page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            title = second.json()['title']
            deny_page.locator('[data-activity="saved"]').click()
            deny_page.locator('#saved-list article').filter(has_text=title).get_by_role('button',name='Open adventure').click()
            deny_page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            if deny_page.locator('#live-toggle').is_hidden(): follow(deny_page)
            deny_page.locator('#live-toggle').click()
            deny_page.wait_for_function("document.querySelector('#live-status').textContent.includes('permission denied')")
            assert deny_page.locator('#live-check-in').is_disabled()
            itinerary(deny_page)
            deny_page.locator('#stop-list input').first.check()
            deny_page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            assert '1 / 5 visited' in deny_page.locator('#live-progress').inner_text()
            denied.close()

            unsupported = browser.new_context(reduced_motion='reduce')
            unsupported.add_cookies(context.cookies())
            unsupported.add_init_script("Object.defineProperty(navigator,'geolocation',{value:undefined})")
            unsupported.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=TILE))
            no_page = unsupported.new_page()
            no_page.route('**/walking-route/',walking)
            no_page.goto(BASE)
            no_page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            no_page.locator('[data-activity="saved"]').click()
            no_page.locator('#saved-list article').filter(has_text=title).get_by_role('button',name='Open adventure').click()
            no_page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            if no_page.locator('#live-toggle').is_hidden(): follow(no_page)
            no_page.locator('#live-toggle').click()
            assert 'Location is unavailable' in no_page.locator('#live-status').inner_text()
            unsupported.close()
            assert not errors, errors
            print('PASS: real permission denial, unsupported geolocation and manual-progress fallback; no JavaScript exceptions',flush=True)
        finally:
            token = context.request.get(BASE+'/api/session/').json()['csrfToken']
            for quest_id in created:
                assert context.request.delete(f'{BASE}/api/adventures/{quest_id}/',headers={'X-CSRFToken':token}).status == 204
            context.close()
            browser.close()


if __name__ == '__main__':
    main()
