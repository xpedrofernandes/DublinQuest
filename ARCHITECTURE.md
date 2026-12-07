# DublinQuest architecture

DublinQuest is one conventional Django project with two apps: `places` owns the imported attractions, park boundaries, staff CRUD and spatial searches; `adventures` owns selection, saved quests and guest progress. Django's model/template/view structure fulfils the brief's MVC separation: models store data, views coordinate requests, and templates plus JavaScript provide presentation.

```mermaid
flowchart LR
    Browser["Browser: Django HTML + Bootstrap + vanilla JS + Leaflet"]
    subgraph Backend["Docker Compose: backend custom bridge network"]
        Web["web: Gunicorn + Django / DRF / GeoDjango\nWhiteNoise static assets"]
        DB[("db: PostgreSQL 16 + PostGIS\npostgis_data volume")]
        Admin["pgadmin: database management\npgadmin_data volume"]
    end
    Tiles["OpenStreetMap HTTPS tiles"]
    ORS["HeiGIT / openrouteservice\nRequired for pedestrian routes"]
    Raw["Four bundled raw snapshots + SHA-256 manifest"]
    Browser -->|"localhost:8000 / same-origin JSON + CSRF"| Web
    Browser -->|"HTTPS map tile requests"| Tiles
    Web -->|"db:5432; restricted application role"| DB
    Admin -->|"db:5432; user-supplied credentials"| DB
    Web -->|"server-only key; ordered coordinates"| ORS
    Raw -->|"dataset-specific management commands"| Web
```

The three Docker services are **`web`** (Django and static files), **`db`** (PostgreSQL/PostGIS) and **`pgadmin`** (database management). All share the custom **`backend`** bridge network, with default subnet **172.28.40.0/24** configured through `DOCKER_SUBNET`. Only web and pgAdmin publish ports, both on `127.0.0.1`. Database and pgAdmin data survive container replacement through named volumes. No frontend build system, separate API server, task queue or locally hosted routing engine is required. A valid server-side ORS key is required for the intended pedestrian routes and walking distance/time estimates. With ORS unconfigured or unavailable, core quests/progress remain usable through straight-line fallback, which does not follow walkable streets or provide walking estimates. Map tiles require internet access.

## Request and data flow

1. The template loads local Bootstrap/Leaflet assets and `static/js/explore.js`. `/api/session/` establishes the database-backed guest session and returns a CSRF token.
2. Autocomplete calls the imported-place API. Three attributed starting shortcuts or a map click select coordinates without creating a Place or calling a geocoder.
3. Generating a quest posts start/categories/radius/count. DRF validates inputs, GeoDjango transforms `[longitude, latitude]` from EPSG:4326 to EPSG:2157, and an indexed PostGIS proximity search finds candidates.
4. `adventures/generation.py` reserves category representatives, fills remaining nearest candidates and applies deterministic greedy nearest-next ordering. It excludes coincident stops; it does not optimize walking distances. The transaction saves ordered stops, a PostGIS buffer and a straight-line LineString.
5. Serializers transform copies to 4326 GeoJSON. Leaflet displays numbered markers, the search Polygon and sequence. Journey cards use the same API data, without reproducing spatial selection in JavaScript.
6. After quest rendering, an automatic, CSRF-protected owner-only POST requests a pedestrian overlay; a valid ORS key is required for success. Django validates a single ORS response, including geometry, summaries, waypoint indices and snapping tolerance. It never changes saved geometry or moves attraction markers.
7. The browser caches in-flight/success/failure routing results by quest geometry and stops for that page lifetime. Switching views or updating visits reuses them. Regeneration invalidates them. ORS `way_points` split the actual returned geometry into incoming legs; completed destinations grey their own leg. Equal indices produce no invented line.
8. Visit updates are transactions on the session-owned quest. Map popups and journey checkboxes share one mutation function. Markers, progress, next discovery and route colours update only after the server accepts the change. Completion is self-reported.

## Security and limits

The PWA adds a same-origin manifest, branded icons and a root-scoped service worker.
`config/pwa.py` generates the public asset allowlist using WhiteNoise's hashed
URLs. Installation precaches those files and `/offline/`; navigation to `/` uses
the network and falls back to that generic page on network failure. No online page,
API/session response, admin content, routing response or external tile is written
to Cache Storage. `static/js/pwa.js` handles installation help, connection hints and
user-approved updates. Quest data remains in PostGIS with the existing ownership
and CSRF rules. This stage does not provide offline quests, write synchronization
or background tracking. See [PWA testing](FRONTEND_TESTING.md#pwa-installation-and-offline-testing).

`static/js/live.js` uses the Lecture 8 `watchPosition`/`clearWatch` pattern for
optional foreground location, a separate Leaflet dot/accuracy circle and a
non-authoritative distance hint. It receives the existing quest state from
`explore.js`; successful check-ins return to the same render/progress flow, keeping
markers, cards and cached route legs synchronized. Only explicit check-in sends
the reported fix to Django; tracking updates stay in page memory. There is no
automatic recentering, continuous server upload or routing request on movement.

The guest/CSRF-protected `check-in` action validates input, transforms longitude /
latitude from EPSG:4326 to EPSG:2157 and annotates the actual Place with PostGIS
`ST_Distance`. A primary-key lookup limits this calculation to one attraction.
The reported distance plus accuracy must be within the configured radius (50 m),
and accuracy no worse than 25 m. The existing adventure row lock serializes GPS,
manual progress and regeneration. `visited_at` keeps the progress timestamp;
`gps_checked_in_at` records current GPS-assisted confirmation without storing a
position. Manual undo clears both; regeneration replaces the stops.

`adventures/rewards.py` runs only after successful spatial validation, in the same
transaction as progress. It locks a `GuestRewards` row for the existing owner UUID
after the adventure lock, serializing awards even across different adventures.
`GPSDiscovery` stores one 10 XP award per guest/Place; category is captured when
earned so staff edits cannot rewrite Art Hunter progress. `AchievementUnlock`
persists one unlock per guest/code and the one-time 25 XP completion bonus.
Totals are summed from these records rather than stored as a second counter.
Database uniqueness constraints back up the row locks. These are ordinary Django
models/migrations using the existing session pattern, not new login accounts.

Completion rewards require every current stop to have both progress and GPS
timestamps. A prior discovery in another quest does not silently GPS-confirm a
manual visit. Rewards survive undo, regeneration and quest deletion; rewarded
Place records are protected from deletion. `GET /api/rewards/` exposes only the
current guest's summary with private/no-store caching. The check-in response adds
the same summary, awarded XP and newly unlocked codes, which the existing
JavaScript renders without another routing request. No GPS positions, leaderboards
or attendance-verification claims are introduced.

Every guest object lookup is filtered by the owner UUID held in the server-side session, including routing. Anonymous unsafe requests explicitly enforce CSRF. Staff spatial CRUD uses session authentication, staff permissions, geometry validation and atomic updates; park edits synchronize their representative Place. Protected references prevent deleting attractions used by quests. Staff CRUD is provided by the authenticated DRF browsable interface, not custom Django-admin model screens.

Input geometry is strict 2D GeoJSON; source attribution and owner fields are not client-writable. SQL buffer arguments are parameterized. ORM filtering, escaped text/DOM construction, bounded parameters, no-store quest responses and same-origin requests reduce common injection/data-leak risks. ORS responses are whitelisted; upstream error bodies and credentials are not relayed or logged by the routing helper.

The Compose setup uses loopback HTTP. `DEBUG=False`, non-root Gunicorn, explicit hosts, password validation, restricted database role and private secrets are configured. Four HTTPS-related Django deployment warnings remain intentional for local HTTP. The separate [cloud deployment configuration](DEPLOYMENT.md) enables HTTPS redirects, HSTS, secure cookies and database TLS. Forwarded protocol headers are trusted only by explicit opt-in behind a verified hosting proxy. Formal security, WCAG compliance and load testing have not been assessed.

## Relationship to the module

GeoDjango models/migrations, projected spatial queries, management-command loading, DRF serializers/views/URLs, Leaflet/GeoJSON and Compose/PostGIS/pgAdmin follow the course patterns. See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) and [API.md](API.md) for implementation details. Database-backed guest ownership, explicit anonymous CSRF enforcement and idempotent import ledgers complete the application's requirements. WhiteNoise and the ORS pedestrian overlay are small additions beyond the core lab setup; neither replaces the taught spatial database work.


## Frontend activity layout

The existing template and vanilla JavaScript expose four activities: Explore,
Saved quests, Discoveries and Spatial tools. A small presentation variable selects
which panel is visible; the same Leaflet instance, guest session, adventure and
walking-route cache are reused. Desktop panels scroll beside the map. Mobile
uses focused saved/rewards screens, moves the compact quest overview above the
map and places one combined next-stop/tracking area below it. Existing DOM nodes
move between responsive slots rather than duplicating controls or state. Status
labels use `visited` and `gps_checked_in` from the saved API response; displayed
GPS distance remains a client-side hint, with authoritative validation in PostGIS.
Switching away from Explore stops its geolocation watcher. These layout changes
do not alter API contracts, selection, rewards or database models.
