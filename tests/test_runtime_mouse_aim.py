import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from panda3d.core import ClockObject, Point2, Vec3

from game.runtime import GameRuntime
from game.weapons import WeaponConfig, WeaponMount


class FakePointer:
    def __init__(self, x: int = 400, y: int = 300) -> None:
        self.x = x
        self.y = y

    def getX(self) -> int:
        return self.x

    def getY(self) -> int:
        return self.y


class FakeWindow:
    def __init__(self, pointer: FakePointer) -> None:
        self.pointer = pointer
        self.active = True
        self.move_calls = 0
        self.width = 800
        self.height = 600

    def isActive(self) -> bool:
        return self.active

    def getXSize(self) -> int:
        return self.width

    def getYSize(self) -> int:
        return self.height

    def getPointer(self, _index: int) -> FakePointer:
        return self.pointer

    def movePointer(self, *_args) -> None:
        self.move_calls += 1


class RuntimeMouseAimTests(unittest.TestCase):
    def setUp(self) -> None:
        self.runtime = GameRuntime(headless=True)
        self.pointer = FakePointer()
        self.window = FakeWindow(self.pointer)
        self.runtime.win = self.window
        self.runtime._update_engine_effects = lambda _dt: None
        self.runtime._update_weapons = lambda _dt: None
        self.runtime._update_targeting_display = lambda: None
        self.runtime._update_debug_overlay = lambda _dt: None
        self.runtime._update_hud = lambda: None
        self.clock = ClockObject.getGlobalClock()
        self.previous_dt = self.clock.getDt()
        self.clock.setDt(0.1)

    def tearDown(self) -> None:
        self.clock.setDt(self.previous_dt)
        self.runtime.close_runtime()

    def update_flight(self) -> None:
        self.runtime._update_flight(SimpleNamespace(cont="continue"))

    def test_drag_steers_from_viewport_edge_without_selecting_or_recentering(self) -> None:
        selected_points = []
        self.runtime._select_target_at = selected_points.append
        before = self.runtime.flight_state.orientation
        self.runtime._set_left_mouse(True)
        self.pointer.x = 800
        self.pointer.y = 0

        self.update_flight()

        self.assertTrue(self.runtime._left_mouse_dragged)
        self.assertNotEqual(self.runtime.flight_state.orientation, before)
        self.assertEqual(self.window.move_calls, 0)
        self.runtime._set_left_mouse(False)
        self.assertEqual(selected_points, [])

    def test_runtime_cursor_mapping_uses_resized_viewport_dimensions(self) -> None:
        self.pointer.x = 400
        self.pointer.y = 300
        self.assertEqual(self.runtime._current_screen_point(), Point2(0, 0))
        self.window.width = 640
        self.window.height = 360
        self.pointer.x = 320
        self.pointer.y = 180
        self.assertEqual(self.runtime._current_screen_point(), Point2(0, 0))
        self.pointer.x = 640
        self.pointer.y = 0
        self.assertEqual(self.runtime._current_screen_point(), Point2(1, 1))

    def test_click_within_four_pixels_selects_release_position_without_steering(self) -> None:
        selected_points = []
        self.runtime._select_target_at = selected_points.append
        before = self.runtime.flight_state.orientation
        self.pointer.x = 100
        self.pointer.y = 120
        self.runtime._set_left_mouse(True)
        self.pointer.x = 103
        self.pointer.y = 120

        self.update_flight()
        self.runtime._set_left_mouse(False)

        self.assertEqual(self.runtime.flight_state.orientation, before)
        self.assertEqual(len(selected_points), 1)
        self.assertEqual(selected_points[0], Point2(-0.7425, 0.6))

    def test_focus_loss_clears_held_controls_and_reacquire_discards_pointer_motion(self) -> None:
        self.runtime._set_left_mouse(True)
        self.pointer.x = 790
        self.runtime._set_fire_held(True)
        self.window.active = False
        self.update_flight()
        self.assertFalse(self.runtime._left_mouse_held)
        self.assertFalse(self.runtime._fire_held)
        self.assertFalse(self.runtime.held_flight_keys)

        orientation = self.runtime.flight_state.orientation
        self.window.active = True
        self.pointer.x = 800
        self.pointer.y = 0
        self.update_flight()

        self.assertEqual(self.runtime.flight_state.orientation, orientation)
        self.assertFalse(self.runtime._left_mouse_held)
        self.assertFalse(self.runtime._fire_held)

    def test_right_mouse_fires_on_cursor_ray_independent_of_selected_target(self) -> None:
        self.runtime._update_weapons = GameRuntime._update_weapons.__get__(self.runtime)
        self.runtime.camera = object()
        module = next(item for item in self.runtime.ship_assembly.modules if item.weapon_config)
        config = replace(
            WeaponConfig.from_asset_config(module.weapon_config),
            firing_cone_angle=180.0,
            fire_rate=2.0,
            energy_per_shot=0.0,
            range=2000.0,
        )
        ray_origin = Vec3(5000, -1000, 3000)
        cursor_direction = Vec3(1, 0, 0)
        mount = WeaponMount("mouse-test", ray_origin, cursor_direction, config)
        self.runtime._mounted_weapons = lambda: (mount,)
        self.runtime._own_ship_path_blocked = lambda *_args: False
        self.runtime._update_projectile_visuals = lambda *args: None
        self.runtime.vfx = None
        self.runtime._current_screen_point = lambda: Point2(0.4, -0.2)
        targets = tuple(
            target for target in self.runtime.target_manager.objects()
            if target.id != "player_ship_01"
        )
        self.assertTrue(self.runtime.target_manager.select_target(targets[0].id))
        self.runtime._set_fire_held(True)

        with patch(
            "game.runtime.camera_world_ray",
            return_value=(ray_origin, cursor_direction),
        ):
            self.runtime._update_weapons(0.0)
            first_direction = Vec3(self.runtime.weapon_system.projectiles[-1].direction)
            self.assertTrue(self.runtime.target_manager.select_target(targets[1].id))
            self.runtime._update_weapons(0.5)

        self.assertEqual(len(self.runtime.weapon_system.projectiles), 2)
        self.assertEqual(first_direction, cursor_direction)
        self.assertEqual(self.runtime.weapon_system.projectiles[-1].direction, cursor_direction)

    def test_lead_ignores_cooldown_and_energy_but_checks_mount_geometry(self) -> None:
        target = next(
            item for item in self.runtime.target_manager.objects()
            if item.category == "asteroid"
        )
        target.position = (0.0, 100.0, 8.0)
        self.runtime.target_manager.select_target(target.id)
        module = next(item for item in self.runtime.ship_assembly.modules if item.weapon_config)
        config = replace(
            WeaponConfig.from_asset_config(module.weapon_config),
            firing_cone_angle=180.0,
            projectile_speed=100.0,
            range=500.0,
            projectile_lifetime=5.0,
            energy_per_shot=1.0,
        )
        mount = WeaponMount("lead-test", Vec3(0, 0, 8), Vec3(0, 1, 0), config)
        self.runtime._mounted_weapons = lambda: (mount,)
        self.runtime._own_ship_path_blocked = lambda *_args: False
        self.runtime.damage_system.get("player_ship_01").energy = 1.0
        orientation = self.runtime.flight_state.orientation

        lead = self.runtime._current_shared_lead()

        self.assertIsNotNone(lead)
        self.assertEqual(self.runtime.flight_state.orientation, orientation)
        self.runtime.damage_system.get("player_ship_01").energy = 0.0
        self.assertIsNotNone(self.runtime._current_shared_lead())
        self.runtime.damage_system.get("player_ship_01").energy = 1.0
        self.runtime.weapon_system.request_fire(
            True,
            Vec3(0, 1, 0),
            (mount,),
            0.0,
            self.runtime._own_ship_path_blocked,
            available_energy=1.0,
        )
        self.assertIsNotNone(self.runtime._current_shared_lead())
        self.runtime._own_ship_path_blocked = lambda *_args: True
        self.assertIsNone(self.runtime._current_shared_lead())
        self.runtime._own_ship_path_blocked = lambda *_args: False
        out_of_range = replace(config, range=20.0)
        self.runtime._mounted_weapons = lambda: (
            WeaponMount("lead-test", Vec3(0, 0, 8), Vec3(0, 1, 0), out_of_range),
        )
        self.assertIsNone(self.runtime._current_shared_lead())
        self.runtime._mounted_weapons = lambda: (replace(mount, active=False),)
        self.assertIsNone(self.runtime._current_shared_lead())

        target.category = "enemy"
        self.assertIsNone(self.runtime._current_shared_lead())
        self.assertEqual(self.runtime.flight_state.orientation, orientation)

    def test_hud_weapon_toggle_changes_runtime_mount_activity(self) -> None:
        mount = self.runtime._mounted_weapons()[0]

        self.runtime._set_weapon_mount_active(mount.id, False)

        updated_mount = next(
            item for item in self.runtime._mounted_weapons() if item.id == mount.id
        )
        self.assertFalse(updated_mount.active)
        entry = next(item for item in self.runtime._weapon_hud_entries() if item[0] == mount.id)
        self.assertFalse(entry[2])

    def test_weapon_panel_mouse_input_does_not_select_or_fire(self) -> None:
        class HudPointerCapture:
            @staticmethod
            def pointer_over_weapon_panel(_point: tuple[float, float]) -> bool:
                return True

            @staticmethod
            def destroy() -> None:
                pass

        self.runtime.hud = HudPointerCapture()
        selected_points = []
        self.runtime._select_target_at = selected_points.append

        self.runtime._set_left_mouse(True)
        self.runtime._set_left_mouse(False)
        self.runtime._set_fire_held(True)

        self.assertFalse(self.runtime._left_mouse_held)
        self.assertFalse(self.runtime._fire_held)
        self.assertEqual(selected_points, [])

    def test_highway_mouse_look_toggles_immediately_but_clicks_do_not_exit(self) -> None:
        route = self.runtime.highway_routes[0]
        first_gate = self.runtime.map_definition.highway_instances[0].gates[0]
        self.runtime.flight_state.position = Vec3(*first_gate.position) + Vec3(0, 20, 0)
        self.runtime.flight_state.velocity = Vec3(0, 0, 0)
        self.runtime.flight_state.forward_speed = 0.0
        selected_points = []
        self.runtime._select_target_at = selected_points.append

        self.runtime._set_left_mouse(True)
        self.runtime._set_left_mouse(False)
        self.assertFalse(self.runtime.highway_traversal.traversing)
        self.update_flight()
        self.assertTrue(self.runtime.highway_traversal.traversing)
        self.assertEqual(len(selected_points), 1)

        self.runtime._set_left_mouse(True)
        self.runtime._set_left_mouse(False)
        self.update_flight()
        self.assertTrue(self.runtime.highway_traversal.traversing)

        for _ in range(3):
            self.runtime._set_left_mouse(True)
            self.pointer.x += 10
            self.update_flight()
            self.assertFalse(self.runtime.highway_traversal.traversing)
            orientation_at_exit = self.runtime.flight_state.orientation
            self.update_flight()
            self.assertFalse(self.runtime.highway_traversal.traversing)
            self.assertNotEqual(self.runtime.flight_state.orientation, orientation_at_exit)
            self.runtime._set_left_mouse(False)
            self.update_flight()
            self.assertTrue(self.runtime.highway_traversal.traversing)
        self.assertEqual(len(selected_points), 2)
        self.assertEqual(route.instance_id, self.runtime.highway_traversal.state.route_id)


if __name__ == "__main__":
    unittest.main()
