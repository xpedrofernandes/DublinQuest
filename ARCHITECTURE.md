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

The existing template and vanilla JavaScript expose Explore, My Quests,
Discoveries and Spatial Tools. Presentation state selects the activity,
Next stop/Itinerary view and mobile Map/detail view. The same Leaflet instance,
guest session, adventure and walking-route cache are retained.

A flex/grid shell uses `100dvh` and `min-height:0` to fit the available viewport.
Content scrolls in the selected panel, with the builder submit button and quest
tracking/visit actions outside the scrolling region. Desktop keeps the map beside
the context panel. Mobile has safe-area-aware bottom navigation, a split overview
and explicit Map or detail screens; no drag gesture or overlay drawer is required.
Small-height layouts reduce secondary summary content and retain internal scroll.
Native dialog provides scrollable attribution with Escape/focus restoration.

Leaflet ResizeObserver/page/orientation handling recalculates map dimensions.
Opening a mobile marker popup expands Map view; focus moves to the visible map
rather than staying in a hidden panel. Activity switches stop geolocation; switching
Map/quest views alone does not. Status labels still derive from persisted
`visited`/`gps_checked_in`. No backend contracts, selection, geometry or rewards
change. These are native CSS/DOM/Leaflet event patterns using the existing stack.

## Routing optimisation review — analysis only

No selection, ordering, stored geometry or provider logic changes in this UI release.
The following options are proposals requiring approval before implementation.
These optimisers go beyond the existing lab implementation patterns; no assignment
requirement for exact tour optimisation is assumed.

### Current behavior

`adventures/generation.py` uses `places/spatial.py` to query active places within
an indexed PostGIS distance radius in EPSG:2157. Inactive associated parks are
excluded. Candidates are distance/primary-key ordered; coincident points are
removed at millimetre precision and the origin is excluded. Selection reserves
the closest candidate in each available category (up to the stop limit), then
fills remaining slots by distance from the origin. Greedy nearest-neighbour
ordering chooses the next selected point by projected distance, breaking ties by
primary key. Start plus up to ten stops form an open LineString, without a return
leg. Stored leg distances are projected straight-line metres.

`adventures/routing.py` sends the persisted order to
`https://api.heigit.org/openrouteservice/v2/directions/foot-walking/geojson`.
It does not optimise stop order. A server-only key, ten-second timeout, bounded
response size, strict geometry/index validation and 50 m snapping checks protect this
optional overlay. Attraction markers and the stored LineString never move.
The browser caches in-flight requests, results and failures by quest/path/stop
geometry. Progress and view switches reuse that cache; regeneration invalidates
it and a page reload clears it. `adventures/views.py` checks ownership/CSRF and
applies a 30-second per-session Directions cooldown. This is not a global,
API-key-wide rate limiter or a distance-mode server-side route-result cache.
Time quests additionally persist their accepted route and duration estimates;
see [Time-based planning](#time-based-adventure-planning).

### Options for a fixed origin and free final stop

| Option | Quality and computation | Provider/cloud cost | Fit for DublinQuest |
|---|---|---|---|
| A: nearest neighbour + open-path 2-opt | Improve the chosen sequence by reversing stop subsequences only when total projected distance decreases; no global-optimum guarantee | No extra requests; tiny bounded local work for ten stops | Small, deterministic, explainable extension; cannot account for bridges or access barriers |
| B: walking matrix + Held–Karp | Directed dynamic programming finds the least-cost open order for the selected stops under the returned matrix; O(n² × 2ⁿ) time and O(n × 2ⁿ) state space | One matrix request plus the existing Directions request; network latency dominates computation | Best network-aware ordering of the selected set, but more failure handling and quota dependence |
| C: hosted VROOM optimisation | Delegate one fixed-start, free-end tour to a vehicle-routing solver; heuristic service, not an exactness guarantee | External optimisation call, possibly Directions too for validated geometry; additional entitlement/profile checks | Useful for fleet constraints and time windows; substantially more machinery than this small tour needs |
| D: exact projected-distance DP or cheapest insertion | Exact DP avoids heuristic ordering errors for this small n; insertion can choose a compact category-diverse set as well as an order | Local computation, no extra external requests | DP introduces bitmask logic; selection-aware insertion changes which destinations visitors receive and needs separate evaluation |

For B, ten stops plus start need at most an 11 × 11 matrix (121 cells).
At ten stops there are 5,120 endpoint/subset states and about 23,040
between-stop relaxations, rather than evaluating all 10! permutations. Set
`DP[{j},j] = cost(start,j)`, extend subsets and take the minimum over final stops;
do not add a return-to-start edge. Use directed costs, deterministic tie-breaking
and parent pointers. This is optimal only for the fixed selected set and the
provider's matrix, not for all Dublin attractions or real-world access conditions.
Matrix entries have no route geometry; Directions is still needed for the map.

The official [matrix documentation](https://giscience.github.io/openrouteservice/api-reference/endpoints/matrix/)
supports profile-specific distance/time costs. The
[hosted restrictions](https://giscience.github.io/openrouteservice/hosted-api-restrictions)
list 50 Directions waypoints, 3,500 standard matrix origin/destination cells and
25 cells when dynamic arguments apply. An ordinary 121-cell matrix fits the
standard limit; it does not fit the dynamic-argument limit. Before adopting B,
verify the exact hosted profile/options, matrix snapping metadata and alignment
with the existing Directions snapping policy. Never turn null/unreachable entries
into zero costs or assume a symmetric pedestrian matrix.

The [ORS optimisation documentation](https://giscience.github.io/openrouteservice/api-reference/endpoints/optimization/)
identifies VROOM as a separate hosted service. [VROOM's API](https://github.com/VROOM-Project/vroom/blob/master/docs/API.md)
permits a fixed start with omitted end for an open tour. Hosted `foot-walking`
support and account access must be checked before proposing an actual request;
VROOM's vehicle/profile terminology does not itself verify that configuration.

### Recommendation and safeguards

Recommend **A first**, keeping current category selection unchanged. It adds no
new service dependency, preserves no-key usability and can be explained with a
small deterministic loop. Keep the start fixed, allow the final stop to change,
include reversals reaching the end of the sequence, accept only strict improvements
with a documented tolerance, and cap passes. Recompute stop positions, per-leg
and start distances and the EPSG:2157 LineString together before saving. Label it
an improved straight-line sequence, never an optimal walking tour. A shorter
projected sequence can still be a longer pedestrian route; validate that separately
against walking routes rather than claiming a walking-distance improvement.

B is a reasonable later step if measured pedestrian detours justify it. Its
computational cost at ten stops is modest; reliability and external request
management are the difficult parts. Choose distance or duration explicitly, bound
latency, validate all matrix entries and snapping, and fall back deterministically
without repeatedly retrying. Do not hold database locks while waiting for an
external matrix. The existing two synchronous Gunicorn workers and provider
requests can become a concurrency bottleneck on Render; no live latency benchmark
was performed for this assessment. Do not add a queue just for this proposal.

The [official API FAQ](https://giscience.github.io/openrouteservice/frequently-asked-questions)
describes endpoint-specific daily/minute quotas (Directions examples: 2,000/day
and 40/minute), rolling reset rules and 403/429 failures. Confirm actual Directions,
Matrix and Optimisation allowances in the
[HeiGIT dashboard](https://account.heigit.org/) before implementation; the public
plans page requires JavaScript and did not expose a readable allowance table here.
A per-session cooldown cannot protect one shared key across many guest sessions.
No external routing calls or paid services were used for this review.

Ordering alone cannot fix poor selection: reserving a distant park or artwork can
make any order long. A future selection-aware comparison should measure category
coverage, attraction relevance, total walking cost and detour ratio before changing
that policy. Representative park points remain unverified entrances under every
option. Unreachable attractions need an explicit fallback/explanation; never
silently relocate them or remove category coverage.

Any future algorithm must affect **new quests and explicitly confirmed
regeneration only**. Never reorder an existing saved/partly completed quest during
retrieval or progress updates. Keep owner IDs, unique-location XP and achievement
ledgers unchanged. No migration is inherently required for an ordering-only
change using existing fields. Tests should use fixed point sets/matrix fixtures,
including ties, one/ten stops, rivers/detours, asymmetric costs, unreachable nodes,
provider failures, no-key fallback and preserved existing quest order. Benchmark
route quality separately; no improvement percentage is claimed without measurement.

## Time-based adventure planning

Time mode extends the existing guest-owned Adventure API; distance mode remains
the default. `adventures/time_planning.py` calls the fixed server-side HeiGIT
`/openrouteservice/v2/isochrones/foot-walking` endpoint, using `[longitude, latitude]`,
`range_type=time` and seconds. Reachability time reserves the two-minute buffer
and the shortest selected category visit. The valid Polygon/MultiPolygon is
transformed from WGS84 to EPSG:2157. PostGIS `point__coveredby` (including boundaries,
with the existing Point GiST index) finds candidates. Active/category/park filters,
coincident-point exclusion and a conservative 5 km candidate cap still apply.

An isochrone is a discovery boundary, not a full-itinerary feasibility test.
The existing deterministic category-reservation and greedy nearest-next algorithm
selects a fixed-start, free-end itinerary. Balanced visit estimates live centrally
in `config/settings.py`: street_art 180, public_art 240, heritage 480 and park 900
seconds; `TIME_PLANNING_BUFFER_S=120`. There is no pace selector in this version.
These are short-visit assumptions, not scientific visitor measurements.

The complete ordered path is submitted to the existing validated foot-walking
Directions helper. Acceptance requires **Directions duration + all visit estimates
+ buffer <= requested budget**. Only this final accepted route's figures are saved.
Local baseline selections are built for up to ten stop counts. Visit-only totals
that already exceed the budget are skipped. The largest viable count is routed
first. If over budget, its measured walking duration scaled by projected path
length screens intermediate counts; this is only a selection heuristic, never a
walking-time validation. Once a feasible route exists, remaining requests probe
higher intermediate counts rather than accepting a short core immediately.

If no untested higher baseline remains, up to two nearby alternatives per count
are considered by excluding the first or last selected attraction and reusing the
nearest/category-balanced selector. They must retain count and category coverage.
Their projected length is capped at baseline × 1.35 + 100 m; a validated same-count
alternative must also respect this cap on walking distance relative to the best
route. This limits purposeless detours. There are no permutations, arbitrary far
attractions, changed visit assumptions or additional routing services.

At most three Directions calls are made. The best feasible evaluated result is
ranked by stop count, category coverage, then total time used (walking distance
breaks ties). Search can stop once the requested count uses at least 80% of the
budget; this is a soft stopping rule, not an acceptance requirement. An optional
provider failure preserves an already validated best route and sets
`improvement_limited`; a failure before any valid route still fails explicitly.
Metadata reports unused seconds, utilisation and routing attempts. Existing saved
quests are not recalculated; unused time is derived when serializing them.

This may miss feasible alternatives or a larger feasible stop count: it is bounded,
explainable planning, not optimal selection, pedestrian-distance optimisation or a
guarantee of actual completion time. No assumed-speed straight-line duration is
substituted. A 15-minute parks-only quest cannot fit a 15-minute visit plus buffer.

One isochrone plus at most three Directions calls are made per attempt. Each has
a six-second socket timeout and 2 MB response limit; timeout budgets are not a
strict end-to-end wall-clock guarantee. A per-session 30-second cooldown persists
even on HTTP 503. It is not a global provider-key rate limiter; public load can
consume quotas across guests. Two synchronous Gunicorn workers can be occupied
by slow providers. Account access, quotas and production load must be checked
before extensive public use. No new infrastructure or automatic retries are added.
Official [Isochrones](https://giscience.github.io/openrouteservice/api-reference/endpoints/isochrones/)
and [hosted restrictions](https://giscience.github.io/openrouteservice/hosted-api-restrictions)
cover endpoint capabilities; your HeiGIT dashboard is authoritative for account allowances.

Migration `0003_adventure_planning` adds one blank/default-empty JSONField.
`Adventure.planning` stores the mode, budget, Balanced pace, per-place visit seconds,
duration breakdown, actual/reduced count, WGS84 isochrone and whitelisted validated
walking response. Legacy/distance quests retain `{}` and their radius buffer.
Time quests have `search_area=null`; the isochrone is distinct from a radius buffer.
The Point/LineString remain EPSG:2157 and stops keep existing relationships.
Estimates describe the saved generation, not remaining time or current provider
conditions. Provider geometry is deliberately saved to avoid an immediate duplicate
Directions request and to restore the validated route after page reload.

Provider requests happen before the save transaction. Regeneration checks ownership
and reset confirmation first, then locks/rechecks `updated_at` before replacing
stops, preventing an intervening progress update from being silently overwritten.
Failures do not replace the old quest. CSRF, private/no-store API responses, guest
ownership and rewards are unchanged. Service workers do not cache these responses.
The frontend consumes server estimates without repeating time-selection logic;
its overlay is hidden outside the active quest, while editing or after mode changes.
This reuses taught GeoDjango, GeoJSON, async fetch, Leaflet and server-side provider
patterns. Isochrone planning and duration-budget integration are DublinQuest extensions.

Restored time quests compare current attraction coordinates with the saved path.
A moved attraction marks the timing metadata stale and withholds the cached route;
the UI requests regeneration rather than presenting it as currently validated.
