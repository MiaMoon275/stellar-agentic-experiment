"""Start the SpaceGamePrototype runtime from any working directory."""

from __future__ import annotations

import argparse
import faulthandler
import sys
import traceback

from game.asset_loader import AssetLoadError
from game.obj_pipeline import ModelLoadError
from game.runtime import GameRuntime
from game.ship_assembly import AssemblyError


def main() -> int:
    faulthandler.enable(file=sys.stderr, all_threads=True)
    parser = argparse.ArgumentParser(description="SpaceGamePrototype Panda3D test runtime")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--validate",
        action="store_true",
        help="load and verify the scene without opening a display window",
    )
    mode.add_argument(
        "--vfx-demo",
        action="store_true",
        help="show the loaded engine and weapon visual profiles without gameplay hits",
    )
    parser.add_argument("--vfx-speed", type=float, default=20., help="synthetic preview speed, m/s")
    parser.add_argument("--vfx-seed", type=int, default=1, help="reproducible VFX seed; -1 chooses a random seed")
    parser.add_argument("--vfx-stress", type=int, default=1, help="shots per profile per repeated burst (1 is single-shot)")
    parser.add_argument("--vfx-emitter", help="isolate emitter ID in preview")
    arguments = parser.parse_args()
    runtime = None
    try:
        runtime = GameRuntime(headless=arguments.validate)
        if arguments.validate:
            module_count, texture_count = runtime.validate_scene()
            print(f"Validierung erfolgreich: {module_count} Module, {texture_count} Hull-/Modultexturen.")
            return 0
        if arguments.vfx_demo:
            import math
            import secrets
            if not math.isfinite(arguments.vfx_speed) or not 0 <= arguments.vfx_speed <= 10000:
                raise RuntimeError("--vfx-speed must be finite and in [0, 10000]")
            seed = secrets.randbits(64) if arguments.vfx_seed == -1 else arguments.vfx_seed
            print(f"VFX seed: {seed}")
            profile_count = runtime.create_vfx_showcase(arguments.vfx_speed,seed,arguments.vfx_stress,arguments.vfx_emitter)
            print(f"VFX-Profilvorschau gestartet: {profile_count} Waffenprofile, Engine-Layer aktiv.")
        print("Runtime gestartet. Escape beendet das Fenster.")
        runtime.run()
        return 0
    except (AssetLoadError, AssemblyError, ModelLoadError, OSError, RuntimeError, AssertionError) as error:
        print("Runtime-Fehler:", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return 1
    finally:
        if runtime is not None:
            runtime.close_runtime()


if __name__ == "__main__":
    raise SystemExit(main())
