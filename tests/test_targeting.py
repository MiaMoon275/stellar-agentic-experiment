import math
import unittest

from game.targeting import (
    MountInterceptInput,
    ShooterLaunchState,
    TargetMotionSnapshot,
    calculate_mount_intercept,
    calculate_shared_lead,
)


def make_mount(mount_id="mount", **overrides):
    values = {
        "mount_id": mount_id,
        "muzzle_position": (0.0, 0.0, 0.0),
        "forward": (0.0, 1.0, 0.0),
        "projectile_speed": 20.0,
        "maximum_range": 1000.0,
        "projectile_lifetime": 100.0,
        "firing_cone_angle": 180.0,
    }
    values.update(overrides)
    return MountInterceptInput(**values)


class TargetingTests(unittest.TestCase):
    def test_stationary_target_intercept(self):
        result = calculate_mount_intercept(
            TargetMotionSnapshot("target", (0.0, 100.0, 0.0), (0.0, 0.0, 0.0)),
            make_mount(projectile_speed=20.0),
            ShooterLaunchState((0.0, 0.0, 0.0)),
        )

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.flight_time, 5.0)
        self.assertEqual(result.position, (0.0, 100.0, 0.0))

    def test_no_intercept_when_target_moves_away_faster_than_projectile(self):
        result = calculate_mount_intercept(
            TargetMotionSnapshot("target", (100.0, 0.0, 0.0), (10.0, 0.0, 0.0)),
            make_mount(projectile_speed=5.0, forward=(1.0, 0.0, 0.0)),
            ShooterLaunchState((0.0, 0.0, 0.0)),
        )

        self.assertIsNone(result)

    def test_small_negative_discriminant_does_not_create_intercept(self):
        result = calculate_mount_intercept(
            TargetMotionSnapshot("target", (1e-7, 0.0, 0.0), (-1.0, 2.0, 0.0)),
            make_mount(projectile_speed=0.5),
            ShooterLaunchState((0.0, 0.0, 0.0)),
        )

        self.assertIsNone(result)

    def test_rounding_near_tangent_does_not_discard_intercept(self):
        result = calculate_mount_intercept(
            TargetMotionSnapshot("target", (1.0, 0.0, 0.0), (-1.0, 1.0, 0.0)),
            make_mount(projectile_speed=math.nextafter(1.0, 0.0)),
            ShooterLaunchState((0.0, 0.0, 0.0)),
        )

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.flight_time, 1.0)

    def test_relative_target_motion_is_included(self):
        result = calculate_mount_intercept(
            TargetMotionSnapshot("target", (100.0, 0.0, 0.0), (0.0, 10.0, 0.0)),
            make_mount(projectile_speed=15.0, forward=(1.0, 0.0, 0.0)),
            ShooterLaunchState((0.0, 0.0, 0.0)),
        )

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.flight_time, 80.0**0.5)
        self.assertAlmostEqual(result.position[0], 100.0)
        self.assertAlmostEqual(result.position[1], 10.0 * result.flight_time)

    def test_launch_inherits_shooter_velocity(self):
        target = TargetMotionSnapshot("target", (0.0, 100.0, 0.0), (5.0, 0.0, 0.0))
        mount = make_mount(projectile_speed=10.0)

        result = calculate_mount_intercept(
            target, mount, ShooterLaunchState((5.0, 0.0, 0.0))
        )

        self.assertIsNotNone(result)
        self.assertAlmostEqual(result.flight_time, 10.0)
        self.assertAlmostEqual(result.position[0], 50.0)
        self.assertAlmostEqual(result.position[1], 100.0)

    def test_ineligible_blocked_or_out_of_cone_mount_does_not_contribute(self):
        target = TargetMotionSnapshot("target", (0.0, 100.0, 0.0), (0.0, 0.0, 0.0))
        launch = ShooterLaunchState((0.0, 0.0, 0.0))
        candidates = (
            make_mount("inactive", active=False),
            make_mount("disabled", enabled=False),
            make_mount("cooling", ready=False),
            make_mount("blocked", blocked=True),
            make_mount("outside_cone", forward=(1.0, 0.0, 0.0), firing_cone_angle=10.0),
        )

        for mount in candidates:
            with self.subTest(mount=mount.mount_id):
                self.assertIsNone(calculate_mount_intercept(target, mount, launch))

    def test_shared_lead_is_mean_of_valid_world_points_at_different_speeds(self):
        target = TargetMotionSnapshot("target", (0.0, 100.0, 0.0), (5.0, 0.0, 0.0))
        launch = ShooterLaunchState((0.0, 0.0, 0.0))
        mounts = (
            make_mount("slow", projectile_speed=20.0),
            make_mount("fast", projectile_speed=40.0),
            make_mount("unready", projectile_speed=30.0, ready=False),
        )

        slow = calculate_mount_intercept(target, mounts[0], launch)
        fast = calculate_mount_intercept(target, mounts[1], launch)
        result = calculate_shared_lead(target, mounts, launch)

        self.assertIsNotNone(slow)
        self.assertIsNotNone(fast)
        self.assertIsNotNone(result)
        self.assertEqual(result.candidate_count, 2)
        self.assertAlmostEqual(result.position[0], (slow.position[0] + fast.position[0]) / 2.0)
        self.assertAlmostEqual(result.position[1], 100.0)
        self.assertNotAlmostEqual(result.position[0], (20.0 + 40.0) / 2.0)

    def test_no_valid_candidate_means_no_shared_lead(self):
        target = TargetMotionSnapshot("target", (0.0, 100.0, 0.0), (0.0, 0.0, 0.0))
        launch = ShooterLaunchState((0.0, 0.0, 0.0))

        self.assertIsNone(calculate_shared_lead(target, (), launch))
        self.assertIsNone(
            calculate_shared_lead(target, (make_mount(ready=False),), launch)
        )

    def test_range_and_lifetime_bound_solutions(self):
        target = TargetMotionSnapshot("target", (0.0, 100.0, 0.0), (0.0, 0.0, 0.0))
        launch = ShooterLaunchState((0.0, 0.0, 0.0))

        self.assertIsNone(
            calculate_mount_intercept(target, make_mount(maximum_range=99.0), launch)
        )
        self.assertIsNone(
            calculate_mount_intercept(target, make_mount(projectile_lifetime=4.99), launch)
        )


if __name__ == "__main__":
    unittest.main()
