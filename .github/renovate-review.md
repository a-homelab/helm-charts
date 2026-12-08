# Renovate review guide: a-homelab/helm-charts

This repository holds the Helm charts a-homelab writes itself: application charts, and `common`, a library chart most new charts build on. a-homelab/gitops deploys them with Argo CD, most of them straight from this repository's `HEAD`, so **merging an update deploys it** for every Application that tracks `HEAD` and syncs automatically. A few Applications pin a commit instead and change only when gitops moves the pin.

A clean `pass` merges the update on its own, so give `pass` only to an update that is safe to deploy unattended. `renovate.jsonc` never automerges a change to a chart's `common` dependency or a major update; Ben merges those.

## How the repository is laid out

- `charts/<name>/Chart.yaml`: the chart's `version`, its `appVersion`, and its `dependencies`. A comment `# renovate: datasource=docker depName=<image>` above `appVersion` means the chart's image tag defaults to `appVersion`, so updating `appVersion` changes the image the chart deploys.
- `charts/<name>/values.yaml`: default values, including image repositories and tags that Renovate updates.
- `charts/<name>/templates/`: the chart's templates. Charts on `common` render almost everything through it.
- `charts/common/`: the library chart, published to `oci://registry.benfu.me/helm` when it changes on `main`. Charts depend on it at `1.0.0-alpha.*`, built from this repository, or at the older `0.1.0`.
- `charts/<name>/ci/` and `charts/<name>/examples/`: values files that CI renders each chart with.
- `docs/`: how charts here are authored (an Open Knowledge Format bundle). Read it before proposing a change to a template.

gitops often sets a chart's image tag in its own values file, which overrides this repository's default. An image update here then changes what a fresh install would get, not what runs today. Say so in the summary when the PR's rendered diff shows the image changing; that's still worth merging, so the defaults don't fall behind.

## The rendered changes

CI renders every chart the update touches, before and after the change, with each values file in its `ci/` and `examples/` directories, or with its defaults when it has none. It checks each render with kubeconform (Kubernetes schemas), pluto (removed and deprecated APIs) and kube-linter, and puts the result in `.renovate-review/rendered/`:

- `index.md`: each chart, its version and `appVersion` before and after, the images that changed, render errors, and check findings, each marked as introduced by the change, there before and after, or fixed by it. Notes list APIs the next Kubernetes minor deprecates or removes.
- `manifests/<chart>--<values>.diff`: what the chart renders differently. Read it for every chart.

An error the change introduces fails CI; report it as `breaking` unless it is unrelated to the update. An error before and after the change is existing and not a finding.

## What to check

- **The application's release notes**, for every release the update spans: breaking changes, changed configuration, new required settings, and data migrations. A chart here sets the application's configuration in its values and templates, so check that the settings it renders still exist in the new release.
- **Chart versions.** Renovate doesn't bump a chart's `version`, and release tooling will. Don't report a missing version bump.
- **linuxserver.io images** carry a build number (`5.2.2-ls240`). A build-only change is a rebuild of the same application release.
- **`common` updates** change what every resource of that chart renders. Read the whole rendered diff, and hold anything that changes a resource's identity (name, labels, selectors) or removes a resource.
- **Restarts.** An image or configuration change restarts the workload. Say so in the summary for anything stateful (databases, Dragonfly, Kafka).

## Adopting features

Read `docs/` before proposing a change to a chart: templates read as the YAML they produce, and logic sits where it is used. A feature finding proposes the values or template change upstream's documentation recommends, in that style.

## Out of scope

- The charts `renovate.jsonc` ignores (mongodb, ntfy, unifi-network-application, unms, and the netbird directories): gitops doesn't deploy them.
