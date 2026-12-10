# Prowlarr

[Prowlarr](https://prowlarr.com), the indexer manager that keeps Sonarr, Radarr,
Lidarr and Readarr supplied with indexers, from the
[linuxserver.io image](https://docs.linuxserver.io/images/docker-prowlarr/).
The chart uses the repository's `common` library and runs
`lscr.io/linuxserver/prowlarr` at its `appVersion` unless a deployment pins a
tag. linuxserver.io moves the bare version tag with each weekly rebuild, so pin
the tag with its digest.

## Configuration

Prowlarr reads its settings from `/config/config.xml`, and an environment
variable named `PROWLARR__<SECTION>__<KEY>` overrides each one
([environment variables](https://wiki.servarr.com/prowlarr/environment-variables)).
Add them to `components.main.container.env`, which merges with the chart's
`PUID` and `PGID`. Two are worth setting on every deployment:

- `PROWLARR__SERVER__ALLOWEDHOSTS`: the hostnames clients use, comma-separated.
  Prowlarr 2.6.3 and later answer HTTP 400 to any other `Host` header. Include
  the Service name the *arr apps call (`<release>`), its cluster FQDN, and any
  route hostname.
- `PROWLARR__SERVER__TRUSTEDNETWORKS`: the addresses of the proxies in front of
  Prowlarr, such as the pod CIDR when a Gateway runs in the cluster. Prowlarr
  ignores `X-Forwarded-For` from any other peer, and logs the proxy's address
  instead of the client's.

Indexers, applications, download clients and notifications live in Prowlarr's
database and are configured in its UI.

## Network

The Service is `<release>` on port 9696, the address the *arr apps sync from.
The chart adds no route; add one under `components.main.routes`.

The probes call `/ping`, which needs no authentication, with `Host: localhost`,
which Allowed Hosts always accepts.

## Storage

`/config` is a ReadWriteOnce claim, `<release>-config`, 1Gi by default, holding
`config.xml`, the SQLite databases, logs and Prowlarr's own backups. The
Deployment uses the Recreate strategy, so the old pod releases the claim and
the database before the new one starts.

An existing claim of that name is adopted, but most PVC fields are immutable:
set `appResources.pvc.config.spec` to the live claim's storage class and size.

## Security

The image's s6 init starts as root, takes ownership of `/config` and runs
Prowlarr as `PUID`:`PGID` (1000). The pod mounts no service account token and
runs under the runtime's default seccomp profile. The image also supports a
non-root, read-only mode that this chart does not use yet.

## Upgrading from 0.1

0.2.0 rebuilds the chart on common 1.0.0-alpha.7. The top-level `image`,
`env`, `resources`, `volumes`, `volumeMounts`, `httpRoute` and
`persistentVolumeClaims` keys are gone in favour of `components.main` and
`appResources`, and the values schema rejects them.

The Deployment's selector gains `app.kubernetes.io/component: main`, which
Kubernetes cannot change in place: delete the Deployment and let the new
release create it. The Service, ServiceAccount, claim and route keep their
names.
