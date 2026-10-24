import unittest
from pathlib import Path

from game.combat_attributes import AttributeModifier, calculate_effective_attributes
from game.ship_assembly import resolve_interceptor_assembly


class ShipAssemblyTests(unittest.TestCase):
    def test_interceptor_assembly_loads_asset_model_and_flight_profile(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        assembly = resolve_interceptor_assembly(project_root)

        self.assertEqual(assembly.ship_model_path.name, "Interceptor-Mk1.obj")
        self.assertEqual(assembly.ship_texture_path.name, "Interceptor-Mk1.png")
        self.assertEqual(
            assembly.ship_texture_path.parent,
            project_root / "content/models/ships/Interceptor-Mk1",
        )
        self.assertEqual(assembly.ship_id, "interceptor_mk1")
        self.assertEqual(assembly.ship_name, "Interceptor-Mk1")
        self.assertEqual(len(assembly.modules), 5)
        self.assertEqual(assembly.flight_profile.maximum_normal_speed, 80.0)
        self.assertEqual(assembly.flight_profile.maximum_travel_speed, 320.0)
        self.assertEqual(assembly.flight_profile.emergency_stop_seconds, 1.0)
        self.assertEqual(assembly.damage_profile.maximum_shield, 50.0)
        self.assertEqual(assembly.damage_profile.maximum_hull, 100.0)
        self.assertEqual(assembly.capacity_profile.maximum_energy_units, 100.0)
        self.assertEqual(assembly.capacity_profile.maximum_cargo_units, 50.0)
        self.assertEqual(assembly.recovery_profile.energy_regeneration_rate, 5.0)
        self.assertEqual(assembly.recovery_profile.shield_regeneration_rate, 2.0)
        self.assertEqual(
            [module.module_id for module in assembly.modules],
            ["blaster_mk1", "blaster_mk1", "sentinel_mk1", "booster_mk1", "booster_mk1"],
        )
        weapons = [module for module in assembly.modules if module.weapon_config is not None]
        self.assertEqual(len(weapons), 3)
        self.assertEqual(weapons[0].weapon_config["level"], 1)
        self.assertEqual(weapons[0].weapon_config["shield_damage"], 12.0)
        self.assertEqual(weapons[0].weapon_config["hull_damage"], 12.0)
        self.assertEqual(weapons[0].weapon_config["energy_per_shot"], 5.0)
        self.assertEqual(weapons[0].weapon_config["fire_rate"], 3.0)
        self.assertEqual(weapons[0].weapon_config["effect"]["id"], "blaster_pulse")
        self.assertEqual(weapons[0].weapon_config["effect"]["visual"]["emitters"][0]["shape"], "sphere")
        self.assertEqual(weapons[0].weapon_config["firing_cone_angle"], 30.0)
        self.assertEqual(weapons[0].weapon_config["muzzle_offset"], (0.0, 1.62, 0.0))
        self.assertEqual(weapons[2].weapon_config["firing_cone_angle"], 120.0)
        self.assertEqual(weapons[2].weapon_config["effect"]["id"], "sentinel_burst")
        self.assertEqual(weapons[2].weapon_config["effect"]["visual"]["emitters"][0]["trail"]["lifetime"], 0.5)
        self.assertIsNone(assembly.modules[-1].weapon_config)

    def test_effective_modifiers_are_pure_unique_and_deterministic(self) -> None:
        base_values = {"shield_damage": 12.0, "maximum_energy_units": 100.0}
        modifiers = (
            AttributeModifier("skill-1", "skill", "shield_damage", 2.0),
            AttributeModifier("module-1", "module", "shield_damage", 3.0),
        )

        first = calculate_effective_attributes(base_values, modifiers)
        repeated = calculate_effective_attributes(base_values, reversed(modifiers))

        self.assertEqual(dict(first), {"shield_damage": 17.0, "maximum_energy_units": 100.0})
        self.assertEqual(first, repeated)
        self.assertEqual(base_values["shield_damage"], 12.0)
        with self.assertRaisesRegex(ValueError, "Doppelte Modifier-ID"):
            calculate_effective_attributes(base_values, (*modifiers, modifiers[0]))

    def test_invalid_effective_modifiers_are_rejected(self) -> None:
        base_values = {"hull_capacity": 10.0}
        invalid = (
            AttributeModifier("bad", "test", "hull_capacity", float("nan")),
            AttributeModifier("negative", "test", "hull_capacity", -11.0),
            AttributeModifier("unknown", "test", "missing", 1.0),
        )
        for modifier in invalid:
            with self.subTest(modifier=modifier), self.assertRaises(ValueError):
                calculate_effective_attributes(base_values, (modifier,))


if __name__ == "__main__":
    unittest.main()
