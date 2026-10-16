import unittest
from dataclasses import replace
from types import SimpleNamespace

from panda3d.core import Vec3

from game.runtime import GameRuntime
from game.weapons import ProjectileTarget, WeaponConfig, WeaponMount, WeaponSystem


class RuntimeVfxIntegrationTests(unittest.TestCase):
    def test_runtime_starts_in_empty_unbounded_map_with_loaded_skybox(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            self.assertEqual(runtime.map_definition.id, "sol")
            self.assertEqual(runtime.map_definition.galaxy_position, (0, 0))
            self.assertEqual(runtime.test_world_root, None)
            self.assertEqual(runtime.cube_ids, ())
            self.assertEqual(runtime.collision_obstacles, ())
            self.assertIsNone(runtime.world_bounds)
            self.assertEqual(tuple(target.id for target in runtime.target_manager.objects()), ("player_ship_01",))
            self.assertIsNotNone(runtime.skybox)
            self.assertEqual(runtime.skybox.getName(), "map-skybox")
            self.assertIsNotNone(runtime.skybox.getTexture())
            self.assertEqual(
                runtime.map_definition.skybox_path,
                runtime.project_root / "content/textures/skyboxes/purple-glow.png",
            )
            runtime._assert_scene()
        finally:
            runtime.close_runtime()

    def test_profile_showcase_does_not_create_gameplay_projectiles(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            preview_count = runtime.create_vfx_showcase()

            self.assertEqual(preview_count, 3)
            self.assertEqual(runtime.weapon_system.projectiles, [])
            self.assertEqual(len(runtime._vfx_demo_projectiles), 3)
            self.assertEqual(runtime.vfx.active_count, 12)
            runtime.create_vfx_showcase()
            self.assertEqual(len(runtime._vfx_demo_projectiles), 3)
            self.assertEqual(runtime.vfx.active_count, 12)
            self.assertEqual(
                len(runtime.scene_root.findAllMatches("**/projectile-visual")),
                3,
            )
            self.assertEqual(
                runtime._update_vfx_showcase(SimpleNamespace(cont="continue")),
                "continue",
            )
        finally:
            runtime.close_runtime()

    def test_engine_layers_stop_births_at_idle_and_emit_at_full_throttle(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            effect = next(iter(runtime.engine_effects.values()))
            self.assertEqual(set(effect.layers), {"core", "shell"})
            self.assertEqual(set(effect.plume_layers), {"core", "shell"})
            for node in effect.plume_layers.values():
                self.assertEqual(node.getPos(), Vec3(*effect.config["emitter_offset"]))

            runtime.flight_state.speed_input_percent = 0.0
            runtime._update_engine_effects()
            for layer in effect.layers.values():
                self.assertEqual(layer.particles.getBirthRate(), 1e9)

            runtime.flight_state.speed_input_percent = 50.0
            for _ in range(8):
                runtime._update_engine_effects(0.1)
            half_scale = effect.plume_layers["shell"].getScale().x
            self.assertGreater(half_scale, 0.0)

            runtime.flight_state.speed_input_percent = 100.0
            for _ in range(8):
                runtime._update_engine_effects(0.1)
            self.assertGreater(effect.plume_layers["shell"].getScale().x, half_scale)
            for _ in range(8):
                runtime.particleMgr.doParticles(0.1)
                runtime.physicsMgr.doPhysics(0.1)

            self.assertTrue(
                all(layer.particles.getLivingParticles() > 0 for layer in effect.layers.values())
            )
            for layer in effect.layers.values():
                self.assertEqual(layer.emitter.getExplicitLaunchVector(), Vec3(0, -1, 0))

            runtime.flight_state.speed_input_percent = 0.0
            runtime._update_engine_effects()
            for layer in effect.layers.values():
                self.assertEqual(layer.particles.getBirthRate(), 1e9)
            for _ in range(12):
                runtime._update_engine_effects(0.1)
            self.assertTrue(all(node.isHidden() for node in effect.plume_layers.values()))
            self.assertTrue(
                all(layer.particles.getLivingParticles() > 0 for layer in effect.layers.values())
            )
            for _ in range(8):
                runtime.particleMgr.doParticles(0.1)
                runtime.physicsMgr.doPhysics(0.1)
            self.assertTrue(
                all(layer.particles.getLivingParticles() == 0 for layer in effect.layers.values())
            )
        finally:
            runtime.close_runtime()

    def test_only_confirmed_damage_spawns_profiled_impact_effects(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            runtime.damage_system.register("vfx-test-target", shield=5.0, hull=20.0)
            module = next(item for item in runtime.ship_assembly.modules if item.weapon_config)
            config = WeaponConfig.from_asset_config(module.weapon_config)
            weapon = WeaponSystem()
            mount = WeaponMount("vfx-test-weapon", Vec3(0, 0, 0), Vec3(0, 1, 0), config)
            shots = weapon.request_fire(
                True, Vec3(0, 1, 0), (mount,), 0.0, lambda *_: False
            )
            hits = weapon.advance_projectiles(
                0.25,
                (ProjectileTarget("vfx-test-target", Vec3(0, 3, 0), 0.3),),
            )

            self.assertEqual(len(shots), 1)
            self.assertEqual(len(hits), 1)
            self.assertIsNone(runtime._apply_projectile_hit(replace(hits[0], target_id="missing-target")))
            self.assertEqual(runtime.vfx.active_count, 0)

            runtime.damage_system.register("confirmed-target", shield=5.0, hull=20.0)
            confirmed_hit = replace(hits[0], target_id="confirmed-target")
            result = runtime._apply_projectile_hit(confirmed_hit)

            self.assertEqual(result.shield_damage, 5.0)
            self.assertGreater(result.hull_damage, 0.0)
            self.assertEqual(runtime.vfx.active_count, 2)
            runtime.vfx.update(1.0)
            self.assertEqual(runtime.vfx.active_count, 0)
            self.assertEqual(runtime.vfx.pooled_count, 2)

            runtime.damage_system.register("destroyed-target", shield=0.0, hull=1.0)
            destruction = runtime._apply_projectile_hit(
                replace(hits[0], target_id="destroyed-target")
            )
            self.assertTrue(destruction.destroyed)
            self.assertEqual(runtime.vfx.active_count, 2)
        finally:
            runtime.close_runtime()


if __name__ == "__main__":
    unittest.main()
