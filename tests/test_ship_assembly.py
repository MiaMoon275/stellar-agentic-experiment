import unittest
from pathlib import Path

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
        self.assertEqual(
            [module.module_id for module in assembly.modules],
            ["blaster_mk1", "blaster_mk1", "sentinel_mk1", "booster_mk1", "booster_mk1"],
        )
        weapons = [module for module in assembly.modules if module.weapon_config is not None]
        self.assertEqual(len(weapons), 3)
        self.assertEqual(weapons[0].weapon_config["fire_rate"], 3.0)
        self.assertEqual(weapons[0].weapon_config["effect"]["id"], "blaster_pulse")
        self.assertEqual(weapons[0].weapon_config["effect"]["visual"]["shape"], "orb")
        self.assertEqual(weapons[0].weapon_config["firing_cone_angle"], 30.0)
        self.assertEqual(weapons[0].weapon_config["muzzle_offset"], (0.0, 1.62, 0.0))
        self.assertEqual(weapons[2].weapon_config["firing_cone_angle"], 120.0)
        self.assertEqual(weapons[2].weapon_config["effect"]["id"], "sentinel_burst")
        self.assertEqual(weapons[2].weapon_config["effect"]["visual"]["shape"], "diamond")
        self.assertIsNone(assembly.modules[-1].weapon_config)


if __name__ == "__main__":
    unittest.main()
