# SPDX-FileCopyrightText: Copyright (c) 2026 FiveAges
# SPDX-License-Identifier: Apache-2.0
"""Mount an Isaac asset-root-relative USD onto this prim when the stage opens.

Reads ``customData["fasim_asset_root_rel_path"]``, resolves it with
``get_assets_root_path()`` (honors ``ISAACSIM_ASSET_REGION_PROFILE`` /
``ISAACSIM_ASSET_ROOT``), and authors a payload on the session edit target.

Optional ``fasim_asset_root_version_fallbacks`` (string[]): Isaac content
versions to try when the current asset root's copy is missing (China 6.2
currently lacks some SimReady Fruit assets such as Apple_A01). Example:
``["6.1", "6.0"]``.

Do not hardcode S3 / omniverse-content URLs in USDA.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.request

import carb
from omni.behavior.scripting.core import BehaviorScript
from pxr import Sdf


_REL_PATH_KEY = "fasim_asset_root_rel_path"
_FALLBACKS_KEY = "fasim_asset_root_version_fallbacks"
_DEFAULT_REL_PATH = (
    "Isaac/SimReady/Residential/Kitchen/Food/Fruit/Apple_A01/sm_apple_a01_01.usd"
)
_VERSION_RE = re.compile(r"(/Assets/Isaac/)(\d+\.\d+)(/|$)")
# China profile asset_root is the OSS endpoint (urllib HEAD → 403). Public CDN
# serves the same keys anonymously; use it for exists-check + payload URL.
_OSS_TO_CDN = (
    (
        "https://simready-cn.s3.oss-cn-shanghai.aliyuncs.com/",
        "https://assets.simready.cn/",
    ),
)


def _payload_asset_paths(prim) -> list[str]:
    op = prim.GetMetadata("payload")
    if not op:
        return []
    if hasattr(op, "GetAddedOrExplicitItems"):
        return [str(p.assetPath) for p in op.GetAddedOrExplicitItems()]
    paths: list[str] = []
    for attr in ("explicitItems", "prependedItems", "addedItems"):
        items = getattr(op, attr, None) or []
        paths.extend(str(p.assetPath) for p in items)
    return paths


def _join_asset_root(root: str, rel: str) -> str:
    return f"{root.rstrip('/')}/{rel.lstrip('/')}"


def _to_public_url(url: str) -> str:
    for oss, cdn in _OSS_TO_CDN:
        if url.startswith(oss):
            return cdn + url[len(oss) :]
    return url


def _rewrite_isaac_version(root: str, version: str) -> str | None:
    match = _VERSION_RE.search(root)
    if not match:
        return None
    return _VERSION_RE.sub(rf"\g<1>{version}\g<3>", root, count=1)


def _http_exists(url: str) -> bool:
    if not url.startswith(("http://", "https://")):
        return True
    public = _to_public_url(url)
    try:
        request = urllib.request.Request(public, method="HEAD")
        with urllib.request.urlopen(request, timeout=8) as response:
            return 200 <= int(response.status) < 400
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
        return False


def _candidate_roots(root: str, fallbacks: list[str]) -> list[str]:
    roots = [root]
    for version in fallbacks:
        rewritten = _rewrite_isaac_version(root, str(version).strip())
        if rewritten and rewritten not in roots:
            roots.append(rewritten)
    return roots


def _resolve_mount(root: str, rel: str, fallbacks: list[str]) -> str | None:
    """Return a loadable payload URL, or None if every candidate 404s."""
    tried: list[str] = []
    for candidate_root in _candidate_roots(root, fallbacks):
        full = _to_public_url(_join_asset_root(candidate_root, rel))
        tried.append(full)
        if _http_exists(full):
            return full
    carb.log_error(
        "MountAssetRoot: no reachable asset for "
        f"{rel!r}; tried: {', '.join(tried)}"
    )
    return None


def _is_official_mount(path: str, rel: str, full: str) -> bool:
    if path == full:
        return True
    rel_norm = rel.lstrip("/")
    normalized = path.replace("\\", "/").rstrip("/")
    if not normalized.endswith("/" + rel_norm) and normalized != rel_norm:
        return False
    return "://" in path or normalized.startswith("/") or normalized.startswith("omniverse:")


class MountAssetRoot(BehaviorScript):
    def on_init(self):
        prim = self.prim
        if not prim or not prim.IsValid():
            carb.log_error(f"MountAssetRoot: invalid prim at {self.prim_path}")
            return

        rel = (prim.GetCustomDataByKey(_REL_PATH_KEY) or _DEFAULT_REL_PATH).strip()
        if not rel:
            carb.log_error(f"MountAssetRoot: empty {_REL_PATH_KEY} on {self.prim_path}")
            return

        fallbacks_raw = prim.GetCustomDataByKey(_FALLBACKS_KEY) or []
        if isinstance(fallbacks_raw, str):
            fallbacks = [fallbacks_raw]
        else:
            fallbacks = [str(v) for v in fallbacks_raw]

        try:
            from isaacsim.storage.native import get_assets_root_path

            root = get_assets_root_path()
        except Exception as exc:  # noqa: BLE001
            carb.log_error(
                f"MountAssetRoot: get_assets_root_path failed for {self.prim_path}: {exc}"
            )
            return

        if not root:
            carb.log_error(f"MountAssetRoot: empty asset root for {self.prim_path}")
            return

        full = _resolve_mount(root, rel, fallbacks)
        if not full:
            return

        current = _payload_asset_paths(prim)
        stale = [path for path in current if _is_official_mount(path, rel, full)]
        if stale == [full] and current.count(full) == 1:
            carb.log_info(f"MountAssetRoot: already mounted {full} -> {self.prim_path}")
            return

        payloads = prim.GetPayloads()
        for path in stale:
            payloads.RemovePayload(Sdf.Payload(path))
        payloads.AddPayload(Sdf.Payload(full))
        carb.log_info(
            f"MountAssetRoot: mounted {full} -> {self.prim_path} (was {current})"
        )
