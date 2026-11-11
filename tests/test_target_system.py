import unittest

from game.target_system import TargetManager, TargetObject


class TargetManagerTests(unittest.TestCase):
    def test_asset_id_can_have_multiple_independent_runtime_instances(self) -> None:
        manager = TargetManager()
        first_node = object()
        second_node = object()
        manager.register(
            TargetObject(
                "ship_instance_01", "Interceptor A", "player_ship", (0, 0, 0), 5,
                asset_id="interceptor_mk1", scene_node=first_node, faction="player",
            )
        )
        manager.register(
            TargetObject(
                "ship_instance_02", "Interceptor B", "enemy", (10, 0, 0), 5,
                asset_id="interceptor_mk1", scene_node=second_node, faction="hostile",
            )
        )

        self.assertEqual(len(manager.objects()), 2)
        self.assertEqual(manager.get("ship_instance_01").asset_id, "interceptor_mk1")
        self.assertIsNot(manager.get("ship_instance_01").scene_node, manager.get("ship_instance_02").scene_node)
        self.assertTrue(manager.select_target("ship_instance_02"))
        self.assertEqual(manager.current_target().instance_id, "ship_instance_02")

    def test_highway_gate_selection_is_independent_of_access_and_instance_state(self) -> None:
        from game.asset_loader import highway_access_allowed

        manager = TargetManager()
        first = TargetObject("highway_a_gate_001", "Gate", "highway_gate", (0, 0, 0), 24, asset_id="gate_asset")
        second = TargetObject("highway_b_gate_001", "Gate", "highway_gate", (10, 0, 0), 24, asset_id="gate_asset")
        manager.register(first)
        manager.register(second)
        self.assertTrue(manager.select_target(first.id))
        self.assertFalse(highway_access_allowed({"allowed_types": ["ship"], "ship_classes": ["M"]}, "ship", "S"))
        self.assertEqual(manager.selected_id, first.id)
        self.assertTrue(manager.select_target(second.id))
        first.active = False
        self.assertTrue(second.active)
        self.assertEqual(second.position, (10, 0, 0))

    def test_noninteractive_inactive_and_removed_objects_cannot_remain_targets(self) -> None:
        manager = TargetManager()
        manager.register(TargetObject("decor", "Decor", "neutral", (0, 1, 0), 1, interactive=False))
        manager.register(TargetObject("enemy", "Enemy", "enemy", (0, 2, 0), 1))

        self.assertFalse(manager.select_target("decor"))
        self.assertTrue(manager.select_target("enemy"))
        manager.get("enemy").active = False
        self.assertIsNone(manager.current_target())
        manager.get("enemy").active = True
        self.assertTrue(manager.select_target("enemy"))
        removed = manager.unregister("enemy")

        self.assertFalse(removed.active)
        self.assertIsNone(manager.current_target())
        self.assertIsNone(manager.get("enemy"))

    def test_non_targetable_player_ship_remains_interactive_but_cannot_be_selected(self) -> None:
        manager = TargetManager()
        player_ship = TargetObject(
            "player_ship_01", "Player", "player_ship", (0, 0, 0), 5,
            targetable=False,
        )
        manager.register(player_ship)

        self.assertTrue(player_ship.interactive)
        self.assertFalse(manager.select_target("player_ship_01"))
        self.assertIsNone(manager.selected_id)
        self.assertTrue(manager.update_position("player_ship_01", (1, 2, 3)))
        self.assertEqual(player_ship.position, (1, 2, 3))

    def test_target_position_tracks_runtime_instance_without_asset_mutation(self) -> None:
        manager = TargetManager()
        manager.register(TargetObject("ship_01", "Ship", "player_ship", (0, 0, 0), 5, asset_id="ship_asset"))

        self.assertTrue(manager.update_position("ship_01", (1, 2, 3)))
        self.assertEqual(manager.get("ship_01").position, (1, 2, 3))
        self.assertEqual(manager.get("ship_01").asset_id, "ship_asset")

    def test_registration_rejects_nonfinite_and_overflowing_collision_radii(self) -> None:
        manager = TargetManager()
        for radius in (0.0, float("inf"), 10**1000):
            with self.subTest(
                radius_type=type(radius).__name__
            ), self.assertRaises(ValueError):
                manager.register(
                    TargetObject("target", "Target", "enemy", (0, 0, 0), radius)
                )


if __name__ == "__main__":
    unittest.main()
