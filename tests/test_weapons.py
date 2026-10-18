import unittest

from panda3d.core import Vec3

from game.damage import DamageSystem
from game.geometry import TriangleMesh, ray_aabb_distance, ray_mesh_hit_distance
from game.target_system import TargetManager, TargetObject
from game.weapons import (
    ProjectileTarget,
    ProjectileVisualConfig,
    WeaponConfig,
    WeaponMount,
    WeaponSystem,
)


def make_config(
    fire_rate: float = 3.0,
    firing_cone_angle: float = 30.0,
    maximum_range: float = 100.0,
    projectile_lifetime: float = 5.0,
    energy_per_shot: float = 0.0,
) -> WeaponConfig:
    return WeaponConfig(
        effect_id="test_effect",
        effect_type="energy_projectile",
        visual=ProjectileVisualConfig(
            shape="orb",
            color=(0.2, 0.8, 1.0, 1.0),
            size=0.4,
            glow_intensity=1.5,
            trail_enabled=True,
            trail_duration_seconds=0.02,
            trail_width_pixels=2.0,
            trail_color=(0.2, 0.8, 1.0, 1.0),
        ),
        level=1,
        fire_rate=fire_rate,
        shield_damage=12.0,
        hull_damage=12.0,
        energy_per_shot=energy_per_shot,
        projectile_speed=20.0,
        range=maximum_range,
        projectile_lifetime=projectile_lifetime,
        firing_cone_angle=firing_cone_angle,
        muzzle_offset=(0.0, 0.0, 0.0),
    )


class WeaponSystemTests(unittest.TestCase):
    def test_fire_readiness_query_matches_spawn_gates(self) -> None:
        mount = WeaponMount(
            "ready",
            Vec3(0, 0, 0),
            Vec3(0, 1, 0),
            make_config(firing_cone_angle=20.0, energy_per_shot=2.0),
        )
        weapons = WeaponSystem()
        clear_path = lambda *_: False
        blocked_path = lambda *_: True

        self.assertTrue(weapons.mount_available(mount, 2.0))
        self.assertFalse(weapons.mount_available(mount, 1.0))
        self.assertTrue(weapons.can_mount_fire(mount, Vec3(0, 1, 0), clear_path, 2.0))
        self.assertFalse(weapons.can_mount_fire(mount, Vec3(0, 1, 0), clear_path, 1.0))
        self.assertFalse(weapons.can_mount_fire(mount, Vec3(1, 0, 0), clear_path, 2.0))
        self.assertFalse(weapons.can_mount_fire(mount, Vec3(0, 1, 0), blocked_path, 2.0))

        shots = weapons.request_fire(
            True, Vec3(0, 1, 0), (mount,), 0.0, clear_path, available_energy=2.0
        )
        self.assertEqual(len(shots), 1)
        self.assertFalse(weapons.can_mount_fire(mount, Vec3(0, 1, 0), clear_path, 2.0))

    def test_geometry_check_can_ignore_cooldown_and_energy(self) -> None:
        mount = WeaponMount(
            "geometry-only",
            Vec3(0, 0, 0),
            Vec3(0, 1, 0),
            make_config(firing_cone_angle=20.0, energy_per_shot=2.0),
        )
        weapons = WeaponSystem()
        clear_path = lambda *_: False
        blocked_path = lambda *_: True
        weapons.request_fire(
            True, Vec3(0, 1, 0), (mount,), 0.0, clear_path, available_energy=2.0
        )

        self.assertFalse(weapons.can_mount_fire(mount, Vec3(0, 1, 0), clear_path, 2.0))
        self.assertTrue(
            weapons.can_mount_fire(
                mount, Vec3(0, 1, 0), clear_path, 0.0, check_readiness=False
            )
        )
        self.assertFalse(
            weapons.can_mount_fire(
                mount, Vec3(1, 0, 0), clear_path, check_readiness=False
            )
        )
        self.assertFalse(
            weapons.can_mount_fire(
                mount, Vec3(0, 1, 0), blocked_path, check_readiness=False
            )
        )

    def test_fire_is_independent_from_target_selection(self) -> None:
        targets = TargetManager()
        targets.register(TargetObject("enemy", "Enemy", "enemy", (0, 20, 0), 2))
        mount = WeaponMount("weapon_a", Vec3(0, 0, 0), Vec3(0, 1, 0), make_config())
        weapons = WeaponSystem()

        shots = weapons.request_fire(True, Vec3(0, 1, 0), (mount,), 0, lambda *_: False)

        self.assertEqual(len(shots), 1)
        self.assertEqual(shots[0].effect_id, "test_effect")
        self.assertEqual(shots[0].mount_id, "weapon_a")
        self.assertEqual(shots[0].visual.shape, "orb")
        self.assertIsNone(targets.selected_id)
        targets.select_target("enemy")
        self.assertEqual(weapons.request_fire(False, Vec3(0, 1, 0), (mount,), 0.1, lambda *_: False), ())
        self.assertEqual(targets.selected_id, "enemy")

    def test_each_mount_has_its_own_cone_path_and_cooldown(self) -> None:
        forward = WeaponMount("forward", Vec3(0, 0, 0), Vec3(0, 1, 0), make_config(2.0))
        rear = WeaponMount("rear", Vec3(1, 0, 0), Vec3(0, -1, 0), make_config(4.0, 180.0))
        weapons = WeaponSystem()
        blocked = lambda position, _direction, _distance: position.x == 0

        first = weapons.request_fire(True, Vec3(0, -1, 0), (forward, rear), 0, blocked)
        second = weapons.request_fire(True, Vec3(0, -1, 0), (forward, rear), 0.25, lambda *_: False)

        self.assertEqual([shot.id for shot in first], [1])
        self.assertEqual([shot.id for shot in second], [2])
        self.assertEqual(weapons.projectiles[0].direction, Vec3(0, -1, 0))

    def test_weapon_outside_its_configured_half_angle_does_not_fire(self) -> None:
        mount = WeaponMount(
            "narrow_weapon", Vec3(0, 0, 0), Vec3(0, 1, 0), make_config(firing_cone_angle=20.0)
        )
        direction = Vec3(0.5, 0.8660254, 0)

        shots = WeaponSystem().request_fire(True, direction, (mount,), 0, lambda *_: False)

        self.assertEqual(shots, ())

    def test_mounts_converge_on_the_same_aim_point(self) -> None:
        config = make_config(firing_cone_angle=180.0)
        mounts = (
            WeaponMount("left", Vec3(-2, 0, 0), Vec3(0, 1, 0), config),
            WeaponMount("right", Vec3(2, 0, 0), Vec3(0, 1, 0), config),
        )
        target = Vec3(0, 100, 0)

        shots = WeaponSystem().request_fire(
            True,
            Vec3(0, 1, 0),
            mounts,
            0,
            lambda *_: False,
            aim_target=target,
        )

        self.assertEqual(len(shots), 2)
        for shot in shots:
            distance_to_target_plane = (target.y - shot.position.y) / shot.direction.y
            impact_x = shot.position.x + shot.direction.x * distance_to_target_plane
            self.assertAlmostEqual(impact_x, target.x, places=5)

    def test_fire_rate_is_time_based_and_independent_of_frame_rate(self) -> None:
        counts = []
        for frame_rate in (30, 60):
            mount = WeaponMount("weapon", Vec3(0, 0, 0), Vec3(0, 1, 0), make_config(3.0))
            weapons = WeaponSystem()
            count = 0
            for _ in range(frame_rate):
                count += len(
                    weapons.request_fire(
                        True,
                        Vec3(0, 1, 0),
                        (mount,),
                        1.0 / frame_rate,
                        lambda *_: False,
                    )
                )
            counts.append(count)

        self.assertEqual(counts, [3, 3])

    def test_energy_is_reserved_only_for_projectiles_that_spawn(self) -> None:
        config = make_config(firing_cone_angle=180.0, energy_per_shot=2.0)
        mounts = (
            WeaponMount("blocked", Vec3(1, 0, 0), Vec3(0, 1, 0), config),
            WeaponMount("ready", Vec3(0, 0, 0), Vec3(0, 1, 0), config),
        )
        weapons = WeaponSystem()

        shots = weapons.request_fire(
            True,
            Vec3(0, 1, 0),
            mounts,
            0.0,
            lambda position, *_: position.x > 0,
            available_energy=2.0,
        )

        self.assertEqual(tuple(shot.mount_id for shot in shots), ("ready",))
        self.assertEqual(shots[0].energy_cost, 2.0)
        self.assertEqual(weapons.projectiles, list(shots))
        insufficient_weapons = WeaponSystem()
        self.assertEqual(
            insufficient_weapons.request_fire(
                True, Vec3(0, 1, 0), mounts, 0.0, lambda *_: False,
                available_energy=1.0,
            ),
            (),
        )

        unavailable_weapons = WeaponSystem()
        self.assertEqual(
            unavailable_weapons.request_fire(
                True, Vec3(0, 1, 0), (mounts[0],), 0.0, lambda *_: False,
                available_energy=None,
            ),
            (),
        )

        zero_cost_mount = WeaponMount(
            "zero_cost", Vec3(0, 0, 0), Vec3(0, 1, 0),
            make_config(firing_cone_angle=180.0, energy_per_shot=0.0),
        )
        zero_cost_shots = WeaponSystem().request_fire(
            True, Vec3(0, 1, 0), (zero_cost_mount,), 0.0,
            lambda *_: False,
            available_energy=None,
        )
        self.assertEqual(len(zero_cost_shots), 1)
        self.assertEqual(zero_cost_shots[0].energy_cost, 0.0)

    def test_unreleased_fire_request_does_not_spawn_and_projectile_hits_once(self) -> None:
        mount = WeaponMount("weapon_a", Vec3(0, 0, 0), Vec3(0, 1, 0), make_config())
        weapons = WeaponSystem()
        self.assertEqual(weapons.request_fire(False, Vec3(0, 1, 0), (mount,), 0.1, lambda *_: False), ())
        weapons.request_fire(True, Vec3(0, 1, 0), (mount,), 0, lambda *_: False)
        self.assertEqual(weapons.projectiles[0].trail_progress, 0.0)
        weapons.advance_projectiles(0.005, ())
        self.assertAlmostEqual(weapons.projectiles[0].trail_progress, 0.25)
        weapons.advance_projectiles(0.0, ())
        self.assertEqual(len(weapons.projectiles), 1)

        hits = weapons.advance_projectiles(0.3, (ProjectileTarget("enemy", Vec3(0, 5, 0), 0.5),))

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].target_id, "enemy")
        self.assertAlmostEqual(hits[0].position.y, 4.5, places=5)
        self.assertEqual(hits[0].visual, make_config().visual)
        self.assertEqual(weapons.projectiles, [])
        self.assertEqual(weapons.advance_projectiles(1.0, (ProjectileTarget("enemy", Vec3(0, 5, 0), 0.5),)), ())

    def test_projectile_cannot_hit_its_owning_ship(self) -> None:
        mount = WeaponMount(
            "weapon_a",
            Vec3(0, 0, 0),
            Vec3(0, 1, 0),
            make_config(),
            owner_id="player_ship_01",
        )
        weapons = WeaponSystem()
        weapons.request_fire(True, Vec3(0, 1, 0), (mount,), 0, lambda *_: False)

        hits = weapons.advance_projectiles(
            0.5,
            (
                ProjectileTarget("player_ship_01", Vec3(0, 0, 0), 8.0),
                ProjectileTarget("enemy", Vec3(0, 5, 0), 0.5),
            ),
        )

        self.assertEqual(tuple(hit.target_id for hit in hits), ("enemy",))

    def test_projectile_expires_at_range_or_lifetime(self) -> None:
        mount = WeaponMount(
            "weapon_a", Vec3(0, 0, 0), Vec3(0, 1, 0), make_config(maximum_range=2.0)
        )
        weapons = WeaponSystem()
        weapons.request_fire(True, Vec3(0, 1, 0), (mount,), 0, lambda *_: False)
        weapons.advance_projectiles(1.0, ())
        self.assertEqual(weapons.projectiles, [])

        slow_config = make_config(projectile_lifetime=0.1)
        slow_mount = WeaponMount("weapon_b", Vec3(0, 0, 0), Vec3(0, 1, 0), slow_config)
        weapons.request_fire(True, Vec3(0, 1, 0), (slow_mount,), 0, lambda *_: False)
        hits = weapons.advance_projectiles(
            0.5,
            (ProjectileTarget("beyond_lifetime", Vec3(0, 5, 0), 0.5),),
        )
        self.assertEqual(hits, ())
        self.assertEqual(weapons.projectiles, [])

    def test_shield_depleting_hit_does_not_overflow_into_hull(self) -> None:
        damage = DamageSystem()
        damage.register("enemy", shield=5.0, hull=10.0)

        first = damage.apply("enemy", 12.0, 20.0)
        self.assertEqual(first.component, "shield")
        self.assertEqual((first.shield_damage, first.hull_damage), (5.0, 0.0))
        self.assertEqual((damage.get("enemy").shield, damage.get("enemy").hull), (0.0, 10.0))

        second = damage.apply("enemy", 12.0, 20.0)

        self.assertEqual(second.component, "hull")
        self.assertEqual((second.shield_damage, second.hull_damage), (0.0, 10.0))
        self.assertTrue(second.destroyed)
        self.assertIsNone(damage.apply("enemy", 12.0, 20.0))

    def test_non_depleting_shield_hit_and_already_zero_shield(self) -> None:
        damage = DamageSystem()
        damage.register("shielded", shield=10.0, hull=10.0)
        damage.register("unshielded", shield=0.0, hull=10.0)

        shield_result = damage.apply("shielded", 4.0, 8.0)
        hull_result = damage.apply("unshielded", 4.0, 8.0)

        self.assertEqual((shield_result.component, shield_result.shield_damage, shield_result.hull_damage),
                         ("shield", 4.0, 0.0))
        self.assertEqual((hull_result.component, hull_result.shield_damage, hull_result.hull_damage),
                         ("hull", 0.0, 8.0))

    def test_damage_is_instance_local(self) -> None:
        damage = DamageSystem()
        damage.register("first", shield=0.0, hull=12.0)
        damage.register("second", shield=0.0, hull=12.0)

        result = damage.apply("first", 12.0, 12.0)

        self.assertTrue(result.destroyed)
        self.assertFalse(damage.get("second").destroyed)
        self.assertEqual(damage.get("second").hull, 12.0)

    def test_energy_and_shield_recovery_are_instance_local_time_based_and_capped(self) -> None:
        damage = DamageSystem()
        damage.register(
            "first", 10.0, 10.0, 5.0,
            energy_regeneration_rate=2.0,
            shield_regeneration_rate=1.0,
        )
        damage.register(
            "second", 10.0, 10.0, 5.0,
            energy_regeneration_rate=2.0,
            shield_regeneration_rate=1.0,
        )
        first = damage.get("first")
        second = damage.get("second")
        first.energy = 1.0
        first.shield = 5.0
        second.energy = 0.0
        second.shield = 5.0

        damage.apply("first", 1.0, 1.0)
        damage.advance(2.0)
        self.assertEqual((first.energy, first.shield), (5.0, 4.0))
        self.assertEqual((second.energy, second.shield), (4.0, 7.0))

        damage.apply("first", 1.0, 1.0)
        damage.advance(3.5)
        self.assertEqual(first.shield, 3.5)
        damage.advance(10.0)
        self.assertEqual((first.energy, first.shield), (5.0, 10.0))
        self.assertEqual((second.energy, second.shield), (5.0, 10.0))

    def test_missing_energy_capacity_and_recovery_remain_unavailable(self) -> None:
        damage = DamageSystem()
        damage.register("unknown", 0.0, 5.0)
        damage.get("unknown").shield = 0.0

        damage.advance(10.0)

        self.assertIsNone(damage.get("unknown").energy)
        self.assertIsNone(damage.get("unknown").maximum_energy)
        self.assertEqual(damage.get("unknown").shield, 0.0)

    def test_destroyed_instances_do_not_recover(self) -> None:
        damage = DamageSystem()
        damage.register(
            "destroyed", 5.0, 1.0, 5.0,
            energy_regeneration_rate=1.0,
            shield_regeneration_rate=1.0,
        )
        damage.consume_energy("destroyed", 5.0)
        damage.apply("destroyed", 5.0, 1.0)
        damage.apply("destroyed", 1.0, 1.0)

        damage.advance(10.0)

        state = damage.get("destroyed")
        self.assertTrue(state.destroyed)
        self.assertEqual((state.energy, state.shield, state.hull), (0.0, 0.0, 0.0))

    def test_persistent_instance_regenerates_hull_from_zero_without_destruction(self) -> None:
        damage = DamageSystem()
        damage.register(
            "persistent_gate", 5.0, 2.0,
            shield_regeneration_rate=1.0,
            hull_regeneration_rate=0.5,
            persistent=True,
        )

        damage.apply("persistent_gate", 5.0, 1.0)
        destruction_hit = damage.apply("persistent_gate", 1.0, 10.0)

        state = damage.get("persistent_gate")
        self.assertFalse(destruction_hit.destroyed)
        self.assertFalse(state.destroyed)
        self.assertEqual(state.hull, 0.0)
        damage.advance(2.0)
        self.assertEqual(state.hull, 1.0)
        self.assertEqual(state.shield, 0.0)
        damage.advance(1.0)
        self.assertEqual(state.shield, 0.0)
        damage.advance(0.5)
        self.assertEqual((state.hull, state.shield), (1.75, 0.5))
        damage.advance(10.0)
        self.assertEqual((state.hull, state.shield), (2.0, 5.0))

    def test_actual_triangles_block_rays_through_own_ship_geometry(self) -> None:
        triangles = (
            (Vec3(-1, 5, -1), Vec3(1, 5, -1), Vec3(0, 5, 1)),
        )
        mesh = TriangleMesh(triangles)
        self.assertEqual(ray_mesh_hit_distance(Vec3(0, 0, 0), Vec3(0, 1, 0), triangles, 10), 5)
        self.assertEqual(mesh.triangle_count, 1)
        self.assertEqual(mesh.ray_hit_distance(Vec3(0, 0, 0), Vec3(0, 1, 0), 10), 5)
        self.assertIsNone(ray_mesh_hit_distance(Vec3(3, 0, 0), Vec3(0, 1, 0), triangles, 10))
        self.assertIsNone(mesh.ray_hit_distance(Vec3(3, 0, 0), Vec3(0, 1, 0), 10))
        self.assertEqual(
            ray_aabb_distance(
                Vec3(0, 0, 0), Vec3(0, 1, 0), Vec3(-1, 5, -1), Vec3(1, 6, 1), 10
            ),
            5,
        )
        self.assertIsNone(
            ray_aabb_distance(
                Vec3(3, 0, 0), Vec3(0, 1, 0), Vec3(-1, 5, -1), Vec3(1, 6, 1), 10
            )
        )

    def test_triangle_mesh_bvh_matches_linear_scan_across_multiple_leaves(self) -> None:
        triangles = tuple(
            (Vec3(-1, distance, -1), Vec3(1, distance, -1), Vec3(0, distance, 1))
            for distance in range(1, 33)
        )
        mesh = TriangleMesh(triangles)
        rays = (
            (Vec3(0, 0, 0), Vec3(0, 1, 0), 100),
            (Vec3(0, 20, 0), Vec3(0, 1, 0), 100),
            (Vec3(0, 33, 0), Vec3(0, -1, 0), 100),
            (Vec3(3, 0, 0), Vec3(0, 1, 0), 100),
        )

        self.assertEqual(mesh.triangle_count, len(triangles))
        for origin, direction, maximum_distance in rays:
            with self.subTest(origin=origin, direction=direction):
                self.assertEqual(
                    mesh.ray_hit_distance(origin, direction, maximum_distance),
                    ray_mesh_hit_distance(origin, direction, triangles, maximum_distance),
                )


if __name__ == "__main__":
    unittest.main()
