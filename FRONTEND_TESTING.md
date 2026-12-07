# Using and testing the DublinQuest interface

## Start the application

Complete the README setup, migrations and four imports first. Rebuild to include
updated templates and static files:

```bash
docker compose up -d --build --wait
```

Open **http://localhost:8000/**. No visitor login is required. JavaScript must be
enabled. Leaflet and Bootstrap assets are bundled locally; the basemap needs
internet access to OpenStreetMap. Do not test from a `file://` copy of the HTML.

## Generate your first adventure

1. In **Explore**, search for **Thomas Moore** under “Find a starting place”. Choose the imported
   statue near College Green/Trinity. The selected coordinates should be around
   `53.34517, -6.25892`. This is a statue location, not a verified campus entrance.
   Alternatively, use **Locate me** for a one-time browser position, choose a
   popular shortcut, or choose **Choose on map** and click a point. The **S**
   marker identifies your selected start. Locate me never starts live tracking.
2. Select **Continue** to open **Pick your discoveries**. Leave all four categories
   selected, choose **Distance**, **2 km** and **5 stops**, then select **Continue**.
   Review the summary in **Build your quest**, optionally name it, then select
   **Build my quest**. **Back** preserves choices; no quest is created until Build.
   Time mode instead offers a walking/visit budget and requires ORS.
3. Expect five numbered map markers; select **Itinerary** for five cards in the same order, a radius
   overlay, a connecting line and progress **0 of 5**. With the unchanged bundled
   data and the statue origin, the sequence is Normal People, Henry Grattan
   Statue, Stein Sculpture, Georges Quay and Hapenny Bridge. A nearby map click
   can produce a different sequence.
4. Read the straight-line notice. Distances are not walking distances; the radius
   limits each stop's distance from the origin, not the total sequence length.
   Georges Quay is a park representative point, not a verified entrance.
5. Select **Show on map** on a stop card. The corresponding marker should be
   centred and its popup should open. Pan, zoom using +/−, then use **Fit results**.
   The scale and OpenStreetMap attribution should remain visible.
6. Open **About this stop**, then **Data source & attribution**. Its original publisher and
   resource link should be present. Descriptions and names are source text;
   absent descriptions are explicitly identified rather than invented.

## Saving, progress and editing

- Adventures save automatically when generated. Open **My Quests** in the main navigation. Reload the page, then select **Open adventure**: its
  stops and progress should reappear. The initial page does not automatically
  choose one of your saved adventures.
- Check **Mark visited** on the first stop. Expect **1 of 5 / 20%**. Reload and reopen
  to verify persistence. Uncheck it to return to zero.
- Mark all stops visited to see the completion message. This is a manual checklist,
  not GPS verification of a visit.
- **Rename** changes the saved title without resetting progress.
- Open **Edit quest**. Continue to Step 2 and choose three stops, then continue
  to Step 3 and choose **Regenerate this quest with edits**.
  Confirm the reset. The same saved adventure now has three newly generated stops
  and zero visited progress. A deterministic algorithm can select the same places
  again when criteria are unchanged. Cancel leaves the adventure untouched.
- **Delete adventure** asks for confirmation, then removes that saved adventure
  and its progress. It does not delete imported places or parks.
- To check ownership, open a separate private-browser session or different browser
  profile. Its saved list should be empty. Ordinary tabs share the same session.
  Clearing cookies, session expiry or Django logout loses access to guest saves;
  there is no guest recovery or sharing mechanism.

## Demonstrate all three spatial operations

Open **Spatial Tools** in the main navigation. These controls work independently
of adventure generation. Use **Choose start & filters** to select a start, radius
and categories in the builder, then return to Spatial tools. Results are a separate map layer and list;
**Clear layer** removes them without deleting the adventure.

| Control | What to check | Backend operation |
|---|---|---|
| **Find nearby places** | Places matching the selected categories within the chosen radius; changing radius/categories changes results | Indexed `dwithin` plus distance ordering |
| **Find parks overlapping radius** | Park boundary polygons intersecting the radius area; categories do not filter this query | Buffered search area and `intersects` |
| **Find places inside a park** | Search **Merrion**, choose **Inside Merrion Square**. With public art selected, expect nine places for the unchanged bundled data | Boundary-inclusive `coveredby` |

The park-containment control requires a non-park category. Other matching park
names may appear; choose Merrion Square specifically. Nearby/overlap/containment
requests follow every API page, avoiding the labs' first-page-only limitation.
Place/park name searches show up to 20 matches and ask you to refine broad searches.

## Errors, security and responsive behaviour

- Search for a nonexistent name: expect an empty-results message.
- Clear all categories and generate: expect a useful validation message, without
  changing the saved adventure. Restore at least one category afterwards.
- Choose a map point away from Dublin with no nearby data: generation should report
  insufficient eligible places rather than inventing stops. Where some places are
  available, the backend returns fewer stops with a visible warning.
- During requests, controls show a loading state and prevent duplicate submissions.
  A failed progress save restores the previous checkbox value.
- Reload after an expired CSRF token. Requests use the same-origin session cookies
  and the masked token obtained from `/api/session/`; no owner identifier or
  authentication token is stored in localStorage.
- Browser developer tools can simulate offline mode. Try **Refresh saved**: expect
  a connection error, then restore online mode. Previously displayed data stays
  visible. Missing map tiles produce a map-connectivity warning.
- Check widths around **1440 px**, **820 px** and **390 px**. The layout becomes one
  column on phones, controls remain readable, and the page should not scroll
  horizontally. Scroll-wheel zoom is deliberately disabled; +/− and touch zoom
  remain available. Real-device touch testing is still worthwhile.
- Use Tab/Shift+Tab and Enter/Space: the skip link, labelled form controls, search
  results, saved cards and visited controls must be usable. Place search is the
  keyboard alternative to choosing coordinates by map click. Feedback is announced
  through a live region. This is not a formal accessibility conformance audit.

## Automated checks

Run the Django/PostGIS suite using the restricted test-database setup documented
in DATABASE_SCHEMA.md:

```bash
docker compose run --rm -T web python manage.py test places adventures config --keepdb --verbosity 1
```

An additional browser smoke test is in `tests/browser/test_explore.py`. It uses
Playwright with the existing Google Chrome installation on macOS, in an isolated
guest context. Playwright is optional test tooling, not an application dependency;
no frontend build pipeline or browser automation package is installed in Docker.
For example, install it in a temporary host environment:

```bash
python3 -m venv /tmp/dq-browser-env
/tmp/dq-browser-env/bin/pip install playwright
/tmp/dq-browser-env/bin/python tests/browser/test_explore.py
```

Override `DQ_CHROME` for another Chrome executable location, or `DQ_TEST_URL` for
another local port. The test requires the unchanged imported data. It intercepts tile requests with
a tiny test image, so automated pan/zoom never fetches real OSM tiles. A loaded
image or HTTP 200 alone does not establish that the real basemap is working. It generates temporary adventures and deletes only those it created,
including on failure. Screenshots go to `/tmp/dublinquest-{desktop,tablet,mobile}.png`,
not the repository. It checks the user journey, all three spatial controls,
responsive overflow, errors, guest isolation and CSRF; it is not a comprehensive
cross-browser, screen-reader or performance test.

## Verify real OpenStreetMap tiles

Open the application normally in Chrome and confirm visible Dublin streets,
river and labels, not yellow/black Access blocked images. In Developer Tools:

1. Select Network, leave **Disable cache unchecked**, then filter for `tile.openstreetmap.org`.
2. Open a tile request. Its HTTPS URL must use
   `https://tile.openstreetmap.org/{z}/{x}/{y}.png`.
3. Request headers should include `Referer: http://localhost:8000/` when using the
   documented local address. The document response header must be
   `Referrer-Policy: strict-origin-when-cross-origin`. Cross-origin referrers
   disclose only the origin, not page paths or query strings.
4. Inspect the tile Preview: a successful status can still contain a block image.
   Verify actual map imagery and visible OpenStreetMap attribution. Normal browser
   caching is left intact; the API helper's `cache: no-store` applies only to API
   requests, not Leaflet's image requests.

The original Django default `same-origin` suppressed the tile referrer. A
regression assertion checks the new response header; browser interaction tests
use mock tiles and do not claim to verify live imagery. Do not add cache-busting
parameters, spoof headers, proxy requests to evade restrictions, prefetch tiles,
or run automated real-tile pan/zoom scans. See the official
[OSMF Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/).

## Walking-route verification

The intended pedestrian-routing experience requires a valid HeiGIT/openrouteservice
key for street-following routes, walking distances and estimated durations. Follow
the [README key setup](README.md#running-locally), set `ORS_API_KEY` in the ignored
root `.env`, then run `docker compose up -d --wait web` so the container receives it.
Do not print resolved Compose configuration or share `.env`. With the key blank or
routing unavailable, quest generation, saving and progress still work, but only
straight-line connections are shown: these are not walking directions or reliable
walking distance/time estimates.

1. Generate the five-stop Thomas Moore/College Green example described above.
2. The stops and dashed fallback appear immediately, while **Calculating walking
   route…** and a spinner indicate the background request. Controls remain usable.
   The form discloses that coordinates are sent to HeiGIT through Django. On
   success, a solid coloured route and estimated distance/time become primary; the
   dashed connection is hidden. **View straight-line sequence** switches views
   without another routing request; **View walking route** switches back.
3. Our live verification returned **1608.1 m / 1157.8 s (19.3 min)** and 99 route
   vertices. Maximum waypoint adjustment was 2.99 m; Georges Quay was 0.53 m.
   Results can change with the provider's data. The pedestrian route followed mapped
   streets and south-bank quays rather than a direct diagonal across the Liffey.
4. Read the snapping/entrance disclaimer and any provider warning. The verified
   response warned that road-access-restriction extra information was unavailable.
   Markers stay at source coordinates; adjusted network positions are not verified
   entrances. Times exclude visits; this is not live turn-by-turn navigation.
5. Mark a stop visited. The selected route view should remain. Switch views, zoom
   and pan: none of these actions should make another walking-route request
   (check Network for `walking-route`). Open the same saved adventure: the cached
   result should display automatically without another request.
6. Regenerate or switch adventures: the previous overlay disappears, and routing
   loads automatically for the new selection. Switching back can reuse a cached
   result; regeneration invalidates the old one, even when the selected places
   are the same. A new request within 30 seconds can return the existing backend
   cooldown message and dashed fallback. Reloading discards page memory. Failed
   results are cached too; reload or regenerate later to retry.
7. Without a key, with an unreachable service or with an unroutable waypoint, expect
   an automatic fallback message and a fully usable dashed sequence, cards and progress.
   Automated tests cover these failures with mocks; do not deliberately spend live
   quota repeatedly testing provider failures.

All routing calls in `tests/browser/test_explore.py` are intercepted with mock
responses, just like OSM tiles. Backend routing tests mock the HTTP transport,
including invalid geometry, snapping, limits, timeouts, ownership and CSRF. The
single live verification is separate from regression tests. No routing SDK,
migration or external infrastructure is required.

Automatic-route regression checks hold a mocked response open to verify non-blocking
rendering, then test success, missing-key fallback, network errors, cached saved
loading, regeneration and ignored late responses. These checks consume no live
routing quota.

## Quest presentation and progression

- The builder has three steps: Choose your start, Pick your discoveries, Build your
  quest. The quest header shows the actual stop count, route type, distance/time
  and the saved checklist progress. Routing warnings and attribution remain visible;
  expand Route details & waypoint adjustments for snapping information.
- Next discovery and the Next stop card always identify the **first unvisited stop
  in the saved sequence**, never your GPS location. Show on map opens its marker.
- Mark the third stop before the first: the first remains next, while the third
  gains a Visited label. Mark the first to advance the next discovery. Unmark it
  to restore it. Labels and icons distinguish states as well as colour.
- Mark every stop to reveal Quest complete and hide Next discovery. Unmark any stop
  to hide completion and restore the first unchecked stop. All progress is
  explicitly self-reported; the app does not verify physical visits.
- At phone widths, use Map / Journey / Edit quest links. Visited controls and the
  next-discovery action have large touch targets. No drawer or overlay obscures
  the map, its controls or its attribution. Use keyboard Tab/Enter/Space too.

The browser regression covers these progression cases and automatic routing-cache
behaviour with mocked external services. The design was also inspected in headed
Chrome at 1440, 820 and 390 px, including reduced-motion preference, mobile links
and completion. This is a focused usability check, not a formal accessibility audit.

## Map/journey workspace and local autocomplete

1. Start at `/`. Type **Thomas Moo** and wait briefly: imported matches appear
   without pressing Search. Arrow Down/Up changes the active suggestion; Enter
   selects it; Escape dismisses it. Tab continues normal keyboard navigation.
   Queries are debounced by 300 ms, and late replies cannot replace newer results.
2. Search **Trinity College**. If there is no imported match, the empty state points
   to the separate popular shortcuts and map click. Select **Trinity College
   Dublin**, **St Stephen’s Green** or **Temple Bar** to use that reference location.
   These are not new imported attractions or verified entrances; sources are in
   DATA_SOURCES.md and linked beside the shortcuts.
3. Generate a quest. On desktop/tablet, the builder is replaced by the journey on
   the left; scroll it down and mark/unmark a stop. The right-hand map should remain
   visible, with route metrics/controls and attribution. Click a card or focus it
   and press Enter/Space: the matching marker opens and gains an orange outline.
4. Select **Edit quest**. Change categories/radius/stops/start, then choose
   **Regenerate this quest with edits** and confirm. The same saved quest gets the
   new criteria, stops and geometry through the existing API. **Build my quest**
   instead creates a new saved quest. **Return to saved quest** discards unapplied
   edits and restores its map/journey view.
5. **Spatial Tools** opens the builder's existing independent query controls.
   These searches and their GeoJSON layers still work. Rename, deletion and saved
   adventures remain available; detailed route information is below the journey.
6. At phone widths, Next discovery is just below the map. **Mark next stop visited**
   saves through the same stop checkbox handler; **Undo last mark** reverses it.
   Focus stays on a usable nearby control. **Full journey** opens the native details
   section for any stop, including out-of-order visits or unvisiting older stops.
   No drawer covers the map or attribution.
7. Reopen a saved quest and repeat progress changes. Automatic routing/cache reuse
   should remain unchanged. Normal mobile map height is at least 320 px; with
   desktop spatial results shown, the map and query results share the right panel.

The focused test uses mocked routing and tiles and removes only its temporary
adventure:

```bash
/tmp/dq-browser-env/bin/python tests/browser/test_workspace.py
```

Run it alongside the existing `test_explore.py` regression. Desktop scroll/save,
keyboard card focus, editor regeneration, mobile quick controls/full journey,
responsive overflow and saved-route caching are checked independently.

### Map progress and route legs

Generate a quest and open a numbered marker. Mark it visited from the popup; its number remains visible beside a checkmark. The first unchecked stop has an orange ring and arrow. Mark stops 1 and 3 out of order: only incoming legs Start → 1 and 2 → 3 turn grey; stop 2 becomes next. Undo a visit to restore that leg's colour. Journey cards and progress must agree. Expand “Leg colours” for numbered leg labels; grey indicates a destination reported visited, never verified travel.

Reopen the saved quest and check states persist. Visits, map pan/zoom and route-view toggles must not send another walking-route request (Chrome Network panel). Regeneration resets progress and invalidates the old route. Without routing, the dashed sequence remains usable. Shared mapped streets can overlap; hover a line for its leg label.

## PWA installation and offline testing

The PWA uses the existing Django/Leaflet interface. Service worker and manifest
implementation go beyond the supplied mobile lab's localStorage example to meet
CA2's chosen PWA option; no Cordova or new runtime framework is needed.

### Install and open

Use the reviewed PWA branch and rebuild with the README commands. On a desktop,
`http://localhost:8000/` is a secure-context exception suitable for development.
On a phone, use the actual deployed **HTTPS** URL. An HTTP LAN URL such as
`http://192.168.x.x:8000/` does not provide the required secure context. Do not
publish the local database or pgAdmin to make the app reachable.

- **Android Chrome:** visit the HTTPS site, allow the first online visit to finish,
  then use **Install app** if a browser prompt is offered. Otherwise use Chrome's
  menu → **Add to Home screen / Install**. Confirm and open the DublinQuest icon.
- **iOS Safari:** visit the HTTPS site, use **Share → Add to Home Screen**, keep
  **Open as Web App** enabled if offered, then **Add**. Open the new icon. Safari
  may offer instructions rather than Chrome's in-page installation prompt.
- Verify the name/icon, standalone window, portrait/landscape layout and map
  controls. Build a quest, use mobile next/undo/full journey, rename/regenerate
  with their existing confirmation dialogs, close/reopen and check saved progress.
  The installed app may have storage separate from the browser; it is not a
  cross-browser account or recovery mechanism. GPS permission is requested only
  when you explicitly choose **Start tracking** in a quest.

These are manual device checks, not claims that Android/iOS installation has been
performed. Install prompts and wording vary by browser/version. References:
[MDN installability](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Guides/Making_PWAs_installable),
[Apple Home Screen web apps](https://support.apple.com/guide/iphone/iphea86e5236/ios).

### Offline boundaries and updates

1. Visit online first. In Chrome DevTools → Application, inspect the manifest
   (192/512 PNG icons and standalone), active root-scoped worker and Cache Storage.
   Expect one `dublinquest-public-<version>` cache containing only allowlisted
   `/static/` URLs and `/offline/`. No root HTML, `/api/`, `/admin/`, CSRF/session
   responses, ORS results or external OSM URLs should appear.
2. Generate a temporary quest and mark one stop. Toggle network offline. The page
   shows a connection notice. Attempt another visit: saving fails visibly, with
   the original progress retained. Changes are not queued or silently synchronized.
3. Reload while offline: the branded generic page explains that quests/map data
   need connectivity. It must not display a previous guest's quest. Its styles and
   icon should load offline. It is not an offline map or saved-tour viewer.
4. Reconnect and use **Try again**. Reopen the saved quest: only successfully saved
   visits remain. Confirm normal searches, session ownership and walking fallback
   still work. DevTools **Bypass for network** must be disabled when testing the
   worker itself; inspect actual OSM tiles separately with normal browser caching.
5. For a subsequent reviewed release, the new worker waits while an old app window
   is open. An update notice offers **Update app**. Decline to continue; accept to
   reload, losing only unsaved form choices. A busy quest mutation blocks that
   reload until the action finishes. Closing all app windows also lets the new
   worker activate normally. Old caches with this app's public-cache prefix are
   removed; unrelated caches are retained.
6. If troubleshooting an old version, first inspect the worker/update notice.
   Unregistering the worker and deleting just its Cache Storage entry resets its
   offline assets. Do not clear cookies/site data casually: that can lose guest
   access. Rollback may present as another waiting app update; coordinate it with
   the deployment rollback guide.

The public asset URLs are hashed by WhiteNoise; the worker's cache version also
includes its own source and offline template. It does not force an automatic
reload during an active page. Online navigation is network-only, not cache-first.
Admin/login/health/API requests and all non-GET/external requests bypass worker
handling. `navigator.onLine` supplies only a connection hint; actual API failures
still use the existing error messages.

### Automated checks

Django tests run inside Docker:

```bash
docker compose run --rm -T web python manage.py test config.test_pwa --keepdb
```

For browser tests only, use an isolated host Python environment with Playwright
and an existing Chrome installation (these are not application dependencies):

```bash
python3 -m venv .venv
.venv/bin/python -m pip install playwright
.venv/bin/python tests/browser/test_pwa.py
.venv/bin/python tests/browser/test_explore.py
.venv/bin/python tests/browser/test_workspace.py
```

On Windows, use `.venv\Scripts\python.exe` and set `DQ_CHROME` to the actual Chrome
executable. `DQ_TEST_URL` defaults to `http://localhost:8000`; use only a test target
where temporary quest creation/deletion is approved. The PWA suite requires local
HTTP Docker: its loopback-only proxy simulates a worker release without changing
the application. No downloaded Playwright browser is necessary when Chrome is
available. The PWA suite uses a disposable
Chrome profile, real service workers and Cache Storage, real Django/PostGIS API
requests, and mocked OSM/routing responses. It cleans up only its own quest.

The tests cover manifest/icons, registration and scope, cached asset boundaries,
Chrome installability diagnostics, CSRF/ownership, progress, offline failure and
reconnection, worker updates and viewport changes. They do not prove physical
Android/iOS installation, native standalone behavior, live tile imagery, provider
availability, mobile battery performance or a deployed HTTPS trust boundary.

The PWA milestone passed 73 Django/PostGIS tests and the three browser suites
above on 7 December 2026; the later full regression results are recorded below. Chrome reported no manifest or installability errors.
The focused workspace suite uses reduced motion to measure settled map geometry;
the main browser suite retains normal motion. Desktop, tablet, mobile and landscape
checks passed with mocked tiles/routing. This Chrome build could not emulate
standalone display mode, so installation and standalone behavior remain device
checks.

## Live Adventure Mode — indoor demonstration

This feature applies the Lecture 8 geolocation watcher and Leaflet layer patterns
to the existing guest quest API. Django/PostGIS validates check-ins independently
of the browser's distance hint. It does not prove physical attendance. Use only a
temporary quest for the following demonstration; no outdoor travel is needed.

### Create a quest and obtain its real coordinates

1. Rebuild/start with `docker compose up -d --build --wait web`. Open Chrome at
   `http://localhost:8000/` (or the approved HTTPS deployment). Create a five-stop,
   2 km quest from the Trinity shortcut with several categories. Name it
   **Indoor GPS demo**. No location permission is requested until tracking starts.
2. Open DevTools → Console. Obtain this session's saved quest and its actual
   imported destination coordinates:

   ```javascript
   const demoList = await fetch('/api/adventures/?search=Indoor%20GPS%20demo').then(r => r.json());
   const demoQuest = await fetch(`/api/adventures/${demoList.results[0].id}/`).then(r => r.json());
   console.table(demoQuest.stops.map(s => ({
     stop: s.position, id: s.id, name: s.place.properties.name,
     latitude: s.place.geometry.coordinates[1],
     longitude: s.place.geometry.coordinates[0]
   })));
   console.log('Start lat/lng:', demoQuest.start.coordinates[1], demoQuest.start.coordinates[0]);
   ```

   If several quests share that title, use the ID of the intended result. These
   coordinates come from the real API, not a fictional landmark/test dataset.
3. DevTools menu → **More tools → Sensors** (or command menu → **Show Sensors**).
   Under Location, choose **Other / Custom location** and copy the start latitude
   and longitude separately. If an Accuracy field is offered, set it to **5** metres.
   Do not reverse latitude/longitude. Choose **Start tracking** and
   allow location access. Look for the blue dot/circle, reported accuracy, distance
   to next stop, and visited/total count. A change does not recenter the map;
   **Show my location** does that explicitly. Tracking stays on this page only.

### Distant, accurate and successful check-ins

4. Choose a distant destination from the table (check that its distance from the
   first stop exceeds 50 m). Set Sensors to those coordinates. Distance/marker
   should update, and **Confirm GPS check-in** should remain disabled. This avoids
   sending an obviously ineligible request. To demonstrate the independent server
   rejection once, use the same test guest session in Console:

   ```javascript
   const demoToken = (await fetch('/api/session/').then(r => r.json())).csrfToken;
   const demoFar = [...demoQuest.stops].sort((a,b) => b.distance_from_start_m - a.distance_from_start_m)[0];
   const rejected = await fetch(`/api/adventures/${demoQuest.id}/stops/${demoQuest.stops[0].id}/check-in/`, {
     method: 'POST', headers: {'Content-Type':'application/json', 'X-CSRFToken':demoToken},
     body: JSON.stringify({lat:demoFar.place.geometry.coordinates[1],
       lng:demoFar.place.geometry.coordinates[0], accuracy_m:5})
   });
   console.log(rejected.status, await rejected.json());
   ```

   Expect 400 with `outside_check_in_radius` and no progress change, provided the
   selected points are more than 50 m apart. This calls the normal secured API;
   there is no bypass/simulation endpoint.
5. In Sensors, move to the first stop's actual coordinates. Chrome's reported
   accuracy must be at most 25 m, and **distance + accuracy <= 50 m**. The browser
   exposes its accuracy value in the live panel. Set Sensors accuracy to 5 m where
   available; older versions may not offer accuracy editing. If their reported
   accuracy is too poor, use the automated command below rather than weakening
   production validation. It controls accuracy reproducibly.
6. Choose **Confirm GPS check-in**, accept the confirmation and inspect the
   Network response. Expect 200 with `check_in.recorded:true`, one visited stop,
   its emerald/checkmarked marker, changed route-leg style when walking routing is
   available, and the next destination. Walking routing must not run again.
7. Copy each next stop's coordinates into Sensors and repeat until complete.
   Refresh, reopen the saved quest and check the same progress. Tracking does not
   resume automatically. Repeat requests do not create extra visits or replace
   the original timestamp. Manual undo/mark still works, including out of order.

### Failure, permission and lifecycle checks

- Stop/start tracking: only one location dot/watcher should exist. Move/pan normally;
  automatic updates must not steal the map view. Editing, regeneration, changing
  quests or hiding the page stops tracking and clears the old fix. Start again
  explicitly after returning. No background tracking is provided.
- Sensors **Location unavailable** should show an error without breaking the map
  or manual progress. To test denial, stop tracking, block Location in Chrome's
  site controls, reload/open the quest, then start. Expect permission feedback and
  working manual visit controls. Restore permission afterwards.
- Poor accuracy disables check-in; a fix older than 30 seconds cannot be used by
  the UI. The server rejects poor accuracy and uncertain/distant requests regardless
  of what the UI shows. GPS can be spoofed; the confidence rule is a conservative
  reported-uncertainty check, not a guarantee of position or access.
- Disconnect the network and attempt a save: existing error handling must retain
  the last saved progress. The PWA never queues check-ins, stores GPS fixes or
  caches API responses. Its generic offline page remains unchanged.
- On Android Chrome and iOS Safari/installed PWA, manually check permissions,
  portrait/landscape, controls, foreground resume and accuracy behavior. Desktop
  emulation does not establish real-device GPS quality, battery use or background
  behavior. HTTPS and a reachable approved deployment are needed on phones.

### Single-command automated indoor demonstration

With populated Docker running and the optional Playwright environment above:

```bash
.venv/bin/python tests/browser/test_live.py
```

Windows: `.venv\Scripts\python.exe tests/browser/test_live.py`. Set `DQ_CHROME` if
Chrome is elsewhere; `DQ_TEST_URL` defaults to localhost. Run only against an
approved test target. The test creates temporary guest quests, reads their real
attraction coordinates, grants/denies browser permission and emulates position
changes through Playwright. Tiles and routing are mocked; check-ins reach real
PostGIS. A test-only wrapper counts native watches and triggers the timeout
callback. It also checks inaccurate/invalid/outside requests, CSRF/ownership,
duplicate timestamps, complete progress, refresh, manual fallback, switching,
regeneration and responsive controls. Finally it deletes only quests it created.

Focused backend tests run in an isolated test database:

```bash
docker compose run --rm -T web python manage.py test adventures.tests.test_check_in config.tests.CheckInConfigurationTests --keepdb
```

Reported GPS fixes remain transient. Gamification now adds a nullable current
GPS-confirmation timestamp beside the progress timestamp, plus permanent discovery
rewards; reopening shows GPS-assisted confirmation where evidence exists. Older
visits retain no inferred GPS method. Neither reward rows nor stop timestamps
store submitted coordinates. See the reward tests below.

Browser references: [MDN watchPosition](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation/watchPosition)
and [Chrome Sensors](https://developer.chrome.com/docs/devtools/sensors/).

Verified locally on 7 December 2026: all 83 Django/PostGIS tests and all four
browser suites passed with real
local APIs and mocked tiles/routing, including GPS check-ins while controlled by
the service worker. The live suite completed a real five-stop quest, tested stale
fixes and stopping tracking during a pending check-in, and removed only its own
quests. The main suite now waits for smooth scrolling to settle before measuring
map stability; its visibility assertions and normal-motion preference are retained.
Physical-device GPS, installed standalone behavior and public cloud ingress remain
manual checks.

## XP and achievements

Apply the normal migrations before running the new code. This release adds
`adventures/0002_guest_rewards`, without changing the snapshots or spatial schema.

1. In a fresh test browser session, open **Discoveries** in the main navigation. Expect 0 XP and
   four locked cards, with visible progress/targets. A second guest must see its
   own zero totals rather than another guest's rewards.
2. Create a five-stop quest and manually mark/undo a stop. Its quest progress
   changes, but XP remains zero. The card identifies manual/earlier progress.
3. Use the indoor GPS procedure above at the next stop. A successful first unique
   discovery earns 10 XP, unlocks First Steps and displays confirmation in the
   quest header. The card/popup identifies GPS-assisted confirmation, without
   claiming attendance proof. Repeating the same stop earns no extra XP.
4. GPS-confirm five unique public artworks: Art Hunter unlocks. `street_art` does
   not count towards this badge. An all-GPS quest unlocks Quest Complete and adds
   25 XP once. Five unique GPS stops therefore earn 50 XP, plus that first 25 XP
   bonus. A valid one-stop quest also qualifies for the one-time bonus.
5. GPS-confirm ten unique attractions overall: Dublin Explorer unlocks. Threshold
   badges have no extra XP bonus. Counts use unique Place IDs, with category at
   first award time. Existing data may contain nearby/distinct source records;
   this is not a new physical-world entity-deduplication algorithm.
6. Undo/recheck, repeat locations in a second quest, regenerate and delete quests.
   Earned totals and unlock timestamps stay unchanged unless a genuinely new
   attraction earns XP. The first-completion bonus never repeats. Manual completion
   does not earn the GPS completion badge; undo a manual stop and GPS-confirm it
   if you want to earn its GPS reward through the interface.
7. Refresh/reopen and verify totals, cards and achievements persist in the same
   guest session. Clear/block location permission and verify manual progress still
   works. On mobile, check the dedicated achievement screen, readable progress
   and large visit controls. Rewards API errors must not block quest creation;
   Refresh rewards retries the read. No private reward response enters Cache Storage.

Focused isolated-database backend checks:

```bash
docker compose run --rm -T web python manage.py test adventures.tests.test_rewards adventures.tests.test_check_in --keepdb
```

The optional browser test uses the same Playwright setup as above:

```bash
DQ_TEST_URL=http://localhost:8001 .venv/bin/python tests/browser/test_rewards.py
```

Use the URL of a **separate populated disposable local test deployment**; port 8001
is an example, not a second service in the shipped Compose file. In PowerShell,
set `$env:DQ_TEST_URL` first and use `.venv\Scripts\python.exe`. The test uses
real imported public-art/heritage coordinates, simulated browser GPS and mocked
tiles/routing. It checks all four unlocks, manual/no-XP, duplicates across quests,
undo, regeneration, deletion, persistence, isolation and responsive cards.

Reward rows intentionally outlive quests. This also applies to the existing live
browser suite, which now earns rewards while testing GPS. These suites delete only
their temporary quests; run them against disposable data so lasting test rewards
do not enter a development/assessment guest history. There is no public reset or
simulation endpoint. Repeated cookie resets create new guest identities; without
accounts/device attestation, the system cannot enforce one identity per person or
prove that coordinates are genuine. Losing the session loses access, not records.

Verified locally on 7 December 2026: all 94 Django/PostGIS tests passed, including
concurrent awards across quests, database uniqueness, transactional rollback and
older-worker timestamp recovery. All five browser suites passed against a separate
populated local browser database (exploration, workspace, live, PWA and rewards).
The rewards suite also verified API-outage recovery. Tiles/routing were mocked;
desktop, tablet and mobile reward panels were inspected. The disposable browser
container/database were removed after testing. Original development quests and
timestamps retained their pre-migration digest, with no test rewards left there.
This verifies the feature locally, not a new Render release or physical-device
standalone/GPS behavior.


## Activity navigation and map-first layout

- Use **Explore**, **My Quests**, **Discoveries** and **Spatial Tools** with
  both mouse/touch and keyboard Tab/Enter. The current link is identified with
  `aria-current`. Only the relevant side panel is displayed; navigation retains
  the same Leaflet map and does not reload the page or request walking routes.
- Desktop/tablet: scroll the quest journey and change progress while the map
  stays visible. Open a saved quest, visit Discoveries, then return to Explore:
  the active quest, progress and cached route should still be present.
- Mobile: Saved quests and Discoveries use focused screens. Explore keeps a
  320 px or taller map with next-stop visit/undo controls immediately below its
  route summary; tracking and check-in share that same next-stop area. The compact
  overview stays above the map. Full journey opens
  the ordered cards. Edit quest returns to the builder without losing the save.
- Start tracking, switch to another activity and return. Tracking must have
  stopped; restart explicitly. No location watcher should remain hidden behind
  another activity. Route details, provider attribution and privacy limits remain
  available. Open **About** for dataset attribution.
- Verify 1440, 820, 390 and 320 px widths, plus phone landscape. Check map fit,
  keyboard focus, touch targets, dialog confirmation and no horizontal overflow.

The workspace suite now covers activity navigation, keyboard activation, focus,
map reuse and cached-route preservation as well as scroll/progress behaviour.
All five browser suites use the real local API, with tiles and routing mocked.
Use a disposable populated database for GPS/reward suites: earned rewards
intentionally survive deletion of temporary adventures.


Redesign verification on 7 December 2026: all 94 Django/PostGIS tests and all
five browser suites passed against the final frontend. The browser checks covered
activity navigation, keyboard focus, map reuse, all three spatial operations,
quest editing/progress, cached routing/fallback, GPS check-ins, rewards and PWA
offline/update behavior. Desktop/tablet workspace height and phone/landscape
horizontal overflow were checked. Screenshots in `/tmp/dq-workspace-*.png` and
`/tmp/dq-rewards-*.png` were inspected with mocked tiles/routing; they are test
captures, not evidence of live map/provider availability. Physical Android/iOS
installation, standalone behavior and a new Render release remain manual checks.
Original development counts and the saved-adventure checksum were unchanged.


## Visit wording and visual refinement

- Mark itinerary Stop 1 visited: **UP NEXT · STOP 02** must name the second stop.
  The description says **Next unvisited stop**, not “First stop”. Marking later
  stops out of order must keep the earliest unvisited stop next; undoing Stop 1
  returns it to **UP NEXT · STOP 01**. Reload/open another saved quest and verify
  labels against that quest's persisted state.
- Manual/earlier visits show **Manual / earlier visit · no current GPS check-in**;
  successful GPS-assisted visits show **GPS-assisted check-in · reported position**.
  Old visits cannot be retrospectively classified more precisely. Open Full
  journey on mobile to inspect method labels. GPS checks validate reported
  coordinates, not physical attendance. Both methods advance quest progress.
- All stops visited hides Up next and shows Quest complete with the number of
  current GPS-assisted check-ins. Undoing a visit restores the correct next stop.
- Repeated rewarded check-ins show a brief **no extra XP** notification outside
  the quest header. It expires after eight seconds or can be dismissed. XP totals
  and achievement unlocks remain persistent in Discoveries. Errors remain visible.
- Review the system-serif display headings, warm ivory surfaces, forest controls
  and connected itinerary at 1440, 820, 390 and 320 px. Descriptions/source links
  remain under About this stop. No external fonts or new UI libraries are needed.

Test captures use mocked tiles/routing and real local API responses:
`/tmp/dq-refined-initial.png`, `/tmp/dq-workspace-desktop.png`,
`/tmp/dq-workspace-tablet.png`, `/tmp/dq-workspace-mobile.png`,
`/tmp/dq-refined-live.png`, `/tmp/dq-refined-complete.png` and
`/tmp/dq-rewards-390.png`. These are layout evidence, not live routing/tile or
physical-device verification.


Refinement verification on 7 December 2026: 94 Django/PostGIS tests and all five
browser suites passed. Added assertions cover manual/GPS labels, next-stop wording,
completion method counts, saved-quest restoration/switching, and reward notification
dismissal/expiry. Desktop, tablet, mobile and landscape checks passed. The captures
above were visually inspected; all original development counts and the saved-quest
checksum were preserved. Physical-device PWA and Render checks remain manual.


## Viewport workspace and app navigation

The current viewport workspace replaces the earlier vertically stacked layout.
Normal document scrolling should remain zero; only the selected content panel,
route information or attribution dialog scrolls.

1. Test 1440 × 900, 1366 × 768 and 768 × 1024. Navigation, current quest title,
   progress, next destination and tracking/manual action must be visible without
   document scrolling. Itinerary opens all stops in the internal quest region.
2. Test 390 × 844 and 375 × 667: bottom navigation stays above the device safe area.
   Map expands the map; Next stop expands the active quest; Itinerary opens all
   stops; Plan quest opens the builder. GPS and manual actions remain in the
   panel footer. Starting tracking opens the phone's quest detail view. Tap the
   destination name to open its map marker; popups expand Map view automatically.
3. Test 844 × 390 landscape and reduced CSS viewport sizes such as 960 × 600.
   Secondary summary text is reduced; remaining content scrolls internally.
   Also manually test Chrome's 125%, 150% and 200% browser zoom and larger device
   text settings. Reduced-viewport automation is not proof of actual browser zoom.
4. Scroll Discoveries down, switch to My Quests and back: Discoveries starts at
   the top. Switching Map/Next stop/Itinerary must not request routing again.
   Regeneration still invalidates the route, as before.
5. The builder submit button stays visible while its fields scroll. Route
   limitations, provider attribution, leg colours and the route-view switch are
   inside Route info & leg colours. About opens a bounded native dialog: scroll,
   close with its button or Escape, and check focus returns to About.
6. Check primary controls with a reward notification visible: it must not cover
   tracking/visit actions. Errors stay visible. Permission denial and offline
   operation must preserve manual use and existing progress rules.

Run the existing five suites and the additional viewport suite against a disposable
populated test database (provider traffic is mocked):

```bash
DQ_TEST_URL=http://localhost:8001 .venv/bin/python tests/browser/test_app_workspace.py
```

`tests/browser/ui.py` navigates the actual Map, Next stop, Itinerary and route-info
controls before inspecting contextual content. It does not expose hidden controls
by editing the DOM. Existing regression assertions are retained; short-height map
checks use the available viewport rather than demanding a 240 px map plus chrome
inside a 390 px-high landscape window. Additional assertions check zero document
overflow, unobscured primary actions, focus and access to secondary content.

Review captures: `/tmp/dq-app-initial.png`, `dq-app-desktop.png`,
`dq-app-laptop.png`, `dq-app-tablet.png`, `dq-app-mobile.png`,
`dq-app-small-mobile.png`, `dq-app-landscape.png`, `dq-app-itinerary.png`,
`dq-app-discoveries.png` and `dq-app-spatial.png` (all under `/tmp`). Tiles and
walking geometry are mocked; these verify layout, not provider availability.


Viewport release verification on 7 December 2026: all 94 Django/PostGIS tests and
all six browser suites passed on the final implementation. Actual DOM hit-testing
checked unobscured primary actions and navigation; screenshots were inspected at
the listed sizes. Marker fit, mobile GIS result limits, dialog/focus behavior,
GPS/manual progress, rewards, sessions/CSRF, routing fallback/cache and PWA
boundaries remained passing. Two concurrent Chrome startup stalls were interrupted;
the final suites ran successfully in smaller batches. Actual desktop zoom,
physical Android/iOS standalone behavior and a new Render release remain manual
checks. No live routing calls were made; original development data was preserved.

## Time-based adventures

After building this version and applying migrations, select Trinity College,
choose **Explore by Time**, select 45 minutes, choose street art/public art/heritage
and request four stops. Build the quest. Expect a saved route only after the full
walking + visiting + buffer estimate fits 45 minutes. Exact stops/times depend on
the live provider and database, not the illustrative values below.

Check the compact breakdown, then Route info → Hide/Show reachable area. The
isochrone is a candidate boundary, not the full-tour validation. Toggle route views,
mark/undo visits, reopen the saved quest and reload: its validated route/estimates
should restore without a new Directions request. Check GPS and rewards normally.
Edit/regenerate with reset confirmation; switch to distance mode and verify the
time overlay disappears. Test desktop and mobile Map/Next stop/Itinerary/Plan quest
navigation. Provider failures should keep the builder/current quest usable and
suggest distance planning, never claim an unvalidated time budget fits.

For deterministic browser testing, create a **separate disposable** PostGIS database
whose name starts `dq_time_`, initialize PostGIS as an administrator, then migrate
and run the four standard imports against it using `DATABASE_NAME`. Never use the
normal or cloud database. Start the fixture app, after building the web image:

```bash
docker compose run -d --name dq-time-browser -p 127.0.0.1:8001:8000 -e DATABASE_NAME=dq_time_workspace -e ORS_API_KEY= web sh -c 'python manage.py collectstatic --noinput && python tests/browser/time_server.py'
DQ_TEST_URL=http://localhost:8001 python tests/browser/test_time_adventures.py
```

The host test runner needs Playwright and Chrome as described earlier. The explicit
`time_server.py` entrypoint refuses a non-`dq_time_` database. It mocks outbound ORS
responses only; the UI, sessions, CSRF, PostGIS selection, saving, progress and GPS
validation are real. No test provider switches/endpoints exist in the production
application. For the other six suites, use the same test URL. Stop/remove only this
test container afterwards; do not delete the regular database or volumes.

A limited live check on 7 December 2026 used Trinity College, four requested stops
and street_art/public_art/heritage with 45 minutes. ORS returned 676 seconds walking
and 938.9 m; 1,140 seconds of assumed visits plus 120 seconds buffer yielded
1,936 seconds (32.3 minutes). Stops were Normal People, Thomas Moore Statue, Henry
Grattan Statue and Freemasons Hall. This was a real provider measurement, queried
without saving a quest. Browser fixtures instead return 600 seconds/1,400 m and
draw straight test geometry; screenshots from those runs are not real walking
network evidence. Account quotas and physical outdoor completion times are not
validated by these tests.

Final local verification (7 December 2026): 106 Django/PostGIS tests passed and
all seven browser scripts passed against the isolated fixture app, including the
existing adventure, workspace, Live Adventure, PWA, rewards and viewport suites.
The new time suite covers mode changes, estimates, overlay controls, saved/reloaded
route reuse, GPS, manual progress, regeneration and provider-error feedback.
Desktop 1366×768 and mobile 390×844 captures were inspected; the existing viewport
suite also exercised its desktop/tablet/mobile/landscape sizes. The captures at
`/tmp/dq-time-desktop.png` and `/tmp/dq-time-mobile.png` use mocked tiles/routing.
Django checks, migration consistency, API schema validation, dependency and Compose
checks passed; HTTPS configuration checks passed with two existing explicit
silences. One Chrome startup stalled and was stopped before the successful serial
runs. Physical-device GPS/installation and a Render release remain manual checks.

### Time-budget quality comparison

Check that the time breakdown includes unused minutes, including when reopening
an older saved time quest. Only new generation/explicit regeneration uses the
improved search; existing stops and progress must remain unchanged.

The read-only comparison script below uses the imported attractions, but **all
provider results are mocked**. It compares the original e52a00b count/acceptance
loop with the improved search at both St Stephen's Green and Trinity College:

```bash
docker compose run --rm -T -e DATABASE_NAME=dq_time_workspace web python manage.py shell -c 'exec(open("tests/browser/evaluate_time_quality.py").read())'
```

Use the isolated populated test database described above. The mock uses a circular
isochrone and synthetic walking distance/time solely inside test tooling; these
are never production fallbacks. Request counts include one isochrone. Millisecond
measurements cover local computation/database work, not real provider latency.

Measured comparison (7 December 2026; mocked provider, real imported data):

| Start / budget | Previous minutes / stops / used | Improved minutes / stops / used | Requests before → after |
|---|---|---|---|
| St Stephen's / 15 | 13.0 / 1 / 86.5% | 13.0 / 1 / 86.5% | 3 → 4 |
| St Stephen's / 30 | 22.9 / 2 / 76.3% | 22.9 / 2 / 76.3% | 2 → 4 |
| St Stephen's / 45 | 22.9 / 2 / 50.8% | 44.6 / 4 / 99.1% | 3 → 4 |
| St Stephen's / 60 | 57.6 / 5 / 96.0% | 57.6 / 5 / 96.0% | 2 → 2 |
| Trinity / 15 | 8.0 / 1 / 53.3% | 8.0 / 1 / 53.3% | 3 → 4 |
| Trinity / 30 | 24.9 / 2 / 83.1% | 24.9 / 2 / 83.1% | 3 → 4 |
| Trinity / 45 | 24.9 / 2 / 55.4% | 39.8 / 4 / 88.4% | 3 → 4 |
| Trinity / 60 | 47.6 / 5 / 79.4% | 52.1 / 5 / 86.9% | 2 → 4 |

No improvement was measured in five of these eight cases. On this run, new local
computation/database times were 96–196 ms versus 66–224 ms previously; individual
changes ranged from −64 to +118 ms. These are single-run, mocked-network timings,
not a robust performance benchmark. Real latency also includes any extra provider
calls; the worst-case limit remains one isochrone plus three Directions calls.

A separate **live** read-only check reproduced the reported St Stephen's Green
quest (heritage + street art, five requested stops, 45 minutes). Its saved baseline
was 1,254.7 seconds / two stops (20.9 minutes, 46.5%). Reusing its saved isochrone,
the new algorithm validated four stops at 2,567 seconds (42.8 minutes, 95.1%):
827 seconds walking + 1,620 seconds visits + 120 seconds buffer, leaving 133 seconds.
The stops were Newman House, Newman University Church, Stephens Green- Then and
Now', and Mansion House. Three live Directions calls (five stops, four stops,
then a five-stop alternative) took 0.778 seconds overall. The old execution path
used two Directions calls; its original latency was not recorded, so no measured
live latency difference is claimed. No new isochrone was requested, and no existing
quest or progress was updated. These live measurements differ from the mock table.

Quality-change verification: all 111 Django/PostGIS tests and all seven Chrome
browser suites passed against the isolated database/provider fixture app. This
includes intermediate counts, nearby alternatives, unchanged/bounded cases,
optional-provider-failure recovery, deterministic selection, unused-time display,
distance planning, GPS/rewards, saved restoration, PWA and viewport regressions.
The current desktop/mobile captures were inspected. No model/migration/dependency
changes were needed. The original database and four dataset snapshots were
preserved. These local checks do not certify a new Render release or physical
outdoor completion times.

### Back to planning

The secondary **← Back to planning** button above the green quest heading clears
only the active workspace and returns to a fresh planner. It does not mutate the
saved quest; reopen it from My Quests to restore progress. **Edit quest** retains
its existing regenerate/return behaviour. Verify this on desktop and mobile,
including leaving while walking routing is pending and reopening a cached route.
The focused regression script is `tests/browser/test_planning_navigation.py`;
run it with `DQ_TEST_URL` against the isolated fixture app described above.

## Three-step planner checks

- On a new page or after **Back to planning**, only **Choose your start** appears.
  Continue remains disabled until a location is selected and the session is ready.
- Continue opens **Pick your discoveries**. An empty category selection or stop
  count outside 1–10 keeps this step open with validation feedback.
- Step 3 summarises the start, categories, distance/time choice and maximum stops.
  Go Back twice and forward again: choices and the optional name should remain.
- **Edit quest** starts at Step 1 with saved values. Returning to the saved quest
  discards unapplied changes; regeneration still requires confirmation.
- Check keyboard focus, the current-step indicator and footer controls on desktop,
  tablet and mobile. The map remains available through the existing Map control.

Automated planner check (against the disposable `time_server.py` test server):

```bash
DQ_TEST_URL=http://localhost:8001 python tests/browser/test_planning_steps.py
```

## Current-location starting points

Step 1 offers **Use my current location**, **Choose on the map** and **Search for a
place**. Search still covers imported destinations only; Trinity College is a
popular reference shortcut, not an external geocoding result.

- Click **Locate me** and allow location permission. Expect a selected start,
  reported accuracy, an S marker and enabled Continue. This is a one-time position
  request, not live tracking or a GPS check-in. No quest is saved until Build.
- Deny permission or disable device location: feedback should offer map/search
  alternatives. Timeout, unavailable and unsupported browsers also keep these
  alternatives usable. Location needs HTTPS or localhost.
- Choose another start while a location request is pending: the late fix must not
  override it. Back/Continue retains the selected coordinate.
- The map heading changes after selection. **Show start** recentres the chosen
  point; **Fit results** appears when quest/spatial layers exist. With no start or
  results there is no fit control.
- Step 3 says **Your quest will be saved automatically. No account needed.** The
  adventure is stored server-side and accessed through the existing guest session.

```bash
DQ_TEST_URL=http://localhost:8001 python tests/browser/test_start_location.py
```

This test uses browser-emulated coordinates from an imported attraction and mocked
routing/tiles. It does not measure real device GPS accuracy.
