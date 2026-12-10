# Lidarr

[Lidarr](https://lidarr.audio), the music collection manager, from the
[linuxserver.io image](https://docs.linuxserver.io/images/docker-lidarr/).
The chart uses the repository's `common` library and runs
`lscr.io/linuxserver/lidarr` at its `appVersion` unless a deployment pins a tag.
linuxserver.io moves the bare version tag with each weekly rebuild, so pin the
tag with its digest.

## Configuration

Lidarr reads its settings from `/config/config.xml`, and an environment
variable named `LIDARR__<SECTION>__<KEY>` overrides each one
([environment variables](https://wiki.servarr.com/lidarr/environment-variables)).
Add them to `components.main.container.env`, which merges with the chart's
`PUID` and `PGID`. Two are worth setting on every deployment:

- `LIDARR__SERVER__ALLOWEDHOSTS`: the hostnames clients use, comma-separated.
  Lidarr answers HTTP 400 to any other `Host` header. Include the Service name
  that Prowlarr and other clients call (`<release>`), its cluster
  FQDN, and any route hostname.
- `LIDARR__SERVER__TRUSTEDNETWORKS`: the addresses of the proxies in front of
  Lidarr, such as the pod CIDR when a Gateway runs in the cluster. Lidarr
  ignores `X-Forwarded-For` from any other peer, and logs the proxy's address
  instead of the client's.

Indexers, download clients, quality profiles, custom formats and the rest live
in Lidarr's database and are configured in its UI or through its API.

## Network

The Service is `<release>` on port 8686. The chart adds no route; add one under
`components.main.routes`.

The probes call `/ping`, which needs no authentication, with `Host: localhost`,
which Allowed Hosts always accepts.

## Storage

`/config` is a ReadWriteOnce claim, `<release>-config`, 1Gi by default, holding
`config.xml`, the SQLite databases, logs, the poster and fanart cache
(`MediaCover`, artist and album artwork that grows with the library) and Lidarr's own backups. The
Deployment uses the Recreate strategy, so the old pod releases the claim and
the database before the new one starts.

An existing claim of that name is adopted, but most PVC fields are immutable:
set `appResources.pvc.config.spec` to the live claim's storage class and size.

The music library and the download client's directory are the deployment's:
add them under `components.main.pod.volumes` and
`components.main.container.volumeMounts`, at the paths Lidarr's root folders and
remote path mappings name.

## Security

The image's s6 init starts as root, takes ownership of `/config` and runs
Lidarr as `PUID`:`PGID` (1000). The pod mounts no service account token and runs
under the runtime's default seccomp profile. The image also supports a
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
