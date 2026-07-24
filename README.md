# vcpkg component-data test

This repository exercises vcpkg's experimental
[GitHub dependency graph integration][integration] with component-data changes
from:

- [microsoft/vcpkg-tool#2049][pr-2049]
- [microsoft/vcpkg-tool#2072][pr-2072]
- [microsoft/vcpkg-tool#2073][pr-2073]
- [microsoft/vcpkg-tool#2074][pr-2074]

The workflow builds vcpkg-tool from source rather than bootstrapping the latest
released binary. It pins:

- vcpkg-tool: `4b3657b2874c98b2e3e4cccf48bf10dd9c052532`
- vcpkg scripts: `5397c5c9f17bb08fc29d1e7d79433e05704a6b29`

The scripts revision is the revision declared by that vcpkg-tool commit for its
own end-to-end tests.

## What the workflow checks

The workflow runs a real `vcpkg install` on `x64-linux`, submits the resolved
dependencies to GitHub, and verifies:

- detector version `2.0.0`;
- canonical `pkg:vcpkg/...` package URLs;
- direct and indirect dependency relationships;
- the `libpng` to `zlib` dependency edge;
- a stable workflow/job/triplet correlator that excludes the run ID;
- generated SPDX 2.3 documents;
- vcpkg PURL and git-tree gitoid external references.

The first repository revision requests `fmt` and `libpng`; `libpng` brings in
`zlib` transitively. A later revision removes `fmt`. The final dependency graph
should retain `libpng` and `zlib` without retaining stale `fmt` data from the
first workflow run.

Each run uploads its debug log, submitted snapshot, tool version, and selected
generated SPDX documents as a `vcpkg-component-data-*` artifact.

[integration]: https://learn.microsoft.com/vcpkg/github-integration
[pr-2049]: https://github.com/microsoft/vcpkg-tool/pull/2049
[pr-2072]: https://github.com/microsoft/vcpkg-tool/pull/2072
[pr-2073]: https://github.com/microsoft/vcpkg-tool/pull/2073
[pr-2074]: https://github.com/microsoft/vcpkg-tool/pull/2074
