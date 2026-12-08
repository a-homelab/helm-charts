# Immich

[Immich](https://immich.app) as three workloads on the repository's `common`
library, each with two replicas spread across nodes:

| Component | Runs | Serves |
| --- | --- | --- |
| `main` (`<release>`) | `immich-server` with `IMMICH_WORKERS_INCLUDE=api` | Web UI, API, uploads, websockets on 2283; metrics on 8081 |
| `microservices` | `immich-server` with `IMMICH_WORKERS_EXCLUDE=api` | Background jobs; metrics on 8082 |
| `machine-learning` | `immich-machine-learning` | Smart search, faces and OCR on 3003 |

The chart deploys no database or Redis. Bring them yourself:

- PostgreSQL 14 to 19 with VectorChord (`>=0.3 <2`) in `shared_preload_libraries`.
  Immich runs `CREATE EXTENSION` for `vchord`, `vector`, `cube`,
  `earthdistance`, `pg_trgm`, `unaccent` and `uuid-ossp`. The first four need a
  superuser, so create them ahead of time when Immich's role is not one (the
  `postgresql` chart's `database.extensions` does).
- A Redis-compatible server for BullMQ and the socket.io adapter, with
  eviction off.

Scaling and worker split follow upstream's
[scaling guide](https://docs.immich.app/guides/scaling-immich) and
[workers page](https://docs.immich.app/administration/jobs-workers).

## Configuration

Immich's [config file](https://docs.immich.app/install/config-file) comes
from an existing Secret, `immich.configSecret.name`, at key
`immich.configSecret.key` (default `immich.yaml`). Both server workloads mount
it read-only at `/config/immich.yaml` and get it as `IMMICH_CONFIG_FILE`.

- It is a Secret because the file holds secrets, such as `oauth.clientSecret`,
  and Immich reads it raw, without substituting variables.
- Render it from a template, such as a SealedSecret's or an ExternalSecret's
  `template.data`, so the non-secret settings stay readable where you keep
  them.
- Immich parses it as YAML and refuses to start on an unknown or invalid key.
- With a config file, the admin settings page is read-only.
- Pods read the file at start. Both server Deployments carry a
  `secret.reloader.stakater.com/reload` annotation naming it, the database
  client certificate and the Redis password Secret, so Reloader restarts them
  after a change.

With no name set, nothing is mounted, and Immich keeps its settings in the
database, editable from the settings page.

`immich.timeZone` sets `TZ` on both server workloads. Immich renders
storage-template dates and runs its cron settings, such as the 02:00 database
dump, in that zone; empty means UTC.

`immich.securityHeaders` (default `true`) serves upstream's
[helmet](https://www.npmjs.com/package/helmet) headers and Content-Security-Policy
from the image's `server/helmet.json`. The policy upgrades requests to HTTPS, so
turn it off only for a plain-HTTP instance.

`immich.traces.endpoint` sends OpenTelemetry traces over OTLP/HTTP, sampled at
`immich.traces.sampleRatio`. Empty turns traces off: Immich starts the
OpenTelemetry SDK for its Prometheus metrics without a trace exporter, and the
SDK would otherwise send spans to `localhost:4318`.

## Database and Redis

`immich.database` builds `DB_URL` with `sslmode=verify-full`: Immich sends the
client certificate in `immich.database.clientCertificateSecret` and checks the
server certificate against `ca.crt` from `immich.database.serverCAConfigMap`
(default `homelab-root-ca`, trust-manager's estate root). No password is used.
`DB_VECTOR_EXTENSION=vectorchord` makes a database without VectorChord fail at
startup instead of falling back to pgvector.

`immich.redis` sets `REDIS_HOSTNAME` and `REDIS_PORT`, and
`REDIS_PASSWORD_FILE` when `immich.redis.passwordSecret.name` is set.

## Storage

| Claim | Mounted at | Holds |
| --- | --- | --- |
| `<release>-library` | `/data` | Originals, profile pictures, encoded video, Immich's database dumps |
| `<release>-thumbs` | `/data/thumbs` | Thumbnails and previews, regenerable |

Both are ReadWriteMany, because every server replica mounts them; set
`appResources.pvc.<claim>.spec.storageClassName` to a CephFS class or similar.
Both carry `helm.sh/resource-policy: keep` and Argo CD's `Prune=false,Delete=false`,
so deleting the release keeps the photos. Set
`appResources.pvc.thumbs.enabled: false` to keep thumbnails in the library
claim; the mounts follow.

Back up the database first, then `library/`, `upload/` and `profile/` under
`/data` ([backup guide](https://docs.immich.app/administration/backup-and-restore)).

## Security

Every container runs as UID and GID 1000, upstream's rootless user, with a
read-only root filesystem, all capabilities dropped and no service account
token. `/tmp` is an `emptyDir` in every pod, and machine learning keeps its
models in an `emptyDir` at `/cache`. `fsGroupChangePolicy: OnRootMismatch`
avoids a recursive chown of the library on each start.

## Machine learning

Machine learning downloads upstream's `v2` model exports
(`MACHINE_LEARNING_MODEL_REVISION`, as upstream's compose files set it) into an
`emptyDir` at `/cache`. After five idle minutes its worker process restarts and
frees every model. List models in `MACHINE_LEARNING_PRELOAD__*` variables to
load them again at each restart, for example the text half of the CLIP model so
the first search after a quiet spell is fast.

### On a GPU

The default image is the CPU build. For CUDA, set the tag suffix and request a
GPU:

```yaml
components:
  machine-learning:
    container:
      image:
        tag: '{{ .Chart.AppVersion }}-cuda'
      resources:
        limits:
          nvidia.com/gpu: 1
```

## Exposure

`components.main.routes.main` is an HTTPRoute, off by default. Enable it with a
hostname and a Gateway parent. Its rule disables request timeouts: Immich
v3.4.2 uploads each asset in one request, and the websocket stays open. A proxy
with a body-size limit, such as Cloudflare's 100 MB, breaks larger uploads.

## Tests

```sh
helm unittest charts/immich
```
