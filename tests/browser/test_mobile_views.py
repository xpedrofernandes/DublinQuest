"""Exclusive mobile views with real quest APIs; tiles, routes and GPS are fixtures."""
import os
from pathlib import Path

from playwright.sync_api import sync_playwright
from ui import CHROME, TILE, disposable_base, idle, planning, walking_ready

BASE = disposable_base()
OUTPUT = Path('/tmp/dq-mobile-review')


def main():
    OUTPUT.mkdir(exist_ok=True)
    with sync_playwright() as playwright:
        engine = os.environ.get('DQ_BROWSER', 'chromium')
        browser = (playwright.webkit.launch(headless=True) if engine == 'webkit'
                   else playwright.chromium.launch(executable_path=CHROME, headless=True))
        for width, height in ((390, 844), (375, 812), (375, 667), (844, 390)):
            context = browser.new_context(viewport={'width': width, 'height': height},
                is_mobile=True, has_touch=True, permissions=['geolocation'], reduced_motion='reduce',
                service_workers='block')  # Keep mock interception consistent across engines; test_pwa covers the worker.
            context.route('https://tile.openstreetmap.org/**',
                lambda route: route.fulfill(content_type='image/png', body=TILE))
            page = context.new_page()
            created, calls, errors = [], [], []
            page.on('pageerror', lambda error: errors.append(str(error)))

            def routing(route):
                calls.append(route.request.url)
                data = context.request.get(route.request.url.replace('walking-route/', '')).json()
                route.fulfill(json={'status': 'available', 'route': data['path'],
                    'way_points': list(range(len(data['path']['coordinates']))),
                    'distance_m': 1400, 'duration_s': 600, 'warnings': [],
                    'waypoints': [{'displacement_m': 1}], 'notice': 'Mock route, not live streets.'})

            page.route('**/walking-route/', routing)

            def view(name):
                selector = {'map': '#mobile-map', 'next': '#mobile-follow',
                            'itinerary': '#journey-link', 'plan': '#mobile-plan'}[name]
                page.locator(selector).click()
                page.wait_for_timeout(100)
                assert page.locator(selector).get_attribute('aria-pressed') == 'true'
                assert page.locator('#map').is_visible() == (name == 'map')
                assert page.locator('#builder').is_visible() == (name == 'plan')
                assert page.locator('#adventure-section').is_visible() == (name in ('next', 'itinerary'))
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
                assert page.evaluate('document.documentElement.scrollHeight <= innerHeight + 1')
                layout = page.locator('.explore-layout').bounding_box()
                panel = page.locator('#map-panel' if name == 'map' else
                    '#builder' if name == 'plan' else '#adventure-section').bounding_box()
                assert abs(panel['y'] - layout['y']) <= 2, (name, panel, layout)
                assert panel['y'] + panel['height'] <= layout['y'] + layout['height'] + 2
                if name in ('next', 'itinerary'):
                    assert page.locator('#follow-view').is_hidden()
                    assert page.locator('#itinerary-view').is_hidden()
                    assert page.locator('#edit-quest').is_visible()
                if name == 'map':
                    # fitBounds may still be animating after opening a saved quest.
                    page.wait_for_timeout(350)
                    assert page.locator('#map .route-leg').count() == 5
                    assert page.locator('#map .route-leg').evaluate_all('''paths => {
                        const map = document.querySelector('#map').getBoundingClientRect();
                        return paths.some(path => {const b=path.getBoundingClientRect();
                            return b.width+b.height>0 && b.right>=map.left && b.left<=map.right
                                && b.bottom>=map.top && b.top<=map.bottom;});
                    }'''), 'Pedestrian geometry must render inside the visible map'
                    page.screenshot(path=str(OUTPUT / f'{engine}-{width}x{height}-{name}.png'))
                    assert page.locator('#map').bounding_box()['height'] >= (110 if height < 500 else 240), page.locator('#map').bounding_box()
                    assert page.locator('.leaflet-control-attribution').is_visible()
                if name == 'itinerary':
                    assert page.locator('#quest-content').evaluate('(e) => e.scrollTop') == 0
                    first = page.locator('#stop-list > li').first.bounding_box()
                    scroller = page.locator('#quest-content').bounding_box()
                    assert first['y'] >= scroller['y'] - 1
                page.screenshot(path=str(OUTPUT / f'{engine}-{width}x{height}-{name}.png'))

            try:
                page.goto(BASE)
                idle(page)
                assert page.locator('#map').is_hidden()
                assert page.locator('#locate-start').is_visible()
                assert page.locator('#locate-start').bounding_box()['y'] < page.locator('#builder').bounding_box()['y'] + 250
                page.screenshot(path=str(OUTPUT / f'{engine}-{width}x{height}-plan-start.png'))
                page.get_by_role('button', name='Trinity College Dublin', exact=True).click()
                planning(page, 3)
                page.locator('#adventure-title').fill(f'Mobile views {engine} {width}')
                with page.expect_response(lambda r: r.url.endswith('/api/adventures/') and r.request.method == 'POST') as response:
                    page.locator('#generate').click()
                    idle(page)
                quest = response.value.json()
                assert response.value.status == 201, quest
                created.append(quest['id'])
                walking_ready(page)
                view('map')
                assert page.locator('#map .quest-pin').evaluate_all('''markers => {
                    const map=document.querySelector('#map').getBoundingClientRect();
                    return markers.every(marker => {const b=marker.getBoundingClientRect();
                        return b.left>=map.left && b.right<=map.right && b.top>=map.top && b.bottom<=map.bottom;});
                }'''), 'Newly opened quests must fit their numbered markers'
                page.locator('#map').focus()
                page.keyboard.press('ArrowRight')
                page.wait_for_timeout(350)
                marker_position = "e => {const b=e.getBoundingClientRect();return [b.x,b.y]}"
                before = page.locator('#map .quest-pin').first.evaluate(marker_position)
                for name in ('next', 'itinerary', 'map'):
                    view(name)
                after = page.locator('#map .quest-pin').first.evaluate(marker_position)
                assert all(abs(a-b) < 2 for a, b in zip(before, after)), (before, after)
                view('next')
                page.locator('#quick-visit').click()
                idle(page)
                assert '1 of 5' in page.locator('#progress-label').inner_text()
                first = quest['stops'][1]['place']['geometry']['coordinates']
                context.set_geolocation({'latitude': first[1], 'longitude': first[0], 'accuracy': 5})
                page.locator('#live-toggle').click()
                page.wait_for_function("document.querySelector('#live-toggle').textContent === 'Stop tracking'")
                for name in ('map', 'itinerary', 'next'):
                    view(name)
                    assert page.locator('#live-toggle').inner_text() == 'Stop tracking'
                page.locator('#live-toggle').click()
                view('itinerary')
                page.locator('#stop-list input').nth(2).check()
                idle(page)
                page.locator('#quest-content').evaluate('(e) => e.scrollTop = e.scrollHeight')
                view('next')
                view('itinerary')
                view('plan')
                planning(page, 2)
                page.locator('#stop-count').fill('3')
                for name in ('map', 'next', 'itinerary', 'plan'):
                    view(name)
                assert page.locator('#planning-step-2').is_visible()
                assert page.locator('#stop-count').input_value() == '3'
                planning(page, 3)
                page.locator('#adventure-title').fill('Unapplied mobile title')
                view('map')
                view('plan')
                assert page.locator('#adventure-title').input_value() == 'Unapplied mobile title'
                assert page.locator('#planning-step-3').is_visible()
                page.locator('#return-quest').click()
                idle(page)
                assert page.locator('#map').is_visible()
                view('next')
                assert '2 of 5' in page.locator('#progress-label').inner_text()
                page.locator('#edit-quest').click()
                assert page.locator('#planning-step-1').is_visible()
                page.locator('#return-quest').click()
                idle(page)
                assert len(calls) == 1, ('Views and progress must reuse the route', calls)
                page.reload()
                idle(page)
                page.locator('[data-activity=saved]').click()
                page.locator('#saved-list article').filter(has_text=quest['title']).get_by_role('button', name='Open adventure').click()
                idle(page)
                walking_ready(page)
                view('map')
                view('next')
                assert '2 of 5' in page.locator('#progress-label').inner_text()
                page.locator('#back-to-planning').click()
                assert page.locator('#builder').is_visible()
                assert page.locator('#map').is_hidden()
                assert context.request.get(f"{BASE}/api/adventures/{quest['id']}/").status == 200
                assert not errors, errors
                print(f'PASS: {engine} {width}x{height} exclusive views, scrolling, planner choices, GPS, saved progress and map cache', flush=True)
            finally:
                token = context.request.get(BASE + '/api/session/').json()['csrfToken']
                for identifier in created:
                    context.request.delete(f'{BASE}/api/adventures/{identifier}/', headers={'X-CSRFToken': token})
                context.close()
        browser.close()


if __name__ == '__main__':
    main()
