# Using and testing DublinQuest

Complete the [local setup](README.md#running-locally), including migrations and
all four imports. Rebuild after changing templates or static assets:

```bash
docker compose up -d --build --wait
```

Open http://localhost:8000/. The public deployment is
https://dublinquest.onrender.com; its deployed SHA must be checked in Render.
Use a disposable local database for automated tests, not the public deployment.

## Planner, map and saved quests

1. In Explore, Step 1 offers **Locate me**, **Choose on map** and imported-place
   search. Locate me requests one position; it does not start tracking. Search
   **Thomas Moo**, use Arrow Up/Down and Enter to select a suggestion, or Escape
   to dismiss. Suggestions cover imported places, not arbitrary addresses.
   Trinity College, St Stephen’s Green and Temple Bar are separate reference
   shortcuts, not imported destinations or verified entrances.
2. Continue to Step 2. Choose categories, **Distance**, **2 km** and **5 stops**.
   Continue to Step 3, review the summary and optionally name the quest. Back
   retains choices. Nothing is saved until **Build my quest**.
3. Expect the start marker, numbered stops, radius and route. The Itinerary lists
   stops in API order; selecting a card or its map action highlights its marker.
   Source descriptions and attribution are under **About this stop**.
4. Visit Stop 3 before Stop 1. Only Stop 3 and its incoming walking leg become
   completed; Stop 1 remains next. Undo visits and confirm markers, cards, progress
   and next discovery agree. All visited reveals completion; undo restores the
   next unvisited stop. Progress is user-reported, not proof of attendance.
5. Open My Quests. Reload and reopen the saved quest: progress must persist.
   Ordinary tabs share the guest session; a separate private browser must not
   retrieve the quest. Clearing/expiring cookies loses access, not database rows.
6. **Back to planning** clears the active workspace, markers and route without
   deleting the saved quest. **Edit quest** instead retains criteria for editing;
   Return discards unapplied edits. Regeneration keeps the quest ID but replaces
   stops and resets progress after confirmation. Rename leaves progress intact.
   Delete removes the quest, not its attractions or earned rewards.

Desktop keeps an internally scrolling context panel beside the map. Mobile has
Explore/My Quests/Discoveries/Spatial Tools navigation and Map/Next stop/Itinerary
views plus Plan quest. Each mobile view fills the content area: the map is hidden
in Next stop, Itinerary and Plan quest. Visit/tracking controls belong to Next
stop; the Itinerary has its own scrolling list. Desktop keeps its original tabs.
Visit and tracking actions remain outside the scrolling quest content.
Check 1440, 820, 390 and 320 px widths and phone landscape: no page overflow,
covered controls or hidden attribution. Use Map for a larger map when needed.
Check Tab/Shift+Tab, Enter/Space, visible focus, dialog Escape, search suggestions
and announced feedback. These checks are not an accessibility certification.

## Demonstrate all three spatial operations

Spatial Tools uses the builder’s selected start, radius and categories. It is
independent of adventure generation; Clear layer removes results, not saved data.

| Control | Expected behaviour | PostGIS operation |
|---|---|---|
| Find nearby places | Matching categories within the radius, ordered by distance | `ST_DWithin` and `ST_Distance` |
| Find parks overlapping radius | Boundaries intersecting the buffered area | `ST_Buffer` and `ST_Intersects` |
| Find places inside a park | Search Merrion and select Merrion Square; public art gives nine places with the bundled data | Boundary-inclusive `ST_CoveredBy` |

Containment requires a non-park category. Searches follow API pagination;
place-name suggestions show up to 20 results and ask users to refine broad input.
See [API examples](API.md#manual-testing-guide--places-and-parks) for exact requests.

## Walking-route verification

A valid server-side ORS key is required for real pedestrian geometry and estimates.
Distance quests render immediately and request walking routes in the background.
Check loading, coloured legs, walking distance/time, waypoint adjustments and the
straight-line view switch under **Route info & leg colours**. Attraction markers
must not move. Visit updates, view changes and cached reopening must not reroute.
Regeneration invalidates the page cache; reloading discards it for distance quests.

Without a key, on a provider failure or excessive snapping, distance quests retain
the dashed sequence with an explanation. It is not a walkable path and gives no
walking duration. Time quests retain their validated route in the database and
restore it without another external request. Automated tests mock provider replies;
they do not establish actual street access, entrances or outdoor walking times.

For one limited live check, generate a distance quest from Thomas Moore near
College Green with five stops and 2 km. Inspect the returned route around river
crossings and Georges Quay; review reported snapping. Times exclude attraction
visits. Do not repeatedly regenerate just to test the external service.

## Time-based adventures

In Step 2 choose Time and 15, 30, 45 or 60 minutes. ORS supplies the reachability
isochrone; PostGIS selects candidates and Directions validates walking plus assumed
visits plus the two-minute buffer. Check the reachable-area toggle, time breakdown,
actual stop count and unused time. A bounded search may return fewer stops.

Reopen/reload a saved time quest: its validated route and estimates must restore.
Switch to distance mode through Edit and regenerate: time metadata and isochrone
must disappear. Missing access, quota/network errors or no fitting itinerary must
report a useful error rather than saving an unvalidated time quest. Existing
quests must remain intact. Assumptions are in [ARCHITECTURE.md](ARCHITECTURE.md#time-based-adventure-planning).

## Live Adventure Mode — indoor demonstration

Use a disposable local target for check-in demonstrations that create reward rows.

1. Generate a quest from the Trinity shortcut. Open its GET response in browser
   Network tools, or use the API guide’s session helper. For each stop, read
   `place.geometry.coordinates`: the order is **longitude, latitude**.
2. Open Chrome DevTools → More tools → Sensors. Choose a custom Location and enter
   the actual first stop’s latitude/longitude in the correctly labelled fields.
   If Accuracy is offered, use 5 m. No sample attraction coordinate is invented.
3. Choose Start tracking. A blue dot/accuracy circle, reported accuracy and distance
   appear. Show my location recentres explicitly; normal updates do not recenter.
4. To demonstrate rejection, select the coordinates of a distant stop from this
   quest. Confirm check-in is disabled. To demonstrate the server independently,
   use the API check-in example with those same distant coordinates: expect 400.
5. Move the simulated location to the first stop. With a recent accurate fix,
   Confirm GPS check-in becomes available; accept the confirmation. Expect updated
   progress, next stop, marker, leg colour and GPS-assisted method label.
6. Repeat at the remaining real stop coordinates. Repeated check-ins must not add
   progress or XP. Reload/reopen to verify persistence; manual undo remains usable.
7. Stop/restart tracking and switch quests or activities. Only one watcher may run;
   old fixes must not enable a new quest’s check-in. Hiding the page stops tracking.
8. Reset/deny location permission and try again. The error must leave manual visits
   available. Test timeout/unavailable states through the automated suite.

The server requires **distance + reported accuracy ≤ 50 m**, accuracy ≤ 25 m.
Limits are configurable. GPS fixes are not persisted; progress and method timestamps
are. Browser geolocation can be spoofed, so this validates a reported position,
not physical attendance. Emulation does not establish real-device GPS accuracy.

## XP and achievements

Discoveries shows 10 XP per unique GPS-assisted Place and progress towards First
Steps (1), Dublin Explorer (10 unique places), Art Hunter (5 public artworks,
excluding street art), and Quest Complete (all current stops GPS-assisted).
The first all-GPS completion gives a one-time 25 XP bonus.

Check manual completion earns nothing, repeated attractions across quests earn
nothing extra, undo/regeneration/deletion retain earned history, and another guest
has an independent summary. Manual and GPS-assisted progress remain distinguishable.
Reward notices expire or can be dismissed; XP remains visible in Discoveries.

## PWA installation and offline testing

- Android Chrome: open the HTTPS application and use Install app or the browser’s
  Install/Add to Home screen menu. iOS Safari: Share → Add to Home Screen; keep
  Open as Web App enabled if offered. Launch the new icon and check standalone
  layout, portrait/landscape, controls and saved quests. Installed-app storage may
  be separate from the browser’s session. These are instructions, not a claim that
  physical-device installation has been verified.
- Location permission may be requested by Locate me or Start tracking. It is not
  needed for ordinary planning or manual progress. HTTP localhost is suitable for
  desktop testing; ordinary HTTP LAN addresses are not secure contexts.
- In DevTools Application, inspect the manifest, root-scoped worker and Cache
  Storage. Only allowlisted public assets and the generic offline page belong
  there: no API, session, admin, routing, rewards or bulk OSM tile responses.
- Go offline on an open quest and attempt a visit. Failure must not falsely show
  saved progress. Reload: expect the generic offline page, not cached private
  quest HTML. Reconnect and reopen the quest to recover saved progress. Offline
  mutations are not queued.
- For a new asset release, leave two tabs open until both offer an update. Decline
  in one tab and confirm it stays usable. Accept in the other: that tab reloads;
  the first must lose its stale notice without losing unsaved choices. Busy actions
  must finish before update acceptance. Updates must not cache private content.

## OpenStreetMap tile check

Automated suites use tiny mock tiles. A loaded image or HTTP 200 is not evidence
of genuine map imagery. In a normal browser, verify visible Dublin streets and
inspect a tile Preview in Network tools. The URL must be
`https://tile.openstreetmap.org/{z}/{x}/{y}.png`, with OSM attribution and a Referer
identifying the site origin. Django sends `strict-origin-when-cross-origin`;
normal browser caching is preserved. Do not bulk-download tiles or bypass blocks.
See the [official tile policy](https://operations.osmfoundation.org/policies/tiles/).

## Automated tests

### Django/PostGIS

Use the separate restricted-role test database described in
[DATABASE_SCHEMA.md](DATABASE_SCHEMA.md). Never run tests against Render:

```bash
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < scripts/create_test_database.sql
docker compose run --rm -T web python manage.py test places adventures config --keepdb --verbosity 1
```

### Disposable browser target

Playwright is optional host test tooling, not an application dependency. Use an
existing environment or create one; Google Chrome is required. Set `DQ_CHROME` to
its executable path if it differs from the macOS default.

```bash
python3 -m venv /tmp/dq-browser-env
/tmp/dq-browser-env/bin/pip install playwright
```

Create a separate local database, never reset the normal one. If reusing this
name, verify that it is already disposable; choose a different `dq_time_` name
otherwise. The following Bash commands do not remove records:

```bash
docker compose build web
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v app_user="$DATABASE_USER"' <<'SQL'
SELECT format('CREATE DATABASE %I OWNER %I', 'dq_time_browser', :'app_user')
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'dq_time_browser') \gexec
\connect dq_time_browser
CREATE EXTENSION IF NOT EXISTS postgis;
SQL
docker compose run --rm -T -e DATABASE_NAME=dq_time_browser web python manage.py migrate --noinput
docker compose run --rm -T -e DATABASE_NAME=dq_time_browser web python manage.py import_canvas
docker compose run --rm -T -e DATABASE_NAME=dq_time_browser web python manage.py import_public_art --source-srid 4326
docker compose run --rm -T -e DATABASE_NAME=dq_time_browser web python manage.py import_heritage
docker compose run --rm -T -e DATABASE_NAME=dq_time_browser web python manage.py import_parks
docker compose run -d --name dq-browser-tests -p 127.0.0.1:8001:8000 -e DATABASE_NAME=dq_time_browser -e ORS_API_KEY= web sh -c 'python manage.py collectstatic --noinput && python tests/browser/time_server.py'
export DQ_TEST_URL=http://localhost:8001
export DQ_DISPOSABLE_TEST_DB=1
/tmp/dq-browser-env/bin/python tests/browser/test_safety.py
for suite in explore workspace app_workspace live rewards pwa time_adventures planning_navigation planning_steps start_location mobile_views; do
  /tmp/dq-browser-env/bin/python "tests/browser/test_${suite}.py" || break
done
```

PowerShell users can save the SQL block to a temporary file and pipe
`Get-Content <file>` into the same `docker compose exec -T` command. Run the import
commands individually, then set `$env:DQ_TEST_URL='http://localhost:8001'` and
`$env:DQ_DISPOSABLE_TEST_DB='1'`. Use an existing Windows Python/Playwright
installation and set `$env:DQ_CHROME` to the Chrome executable. The Bash loop can
be replaced by the individual commands from the table below.

`time_server.py` refuses databases outside `dq_time_*`, closes test database
connections after each request to avoid retaining runserver thread connections,
and mocks outbound ORS,
not application APIs. GPS/reward/time suites additionally require explicit
`DQ_TEST_URL` and `DQ_DISPOSABLE_TEST_DB=1`, rejecting public hosts and the normal
port 8000. This is a guard against mistakes, not a way to prove an arbitrary port
uses a disposable database: run the fixture exactly as above. Reward records
survive quest cleanup by design. Stop the fixture afterwards with
`docker stop dq-browser-tests`; leave the normal services and database untouched.

### Current suite index

Commands below use the host Python environment above and the exported test target.

| Script under `tests/browser/` | Coverage |
|---|---|
| `test_safety.py` | Missing opt-in, normal/public targets rejected; explicit loopback accepted; no database |
| `test_explore.py` | Map/search, three spatial controls, routes/fallback, progress, sessions/CSRF, editing and deletion |
| `test_workspace.py` | Map/journey layout, keyboard focus, mobile actions and cached reopening |
| `test_app_workspace.py` | Viewport navigation, reachable controls, attribution dialog and map sizing |
| `test_live.py` | Emulated movement, permission/errors, watcher cleanup, real PostGIS check-ins and persistence |
| `test_rewards.py` | Achievement thresholds, duplicate prevention, isolation and retained rewards |
| `test_pwa.py` | Real Chrome service workers, installability, offline recovery, two-tab update lifecycle and cache privacy |
| `test_time_adventures.py` | Time/distance modes, estimates/isochrone, saved-route reuse, GPS and provider-error UI |
| `test_planning_navigation.py` | Back versus Edit, unchanged saved quests, late responses and cache reuse |
| `test_planning_steps.py` | Sequential steps, validation, summary, retained values and keyboard navigation |
| `test_mobile_views.py` | Exclusive mobile tabs, planner drafts, scrolling, map sizing, tracking and saved quests at 390×844, 375×812, 375×667 and touch landscape 844×390 |
| `test_start_location.py` | One-shot geolocation, stale callbacks, denial/fallback, saved-button computed contrast in normal/hover/focus/active states |

All browser suites use real local Django APIs and PostGIS. Fixtures provide ORS
responses and mock tiles; the time fixture returns a circular discovery polygon
and straight test geometry with fixed duration/distance. These are deterministic
test inputs, not evidence of live footpaths, street access or GPS accuracy.
`test_pwa.py` uses a loopback proxy to vary worker versions without modifying the
application. Automated screenshots are diagnostic output under the host temporary directory;
the linked mobile regression captures below also use mocked tiles and geometry.
The final-application screenshots featured near the top of the README are supplied
separately in `screenshots/ca2/`; they are not these automated test artefacts.

Current execution results belong in the cleanup verification report, not in
multiple competing “final” counts here. Physical Android/iOS installation,
background/resume behaviour, real GPS accuracy and current Render ingress/settings
still require manual checks. Automated Chrome emulation is not a device test.

## Historical live-provider evidence — 7 December 2026

A limited read-only check reused a saved St Stephen’s Green isochrone for a
45-minute heritage/street-art request. The bounded selector validated four stops
at 2,567 seconds: 827 walking, 1,620 assumed visits and 120 buffer. Three live
Directions calls were made; no new isochrone or quest was saved. This is a dated
provider observation, not a current deployment check, a performance benchmark or
proof of outdoor completion time. The automated fixtures above are separate.

## Mobile view regression and iPhone checks

The four workspace tabs select Map, Next stop, Itinerary or Plan quest, without
recreating the Leaflet map or requesting another walking route. Newly opened or
generated quests show Map. Map/Next stop/Itinerary preserve tracking; entering
the planner stops tracking, as Edit quest already did. Plan quest retains the
current unfinished step and values when moving between tabs. Explicit Edit quest
starts at Step 1; Return discards unapplied edits. Back to planning clears only
the active workspace, leaving the saved quest in My Quests.

On an iPhone, reopen a saved quest and switch all four tabs repeatedly. Check that
only the selected view occupies the content area, there is no blank row above
it, the itinerary starts at its first card, and its bottom actions can be reached.
Mark/undo visits, test tracking and check-in, edit/return and Back to planning,
then refresh and reopen. Check portrait/landscape, Safari toolbar expansion and
standalone mode. Landscape touch devices move activity navigation to the header
to give the map more height. Safe-area padding and map attribution must remain
visible. A real iPhone check is still required; WebKit automation is not iOS Safari.

Run the focused suite against the disposable fixture described above:

```bash
DQ_TEST_URL=http://localhost:8001 DQ_DISPOSABLE_TEST_DB=1 /tmp/dq-browser-env/bin/python tests/browser/test_mobile_views.py
```

For Safari-engine coverage, install the optional test browser and run:

```bash
PLAYWRIGHT_BROWSERS_PATH=/tmp/dq-playwright-browsers /tmp/dq-browser-env/bin/python -m playwright install webkit
PLAYWRIGHT_BROWSERS_PATH=/tmp/dq-playwright-browsers DQ_BROWSER=webkit DQ_TEST_URL=http://localhost:8001 DQ_DISPOSABLE_TEST_DB=1 /tmp/dq-browser-env/bin/python tests/browser/test_mobile_views.py
```

This layout suite blocks service workers so route interception works consistently
in both engines; the separate PWA suite covers actual workers and offline/update
behaviour. These are real browser captures with mocked tiles and walking geometry,
not evidence of live streets or physical GPS accuracy:

- [Map](screenshots/mobile-map.png)
- [Next stop](screenshots/mobile-next-stop.png)
- [Itinerary](screenshots/mobile-itinerary.png)
- [Planner](screenshots/mobile-planner.png)
- [Landscape map](screenshots/mobile-landscape.png)
