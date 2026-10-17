import unittest

from direct.showbase.ShowBase import ShowBase
from panda3d.core import Vec2, Vec3

from game.debug_overlay import FlightDebugOverlay, format_flight_debug
from game.flight import FlightConfig, FlightState


class FlightDebugFormatterTests(unittest.TestCase):
    def test_debug_readout_separates_target_and_actual_speed(self) -> None:
        state = FlightState(
            speed_input_percent=50.0,
            speed_limit=100.0,
            forward_speed=24.0,
            velocity=Vec3(0, 24, 0),
            emergency_braking_deceleration=80.0,
        )
        text = format_flight_debug(
            state=state,
            config=FlightConfig(),
            frame_dt=1 / 60,
            acceleration=Vec3(0, -80, 0),
            held_keys={"w"},
            mouse_held=False,
            mouse_aim=Vec2(0, 0),
            ship_name="Interceptor-Mk1",
        )

        self.assertIn("target   50.00 m/s", text)
        self.assertIn("SPEED NOW   24.00 m/s", text)
        self.assertIn("remaining 0.30 s", text)
        self.assertIn("travel 320.0 m/s", text)
        self.assertIn("INPUT     w", text)

    def test_direct_gui_overlay_toggles_and_updates_headlessly(self) -> None:
        base = ShowBase(windowType="none")
        overlay = None
        try:
            overlay = FlightDebugOverlay(base.aspect2d)
            self.assertFalse(overlay.visible)
            overlay.toggle()
            self.assertTrue(overlay.visible)
            overlay.update(
                state=FlightState(),
                config=FlightConfig(),
                frame_dt=1 / 60,
                acceleration=Vec3(0, 0, 0),
                held_keys=set(),
                mouse_held=False,
                mouse_aim=Vec2(0, 0),
                ship_name="Interceptor-Mk1",
            )
            self.assertIn("Interceptor-Mk1", overlay._label["text"])
            overlay.update(
                state=FlightState(),
                config=FlightConfig(),
                frame_dt=0.5,
                acceleration=Vec3(0, 0, 0),
                held_keys=set(),
                mouse_held=False,
                mouse_aim=Vec2(0, 0),
                ship_name="Updated-Ship",
            )
            self.assertNotIn("Updated-Ship", overlay._label["text"])
            overlay.update(
                state=FlightState(),
                config=FlightConfig(),
                frame_dt=0.5,
                acceleration=Vec3(0, 0, 0),
                held_keys=set(),
                mouse_held=False,
                mouse_aim=Vec2(0, 0),
                ship_name="Updated-Ship",
            )
            self.assertIn("Updated-Ship", overlay._label["text"])
            overlay.toggle()
            self.assertFalse(overlay.visible)
        finally:
            if overlay is not None:
                overlay._frame.destroy()
            base.destroy()


if __name__ == "__main__":
    unittest.main()
