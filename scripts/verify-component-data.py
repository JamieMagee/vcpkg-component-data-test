#!/usr/bin/env python3

import argparse
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, unquote


CANONICAL_PURL_PREFIX = "pkg:vcpkg/"
LEGACY_PURL_PREFIX = "pkg:github/vcpkg/"
GITOID_PATTERN = re.compile(r"gitoid:tree:sha1:([0-9a-f]{40})")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def dependency_name(dependency: object) -> str:
    if isinstance(dependency, str):
        return dependency
    require(isinstance(dependency, dict), f"unsupported manifest dependency: {dependency!r}")
    name = dependency.get("name")
    require(isinstance(name, str), f"manifest dependency has no name: {dependency!r}")
    return name


def parse_purl(purl: str) -> tuple[str, dict[str, list[str]]]:
    require(purl.startswith(CANONICAL_PURL_PREFIX), f"non-canonical vcpkg PURL: {purl}")
    require(not purl.startswith(LEGACY_PURL_PREFIX), f"legacy GitHub vcpkg PURL: {purl}")
    name_and_version, _, query = purl[len(CANONICAL_PURL_PREFIX) :].partition("?")
    name, _, _ = name_and_version.partition("@")
    return unquote(name), parse_qs(query)


def extract_snapshot(debug_log: Path) -> dict[str, object]:
    decoder = json.JSONDecoder()
    snapshots: list[dict[str, object]] = []
    normalized_lines = []

    for line in debug_log.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("[DEBUG] "):
            line = line[len("[DEBUG] ") :]
        normalized_lines.append(line)

    normalized_log = "\n".join(normalized_lines)
    start = normalized_log.find("{")
    while start != -1:
        try:
            value, end = decoder.raw_decode(normalized_log[start:])
        except json.JSONDecodeError:
            start = normalized_log.find("{", start + 1)
            continue

        if (
            isinstance(value, dict)
            and isinstance(value.get("detector"), dict)
            and value["detector"].get("name") == "vcpkg"
            and "manifests" in value
        ):
            snapshots.append(value)
        start = normalized_log.find("{", start + end)

    unique_snapshots = {
        json.dumps(snapshot, sort_keys=True): snapshot for snapshot in snapshots
    }
    require(
        len(unique_snapshots) == 1,
        f"expected one vcpkg dependency snapshot, found {len(unique_snapshots)}",
    )
    return next(iter(unique_snapshots.values()))


def verify_snapshot(
    snapshot: dict[str, object],
    manifest: dict[str, object],
    debug_log: Path,
    triplet: str,
) -> None:
    log_text = debug_log.read_text(encoding="utf-8", errors="replace")
    require(
        "Dependency graph submission successful." in log_text,
        "vcpkg did not report a successful dependency graph submission",
    )

    detector = snapshot["detector"]
    require(isinstance(detector, dict), "snapshot detector is not an object")
    require(detector.get("name") == "vcpkg", "unexpected snapshot detector name")
    require(detector.get("version") == "2.0.0", "unexpected snapshot detector version")

    job = snapshot["job"]
    require(isinstance(job, dict), "snapshot job is not an object")
    workflow = os.environ["GITHUB_WORKFLOW"]
    job_name = os.environ["GITHUB_JOB"]
    run_id = os.environ["GITHUB_RUN_ID"]
    expected_correlator = (
        f"{workflow}-{job_name}-target-{triplet}-host-{triplet}"
    )
    require(job.get("id") == run_id, "snapshot job ID does not match GITHUB_RUN_ID")
    require(
        job.get("correlator") == expected_correlator,
        f"unexpected snapshot correlator: {job.get('correlator')!r}",
    )
    require(run_id not in expected_correlator, "snapshot correlator contains the run ID")
    require(snapshot.get("sha") == os.environ["GITHUB_SHA"], "snapshot SHA mismatch")
    require(snapshot.get("ref") == os.environ["GITHUB_REF"], "snapshot ref mismatch")

    manifests = snapshot["manifests"]
    require(isinstance(manifests, dict), "snapshot manifests is not an object")
    snapshot_manifest = manifests["vcpkg.json"]
    require(isinstance(snapshot_manifest, dict), "vcpkg snapshot manifest is not an object")
    resolved = snapshot_manifest["resolved"]
    require(isinstance(resolved, dict), "snapshot resolved dependencies is not an object")

    expected_direct = {
        dependency_name(dependency)
        for dependency in manifest.get("dependencies", [])
    }
    actual_direct: set[str] = set()
    resolved_by_name: dict[str, list[tuple[str, dict[str, object]]]] = {}

    for purl, item in resolved.items():
        require(isinstance(purl, str), "snapshot contains a non-string PURL key")
        require(isinstance(item, dict), f"snapshot item for {purl} is not an object")
        require(item.get("package_url") == purl, f"package_url mismatch for {purl}")
        name, query = parse_purl(purl)
        require(query.get("triplet") == [triplet], f"missing triplet in PURL: {purl}")
        relationship = item.get("relationship")
        require(
            relationship in {"direct", "indirect"},
            f"unexpected relationship for {purl}: {relationship!r}",
        )
        if relationship == "direct":
            actual_direct.add(name)
        resolved_by_name.setdefault(name, []).append((purl, item))

    require(
        actual_direct == expected_direct,
        f"direct dependencies differ: expected {sorted(expected_direct)}, "
        f"found {sorted(actual_direct)}",
    )
    require("zlib" in resolved_by_name, "zlib is missing from the dependency snapshot")
    require(
        any(item.get("relationship") == "indirect" for _, item in resolved_by_name["zlib"]),
        "zlib is not marked indirect",
    )

    libpng_items = [
        item
        for _, item in resolved_by_name.get("libpng", [])
        if item.get("relationship") == "direct"
    ]
    require(len(libpng_items) == 1, "expected one direct libpng snapshot entry")
    libpng_dependencies = libpng_items[0].get("dependencies")
    require(isinstance(libpng_dependencies, list), "libpng dependencies is not an array")
    require(
        any(parse_purl(purl)[0] == "zlib" for purl in libpng_dependencies),
        "libpng does not reference zlib as a child dependency",
    )


def verify_spdx(
    installed_root: Path,
    output_root: Path,
    expected_ports: set[str],
    triplet: str,
) -> None:
    output_root.mkdir(parents=True, exist_ok=True)

    for port in sorted(expected_ports):
        source = installed_root / triplet / "share" / port / "vcpkg.spdx.json"
        require(source.is_file(), f"missing generated SPDX document: {source}")
        document = json.loads(source.read_text(encoding="utf-8"))
        require(document.get("spdxVersion") == "SPDX-2.3", f"{port} is not SPDX 2.3")
        require(
            "/v2.3/" in document.get("$schema", ""),
            f"{port} does not reference the SPDX 2.3 schema",
        )

        packages = document.get("packages")
        require(isinstance(packages, list), f"{port} SPDX packages is not an array")
        port_packages = [
            package
            for package in packages
            if isinstance(package, dict) and package.get("SPDXID") == "SPDXRef-port"
        ]
        require(len(port_packages) == 1, f"{port} has no unique SPDXRef-port package")

        external_refs = port_packages[0].get("externalRefs")
        require(isinstance(external_refs, list), f"{port} has no external references")
        purl_refs = [
            ref
            for ref in external_refs
            if isinstance(ref, dict) and ref.get("referenceType") == "purl"
        ]
        require(len(purl_refs) == 1, f"{port} has no unique PURL external reference")
        require(
            purl_refs[0].get("referenceCategory") == "PACKAGE-MANAGER",
            f"{port} PURL has the wrong reference category",
        )
        purl = purl_refs[0].get("referenceLocator")
        require(isinstance(purl, str), f"{port} PURL locator is not a string")
        purl_name, purl_query = parse_purl(purl)
        require(purl_name == port, f"{port} SPDX PURL names {purl_name}")
        require(
            purl_query.get("triplet") == [triplet],
            f"{port} SPDX PURL has the wrong triplet",
        )
        vcs_urls = purl_query.get("vcs_url")
        require(vcs_urls and len(vcs_urls) == 1, f"{port} SPDX PURL has no VCS URL")

        gitoid_refs = [
            ref
            for ref in external_refs
            if isinstance(ref, dict) and ref.get("referenceType") == "gitoid"
        ]
        require(len(gitoid_refs) == 1, f"{port} has no unique gitoid external reference")
        gitoid = gitoid_refs[0].get("referenceLocator")
        require(isinstance(gitoid, str), f"{port} gitoid locator is not a string")
        match = GITOID_PATTERN.fullmatch(gitoid)
        require(match is not None, f"{port} has an invalid git-tree gitoid: {gitoid}")
        require(
            vcs_urls[0].endswith(f"@{match.group(1)}"),
            f"{port} PURL VCS URL and gitoid identify different trees",
        )

        shutil.copy2(source, output_root / f"{port}.spdx.json")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--debug-log", type=Path, required=True)
    parser.add_argument("--installed-root", type=Path, required=True)
    parser.add_argument("--triplet", required=True)
    parser.add_argument("--snapshot-output", type=Path, required=True)
    parser.add_argument("--spdx-output", type=Path, required=True)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    snapshot = extract_snapshot(args.debug_log)
    verify_snapshot(snapshot, manifest, args.debug_log, args.triplet)

    expected_ports = {
        dependency_name(dependency)
        for dependency in manifest.get("dependencies", [])
    }
    expected_ports.add("zlib")
    verify_spdx(
        args.installed_root,
        args.spdx_output,
        expected_ports,
        args.triplet,
    )

    args.snapshot_output.parent.mkdir(parents=True, exist_ok=True)
    args.snapshot_output.write_text(
        json.dumps(snapshot, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        "Verified dependency snapshot and SPDX documents for "
        + ", ".join(sorted(expected_ports))
    )


if __name__ == "__main__":
    main()
