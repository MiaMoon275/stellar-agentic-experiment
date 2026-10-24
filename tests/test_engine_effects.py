import unittest
from pathlib import Path

from game.asset_loader import load_emitter_effect_definition
from game.engine_effects import (
    MINIMUM_FORCE_SCALE,
    engine_effect_output,
    engine_emitter_definition,
    scale_engine_emitters,
)
from game.flight import FlightConfig, FlightState, emergency_stop


class EngineEffectTests(unittest.TestCase):
    def setUp(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        self.visual = load_emitter_effect_definition(project_root, "thrust_test").visual
        self.config = {
            "force_min": 0.2,
            "force_max": 1.0,
            "force_travel": 1.0,
        }

    def test_normal_thrust_interpolates_between_minimum_and_maximum(self) -> None:
        expected = ((0.0, 0.2), (25.0, 0.4), (50.0, 0.6), (100.0, 1.0))
        for throttle_percent, force in expected:
            with self.subTest(throttle_percent=throttle_percent):
                output = engine_effect_output(self.config, throttle_percent)
                self.assertAlmostEqual(output.force_multiplier, force)

    def test_force_values_above_one_are_unclamped_and_travel_overrides_normal(self) -> None:
        config = {"force_min": 1.25, "force_max": 2.0, "force_travel": 2.5}
        output = engine_effect_output(config, 50.0)
        self.assertEqual(output.force_multiplier, 1.625)
        travel = engine_effect_output(config, 50.0, 1.0)
        self.assertEqual(travel.force_multiplier, 2.5)

    def test_zero_force_uses_point_one_percent_floor(self) -> None:
        config = {"force_min": 0.0, "force_max": 0.0, "force_travel": 0.0}
        output = engine_effect_output(config, 0.0)
        self.assertEqual(output.force_multiplier, MINIMUM_FORCE_SCALE)

    def test_out_of_range_throttle_and_travel_blend_are_clamped(self) -> None:
        self.assertEqual(engine_effect_output(self.config, -50.0).throttle_fraction, 0.0)
        self.assertEqual(engine_effect_output(self.config, 150.0).throttle_fraction, 1.0)
        self.assertEqual(
            engine_effect_output(self.config, 50.0, 2.0).force_multiplier,
            self.config["force_travel"],
        )

    def test_thruster_adapter_uses_module_rate_and_scales_each_emitter(self) -> None:
        definition = engine_emitter_definition(self.visual, 3.0)
        base_emitters = tuple(dict(emitter) for emitter in definition["emitters"])
        self.assertEqual(len(base_emitters), len(self.visual["emitters"]))
        for emitter in definition["emitters"]:
            self.assertEqual(emitter["emission"], {
                "mode": "rate",
                "count": 1,
                "rate": 3.0,
                "immediate": True,
            })
            self.assertEqual(emitter["binding"], "free")
            self.assertTrue(emitter["bind_to_source"])
            self.assertEqual(emitter["speed_factor"], 1.0)

        scale_engine_emitters(definition, base_emitters, 0.2)
        for emitter, baseline in zip(definition["emitters"], base_emitters):
            self.assertEqual(emitter["size"], baseline["size"] * 0.2)
            self.assertEqual(emitter["lifetime"], baseline["lifetime"] * 0.2)

        scale_engine_emitters(definition, base_emitters, 2.0)
        for emitter, baseline in zip(definition["emitters"], base_emitters):
            self.assertEqual(emitter["size"], baseline["size"] * 2.0)
            self.assertEqual(emitter["lifetime"], baseline["lifetime"] * 2.0)

    def test_thruster_adapter_preserves_emitter_source_binding(self) -> None:
        free_emitter = dict(self.visual["emitters"][0])
        free_emitter.update(
            binding="free",
            bind_to_source=False,
            speed_factor=0.75,
            cone_half_angle_degrees=15.0,
        )

        definition = engine_emitter_definition({"emitters": [free_emitter]}, 3.0)

        emitter = definition["emitters"][0]
        self.assertEqual(emitter["binding"], "free")
        self.assertFalse(emitter["bind_to_source"])
        self.assertEqual(emitter["speed_factor"], 0.75)
        self.assertEqual(emitter["cone_half_angle_degrees"], 15.0)
        self.assertEqual(free_emitter["binding"], "free")
        self.assertFalse(free_emitter["bind_to_source"])
        self.assertEqual(free_emitter["speed_factor"], 0.75)
        self.assertEqual(free_emitter["cone_half_angle_degrees"], 15.0)

    def test_emergency_stop_uses_thruster_minimum_force(self) -> None:
        state = FlightState(speed_input_percent=100.0, forward_speed=80.0)
        emergency_stop(state, FlightConfig())
        output = engine_effect_output(self.config, state.speed_input_percent)
        self.assertEqual(state.speed_input_percent, 0.0)
        self.assertEqual(state.forward_speed, 80.0)
        self.assertEqual(output.force_multiplier, self.config["force_min"])


if __name__ == "__main__":
    unittest.main()
