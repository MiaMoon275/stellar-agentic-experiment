import unittest

from panda3d.core import NodePath, PandaNode, PerspectiveLens, Point2, Vec3

from game.interaction import camera_world_ray, select_from_ray
from game.target_system import TargetManager, TargetObject


class InteractionTests(unittest.TestCase):
    def test_lens_ray_uses_center_projection_and_camera_transform(self) -> None:
        world = NodePath(PandaNode("world"))
        camera = world.attachNewNode("camera")
        camera.setPos(2, 3, 4)
        lens = PerspectiveLens()

        ray = camera_world_ray(camera, lens, Point2(0, 0), world)

        self.assertIsNotNone(ray)
        self.assertEqual(ray[0], Vec3(2, 3, 4))
        self.assertGreater(ray[1].y, 0.99)

    def test_ray_selects_nearest_interactive_target_and_empty_space_clears(self) -> None:
        registry = TargetManager()
        registry.register(TargetObject("far", "Far", "enemy", (0, 20, 0), 2.0))
        registry.register(TargetObject("near", "Near", "stationary", (0, 10, 0), 1.0))
        registry.register(TargetObject("decoration", "Decoration", "neutral", (0, 5, 0), 1.0, False))

        selected = select_from_ray(registry, Vec3(0, 0, 0), Vec3(0, 1, 0), 100.0)
        self.assertEqual(selected, "near")
        self.assertEqual(registry.selected_id, "near")
        self.assertIsNone(select_from_ray(registry, Vec3(0, 0, 0), Vec3(1, 0, 0), 100.0))
        self.assertIsNone(registry.selected_id)

    def test_ray_skips_non_targetable_player_ship_and_selects_target_behind_it(self) -> None:
        registry = TargetManager()
        player_ship = TargetObject(
            "player_ship_01", "Player", "player_ship", (0, 5, 0), 2.0,
            targetable=False,
        )
        registry.register(player_ship)
        registry.register(TargetObject("enemy", "Enemy", "enemy", (0, 15, 0), 2.0))

        selected = select_from_ray(registry, Vec3(0, 0, 0), Vec3(0, 1, 0), 100.0)

        self.assertEqual(selected, "enemy")
        self.assertEqual(registry.selected_id, "enemy")
        self.assertTrue(player_ship.interactive)


if __name__ == "__main__":
    unittest.main()
