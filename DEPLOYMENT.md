# Cloud deployment — DublinQuest CA2

This guide prepares the existing Docker application for Render. It does not
provision services. Confirm the region, service plans and budget before creating
resources. Public deployment must be verified using the checks below; local tests
alone do not establish that Render's proxy or database is configured correctly.

## Current release: existing Starter service

The existing deployment is a paid **Starter web service**, a **Free PostgreSQL**
database with PostGIS, and commit `62fb91e` on `ca2/live-adventure` (owner-confirmed,
not independently inspected). Release the reviewed `ca2/time-adventures` branch
into these same services. Do not follow the new-database provisioning steps below
for this update. Do not reimport populated datasets or change the stable SECRET_KEY.

1. Record the current successful deploy and database counts. Confirm a private,
   retrievable backup and the Free database expiry date before proceeding. Free
   Postgres does not provide automatic backups/recovery and expires after 30 days.
   The current web image does not include `pg_dump`; do not assume Shell has it.
   If no approved private backup method is available, stop here rather than
   opening database access or creating/upgrading resources without approval.
2. In Render Settings, set Auto-Deploy to Off before pushing. Manually push
   `ca2/time-adventures`, then select it as the existing service's branch.
3. Keep Dockerfile `./Dockerfile`, root `.`, the default Docker CMD, the existing
   internal database environment and `/health/` health check. In Starter, set
   Pre-Deploy Command to `sh scripts/cloud-release.sh`.
4. Review the environment table below, retaining exact public HTTPS hosts/origins,
   secure/proxy flags and the existing server-side ORS key. No new variable is
   required. Confirm access to foot-walking Isochrones as well as Directions.
5. Select Manual Deploy → Deploy a specific commit and use the reviewed release
   SHA. Pre-deploy checks and migrations must pass before new traffic is served.
   Verify the deployment logs and commit; do not treat `/health/` alone as proof
   that the new migrations or imports exist.
6. In the new service Shell run `python manage.py showmigrations adventures places`,
   `python manage.py migrate --check` and the deployment checks below. Expect
   adventures 0001–0004 applied and the existing source counts preserved. Record
   pre/post quest and reward counts; new tables should initially be empty if this
   is the first gamification release. Test using a separately identified demo quest.

### Compatibility correction for this unpublished release

Original 0003 backfilled existing quests but left a non-null `planning` column
without a persistent SQL default. An old serving/rollback process omitted that
column, causing new quest INSERTs to fail. The unpublished 0003 now supplies
`db_default={}` from the moment the column is created. Migration
`0004_planning_database_default` also installs that default on local databases
where the original 0003 was already applied. It changes no stored values.
Do not fake or reverse these migrations, and do not roll back to the original
0003-only release. Rollback to the earlier live code may leave the additive schema
in place; the default keeps its writes compatible. Reversing 0004 deliberately
leaves the default intact. Reversing 0002/0003 would destroy reward/timing data.

Local verification: 112 Django/PostGIS tests passed, including an older historical
model INSERT. Seven Chrome suites passed with mocked provider/tiles; frontend code
was unchanged by this compatibility fix. Isolated upgrades with all four datasets,
a saved quest, visited stops, a session and reward rows preserved existing values;
both a fresh 0001→0004 upgrade and repair of an original applied 0003 passed.
Production access/backup/expiry, public HTTPS, device installation and the new
Render release remain manual verification gates. See the final release report
for the ordered smoke test and demonstration checklist.

## Architecture and hosting choices

```mermaid
flowchart LR
    Browser[Browser] -->|HTTPS| Edge[Render TLS proxy]
    Edge -->|Private HTTP ingress| Web[Docker: Gunicorn, Django and WhiteNoise]
    Web -->|Private connection with TLS| DB[(Managed PostgreSQL and PostGIS)]
    Browser -->|HTTPS tiles| OSM[OpenStreetMap]
    Web -->|Server-side API key| ORS[HeiGIT / openrouteservice]
```

Use the existing Dockerfile for one web service and a managed PostgreSQL **16**
database in the same Render region and workspace. Version 16 matches local
Compose; verify the provider's PostGIS version after initialization. The database
stores datasets, quests and Django sessions. No persistent web disk is needed:
static assets and the four snapshots are included in the image. pgAdmin remains
local; do not deploy it or the Compose database to a public web service.

Render supports PostGIS on PostgreSQL 13 and later. Its internal database endpoint
supports `sslmode=require`, which encrypts traffic without validating the
self-signed server certificate. This is the documented private-network choice.
Other providers can use `verify-full` with a trusted CA file and matching hostname.
Never downgrade to plaintext to work around a connection failure.

As checked on 6 December 2026, Render advertises paid web hosting from **US$7/month**;
managed database compute, storage and possible usage charges are separate.
Confirm the current total in the dashboard before accepting any plan. A paid web
service is the straightforward option for this guide because it supports a
pre-deploy command and shell access. Free web services sleep after 15 idle minutes
and do not support pre-deploy commands or shell access. Free Postgres expires after
30 days and has no backups. Do not rely on that expiry window for assessment access.

Provider references: [Docker hosting](https://render.com/hosting/docker),
[pricing](https://render.com/pricing), [free limits](https://render.com/docs/free),
[PostGIS support](https://render.com/docs/postgresql-extensions),
[database connections and access control](https://render.com/docs/postgresql-creating-connecting),
[deploy commands](https://render.com/docs/deploys).

## 1. Prepare the branch and managed database

1. Review and manually push the approved `ca2/time-adventures` branch. In Render,
   connect the correct GitHub repository and select this branch. Disable automatic
   deploys initially so each database-affecting release can be reviewed.
2. After approving the cost, create managed PostgreSQL 16 in your chosen region.
   Use a new cloud database; do not replace or reset the local Compose database.
3. In the database's **Networking / Access Control** settings, remove the default
   public `0.0.0.0/0` rule and leave external access blocked. Confirm the dashboard
   shows no allowed external IPs. Private same-region access remains available.
   Do not add a public database rule for initialization or tests.
4. Copy the **internal** hostname, database name, user and password into the web
   service's secret environment fields. Do not paste credentials into source,
   screenshots, shell command history or logs. Render's managed role differs from
   the local `docker/db/01-app-user.sql` role; do not run that local initializer
   against Render. The managed migration role must be able to create the PostGIS
   extension and application tables. It does not need a publicly accessible port.

## 2. Configure the Docker web service

Select **Docker**, root directory `.`, Dockerfile `./Dockerfile`, the same region
as the database, and health check path **`/health/`**. Keep the default Docker CMD:
it collects static assets then starts Gunicorn on `0.0.0.0:${PORT:-8000}`. Render
supplies `PORT`; local Compose continues using port 8000. Use a single instance
initially. Do not add a persistent disk, pgAdmin, a separate static service or a
new framework.

Set these variables in the Render web service. These are Django's direct variable
names: local Compose translates `DJANGO_SECRET_KEY` to `SECRET_KEY`, for example;
Render does not perform that translation.

| Variable | Cloud value / purpose |
| --- | --- |
| `SECRET_KEY` | New random secret, at least 50 characters; keep stable across releases. Do not reuse the example value. |
| `DEBUG` | `False` |
| `ALLOWED_HOSTS` | Actual assigned hostname, e.g. `your-service.onrender.com`; comma-separated exact hosts for additional custom domains. No scheme or wildcard. |
| `CSRF_TRUSTED_ORIGINS` | `https://your-service.onrender.com`; comma-separated exact HTTPS origins for additional domains, without trailing slashes. Same-origin requests remain the normal flow. |
| `HTTPS_ENABLED` | `True`: secure session/CSRF cookies, HTTPS redirects and HSTS. |
| `TRUST_PROXY_SSL_HEADER` | `True` **only after confirming the proxy boundary described below**. Disabled by default. |
| `SECURE_HSTS_SECONDS` | Defaults to `3600` in HTTPS mode. Subdomains and preload remain disabled. |
| `DATABASE_NAME` | Managed database name. |
| `DATABASE_USER` | Managed database user with migration/import permissions. |
| `DATABASE_PASSWORD` | Managed database password, stored as a secret. |
| `DATABASE_HOST` | Internal hostname, without scheme or port. |
| `DATABASE_PORT` | `5432` |
| `DATABASE_SSLMODE` | `require` for Render's internal endpoint; the HTTPS-mode default. |
| `DATABASE_SSLROOTCERT` | Leave unset for Render. For another provider, path to its trusted CA file when using certificate verification. Never store private keys in Git. |
| `ORS_API_KEY` | Your server-side HeiGIT key for pedestrian routes. Without it, saved quests and all spatial operations work with the existing straight-line fallback. |

Do not upload the local `.env`, use database credentials as Django staff logins,
or put secrets in Docker build arguments. No `DATABASE_URL` parser is needed:
Render provides individual connection details accepted by the existing settings.
Database connections have a five-second connection timeout and a maximum age of
60 seconds, with connection health checks enabled.

### Proxy trust and HTTPS

Render terminates TLS before forwarding HTTP to Gunicorn. Django therefore needs
to recognize the original protocol to avoid redirect loops and accept valid CSRF
requests. `TRUST_PROXY_SSL_HEADER=True` enables only
`SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')`.
`USE_X_FORWARDED_HOST` stays false, and exact `ALLOWED_HOSTS` still apply.

Enable this only where the hosting proxy replaces client-supplied
`X-Forwarded-Proto` and the container's listening port cannot be reached directly
by untrusted clients. Use Render's standard web-service ingress without another
unverified proxy in front. Confirm that boundary with the current provider
configuration/support and the public tests below before opening access. The
setting is an assertion about the hosting setup, not an IP-based proxy filter.
Do not enable it for an arbitrarily exposed Docker port or untrusted private
network. Gunicorn's forwarded-IP allowlist is not broadened by this change.

Internal HTTP `/health/` probes are exempt from HTTPS redirection so they actually
query PostGIS. All other HTTP paths redirect. The health response retains
`{"status":"ok"}` or a 503 without database details; it does not certify imports
or applied migrations. OSM's `strict-origin-when-cross-origin` referrer policy is
preserved. Keep the frontend and API on the same origin; no CORS change is needed.

See [Django proxy-header guidance](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header)
and [Render health checks](https://render.com/docs/health-checks).

## 3. Initialize the schema and release

Set the web service's **Pre-Deploy Command** to:

```sh
sh scripts/cloud-release.sh
```

This runs these commands, stopping at the first failure:

```sh
python manage.py check --deploy --fail-level WARNING
python manage.py migrate --noinput
python manage.py migrate --check
```

GeoDjango's PostGIS backend creates `postgis` if missing before applying migrations.
If the managed role cannot enable it, ask the provider/administrator to run
`CREATE EXTENSION IF NOT EXISTS postgis;` on the intended database, then retry.
Do not grant superuser access or change existing migrations to bypass the error.
Check permissions and extension support before treating the first deploy as ready.

No migrations or imports run during image build. Pre-deploy runs separately from
the new web instance, so do not collect static files there: the normal container
startup does that in its own filesystem. A failed pre-deploy should block the new
release. Later migrations must remain compatible with the previous running code.

After the initial deploy, open the Render **web service Shell** and verify:

```sh
python manage.py shell -c 'from django.db import connection; c=connection.cursor(); c.execute("SELECT PostGIS_Version()"); print(c.fetchone()[0]); c.execute("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()"); print("Database TLS:", c.fetchone()[0]); c.close()'
```

Expect a PostGIS version and `Database TLS: True`. Do not print the connection
settings or environment. If TLS or EPSG support fails, stop and resolve it before
importing or accepting user data.

## 4. Import the four bundled snapshots

Run once in the web service Shell, in this order:

```sh
mkdir -p data/import-reports
python manage.py import_canvas > data/import-reports/canvas.json
python manage.py import_public_art --source-srid 4326 > data/import-reports/public_art.json
python manage.py import_heritage > data/import-reports/heritage.json
python manage.py import_parks > data/import-reports/parks.json
python manage.py shell -c 'from places.models import DatasetSource, Place, Park; print("Sources:", DatasetSource.objects.count(), "Places:", Place.objects.count(), "Parks:", Park.objects.count())'
```

Check each exit status before continuing. On a new database expect **4 sources,
922 places and 484 parks**. Each importer checks the original SHA-256, applies the
qualified exclusions/transformation to EPSG:2157, and commits atomically per
dataset. Reports contain row-level reasons. Preserve required reports privately
outside the ephemeral web filesystem before redeployment.

Rerunning updates source-keyed records without creating duplicates or deleting
quests/unrelated records. It **does restore imported fields and park points**, so
do not automatically import on every startup/release or rerun over staff edits
without reviewing the changes. Importing all four datasets is not a single
transaction: if one fails, correct the cause and rerun that command. See
[data provenance and exclusions](DATA_SOURCES.md) for counts and licensing.

For staff CRUD, create an account using `python manage.py createsuperuser` in the
web Shell. Keep it separate from Render, PostgreSQL and ORS credentials.

## 5. Verify the deployment

In the web Shell:

```sh
python manage.py check
python manage.py check --deploy --fail-level WARNING
python manage.py migrate --check
python manage.py makemigrations --check --dry-run
python -m pip check
```

The deployment checks reject cloud debug mode, wildcard/default-only hosts,
missing proxy HTTPS recognition, unsafe trusted origins, non-TLS database options
and a missing configured CA file. Django adds its standard security checks. These
checks inspect configuration; they cannot establish real network isolation,
certificate behaviour or protection against a spoofed proxy header.

When deploying the reviewed PWA branch, also check `/manifest.webmanifest`,
`/service-worker.js` and `/offline/` over the public HTTPS origin. Keep the worker
at the root URL with its no-cache response headers. A proxy/CDN must not cache
private API or HTML responses. Follow the [PWA device and offline checklist](FRONTEND_TESTING.md#pwa-installation-and-offline-testing);
local Chromium installability checks do not replace Android/iOS device testing.

Live Adventure Mode also needs a secure context and browser location permission.
Keep geolocation available for the same-origin page if configuring a
Permissions-Policy header. Optional `CHECK_IN_RADIUS_M=50` and
`CHECK_IN_MAX_ACCURACY_M=25` configure server validation; Compose forwards these
from `.env`, while cloud hosts set the same names directly. Run `manage.py check`
after changing them. Tracking is foreground-only and GPS fixes are not persisted;
manual progress works without permission. See the indoor demonstration guide in
[FRONTEND_TESTING.md](FRONTEND_TESTING.md#live-adventure-mode--indoor-demonstration).

Cloud mode deliberately silences only Django's `security.W005` and
`security.W021`: HSTS applies to this hostname, without asserting control over
subdomains or committing it to the browser preload list. Other deployment warnings
still fail the release check.

Replace the example hostname below with the actual public hostname:

```sh
curl -I http://your-service.onrender.com/
curl -I https://your-service.onrender.com/
curl -fsS https://your-service.onrender.com/health/
curl -I -H 'X-Forwarded-Proto: http' https://your-service.onrender.com/
```

Expect an HTTP-to-HTTPS redirect, a successful HTTPS page with HSTS and
`Referrer-Policy: strict-origin-when-cross-origin`, and `{"status":"ok"}`. The
last request should still succeed over HTTPS without a redirect loop, indicating
the ingress is replacing the supplied protocol header. Confirm this matches the
provider's trust guarantee; this single check is not a full proxy security audit.

In a browser, check:

1. Real OSM imagery loads visibly, and local CSS/JS are served without errors.
2. Session and CSRF cookies have `Secure`; quest creation/visit updates work over
   HTTPS. A missing CSRF token or foreign Origin is rejected. Another browser
   session cannot retrieve the first browser's quest.
3. All three spatial controls work, and GeoJSON remains longitude/latitude.
4. Generate a five-stop quest, mark a visit, then restart/redeploy the web service:
   the same browser can reopen it with progress intact. Keep `SECRET_KEY` stable.
5. Test walking routes once if credentials are configured. For repeated browser
   tests use mocked routing as documented in [FRONTEND_TESTING.md](FRONTEND_TESTING.md).
   Test missing-key/provider-error fallback in an isolated staging setup.
6. Confirm the database's public access list is empty and no pgAdmin service exists.

Run the full Django/PostGIS suite **locally or against a separate disposable test
database**, never the live assessment database:

```sh
docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < scripts/create_test_database.sql
docker compose run --rm web python manage.py test places adventures config --keepdb
```

These are the existing local test commands; the prepared `test_<POSTGRES_DB>`
database is separate from application data. Browser regression commands and
responsive checks are in [FRONTEND_TESTING.md](FRONTEND_TESTING.md). Use a staging
URL via `DQ_TEST_URL` for browser tests only after approving their temporary quest
creation/deletion. No production database creation privileges are required for
the running web application.

### Local verification — 6 December 2026

- All **66 Django/PostGIS tests** passed, including cloud settings, HTTPS host
  handling, secure cookies, guest CSRF, ownership and the existing spatial/import
  tests. There are no pending migrations, dependency conflicts or API-schema errors.
- A disposable local PostGIS container accepted TLS connections with
  `sslmode=require`. Starting with no PostGIS extension, the release script
  enabled it through GeoDjango and applied all migrations. Both complete import
  runs produced 922 places, 484 parks and four sources; the second created no
  duplicates. Repeating the release script succeeded.
- The Docker CMD served the application with `PORT=10000`; internal health checks
  and simulated proxy HTTPS/HSTS responses succeeded. Local Compose was also
  rebuilt and started using the original HTTP configuration.
- Both existing Chrome browser suites passed with mocked routing/tiles. The
  workspace suite initially failed its scroll-position assertion on two runs,
  then passed in a fresh isolated runner. A comparison using the original Part 1
  settings also passed. Treat that assertion as timing-sensitive and manually
  verify desktop journey scrolling during the public deployment review.
- The original database retained 922 places, 484 parks, four sources, 49 saved
  adventures and 265 stops. All four original dataset hashes remained unchanged.

This verifies the local preparation, not a live Render deployment. Render database
permissions/TLS, actual ingress header replacement, public HTTPS, external access
restrictions, paid-plan resources and live ORS/OSM access still require verification
on the approved hosting account. No cloud services were created for these tests.

## Updates, backups and rollback

### Gamification release — approval required

Review `ca2/gamification` before manually pushing/selecting it for a Render release.
This feature adds `adventures/0002_guest_rewards`; the existing
`sh scripts/cloud-release.sh` applies it through `migrate --noinput`. No new service,
dependency, environment variable or dataset import is needed. Keep the current
database credentials, stable secret, HTTPS configuration and existing data.
Take a private database backup/export first. If the deployed service uses a
different approved release mechanism, run the migration there before serving the
new code; do not assume the dashboard Shell is available on a free instance.

After the approved release, verify existing quest counts/progress, `/health/`,
`/api/rewards/` (initial zero rewards for existing guests), and one explicitly
approved GPS test quest. Older progress receives no inferred reward backfill.
Check undo/reopen and a repeat check-in: XP must not increase twice. The service
worker should offer the updated public assets without caching the rewards API.
Run reward browser suites against disposable test data, not assessment data: reward
history deliberately survives deleting their quests. New reward tables/nullable
column are additive; rolling code back does not remove earned history. Prefer a
forward fix after reward writes. Reversing this migration deletes the ledger and
GPS-method evidence and requires a separately approved backup/recovery decision.

Before a release, review the diff, run local tests and take a managed database
backup/export. Confirm the chosen plan's retention and practice restoring to a
**separate** database. Keep exports private; they include sessions and saved quests.
Do not print connection URLs or commit backups. Release the reviewed commit
manually, run the pre-deploy checks/migrations, then verify health and guest flow.

If new code fails, use Render's rollback to the previous successful image/commit.
Code rollback does **not** reverse migrations, imports or restore data. The original
cloud-readiness change added no model migrations; the current release includes
adventure migrations 0002–0004. For future schema changes, prefer
backward-compatible fixes; review migration reversibility before any reverse
migration. Restore a backup only with explicit approval and preferably into a new
database for validation before switching. Never use `flush`, drop tables, delete
volumes or rerun all imports as routine recovery steps.

Changing `SECRET_KEY` can invalidate guest sessions. A local browser's existing
localhost cookie will not transfer to the new cloud hostname. Files written in
the web container disappear on replacement; PostgreSQL data persists separately.
Keep the original [local setup](README.md#running-locally) available during cloud
verification. Provider costs, actual proxy behaviour, PostGIS/TLS permissions,
resource limits and live deployment still require confirmation on your account.

### Time-planning release

Apply migrations through `adventures/0004_planning_database_default` through the existing release
procedure before starting this version. No dataset imports are needed for an
already populated database. `ORS_API_KEY` now also enables time planning and needs
access to the foot-walking Isochrones and Directions services. Configure it only
on the server. Without it, distance planning remains available, but time planning
returns an explicit error. The new JSON field is additive; back up as normal.
Rolling back application code preserves metadata; do not reverse/drop the field
as a routine rollback. Saved validated time routes persist until regeneration.

Each time attempt uses one isochrone and up to three Directions requests with
six-second socket timeouts. Review real account quotas and worker latency before
heavy public use; a per-session cooldown does not cap total account consumption.
This feature has not been deployed to or load-tested on Render by this change.
