# DublinQuest

### Explore Dublin Your Way

DublinQuest is a location-based application I developed for CMPU4058 — Advanced
Web Mapping at TU Dublin. It generates personalised walking adventures from a
starting location, interests, and available time or distance, using Dublin City
Council open data for street art, public art, heritage and parks.

**[Try DublinQuest on Render](https://dublinquest.onrender.com/)** ·
[Architecture](ARCHITECTURE.md) · [API](API.md) · [Deployment guide](DEPLOYMENT.md)

### From CA1 to CA2

In CA1, I built the spatial database, dataset imports, GeoDjango searches and
interactive Leaflet map, together with distance-based adventure generation and
saved quests. CA2 extends that foundation into live exploration:

- Time-based adventures use openrouteservice isochrones and validated walking
  routes to plan around a time budget.
- Optional live GPS tracking and PostGIS-validated check-ins connect progress to
  reported location; unique GPS discoveries earn XP and achievements.
- A three-step planner includes browser geolocation, with dedicated mobile views
  for the map, itinerary, next stop and planning.
- The PWA supports installation and a limited offline fallback.
- Render runs the Django Docker image with a separate managed PostgreSQL/PostGIS
  database. Docker Compose remains the local setup.

I kept the existing Django, Leaflet and JavaScript structure so these additions
share the same spatial data, guest sessions and saved adventures.

## How it works

1. Choose a start using Locate me, an imported place suggestion, a popular shortcut or a map click.
2. Select your interests, a search radius or available time, and the number of stops.
3. Explore the suggested stops using the map and an ordered list of places.
4. Follow your quest journey, mark stops as visited and keep track of your progress.

The map shows your start, search area and numbered destinations alongside an
ordered quest journey. You can mark visits manually or use GPS-assisted check-ins,
which the backend validates against the attraction using PostGIS distance checks.
Only GPS-assisted discoveries earn rewards. Browser coordinates can be spoofed,
so neither method guarantees physical attendance. See
[Your first adventure](#your-first-adventure) for the controls and mobile layout.

**A valid HeiGIT/openrouteservice key is required for pedestrian routes, walking
distances and estimated durations.** Without a successful routing response, the
distance mode shows a straight-line sequence instead; time mode requires a
validated walking itinerary and reports an error if none can be obtained. See [Pedestrian routing](#pedestrian-routing)
for setup requirements and fallback limitations.

## Web mapping

The project uses real Dublin open data stored in PostgreSQL/PostGIS. Its spatial features include:

- Finding places within a chosen radius.
- Finding attractions inside a park's boundary.
- Finding parks and open spaces that overlap the search area.
- Storing places as points, park boundaries as polygons and adventure sequences as lines.
- Creating, viewing, editing and deleting spatial records through the authenticated DRF browsable API.

Adventures and visited stops are saved for the same browser, without requiring a visitor account.

DublinQuest can also be installed as a **Progressive Web App**. It keeps the same
map and quest controls in a standalone window, with a connection notice and a safe
offline fallback. See [Install on your phone](#install-on-your-phone).

## Technology stack

- **Backend:** Python, Django, GeoDjango and Django REST Framework
- **Database:** PostgreSQL with PostGIS
- **Map:** Leaflet.js and OpenStreetMap
- **Frontend:** HTML, CSS, JavaScript and Bootstrap 5
- **Local deployment:** Docker Compose and pgAdmin

## Scope

The project focuses on spatial searches, interactive mapping and a complete
exploration flow. The three spatial searches can be demonstrated independently of
quest generation. Pedestrian routes connect the selected stops, but the app does
not search for additional attractions along a route corridor. Turn-by-turn
navigation, background GPS tracking and AI remain outside the scope.

## DublinQuest in Action

These screenshots show the final CA2 interface supplied for submission. They are
separate from the mocked browser-test captures in [the testing guide](FRONTEND_TESTING.md#mobile-view-regression-and-iphone-checks).

### Desktop exploration

![Desktop distance quest with an ordered itinerary beside the Dublin map and pedestrian route](screenshots/ca2/desktop-adventure.png)

A distance-based quest keeps the itinerary beside the map, with numbered stops
and estimated walking distance and duration.

![Desktop time-based quest with three stops and a walking, visiting and buffer breakdown](screenshots/ca2/desktop-time-planning.png)

Time planning shows the selected itinerary and its estimated walking, visiting
and buffer time. This example returns three stops from seven requested; unused
time is reported rather than implying an optimal or guaranteed schedule.

### Mobile exploration

| Review the plan | Follow the walking route |
|---|---|
| <img src="screenshots/ca2/mobile-planner.png" alt="Mobile planner at Step 3, reviewing the start, categories, radius and stop count" width="280"> | <img src="screenshots/ca2/mobile-map.png" alt="Mobile map with numbered destinations, coloured walking legs and walking estimates" width="280"> |
| **Read the itinerary** | **Find the next stop** |
| <img src="screenshots/ca2/mobile-itinerary.png" alt="Mobile itinerary with ordered stop cards and manual visit controls" width="280"> | <img src="screenshots/ca2/mobile-next-stop.png" alt="Mobile next-stop view with tracking off, Start tracking and manual visit actions" width="280"> |
| **Track discoveries and achievements** | |
| <img src="screenshots/ca2/mobile-discoveries.png" alt="Mobile Discoveries panel showing XP and progress towards locked achievements" width="280"> | |

## Running locally

For the CA2 cloud setup, see [Deploying on Render](DEPLOYMENT.md). The Docker
Compose guide below remains the local development and demonstration setup.

This guide starts from a fresh clone and an empty database volume. Docker Desktop
(or Docker Engine) must be running in Linux-container mode with Docker Compose v2.
No host Python, PostgreSQL or GIS installation is needed. Allow ports **8000** and
**5050**; internet access is needed for the initial build and OpenStreetMap tiles.
The four source datasets are already bundled in the repository.

I tested the fresh-clone setup on both macOS and Windows. On Windows, I used
Docker Desktop with its WSL2 backend. Run the guide from the project folder,
using the PowerShell alternatives where shown.

### 1. Clone the repository

```bash
git clone --branch ca2/time-adventures https://github.com/xpedrofernandes/DublinQuest.git
cd DublinQuest
```

If using the ZIP instead, extract it and open a terminal in the folder containing
`docker-compose.yml`, then continue below.

### 2. Configure the environment

```bash
cp .env.example .env
```

In Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit `.env` before starting containers:

- Replace every `change-me` value: `POSTGRES_PASSWORD`, `DATABASE_PASSWORD`,
  `DJANGO_SECRET_KEY` and `PGADMIN_DEFAULT_PASSWORD`. Use different random values;
  `openssl rand -hex 32` can generate each one.
- Keep `POSTGRES_USER` and `DATABASE_USER` different: the default names are
  `postgres` (administrator) and `dublinquest` (restricted application account).
- Keep `DJANGO_DEBUG=False` and the default localhost allowed hosts for this setup.
- `PGADMIN_DEFAULT_EMAIL` is the pgAdmin login name; set it to your preferred email.
- Configure **`ORS_API_KEY` for the intended pedestrian-routing experience** using
  the steps below. Leaving it blank permits core use with straight-line fallback,
  without pedestrian directions or walking estimates.
- Keep `DOCKER_SUBNET=172.28.40.0/24` unless it conflicts with another local network;
  choose a non-overlapping subnet before first startup if necessary.

Keep `.env` private. It is excluded from Git, the Docker build context and the
submission archive. Never replace `.env.example` with your real credentials.

If OpenSSL is unavailable on Windows, generate a random secret in PowerShell
(run again for each value):

```powershell
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
[BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
$rng.Dispose()
```

To obtain and configure the routing key:

1. Register or sign in at [HeiGIT Account](https://account.heigit.org/).
2. Open your account dashboard and copy your API key with openrouteservice access.
   The [HeiGIT API page](https://api.heigit.org/) links to registration and the dashboard.
3. In the local **root `.env` file**, alongside `docker-compose.yml`, set:

   ```dotenv
   ORS_API_KEY=your_key_here
   ```

   Replace `your_key_here` with your own key. Keep the value in `.env.example` blank.
   Django uses this credential on the server; it is not sent to frontend JavaScript.

Continue with Docker setup below. If you add or change the key after starting the
application, run `docker compose up -d --wait web` to apply it. For automatic
loading, fallback and caching behaviour, see [Pedestrian routing](#pedestrian-routing).

### 3. Build the web image, start PostGIS and apply migrations

Run each command in order and check that it succeeds before continuing:

```bash
docker compose config --quiet
docker compose build web
docker compose up -d --wait db
docker compose run --rm -T web python manage.py migrate --noinput
```

The database's first startup creates PostGIS and the restricted application role.
Migrations create the Django tables. The temporary `run --rm` web containers use
that same database and exit after each command.

### 4. Import all four bundled datasets

```bash
mkdir -p data/import-reports
docker compose run --rm -T web python manage.py import_canvas > data/import-reports/canvas.json
docker compose run --rm -T web python manage.py import_public_art --source-srid 4326 > data/import-reports/public_art.json
docker compose run --rm -T web python manage.py import_heritage > data/import-reports/heritage.json
docker compose run --rm -T web python manage.py import_parks > data/import-reports/parks.json
```

In PowerShell, replace the `mkdir -p` line with:

```powershell
New-Item -ItemType Directory -Force -Path data/import-reports | Out-Null
```

Run the same four `docker compose` import commands afterwards.

Each command writes its results to the corresponding local JSON report. No
external dataset downloads are required. The public-art command requires
`--source-srid 4326` to explicitly declare its documented WGS84 interpretation.
After all four complete, expect **922 Places, 484 Parks and four DatasetSources**.
See [Import behaviour](#import-behaviour) for exclusions and repeat-run behaviour.

### 5. Start and check the application

```bash
docker compose up -d --wait
docker compose ps
docker compose exec web python manage.py check
```

This starts Django/Gunicorn and pgAdmin alongside PostGIS. The web container
collects static assets automatically; there is no separate frontend build step.

- DublinQuest: http://localhost:8000/ — choose a start and build a quest.
- Readiness: http://localhost:8000/health/ — expect `{"status":"ok"}`.
- Spatial API: http://localhost:8000/api/places/?format=json — expect count 922.
- pgAdmin: http://localhost:5050/ — use the pgAdmin credentials chosen in `.env`.

The guest application needs no login. `/health/` checks database connectivity and
PostGIS availability; it does not check import counts or certify migrations.

### 6. Optional staff account and database management

To create a staff/superuser account for spatial CRUD:

```bash
docker compose exec web python manage.py createsuperuser
```

Log in at http://localhost:8000/api-auth/login/?next=/api/ to use the authenticated
DRF browsable API. [API.md](API.md) includes temporary-record CRUD examples.
http://localhost:8000/admin/ manages Django accounts; spatial models are managed
through the API. Staff login is not required to generate or save guest quests.

In pgAdmin, register a server with host `db`, port `5432`, maintenance database
matching `POSTGRES_DB`, and the `DATABASE_USER` / `DATABASE_PASSWORD` application
credentials. Use the administrator credentials only for database administration.
Django staff accounts are separate from database and pgAdmin accounts.

## Project structure

- `config/`: settings, root URLs, page view, WSGI and readiness checks.
- `places/`: attractions, park data, imports and spatial APIs.
- `adventures/`: adventure selection, guest ownership, persistence and progress.
- `docker/db/`: first-run SQL that creates a restricted application database role.
- `templates/explore.html`: accessible adventure-builder page.
- `static/`: original CSS/JavaScript and licensed Leaflet/Bootstrap assets; collected output stays inside the web container.

The spatial schema is implemented in `places` and `adventures`; see [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) for fields, relationships, CRS handling and database-backed test commands. Migrations are applied explicitly during setup. Dataset import commands are included in the setup guide above; the places/parks endpoints and spatial searches are documented in [API.md](API.md). The frontend uses these same APIs; it does not repeat spatial queries or stop selection in JavaScript.

## Containers and persistence

The three services follow the module's Docker Compose structure. Django connects to `db:5432` over a custom bridge network, using subnet `172.28.40.0/24`. Change `DOCKER_SUBNET` before startup if it conflicts with another local network. Only web and pgAdmin ports are published, bound to the host's loopback address.

PostgreSQL and pgAdmin use named volumes. `docker compose down` keeps their data; **`docker compose down -v` deletes it**. Initialization credentials and the database-role SQL apply only to an empty database volume. Editing `.env` does not change passwords already stored in PostgreSQL or pgAdmin.

The web image runs as a non-root user with Gunicorn. WhiteNoise serves collected static assets without adding an Nginx service. It is a small addition to the labs' static-file setup. Source is copied into the image rather than bind-mounted, so rebuild after changing code, templates, static assets or dependencies:

```bash
docker compose up -d --build --wait
```

Migrations remain a separate explicit step after schema changes. Restarting containers does not reset or seed the database. Secrets and local course materials are excluded from both Git and the Docker build context.

### Apple Silicon

Verified on an Apple Silicon Mac with a `linux/arm64` Docker engine on 2 November 2026. The web image runs natively as ARM64; the PostGIS image runs with explicit `platform: linux/amd64` emulation. PostgreSQL 16.15 and PostGIS 3.6 started successfully, including initialization from an empty temporary database. Database connectivity, an EPSG:4326 → EPSG:2157 GeoDjango transformation and session persistence across container recreation passed.

The database uses `postgis/postgis:16-3.6`, a newer PostGIS version than the labs' 16-3.4 image. Emulation performance has not been benchmarked. Main Python dependencies are pinned in `requirements.txt`; container tags and transitive dependencies may still change on future rebuilds.

## Checks and troubleshooting

```bash
docker compose ps
docker compose logs --tail=100 web db
docker compose exec web python manage.py check
docker compose exec web python manage.py check --deploy
docker compose exec web python manage.py makemigrations --check --dry-run
docker compose exec web python manage.py test config
docker compose exec web python -m pip check
```

To inspect PostGIS:

```bash
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT PostGIS_Version();"'
```

If a port is occupied, stop the conflicting application or change the published host port in Compose. If database login fails, check the original credentials used to initialize the existing volume. Do not delete volumes as a routine fix. If an interrupted first startup leaves initialization incomplete, inspect the logs before repairing the database.

This setup uses `DEBUG=False`, explicit allowed hosts, CSRF middleware, password validators and restricted database credentials. It is intended for a local demonstration over HTTP. The deployment check reports four HTTPS-related warnings: HSTS, HTTPS redirection and secure session/CSRF cookies. These warnings concern local HTTP, not the Render HTTPS deployment. Cloud settings enable TLS recognition, secure cookies and HTTPS redirects; see [DEPLOYMENT.md](DEPLOYMENT.md). Guest adventure mutations enforce CSRF protection and session ownership, including for anonymous visitors.

See [FRONTEND_TESTING.md](FRONTEND_TESTING.md) for the browser testing guide, responsive checks and optional automated browser test.

## Data sources

The repository includes four qualified, unmodified Dublin City Council dataset snapshots in `data/raw/` (3.27 MB total). They are third-party open data published under Creative Commons Attribution, separate from my original DublinQuest application code. See [DATA_SOURCES.md](DATA_SOURCES.md) for quality findings, attribution and reproduction commands, and [data/sources.json](data/sources.json) for exact resource URLs and SHA-256 checksums. A fresh clone includes the source files needed by the import commands, without a separate dataset download. The setup guide above populates PostGIS from those local snapshots. No dataset photographs are bundled. Small Leaflet library icons are included separately under their library licence; map tiles are loaded from OpenStreetMap at runtime.

## Import behaviour

The CSV command explicitly declares WGS84 because its source metadata does not specify a datum; this interpretation is recorded in its report. The GeoJSON sources declare CRS84. All stored geometries are transformed to EPSG:2157. No external dataset downloads are needed.

Each command writes a JSON report containing counts and the outcome/reason for every source row. Reports are ignored by Git. The verified baseline is **314 Canvas places, 82 public artworks, 42 heritage places and 484 park boundaries with 484 representative places: 922 places overall**. See [DATA_SOURCES.md](DATA_SOURCES.md) for exclusions and quarantine reasons.

Re-running these commands updates the same source-keyed records rather than creating duplicates. It also restores their imported fields and park representative points, so run imports deliberately if staff have edited imported records. Commands verify the pinned snapshot checksums and run atomically per dataset; they do not erase the database, remove unrelated records, or download/repair source data. Do not update the source manifest to bypass a checksum error without qualifying the changed dataset first.


## Spatial API

Public GeoJSON endpoints provide place/park listings, category filters, proximity searches, park containment and buffered-area intersection. Spatial writes require an active staff account and session CSRF protection. See [API.md](API.md) for endpoints, example requests, expected Dublin results and manual CRUD tests. Interactive API documentation is available at http://localhost:8000/api/docs/.


## Your first adventure

1. Open http://localhost:8000/. Step 1 offers **Locate me**, imported-place search
   (try **Thomas Moore**), popular starting points and map selection. Autocomplete searches imported names only;
   popular shortcuts are separate reference coordinates, not verified entrances.
2. Continue to Step 2 for categories, distance or time mode and stop count. Step 3
   reviews the choices before building. Back preserves them. The quest is saved
   in PostgreSQL and accessible through this browser’s guest session; no account is needed.
3. Use the map and journey together. The app fits the viewport: desktop keeps a contextual panel beside the map,
   while mobile has activity navigation and separate Map / Next stop / Itinerary /
   Plan quest views. Each mobile tab fills the content area; the map stays
   hidden while reading the journey or planning. Visit and tracking actions stay
   at the bottom of the Next stop panel.
4. Mark or undo visits from cards or marker popups. Visited markers retain their
   number with an emerald checkmark; the first unvisited stop has an orange ring
   and arrow. Cards distinguish Next stop, Upcoming and Visited, with GPS-assisted and
   manual/earlier visit labels. Open **About this stop** for descriptions and sources. When all stops
   are marked visited, the Quest complete panel appears.
5. Open **My Quests** in the main navigation to resume a quest. **Edit quest** returns to the
   builder; regeneration applies changes and resets progress after confirmation.
   You can return without applying edits, rename the quest or delete it.

The main navigation is **Explore**, **My Quests**, **Discoveries** and
**Spatial Tools**. The selected panel scrolls internally; the page stays within
the available screen. **Next stop** prioritises destination and GPS information;
**Itinerary** shows all stops and management actions. The selected stop name opens
its map marker. On mobile, Map expands the map and Next stop expands the quest
panel; neither requires a gesture. Primary visit/tracking actions remain available
in the quest panel. Starting GPS opens that detail view on a phone.

The builder's submit action stays below its scrollable fields. Spatial Tools use
the selected start, radius and categories. **About** opens dataset attribution;
**Route info & leg colours** provides route details, limitations and the route-view
switch. Switching main activities stops tracking and resets the newly selected
panel's scroll position, while the quest and walking-route cache are retained.

For walking routes, leg colours and caching, see [Pedestrian routing](#pedestrian-routing).

The interface uses local Leaflet 1.9.4 and Bootstrap 5.3.8 assets; no frontend build system is required. OpenStreetMap tiles need internet access. Django sends `Referrer-Policy: strict-origin-when-cross-origin` so tile requests identify the application origin without exposing page paths or query strings; normal browser tile caching is preserved. Scroll-wheel map zoom is disabled to make page scrolling easier; use the map zoom controls, keyboard or touch gestures. A place search provides an alternative to choosing a start by clicking the map.

See [FRONTEND_TESTING.md](FRONTEND_TESTING.md) for the full interface walkthrough, or [API.md](API.md#manual-guide-generate-your-first-adventure) to exercise the underlying APIs directly.

## Install on your phone

Open the deployed **HTTPS** website in Android Chrome or iOS Safari. Use **Install
app** in DublinQuest or your browser's installation menu; in Safari choose
**Share → Add to Home Screen**, with **Open as Web App** enabled if offered.
Launch the new DublinQuest icon to use the standalone interface. Real-device
installation needs a reachable HTTPS deployment; desktop `localhost` also works
for development, but an ordinary HTTP LAN address does not qualify.

The service worker caches only selected public interface assets and a generic
offline page. Quests, sessions, API responses, walking routes and OSM tiles are
not stored in that cache. Reconnect to load adventures or save progress; offline
changes are not queued. There is no full offline quest generation or map navigation,
and no Cordova build or native APK. An update waits for **Update app** or for all app windows
to close, rather than interrupting a quest. Saved progress stays on the server;
unsaved form choices are lost on reload. Browser and installed-app storage can
differ, so check which saved quests are visible after installation.

See [PWA installation and offline testing](FRONTEND_TESTING.md#pwa-installation-and-offline-testing)
for the manual checklist and automated tests.

## Live Adventure Mode

Open a quest and choose **Start tracking** in the next-stop area to request location permission. A blue
dot and accuracy circle show your reported position; the next unvisited stop and
straight-line distance update as you move. **Show my location** recentres the map;
tracking does not change stop order or request another walking route. Stop tracking
at any time. It also stops when the app is hidden, edited, switched or regenerated.

**Confirm GPS check-in** becomes available near the next stop with a recent fix.
Django independently checks the reported position in PostGIS: distance plus GPS
accuracy must fit within 50 m, with accuracy at most 25 m. Optional environment
variables `CHECK_IN_RADIUS_M` and `CHECK_IN_MAX_ACCURACY_M` configure these limits.
Only a successful check saves progress; existing manual visit/undo controls remain
available without location permission. GPS coordinates are not stored; the current
stop records whether a GPS-assisted check-in occurred. Reported coordinates can
be spoofed, so this is not proof of physical attendance. Park points remain
representative locations, not verified entrances.

Location needs HTTPS (or desktop localhost), browser permission and device support.
GPS, network and accuracy failures leave the manual adventure usable. For a fully
indoor demonstration using real destination coordinates, see
[Live Adventure testing](FRONTEND_TESTING.md#live-adventure-mode--indoor-demonstration).

## XP and achievements

Open **Discoveries** in the main navigation to see XP and progress towards four achievements.
Earn **10 XP once per unique attraction** through a successful GPS-assisted
check-in. Manual marks still complete quest progress but earn no XP. The first
quest with GPS-assisted check-ins at every stop earns a **one-time 25 XP bonus**.

| Achievement | Condition |
|---|---|
| First Steps | First unique GPS-assisted location |
| Dublin Explorer | 10 unique GPS-assisted locations |
| Art Hunter | 5 unique `public_art` locations; street art is separate |
| Quest Complete | GPS-assisted check-ins at every stop of one quest |

Rewards are saved for the existing browser guest identity. Repeating check-ins,
undoing progress, regenerating or deleting quests cannot earn them again. A new
quest may reuse an attraction, but that attraction earns no additional XP.
Cards distinguish current GPS-assisted visits from manual/earlier progress.
Reward notices can be dismissed and expire after eight seconds; earned totals
remain available under Discoveries.
Older visits receive no automatic backfill because their method was not recorded.
Clearing the session loses access to rewards; there is no cross-browser account.
GPS-assisted rewards validate reported coordinates, not physical attendance.
See [reward testing](FRONTEND_TESTING.md#xp-and-achievements).

## Explore by Time

Choose **Explore by Time** in the planner, then 15, 30, 45 or 60 minutes and your
preferred stop count. A valid ORS key is required. The budget includes the whole
one-way walking route, estimated visits and a two-minute buffer. Balanced short
visits assume 3 minutes for street art, 4 for public art, 8 for heritage and 15 for
parks. These are planning assumptions, not measured behaviour or a completion-time
guarantee. A bounded search tests intermediate counts and nearby alternatives;
fewer stops may be selected to fit. The breakdown shows unused minutes.

A subdued green isochrone shows walking reachability for candidate discovery;
**Hide reachable area** toggles it. It does not prove that a multi-stop tour fits.
The saved quest shows a compact walking/visiting/buffer/total estimate and reuses
its validated walking route. Progress, tracking, check-ins and rewards work as
before. Regeneration recalculates estimates and resets progress after confirmation.
If reachability or full-route validation fails, no time quest is saved; choose
Explore by Distance instead. There is no invented walking-time fallback.

After updating an existing installation, build the image, apply migrations, then
restart web:

```bash
docker compose build web
docker compose run --rm -T web python manage.py migrate --noinput
docker compose up -d --wait web
```

No dataset reimport is required. Existing distance quests retain their stops and
progress. [Architecture](ARCHITECTURE.md#time-based-adventure-planning) explains
the bounded algorithm and provider limitations.

## Pedestrian routing

Walking routes and estimated walking distance/duration require a valid
`ORS_API_KEY` and access to the HeiGIT service. Follow the key setup in
[Running locally](#running-locally). The core application can still generate/save
distance quests, run spatial searches and record visits without this credential.

Django keeps the key server-side and sends the ordered start/stop coordinates to
HeiGIT. For distance quests, a loading indicator appears after generation or
opening while routing runs in the background; the map and controls remain usable.
Time quests already have a validated route when generation succeeds.

A successful response displays a solid pedestrian route with estimated walking
distance/time and hides the dashed sequence. Incoming legs have distinct colours;
a leg turns grey when its destination is marked visited. **Route leg colours** lists
numbered legs, and **View straight-line sequence** switches views. Times exclude
visits; source markers stay in place and access/entrances are not verified. Shared
streets can cause legs to overlap visually.

Distance-mode results, failures and pending requests are cached in page memory.
Progress updates, pan/zoom, view toggles and reopening a cached quest do not
request routing again. Regeneration or changed stops invalidate the cache;
reloading the page clears it. A 30-second server-side session cooldown limits
requests. Reload or regenerate later to retry a cached failure. Time quests also
retain their accepted route in the database, so reopening after a reload does not
repeat Directions. Their budget validation happens before saving, as described
in [Explore by Time](#explore-by-time).

For distance quests, missing/invalid credentials, provider errors or unroutable
points restore the dashed sequence without affecting saved quests. This fallback joins
stops directly, regardless of roads, rivers or access: its distances are
straight-line measurements, not walking distances, and it provides no walking
duration. See [routing tests](FRONTEND_TESTING.md#walking-route-verification) and
[API details](API.md#pedestrian-route).

## Project documentation

- [Architecture and request flow](ARCHITECTURE.md)
- [Cloud deployment, verification and rollback](DEPLOYMENT.md)
- [Database schema and spatial indexes](DATABASE_SCHEMA.md)
- [API endpoints and spatial-query demonstrations](API.md)
- [User guide and browser checks](FRONTEND_TESTING.md)
- [Data sources, licences and import decisions](DATA_SOURCES.md)

### Earlier CA1 screenshots

The [desktop](screenshots/desktop.png), [tablet](screenshots/tablet.png) and
[mobile](screenshots/mobile.png) captures are retained as a record of CA1. They
predate the CA2 navigation, tracking and achievements; the current interface is
shown in [DublinQuest in Action](#dublinquest-in-action).

### Limitations

- Imported data is historical. Invalid/ambiguous records are quarantined, not silently repaired. The public-art CSV datum is an explicit WGS84 interpretation; dataset licence metadata does not identify a specific CC BY version.
- Guest access depends on the browser session cookie (Django's default expiry is two weeks); clearing or losing it removes access to those quests. The database records are not transferred between browsers.
- Radius measures distance from the start, not total walking distance. Stop order is deterministic and greedy, not an optimal pedestrian tour.
- Walking routes depend on ORS credentials, service availability and mapped access. The [routing section](#pedestrian-routing) explains caching and the straight-line fallback; neither routes nor visit claims verify physical presence.
- OSM imagery and Swagger UI assets need internet access. The normal interface assets and datasets are bundled. No offline tile download is provided.
- Local Compose uses loopback HTTP; the Render deployment uses HTTPS. Production settings, release checks and hosting limitations are documented in [DEPLOYMENT.md](DEPLOYMENT.md).
