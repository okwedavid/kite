# Deployment and operations

## Local Docker Compose

Install Docker Desktop (Windows/macOS) or Docker Engine and Compose v2. Make sure the Linux engine is running. From the repository root, copy `.env.example` to `.env`; enable `KITE_DEMO` for the labeled fictional environment. Run `docker compose config --quiet`, then `docker compose up --build -d`. The frontend binds to `http://127.0.0.1:8080`; the API is reachable through `/api/v1` on that origin. `docker compose logs -f` shows logs and `docker compose ps` shows readiness. SQLite persists in the named `kite-data` volume; `docker compose down` preserves it. Never use `down -v` unless deliberately deleting the database.

To train the synthetic classifier in the same container and volume, use `docker compose exec backend python -m app.ml experiment --demo --artifacts /data/artifacts` after enabling `KITE_DEMO`. The backend is not published by Compose; Nginx overwrites incoming forwarding headers, and only this private topology is intended to use the wildcard proxy trust in the Compose command. Do not publish that backend port or attach untrusted services to the network. The standalone backend image disables proxy headers by default.

Back up SQLite with its online backup API or stop the stack and copy the entire data volume. Also back up trusted classifier artifacts: their database entries refer to absolute paths. Test restoring both together. One worker per database is the supported topology. Initialization creates additive tables; destructive schema changes will need a real migration and rollback plan.

## Render live-data preview

`render.yaml` prepares a free Docker API and static frontend with demo data disabled and 30-minute ingestion while the backend is awake. A preview can be empty while providers are unavailable. Authorize the private GitHub repository in Render. To avoid a circular first deploy, create the services manually in this order:

1. In Render, choose **New → Web Service**, connect the repository, choose **Docker** with root directory `backend`, and set health check `/api/v1/ready`. Set `PORT=8000`, `KITE_DEMO=false`, `KITE_INGESTION_INTERVAL=1800`, and an optional private random `KITE_ADMIN_TOKEN`. Do not use GitHub credentials as an application admin token. Deploy and record the actual HTTPS origin from the dashboard. Test `/api/v1/health` and `/api/v1/ready`.
2. Choose **New → Static Site** with root `frontend`, build `npm ci && npm run build`, publish `dist`, Node `22.13.1` or newer in the 22 line, and `VITE_API_ORIGIN` set to the API HTTPS origin without a path. Add a rewrite from `/*` to `/index.html`. Deploy and note the assigned frontend HTTPS origin. `VITE_API_ORIGIN` is public and compiled into the bundle; changing it requires rebuild.
3. Set backend `KITE_CORS_ORIGINS` to the actual frontend origin (scheme and host, no trailing slash) then redeploy. Open the frontend, confirm `/api/v1/health` reports `demo: false`, and inspect `/api/v1/sources` after the startup ingestion. Confirm the observed source and timestamp of at least one live signal; when a provider is degraded, do not substitute synthetic data. The browser suite exercises the local topology, not Render.
4. Free API instances may sleep and their local disk is ephemeral. Reports, briefs, history, and any manually generated model artifacts can disappear; this is a disposable demo. For persistence, choose a plan with a mounted writable disk and set `KITE_DATABASE_URL` and the artifact path on that disk. Verify ownership, restart survival, backup/restore, memory capacity, and a cold-start baseline. Start without scheduler, then enable it at a conservative provider-compatible interval if authorized. Review [provider terms](data-engineering.md) before hosting or commercial use.
5. The standalone image does not trust client forwarding headers. Behind a shared hosted proxy the report quota may be shared. Configure a trusted edge/proxy plan and operator moderation before inviting real public submissions; do not expose admin secrets, automatic reports, or unscreened sensitive content as public intelligence.

## Port Harcourt regional sources

Docker enables `KITE_REGIONAL_SOURCES=true` by default. Set it explicitly for native Uvicorn if you want the Channels Television, Premium Times and NEMA feeds and bundled map fallback. The fallback loads at startup and is replaced by a successful nonempty Overpass refresh. See [snapshot coverage and attribution](map-snapshot.md) and [feed coverage](local-news.md). Publisher headlines and agency publications are not verified incidents or emergency alerts.

Without a key, weather still uses the public Open-Meteo endpoint. If you subscribe to Open-Meteo, set `KITE_OPEN_METEO_API_KEY` only in the backend environment and redeploy. Do not add any key to `VITE_*` variables or Git. Avoid HTTP client INFO/debug request URL logging on deployments using the customer endpoint: Open-Meteo authenticates via a query parameter. No paid account or disk is provisioned by this code. The bundled map survives free-tier restarts as part of the image; fetched history and community submissions still need a persistent writable disk for durability.

## Operating checks

- `/api/v1/health` is process liveness; `/api/v1/ready` checks the database. A ready process can still have degraded upstreams.
- `/api/v1/sources` shows source freshness, errors and cache use. An upstream failure never generates a fictional event.
- Monitor failed jobs, disk growth, SQLite write contention, report spam, provider throttling, and client latency. Avoid accepting personal details; current report content is public. Plan moderation, data retention, alerts, access-control audit and backups before a public launch.
- `KITE_CORS_ORIGINS` is a browser allowlist, not auth. See [runtime settings](backend-contract.md#runtime-configuration) for full environment documentation. Compose reads the root `.env`; native Uvicorn reads process environment. On hosted HTTPS use the platform TLS endpoint or an explicitly configured reverse proxy.
