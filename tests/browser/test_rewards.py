"""Exercise guest XP with simulated GPS and real local API/database persistence.

Use a disposable populated database: quest deletion intentionally keeps rewards.
Only map tiles/routing are mocked. No simulation control is shipped in the app.
"""
import base64
import os

from playwright.sync_api import sync_playwright
from ui import planning, itinerary, follow, walking_ready, edit

BASE = os.environ.get('DQ_TEST_URL','http://localhost:8000').rstrip('/')
CHROME = os.environ.get('DQ_CHROME','/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=CHROME,headless=True)
        context = browser.new_context(viewport={'width':390,'height':844},has_touch=True,
            is_mobile=True,reduced_motion='reduce',permissions=['geolocation'])
        tile = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')
        context.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=tile))
        page = context.new_page()
        errors, route_calls, created, reward_responses = [], [], [], []
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('response',lambda r:reward_responses.append(r.from_service_worker) if r.url.endswith('/api/rewards/') else None)

        def walking(route):
            route_calls.append(route.request.url)
            quest = context.request.get(route.request.url.replace('walking-route/','')).json()
            route.fulfill(json={'status':'available','route':quest['path'],
                'way_points':list(range(len(quest['path']['coordinates']))),'distance_m':1600,'duration_s':1200,
                'warnings':[],'waypoints':[],'notice':'Mock pedestrian route.'})

        page.route('**/walking-route/',walking)
        def idle():page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
        def status():return context.request.get(BASE+'/api/rewards/').json()
        def quest_data(quest):return context.request.get(f"{BASE}/api/adventures/{quest['id']}/").json()

        def generate(category,title):
            if page.locator('#builder').is_hidden():
                edit(page)
            planning(page, 1)
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            planning(page, 2)
            for value in ('street_art','public_art','heritage','park'):
                page.locator(f'[name="category"][value="{value}"]').set_checked(value==category)
            planning(page, 3)
            page.locator('#adventure-title').fill(title)
            with page.expect_response(lambda r:r.url.endswith('/api/adventures/') and r.request.method=='POST') as response:
                planning(page, 3)
                page.locator('#generate').click();idle()
            quest = response.value.json();created.append(quest['id'])
            assert len(quest['stops'])==5
            walking_ready(page)
            return quest

        def arrive(stop):
            lng,lat = stop['place']['geometry']['coordinates']
            context.set_geolocation({'latitude':lat,'longitude':lng,'accuracy':5})
            if page.locator('#live-toggle').inner_text()=='Start tracking':page.locator('#live-toggle').click()
            page.wait_for_function("!document.querySelector('#live-check-in').disabled")
            page.once('dialog',lambda d:d.accept())
            page.locator('#live-check-in').click();idle()

        try:
            page.goto(BASE);idle()
            page.evaluate('navigator.serviceWorker.ready')
            page.wait_for_function('navigator.serviceWorker.controller !== null')
            assert page.locator('#total-xp').inner_text()=='0 XP'
            art = generate('public_art','Rewards art test — temporary')
            # Manual progress earns nothing and carries no current GPS evidence.
            page.locator('#quick-visit').click();idle()
            assert status()['total_xp']==0
            assert not quest_data(art)['stops'][0]['gps_checked_in']
            page.locator('#quick-undo').click();idle()
            for index,stop in enumerate(art['stops'],1):
                arrive(stop)
                expected=index*10+(25 if index==5 else 0)
                assert page.locator('#total-xp').inner_text()==f'{expected} XP'
                assert page.locator('#quest-xp').inner_text().startswith(f'{expected} total XP')
                if index==1:
                    assert 'First Steps' in page.locator('#reward-feedback').inner_text()
                    assert page.locator('#live-toggle').evaluate('(e)=>{const b=e.getBoundingClientRect();return e.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));}')
                    page.locator('#dismiss-reward').click()
                    assert page.locator('#reward-feedback').inner_text()==''
            assert {'art_hunter','quest_complete'} <= {a['code'] for a in status()['achievements'] if a['unlocked']}
            assert len(route_calls)==1
            assert all(stop['gps_checked_in'] for stop in quest_data(art)['stops'])
            follow(page)
            assert page.locator('#completion').is_visible()
            assert page.locator('#quick-visit').is_hidden()
            page.locator('#quest-guidance').screenshot(path='/tmp/dq-refined-complete.png')

            # Unvisit/recheck the last stop without awarding another reward.
            itinerary(page)
            page.locator('#stop-list input').last.uncheck();idle()
            follow(page)
            arrive(art['stops'][-1])
            assert status()['total_xp']==75
            assert 'no extra XP' in page.locator('#reward-feedback').inner_text()
            assert page.locator('.quest-header #reward-feedback').count()==0
            # Informational feedback expires; the persistent XP total stays intact.
            page.wait_for_function("document.querySelector('#reward-feedback').textContent === ''",timeout=12000)
            assert status()['total_xp']==75

            repeated = generate('public_art','Repeated art test — temporary')
            for stop in repeated['stops']:arrive(stop)
            assert status()['total_xp']==75
            assert len(route_calls)==2
            # Regeneration also leaves the permanent ledger intact.
            edit(page)
            page.once('dialog',lambda d:d.accept())
            planning(page, 3)
            page.locator('#apply-regenerate').click();idle()
            walking_ready(page)
            regenerated = quest_data(repeated)
            assert regenerated['progress']['visited']==0
            arrive(regenerated['stops'][0])
            assert status()['total_xp']==75

            heritage = generate('heritage','Rewards heritage test — temporary')
            for stop in heritage['stops']:arrive(stop)
            assert page.locator('#total-xp').inner_text()=='125 XP'
            assert 'Dublin Explorer' in page.locator('#reward-feedback').inner_text()
            assert status()['unique_gps_locations']==10
            assert len(route_calls)==4
            # Delete the earned quest through the real UI; awards must survive.
            itinerary(page)
            page.once('dialog',lambda d:d.accept())
            page.locator('#delete-adventure').click();idle()
            created.remove(heritage['id'])
            assert status()['total_xp']==125
            page.reload();idle()
            assert page.locator('#total-xp').inner_text()=='125 XP'
            page.locator('[data-activity="discoveries"]').click()
            assert page.locator('.achievement-card.unlocked').count()==4
            for width,height in [(1440,1050),(820,1180),(390,844),(320,740)]:
                page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(200)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.locator('#rewards-panel').screenshot(path=f'/tmp/dq-rewards-{width}.png')
            assert reward_responses and not any(reward_responses)
            assert not page.evaluate("async () => {for (const n of await caches.keys()) for (const r of await (await caches.open(n)).keys()) if (r.url.includes('/api/')) return true; return false;}")
            page.route('**/api/rewards/',lambda r:r.fulfill(status=503,json={'detail':'Test outage'}))
            page.reload();idle()
            page.locator('[data-activity="discoveries"]').click()
            page.wait_for_function("document.querySelector('#rewards-status').textContent.includes('could not load')")
            page.locator('[data-activity="explore"]').click()
            planning(page, 1)
            page.get_by_role('button',name='Trinity College Dublin',exact=True).click()
            assert page.locator('#generate').is_enabled()
            page.unroute('**/api/rewards/')
            page.locator('[data-activity="discoveries"]').click()
            page.locator('#refresh-rewards').click();idle()
            assert page.locator('#total-xp').inner_text()=='125 XP'
            other = browser.new_context();other_page=other.new_page()
            other.route('https://tile.openstreetmap.org/**',lambda r:r.fulfill(content_type='image/png',body=tile))
            other_page.goto(BASE);other_page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")
            assert other_page.locator('#total-xp').inner_text()=='0 XP'
            other.close()
            assert not errors,errors
            print('PASS: GPS-only XP, four real-data achievement unlocks, duplicate/undo/repeated-quest/regeneration protection, persistence, isolation, private caching and responsive rewards UI',flush=True)
        finally:
            token=context.request.get(BASE+'/api/session/').json()['csrfToken']
            for quest_id in created:
                assert context.request.delete(f'{BASE}/api/adventures/{quest_id}/',headers={'X-CSRFToken':token}).status==204
            context.close();browser.close()


if __name__=='__main__':
    main()
