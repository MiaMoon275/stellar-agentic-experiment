import json
import unittest
from pathlib import Path

from game.asset_loader import load_engine_effect_definition
from game.engine_effects import engine_effect_output
from game.flight import FlightConfig, FlightState, emergency_stop


class EngineEffectTests(unittest.TestCase):
    def setUp(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        self.visual = load_engine_effect_definition(
            project_root,
            "booster_exhaust",
        ).visual

    def test_output_scales_with_target_throttle(self) -> None:
        idle = engine_effect_output(self.visual, 0.0)
        half = engine_effect_output(self.visual, 50.0)
        full = engine_effect_output(self.visual, 100.0)

        self.assertEqual(idle.intensity, self.visual["idle_intensity"])
        self.assertGreater(half.intensity, idle.intensity)
        self.assertGreater(full.intensity, half.intensity)
        self.assertEqual(idle.throttle_fraction, 0.0)
        self.assertEqual(half.throttle_fraction, 0.5)
        self.assertEqual(full.throttle_fraction, 1.0)

    def test_emergency_stop_immediately_returns_effect_to_idle(self) -> None:
        state = FlightState(speed_input_percent=100.0, forward_speed=80.0)

        emergency_stop(state, FlightConfig())
        output = engine_effect_output(self.visual, state.speed_input_percent)

        self.assertEqual(state.speed_input_percent, 0.0)
        self.assertEqual(state.forward_speed, 80.0)
        self.assertEqual(output.intensity, self.visual["idle_intensity"])

    def test_particle_emission_ranges_from_idle_through_full_throttle(self) -> None:
        particles = self.visual["particles"]

        self.assertEqual(particles["birth_rate_idle"], 0.0)
        self.assertGreater(particles["birth_rate_maximum"], particles["birth_rate_idle"])
        self.assertGreater(particles["lifetime_seconds"], 0.0)
        self.assertGreater(particles["size_meters"], 0.0)
        self.assertEqual(set(self.visual["layers"]), {"core", "shell"})

    def test_emitter_is_at_the_booster_rear_envelope(self) -> None:
        metadata = Path(__file__).resolve().parents[1] / "models/ships/modules/Booster-Mk1/Booster-Mk1.module.json"
        envelope = json.loads(metadata.read_text(encoding="utf-8"))["envelope"]
        self.assertEqual(self.visual["emitter_offset"][1], envelope["min"][1])


if __name__ == "__main__":
    unittest.main()
