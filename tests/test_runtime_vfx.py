import unittest
from datetime import datetime, timedelta, timezone
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType
from types import SimpleNamespace
from unittest.mock import patch

from panda3d.core import ClockObject, Point2, Vec3

from game.asset_loader import (
    MapObjectInstance,
    load_asteroid_definition,
    load_highway_gate_definition,
    load_map_definition,
    load_object_definition,
)
from game.field_generation import (
    generate_field_objects,
    instantiate_field,
    parse_field_asset,
)
from game.map_schema import MapFieldInstance
from game.runtime import GameRuntime
from game.user_config import UserConfig
from game.weapons import ProjectileHit, ProjectileTarget, WeaponConfig, WeaponMount, WeaponSystem


class RuntimeVfxIntegrationTests(unittest.TestCase):
    def test_highway_debug_paths_follow_runtime_user_preference(self) -> None:
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                config = replace(
                    UserConfig(), highway_path_lines_enabled=enabled
                )
                with patch("game.runtime.load_user_config", return_value=config):
                    runtime = GameRuntime(headless=True)
                try:
                    route_node = runtime.highway_route_nodes["highway_001"]
                    self.assertEqual(route_node.isHidden(), not enabled)
                    self.assertTrue(runtime.highway_routes)
                    self.assertTrue(runtime.highway_gate_nodes)
                finally:
                    runtime.close_runtime()

    def test_field_objects_share_runtime_target_lifecycle_and_nebula_presentation(self) -> None:
        root = Path(__file__).resolve().parents[1]
        map_definition = load_map_definition(root, "sol")
        field_asset = parse_field_asset({
            "id": "test_field",
            "name": "Test Field",
            "asset_type": "field",
            "schema_version": 2,
            "functions": {
                "objects": {
                    "assets": [{
                        "asset_id": "asteroid_mk1",
                        "weight": 1,
                        "minimum_scale": 1,
                        "maximum_scale": 1,
                    }],
                },
                "nebula": {
                    "density": 0.5,
                    "color": {"r": 0.3, "g": 0.4, "b": 0.8},
                },
            },
        }, "test_field")
        map_field = MapFieldInstance(
            "test_field",
            "test_field",
            (50, 50, 20),
            (0, 0, 0),
            (50, 50, 50),
            415,
            object_max_count=2,
            object_spacing=1.0,
        )
        field = instantiate_field(field_asset, map_field)
        generated = generate_field_objects(
            field,
            {"asteroid_mk1": load_asteroid_definition(root, "asteroid_mk1")},
        )
        instances = tuple(
            MapObjectInstance(
                item.instance_id, item.asset_id, item.position,
                item.rotation_degrees, item.field_id, item.scale_multiplier,
                item.generation_signature,
            )
            for item in generated
        )
        map_definition = replace(
            map_definition,
            fields=(map_field,),
            asteroids=(
                *(item for item in map_definition.objects if item.field_id is None),
                *instances,
            ),
            field_definitions=(field,),
        )
        with patch("game.runtime.load_map_definition", return_value=map_definition):
            runtime = GameRuntime(headless=True)
        try:
            self.assertEqual(
                tuple(field.id for field in runtime.nebula_fields),
                ("test_field",),
            )
            self.assertFalse(runtime.nebula_nodes)
            self.assertEqual(
                tuple(runtime.object_nodes)[-len(instances):],
                tuple(item.instance_id for item in instances),
            )
            target = runtime.target_manager.get(instances[0].instance_id)
            self.assertIsNotNone(target)
            hit = ProjectileHit(
                1, target.id, Vec3(*target.position), 1000.0, 1000.0,
                "test-effect", "energy",
                SimpleNamespace(hull_impact=None, destruction=None),
            )
            with patch.object(runtime, "_spawn_impact_flash"):
                runtime._apply_projectile_hit(hit)
            self.assertIsNone(runtime.target_manager.get(target.id))
            self.assertNotIn(target.id, runtime.object_nodes)
            runtime.rebuild_scene()
            self.assertIsNone(runtime.target_manager.get(target.id))
            self.assertNotIn(target.id, runtime.object_nodes)
            self.assertEqual(
                tuple(field.id for field in runtime.nebula_fields),
                ("test_field",),
            )
        finally:
            runtime.close_runtime()

    def test_generic_transform_scale_and_non_targetable_projectile_hit(self) -> None:
        root = Path(__file__).resolve().parents[1]
        map_definition = load_map_definition(root, "sol")
        first, *remaining = map_definition.objects
        transformed = replace(first, rotation_degrees=(45.0, 10.0, 20.0))
        map_definition = replace(map_definition, asteroids=(transformed, *remaining))
        definition = load_object_definition(root, "asteroid_mk1")
        configs = dict(definition.configs)
        configs["scale"] = 2.0
        definition = replace(
            definition,
            targetable=False,
            configs=MappingProxyType(configs),
        )
        with (
            patch("game.runtime.load_map_definition", return_value=map_definition),
            patch("game.runtime.load_object_definition", return_value=definition),
        ):
            runtime = GameRuntime(headless=True)
        try:
            target = runtime.target_manager.get(transformed.instance_id)
            node = runtime.object_nodes[transformed.instance_id]
            self.assertFalse(runtime.target_manager.select_target(transformed.instance_id))
            self.assertTrue(target.interactive)
            self.assertFalse(target.targetable)
            self.assertEqual(tuple(node.getPos(runtime.scene_root)), transformed.position)
            self.assertEqual(tuple(node.getHpr(runtime.scene_root)), transformed.rotation_degrees)
            self.assertEqual(tuple(node.getScale()), (2.0, 2.0, 2.0))
            self.assertEqual(target.collision_radius, 10.0)

            module = next(item for item in runtime.ship_assembly.modules if item.weapon_config)
            config = WeaponConfig.from_asset_config(module.weapon_config)
            start = Vec3(*target.position) - Vec3(0.0, 20.0, 0.0)
            mount = WeaponMount("test", start, Vec3(0.0, 1.0, 0.0), config)
            weapon = WeaponSystem()
            shots = weapon.request_fire(
                True, Vec3(0.0, 1.0, 0.0), (mount,), 0.0, lambda *_: False,
                Vec3(*target.position),
            )
            hits = weapon.advance_projectiles(
                20.0 / config.projectile_speed,
                (
                    ProjectileTarget(
                        target.id, Vec3(*target.position), target.collision_radius
                    ),
                ),
            )
            self.assertEqual(len(shots), 1)
            self.assertEqual(len(hits), 1)
            runtime.vfx = None
            result = runtime._apply_projectile_hit(hits[0])
            self.assertEqual(result.component, "hull")
            self.assertIsNotNone(runtime.target_manager.get(target.id))
            self.assertEqual(runtime.damage_system.get(target.id).hull, 100.0 - result.hull_damage)
        finally:
            runtime.close_runtime()

    def test_highway_instances_register_independent_selectable_gates_and_route_line(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            runtime.vfx = None
            first = runtime.target_manager.get("highway_test_loop_gate_001")
            second = runtime.target_manager.get("highway_test_loop_gate_002")
            self.assertEqual(first.category, "highway_gate")
            self.assertEqual(first.asset_id, second.asset_id)
            self.assertIsNot(first.damage_state, second.damage_state)
            self.assertEqual((first.damage_state.shield, first.damage_state.hull), (50.0, 100.0))
            self.assertEqual((second.damage_state.shield, second.damage_state.hull), (50.0, 100.0))
            self.assertEqual(first.damage_state.shield_regeneration_rate, 2.0)
            self.assertEqual(first.damage_state.hull_regeneration_rate, 1.0)
            self.assertTrue(first.damage_state.persistent)
            self.assertTrue(runtime.target_manager.select_target(first.id))
            self.assertEqual(runtime.target_manager.selected_id, first.id)
            hit = ProjectileHit(1, first.id, Vec3(*first.position), 10.0, 10.0, "effect", "energy", None)
            result = runtime._apply_projectile_hit(hit)
            self.assertEqual(result.component, "shield")
            self.assertEqual((first.damage_state.shield, first.damage_state.hull), (40.0, 100.0))
            self.assertEqual((second.damage_state.shield, second.damage_state.hull), (50.0, 100.0))
            self.assertFalse(runtime.highway_route_nodes["highway_test_loop"].isEmpty())
            self.assertEqual(
                runtime.highway_route_nodes["highway_test_loop"].getName(),
                "highway-route-sampled-centerline",
            )
            runtime._assert_scene()
        finally:
            runtime.close_runtime()

    def test_persistent_gate_damage_delay_recovery_visibility_and_route_retention(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            runtime.vfx = None
            first_id = "highway_test_loop_gate_001"
            second_id = "highway_test_loop_gate_002"
            target = runtime.target_manager.get(first_id)
            other = runtime.target_manager.get(second_id)
            state = runtime.damage_system.get(first_id)
            other_state = runtime.damage_system.get(second_id)
            gate_node = runtime.highway_gate_nodes[first_id]
            route_node = runtime.highway_route_nodes["highway_test_loop"]
            self.assertTrue(runtime.target_manager.select_target(first_id))

            def apply_hit(shield_damage: float, hull_damage: float):
                return runtime._apply_projectile_hit(
                    ProjectileHit(
                        1, first_id, Vec3(*target.position), shield_damage,
                        hull_damage, "effect", "energy", None,
                    )
                )

            self.assertEqual(apply_hit(12.0, 12.0).component, "shield")
            self.assertEqual((state.shield, state.hull), (38.0, 100.0))
            self.assertEqual(apply_hit(100.0, 100.0).component, "shield")
            self.assertEqual((state.shield, state.hull), (0.0, 100.0))
            self.assertEqual(apply_hit(100.0, 20.0).component, "hull")
            self.assertEqual(state.hull, 80.0)
            runtime._advance_damage(2.9)
            self.assertAlmostEqual(state.shield, 0.0)
            self.assertAlmostEqual(state.hull, 82.9)
            self.assertAlmostEqual(state.shield_recovery_delay_remaining, 0.1)
            runtime._advance_damage(0.1)
            self.assertAlmostEqual(state.shield, 0.0)
            self.assertAlmostEqual(state.hull, 83.0)
            runtime._advance_damage(0.5)
            self.assertAlmostEqual(state.shield, 1.0)
            self.assertAlmostEqual(state.hull, 83.5)

            apply_hit(100.0, 100.0)
            destruction = apply_hit(100.0, 100.0)
            self.assertFalse(destruction.destroyed)
            self.assertEqual(state.hull, 0.0)
            self.assertFalse(state.destroyed)
            self.assertFalse(gate_node.isHidden())
            self.assertIs(runtime.target_manager.get(first_id), target)
            self.assertIs(runtime.damage_system.get(first_id), state)
            self.assertEqual(runtime.target_manager.selected_id, first_id)
            self.assertEqual(other_state.hull, other_state.maximum_hull)
            self.assertTrue(runtime.target_manager.select_target(second_id))
            self.assertTrue(runtime.target_manager.select_target(first_id))
            self.assertFalse(route_node.isEmpty())

            runtime._advance_damage(10.0)
            self.assertEqual(state.hull, 10.0)
            self.assertFalse(gate_node.isHidden())
            runtime._advance_damage(1000.0)
            self.assertEqual((state.shield, state.hull), (50.0, 100.0))
            self.assertEqual((other_state.shield, other_state.hull), (50.0, 100.0))
            self.assertFalse(route_node.isEmpty())
        finally:
            runtime.close_runtime()

    def test_nonpersistent_gate_is_removed_without_changing_route_or_other_gates(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        definition = load_highway_gate_definition(project_root, "gate_placeholder")
        with patch(
            "game.runtime.load_highway_gate_definition",
            return_value=replace(definition, persistent=False),
        ):
            runtime = GameRuntime(headless=True)
        try:
            runtime.vfx = None
            first_id = "highway_test_loop_gate_001"
            second_id = "highway_test_loop_gate_002"
            gate_node = runtime.highway_gate_nodes[first_id]
            route_node = runtime.highway_route_nodes["highway_test_loop"]
            target = runtime.target_manager.get(first_id)
            self.assertFalse(target.damage_state.persistent)
            self.assertTrue(runtime.target_manager.select_target(first_id))

            def apply_hit(shield_damage: float, hull_damage: float):
                return runtime._apply_projectile_hit(
                    ProjectileHit(
                        1, first_id, Vec3(*target.position), shield_damage,
                        hull_damage, "effect", "energy", None,
                    )
                )

            apply_hit(100.0, 100.0)
            destruction = apply_hit(100.0, 100.0)

            self.assertTrue(destruction.destroyed)
            self.assertIsNone(runtime.target_manager.get(first_id))
            self.assertIsNone(runtime.damage_system.get(first_id))
            self.assertIsNone(runtime.target_manager.selected_id)
            self.assertTrue(gate_node.isEmpty())
            self.assertNotIn(first_id, runtime.highway_gate_nodes)
            self.assertIsNotNone(runtime.target_manager.get(second_id))
            self.assertFalse(route_node.isEmpty())
            runtime._advance_damage(1000.0)
            self.assertIsNone(runtime.target_manager.get(first_id))
            self.assertFalse(runtime.activate_highway_gate("unknown_gate"))
            self.assertTrue(runtime.activate_highway_gate(first_id))
            restored_target = runtime.target_manager.get(first_id)
            restored_state = runtime.damage_system.get(first_id)
            restored_node = runtime.highway_gate_nodes[first_id]
            self.assertEqual(restored_state.hull, restored_state.maximum_hull)
            self.assertEqual(restored_state.shield, restored_state.maximum_shield)
            self.assertIs(restored_target.damage_state, restored_state)
            self.assertFalse(restored_node.isEmpty())
            self.assertFalse(restored_node.isHidden())
            self.assertFalse(runtime.activate_highway_gate(first_id))
            self.assertFalse(route_node.isEmpty())
            runtime._assert_scene()
        finally:
            runtime.close_runtime()

    def test_player_energy_spend_and_recovery_use_spawn_results_and_simulation_dt(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            player_state = runtime.damage_system.get("player_ship_01")
            self.assertEqual(player_state.energy, runtime.ship_assembly.capacity_profile.maximum_energy_units)
            self.assertEqual(player_state.maximum_energy, 100.0)
            player_state.energy = 3.0
            module = next(item for item in runtime.ship_assembly.modules if item.weapon_config)
            config = replace(
                WeaponConfig.from_asset_config(module.weapon_config),
                energy_per_shot=2.0,
                firing_cone_angle=180.0,
            )
            mount = WeaponMount(
                "energy-test-mount",
                Vec3(0, 0, 0),
                Vec3(0, 1, 0),
                config,
                owner_id="player_ship_01",
            )
            runtime._mounted_weapons = lambda: (mount,)
            runtime._own_ship_path_blocked = lambda *_: False
            runtime._current_screen_point = lambda: Point2(0, 0)
            original_camera = runtime.camera
            runtime.camera = object()
            runtime._fire_held = True
            runtime.vfx = None
            runtime._update_projectile_visuals = lambda *args: None
            with patch(
                "game.runtime.camera_world_ray",
                return_value=(Vec3(10000, -1000, 0), Vec3(0, 1, 0)),
            ):
                runtime._update_weapons(0.0)
                self.assertEqual(len(runtime.weapon_system.projectiles), 1)
                runtime.weapon_system = WeaponSystem()
                runtime._update_weapons(0.0)
            runtime.camera = original_camera
            self.assertEqual(player_state.energy, 1.0)
            self.assertEqual(runtime.weapon_system.projectiles, [])

            runtime.damage_system.apply("player_ship_01", 10.0, 1.0)
            player_state.energy = 0.0
            class ActiveWindow:
                @staticmethod
                def isActive() -> bool:
                    return True

            runtime.win = ActiveWindow()
            runtime._update_engine_effects = lambda _dt: None
            runtime._update_weapons = lambda _dt: None
            clock = ClockObject.getGlobalClock()
            previous_dt = clock.getDt()
            clock.setDt(0.05)
            simulation_dt = min(max(clock.getDt(), 0.0), 0.1)
            try:
                with (
                    patch.object(runtime, "_update_targeting_display"),
                    patch.object(runtime, "_update_debug_overlay"),
                    patch.object(runtime, "_update_hud"),
                ):
                    result = runtime._update_flight(SimpleNamespace(cont="continue"))
            finally:
                clock.setDt(previous_dt)
            self.assertEqual(result, "continue")
            self.assertAlmostEqual(player_state.energy, 5.0 * simulation_dt)
            self.assertAlmostEqual(
                player_state.shield_recovery_delay_remaining, 3.0 - simulation_dt
            )
        finally:
            runtime.close_runtime()

    def test_runtime_starts_with_map_highway_loop_in_unbounded_sol(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            self.assertEqual(runtime.map_definition.id, "sol")
            self.assertEqual(runtime.map_definition.galaxy_position, (0, 0, 0))
            self.assertEqual(runtime.map_definition.highway_instances[0].instance_id, "highway_test_loop")
            self.assertEqual(
                tuple(gate.instance_id for gate in runtime.map_definition.highway_instances[0].gates),
                (
                    "highway_test_loop_gate_001",
                    "highway_test_loop_gate_002",
                    "highway_test_loop_gate_003",
                    "highway_test_loop_gate_005",
                    "highway_test_loop_gate_004",
                ),
            )
            self.assertEqual(
                runtime.map_definition.highway_instances[0].gates[0].position,
                (-120.56847381591797, 33.11832046508789, 8.0),
            )
            self.assertEqual(runtime.test_world_root, None)
            self.assertEqual(runtime.cube_ids, ())
            self.assertEqual(runtime.collision_obstacles, ())
            self.assertIsNone(runtime.world_bounds)
            asteroid_ids = tuple(
                instance.instance_id for instance in runtime.map_definition.objects
            )
            highway_gate_ids = tuple(runtime.highway_gate_nodes)
            self.assertEqual(
                tuple(target.id for target in runtime.target_manager.objects()),
                ("player_ship_01", *asteroid_ids, *highway_gate_ids),
            )
            self.assertEqual(len(highway_gate_ids), 13)
            self.assertEqual(tuple(runtime.highway_route_nodes), ("highway_test_loop", "highway_001"))
            route_node = runtime.highway_route_nodes["highway_test_loop"]
            self.assertEqual(route_node.getName(), "highway-route-sampled-centerline")
            for gate_id in highway_gate_ids:
                gate_node = runtime.highway_gate_nodes[gate_id]
                self.assertFalse(gate_node.find("**/Highway Gate-model").isEmpty())
            self.assertEqual(len(asteroid_ids), 10)
            self.assertEqual(tuple(runtime.asteroid_nodes), asteroid_ids)
            asteroid_states = []
            for instance in runtime.map_definition.objects:
                definition = load_asteroid_definition(runtime.project_root, instance.asset_id)
                target = runtime.target_manager.get(instance.instance_id)
                state = runtime.damage_system.get(instance.instance_id)
                node = runtime.asteroid_nodes[instance.instance_id]
                model = node.find(f"**/{definition.name}-model")

                self.assertIsNotNone(target)
                self.assertEqual(target.asset_id, definition.id)
                self.assertEqual(target.name, definition.name)
                self.assertEqual(target.category, "asteroid")
                self.assertTrue(target.targetable)
                self.assertEqual(target.position, instance.position)
                self.assertEqual(target.collision_radius, definition.configs["collision_radius"])
                self.assertIs(target.scene_node, node)
                self.assertIsNotNone(state)
                self.assertIs(target.damage_state, state)
                self.assertIsNone(state.energy)
                self.assertIsNone(state.maximum_energy)
                self.assertEqual(state.maximum_shield, definition.configs["damage"]["maximum_shield"])
                self.assertEqual(state.maximum_hull, definition.configs["damage"]["maximum_hull"])
                self.assertEqual(tuple(node.getPos(runtime.scene_root)), instance.position)
                self.assertEqual(tuple(node.getHpr(runtime.scene_root)), instance.rotation_degrees)
                self.assertEqual(tuple(node.getScale()), (definition.configs["scale"],) * 3)
                self.assertFalse(node.isEmpty())
                self.assertFalse(model.isEmpty())
                self.assertIsNotNone(model.getTexture())
                self.assertEqual(model.getTexture().getName(), definition.textures["diffuse"].stem)
                self.assertTrue(definition.model_path.is_file())
                self.assertTrue(all(path.is_file() for path in definition.textures.values()))
                self.assertTrue(all(path.is_file() for path in definition.materials.values()))
                asteroid_states.append(state)
            self.assertEqual(len({id(state) for state in asteroid_states}), len(asteroid_ids))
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

    def test_asteroid_selection_damage_destruction_and_rebuild_are_instance_local(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            runtime.vfx = None
            asteroid_ids = tuple(runtime.asteroid_nodes)
            first_scene_root = runtime.scene_root
            destroyed_id = asteroid_ids[0]
            unaffected_id = asteroid_ids[1]
            destroyed_node = runtime.asteroid_nodes[destroyed_id]
            unaffected_state = runtime.damage_system.get(unaffected_id)

            self.assertTrue(runtime.target_manager.select_target(destroyed_id))
            self.assertEqual(runtime.target_manager.selected_id, destroyed_id)
            module = next(item for item in runtime.ship_assembly.modules if item.weapon_config)
            projectile_config = WeaponConfig.from_asset_config(module.weapon_config)
            asteroid_target = runtime.target_manager.get(destroyed_id)
            target_position = Vec3(*asteroid_target.position)
            mount_position = target_position - Vec3(0, 20, 0)
            aim_direction = target_position - mount_position
            weapon = WeaponSystem()
            mount = WeaponMount(
                "asteroid-test-weapon",
                mount_position,
                aim_direction,
                projectile_config,
            )
            self.assertEqual(asteroid_target.damage_state.shield, 0.0)
            shots = weapon.request_fire(
                True,
                aim_direction,
                (mount,),
                0.0,
                lambda *_: False,
                target_position,
            )
            projectile_targets = tuple(
                ProjectileTarget(
                    target_id,
                    Vec3(*runtime.target_manager.get(target_id).position),
                    runtime.target_manager.get(target_id).collision_radius,
                )
                for target_id in (destroyed_id,)
            )
            hits = weapon.advance_projectiles(
                (aim_direction.length() + asteroid_target.collision_radius)
                / projectile_config.projectile_speed,
                projectile_targets,
            )

            self.assertEqual(len(shots), 1)
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0].target_id, destroyed_id)
            projectile_result = runtime._apply_projectile_hit(hits[0])
            self.assertEqual(projectile_result.component, "hull")
            self.assertGreater(projectile_result.hull_damage, 0.0)
            partially_damaged_hull = runtime.damage_system.get(destroyed_id).hull
            runtime.rebuild_scene()
            runtime.vfx = None
            self.assertEqual(runtime.damage_system.get(destroyed_id).hull, partially_damaged_hull)
            destroyed_node = runtime.object_nodes[destroyed_id]
            self.assertAlmostEqual(
                runtime.damage_system.get(destroyed_id).hull,
                100.0 - projectile_result.hull_damage,
            )
            self.assertEqual(unaffected_state.hull, 100.0)

            target = runtime.target_manager.get(destroyed_id)
            first_hit = runtime._apply_projectile_hit(
                ProjectileHit(
                    1, destroyed_id, Vec3(*target.position), 1.0, 10.0,
                    "test_effect", "energy_projectile", None,
                )
            )
            self.assertEqual(first_hit.component, "hull")
            self.assertAlmostEqual(
                runtime.damage_system.get(destroyed_id).hull,
                90.0 - projectile_result.hull_damage,
            )
            self.assertEqual(unaffected_state.hull, 100.0)
            now = datetime(2026, 10, 20, tzinfo=timezone.utc)
            runtime._utc_now = lambda: now
            runtime._choose_respawn_delay = lambda minimum, maximum: minimum
            target = runtime.target_manager.get(destroyed_id)
            destruction = runtime._apply_projectile_hit(
                ProjectileHit(
                    2, destroyed_id, Vec3(*target.position), 1.0, 100.0,
                    "test_effect", "energy_projectile", None,
                )
            )
            self.assertTrue(destruction.destroyed)

            runtime._remove_destroyed_target(destroyed_id)
            self.assertIsNone(runtime.target_manager.get(destroyed_id))
            self.assertIsNone(runtime.damage_system.get(destroyed_id))
            self.assertIsNone(runtime.target_manager.selected_id)
            self.assertTrue(destroyed_node.isEmpty())
            self.assertNotIn(destroyed_id, runtime.asteroid_nodes)
            state = runtime.world_object_state_store.read("sol", destroyed_id)
            self.assertEqual(state.respawn_at, now + timedelta(seconds=3600.0))

            runtime.rebuild_scene()
            self.assertTrue(first_scene_root.isEmpty())
            self.assertEqual(tuple(runtime.asteroid_nodes), tuple(
                instance_id for instance_id in asteroid_ids if instance_id != destroyed_id
            ))
            self.assertIsNone(runtime.target_manager.get(destroyed_id))
            runtime._utc_now = lambda: now + timedelta(seconds=3600.0)
            runtime._advance_damage(0.0)
            self.assertEqual(tuple(runtime.asteroid_nodes), asteroid_ids)
            self.assertEqual(
                runtime.damage_system.get(destroyed_id).hull,
                runtime.damage_system.get(destroyed_id).maximum_hull,
            )
            runtime._assert_scene()
        finally:
            runtime.close_runtime()

    def test_profile_showcase_does_not_create_gameplay_projectiles(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            preview_count = runtime.create_vfx_showcase()

            expected_preview_count = len(tuple(
                (runtime.project_root / "assets" / "emitter_effects").glob("*/effect.json")
            ))
            self.assertEqual(preview_count, expected_preview_count)
            self.assertEqual(runtime.weapon_system.projectiles, [])
            self.assertEqual(len(runtime._vfx_demo_projectiles), expected_preview_count)
            expected_shot_count = expected_preview_count + len(runtime.engine_effects)
            self.assertEqual(len(runtime.shooting_vfx.shots), expected_shot_count)
            runtime.create_vfx_showcase()
            self.assertEqual(len(runtime._vfx_demo_projectiles), expected_preview_count)
            self.assertEqual(len(runtime.shooting_vfx.shots), expected_shot_count)
            self.assertGreater(
                len(runtime.scene_root.findAllMatches("**/shooting-sphere")),
                0,
            )
            self.assertEqual(
                runtime._update_vfx_showcase(SimpleNamespace(cont="continue")),
                "continue",
            )
        finally:
            runtime.close_runtime()

    def test_engine_emitters_use_shared_renderer_and_force_scaling(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            effect = next(iter(runtime.engine_effects.values()))
            self.assertIs(effect.shot.definition, effect.definition)
            self.assertEqual(len(effect.definition["emitters"]), 3)
            self.assertTrue(all(
                emitter["emission"]["rate"] == effect.config["emission_rate"]
                and emitter["binding"] == "free"
                and emitter["bind_to_source"]
                for emitter in effect.definition["emitters"]
            ))
            self.assertEqual(effect.shot.speed, effect.config["projectile_speed"])

            runtime.flight_state.speed_input_percent = 0.0
            runtime.flight_state.forward_speed = 80.0
            runtime._update_engine_effects(0.0)
            for emitter, baseline in zip(effect.definition["emitters"], effect.base_emitters):
                self.assertAlmostEqual(
                    emitter["size"], baseline["size"] * effect.config["force_min"]
                )
                self.assertAlmostEqual(
                    emitter["lifetime"], baseline["lifetime"] * effect.config["force_min"]
                )

            initial_count = len(effect.shot.elements)
            runtime._update_engine_effects(0.35)
            self.assertGreater(len(effect.shot.elements), initial_count)

            initial_positions = tuple(Vec3(element.position) for element in effect.shot.elements)
            translation = Vec3(5000.0, 0.0, 0.0)
            module_position = effect.module_node.getPos(runtime.render)
            effect.module_node.setPos(runtime.render, module_position + translation)
            runtime._update_engine_effects(0.0)
            for element, initial_position in zip(effect.shot.elements, initial_positions):
                self.assertLess(
                    (element.position - initial_position - translation).length(),
                    1e-3,
                )

            previous_positions = tuple(Vec3(element.position) for element in effect.shot.elements)
            previous_nozzle_position, _, previous_axes = runtime._engine_nozzle_pose(
                effect.module_node, effect.nozzle_offset
            )
            effect.module_node.setH(effect.module_node.getH() + 90.0)
            runtime._update_engine_effects(0.0)
            new_nozzle_position, _, new_axes = runtime._engine_nozzle_pose(
                effect.module_node, effect.nozzle_offset
            )
            for element, previous_position in zip(effect.shot.elements, previous_positions):
                relative_position = previous_position - previous_nozzle_position
                local_position = tuple(relative_position.dot(axis) for axis in previous_axes)
                expected_position = new_nozzle_position + sum(
                    (axis * value for axis, value in zip(new_axes, local_position)),
                    Vec3(0),
                )
                self.assertLess((element.position - expected_position).length(), 1e-3)

            runtime.flight_state.speed_input_percent = 50.0
            runtime._update_engine_effects(0.0)
            half_thrust_force = (
                effect.config["force_min"]
                + (effect.config["force_max"] - effect.config["force_min"]) * 0.5
            )
            for emitter, baseline in zip(effect.definition["emitters"], effect.base_emitters):
                self.assertAlmostEqual(emitter["size"], baseline["size"] * half_thrust_force)
                self.assertAlmostEqual(
                    emitter["lifetime"], baseline["lifetime"] * half_thrust_force
                )

            runtime.flight_state.travel_blend = 1.0
            runtime._update_engine_effects(0.0)
            for emitter, baseline in zip(effect.definition["emitters"], effect.base_emitters):
                self.assertAlmostEqual(
                    emitter["size"], baseline["size"] * effect.config["force_travel"]
                )
                self.assertAlmostEqual(
                    emitter["lifetime"], baseline["lifetime"] * effect.config["force_travel"]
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
            self.assertEqual(result.hull_damage, 0.0)
            self.assertEqual(result.component, "shield")
            self.assertEqual(runtime.vfx.active_count, 1)
            runtime.vfx.update(1.0)
            self.assertEqual(runtime.vfx.active_count, 0)
            self.assertEqual(runtime.vfx.pooled_count, 1)

            runtime.damage_system.register("hull-target", shield=0.0, hull=20.0)
            hull_result = runtime._apply_projectile_hit(
                replace(hits[0], target_id="hull-target")
            )
            self.assertEqual(hull_result.component, "hull")
            self.assertEqual(hull_result.shield_damage, 0.0)
            self.assertGreater(hull_result.hull_damage, 0.0)
            self.assertEqual(runtime.vfx.active_count, 1)
            runtime.vfx.update(1.0)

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
