# SPDX-FileCopyrightText: Copyright (c) 2026 FiveAges
# SPDX-License-Identifier: Apache-2.0
"""Mount an Isaac asset-root-relative USD onto this prim when the stage opens.

Reads ``customData["fasim_asset_root_rel_path"]`` (e.g.
``Isaac/Environments/Simple_Warehouse/warehouse_with_forklifts.usd``), resolves it
with ``get_assets_root_path()`` (honors ``ISAACSIM_ASSET_REGION_PROFILE`` /
``ISAACSIM_ASSET_ROOT``), and authors a payload on the session edit target.

Do not hardcode ``https://omniverse-content-production...`` URLs in USDA.
"""

from __future__ import annotations

import carb
from omni.behavior.scripting.core import BehaviorScript
from pxr import Sdf, Usd


_REL_PATH_KEY = "fasim_asset_root_rel_path"
_DEFAULT_REL_PATH = "Isaac/Environments/Simple_Warehouse/warehouse_with_forklifts.usd"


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


def _find_background_variant_set(prim):
    """Return the nearest ancestor VariantSet named 'background' with a selection."""
    cur = prim.GetParent()
    while cur and cur.IsValid() and not cur.IsPseudoRoot():
        vsets = cur.GetVariantSets()
        if vsets.HasVariantSet("background"):
            vs = vsets.GetVariantSet("background")
            if vs.GetVariantSelection():
                return vs
        cur = cur.GetParent()
    return None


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

        try:
            from isaacsim.storage.native import get_assets_root_path

            root = get_assets_root_path()
        except Exception as exc:  # noqa: BLE001 — surface any root-resolve failure
            carb.log_error(
                f"MountAssetRoot: get_assets_root_path failed for {self.prim_path}: {exc}"
            )
            return

        if not root:
            carb.log_error(f"MountAssetRoot: empty asset root for {self.prim_path}")
            return

        full = _join_asset_root(root, rel)
        current = _payload_asset_paths(prim)
        if current == [full]:
            carb.log_info(f"MountAssetRoot: already mounted {full} -> {self.prim_path}")
            return

        # Always author onto the Session Layer (never pollute saved scene USDAs),
        # and scope inside the active `background` variant branch when present so
        # switching warehouse -> empty cleanly unloads the payload.
        stage = prim.GetStage()
        session_layer = stage.GetSessionLayer()
        prim_path = prim.GetPath()
        bg_vs = _find_background_variant_set(prim)
        if bg_vs is not None:
            with bg_vs.GetVariantEditContext(session_layer):
                target = stage.OverridePrim(prim_path)
                payloads = target.GetPayloads()
                payloads.ClearPayloads()
                payloads.AddPayload(Sdf.Payload(full))
            carb.log_info(
                f"MountAssetRoot: mounted {full} -> {self.prim_path} "
                f"(session layer, background={bg_vs.GetVariantSelection()})"
            )
        else:
            with Usd.EditContext(stage, session_layer):
                target = stage.OverridePrim(prim_path)
                payloads = target.GetPayloads()
                payloads.ClearPayloads()
                payloads.AddPayload(Sdf.Payload(full))
            carb.log_info(
                f"MountAssetRoot: mounted {full} -> {self.prim_path} (session layer)"
            )
