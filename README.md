# vcpkg component data test

This repository tests recent vcpkg-tool component data changes against
vcpkg's experimental [GitHub dependency graph integration][integration]:

- [microsoft/vcpkg-tool#2049][pr-2049]
- [microsoft/vcpkg-tool#2072][pr-2072]
- [microsoft/vcpkg-tool#2073][pr-2073]
- [microsoft/vcpkg-tool#2074][pr-2074]

To make sure the workflow runs the code under test, it builds vcpkg-tool from
source instead of using the released binary from the normal bootstrap path.
Both checkouts are pinned:

| Repository | Commit |
| --- | --- |
| `microsoft/vcpkg-tool` | `4b3657b2874c98b2e3e4cccf48bf10dd9c052532` |
| `microsoft/vcpkg` | `5397c5c9f17bb08fc29d1e7d79433e05704a6b29` |

The vcpkg commit is the scripts revision declared by the pinned vcpkg-tool
commit for its own end-to-end tests.

## Test setup

The workflow runs `vcpkg install` for `x64-linux` and submits the resolved
dependencies to GitHub. It checks the submitted snapshot for detector version
`2.0.0`, canonical `pkg:vcpkg/...` PURLs, direct and indirect relationships,
the `libpng` to `zlib` edge, and a stable workflow/job/triplet correlator that
does not include the run ID.

The same run checks the generated SPDX 2.3 documents for vcpkg PURLs and
git-tree gitoids. It uploads the debug log, submitted snapshot, tool version,
and selected SPDX documents as a `vcpkg-component-data-*` artifact.

## Replacement test

The [baseline run][baseline-run] requested `fmt` and `libpng`, with `zlib`
pulled in transitively. The [replacement run][replacement-run] removed `fmt`
without changing the workflow name, job name, or triplets.

The two snapshots have different run IDs but the same correlator:
`component-data-component-data-target-x64-linux-host-x64-linux`. GitHub's
[current dependency graph][dependency-graph] contains `libpng` and `zlib`, and
the old `fmt` entry is gone.

[integration]: https://learn.microsoft.com/vcpkg/github-integration
[pr-2049]: https://github.com/microsoft/vcpkg-tool/pull/2049
[pr-2072]: https://github.com/microsoft/vcpkg-tool/pull/2072
[pr-2073]: https://github.com/microsoft/vcpkg-tool/pull/2073
[pr-2074]: https://github.com/microsoft/vcpkg-tool/pull/2074
[baseline-run]: https://github.com/JamieMagee/vcpkg-component-data-test/actions/runs/30069149692
[replacement-run]: https://github.com/JamieMagee/vcpkg-component-data-test/actions/runs/30069303224
[dependency-graph]: https://github.com/JamieMagee/vcpkg-component-data-test/network/dependencies
