import json
import math
import shutil
import shutil
import tempfile
import unittest
from pathlib import Path

from game.asset_loader import (
    AssetLoadError,
    load_asset_definition,
    load_asteroid_definition,
    load_object_definition,
    load_highway_gate_definition,
    highway_access_allowed,
    highway_ship_access_allowed,
    load_map_definition,
    load_emitter_effect_definition,
    validate_emitter_effect_data,
    _validate_engine_config,
    _read_json,
    _read_json_cached,
)
from game.scales import default_highway_gate_straight_length


class AssetLoaderTests(unittest.TestCase):
    def test_reuses_cached_json_file_content_without_sharing_mutable_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "definition.json"
            path.write_text('{"nested": {"value": 1}}', encoding="utf-8")
            _read_json_cached.cache_clear()

            first = _read_json(path)
            first["nested"]["value"] = 2
            second = _read_json(path)

            self.assertEqual(second, {"nested": {"value": 1}})
            self.assertEqual(_read_json_cached.cache_info().misses, 1)
            self.assertEqual(_read_json_cached.cache_info().hits, 1)

    @staticmethod
    def _copy_gate_fixture(root: Path) -> tuple[Path, Path]:
        source_root = Path(__file__).resolve().parents[1]
        source_dir = source_root / "assets/infrastructure/highway_gates/gate_placeholder"
        asset_dir = root / "assets/infrastructure/highway_gates/gate_placeholder"
        asset_dir.mkdir(parents=True)
        shutil.copy2(source_dir / "highway.json", asset_dir / "highway.json")
        asset = json.loads((asset_dir / "highway.json").read_text(encoding="utf-8"))
        for resource in (asset["model"], asset["anchors"], *asset["textures"].values(), *asset["materials"].values()):
            destination = root / resource
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_root / resource, destination)
        return asset_dir / "highway.json", root / asset["anchors"]

    @staticmethod
    def _copy_gate_fixture(root: Path) -> tuple[Path, Path]:
        source_root = Path(__file__).resolve().parents[1]
        source_dir = source_root / "assets/infrastructure/highway_gates/gate_placeholder"
        destination_dir = root / "assets/infrastructure/highway_gates/gate_placeholder"
        destination_dir.mkdir(parents=True)
        shutil.copy2(source_dir / "highway.json", destination_dir / "highway.json")
        definition = json.loads((destination_dir / "highway.json").read_text(encoding="utf-8"))
        for resource in (definition["model"], definition["anchors"], *definition["textures"].values(), *definition["materials"].values()):
            target = root / resource
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_root / resource, target)
        return destination_dir / "highway.json", root / definition["anchors"]

    @staticmethod
    def _write_weapon_asset(root: Path, configs: dict) -> None:
        definition_path = root / "assets/ships/modules/test_weapon/module.json"
        definition_path.parent.mkdir(parents=True)
        resources = {
            "content/models/test.obj": "",
            "content/textures/test.png": "",
            "content/materials/test.mtl": "",
            "content/models/test.module.json": "{}",
            "content/sounds/test.ogg": "test sound",
        }
        for resource, contents in resources.items():
            resource_path = root / resource
            resource_path.parent.mkdir(parents=True, exist_ok=True)
            resource_path.write_text(contents, encoding="utf-8")
        effect_path = root / "assets/emitter_effects/test_effect/effect.json"
        effect_path.parent.mkdir(parents=True)
        effect_path.write_text(
            json.dumps(
                {
                    "id": "test_effect",
                    "name": "Test Effect",
                    "asset_type": "emitter_effect",
                    "schema_version": 1,
                    "visual": json.loads(
                        (Path(__file__).resolve().parents[1] / "assets/emitter_effects/blaster_pulse/effect.json").read_text()
                    )["visual"],
                }
            ),
            encoding="utf-8",
        )
        definition_path.write_text(
            json.dumps(
                {
                    "id": "test_weapon",
                    "name": "Test Weapon",
                    "asset_type": "module",
                    "schema_version": 2,
                    "model": "content/models/test.obj",
                    "textures": {"diffuse": "content/textures/test.png"},
                    "materials": {"mtl": "content/materials/test.mtl"},
                    "module_type": "weapon_forward",
                    "mount_metadata": "content/models/test.module.json",
                    "sounds": {"fire": "content/sounds/test.ogg"},
                    "configs": configs,
                }
            ),
            encoding="utf-8",
        )

    def test_start_map_loads_schema_v2_with_unchanged_highway_data(self) -> None:
        project_root = Path(__file__).resolve().parents[1]

        map_definition = load_map_definition(project_root, "sol")

        self.assertEqual(map_definition.galaxy_position, (0, 0, 0))
        self.assertIsNone(map_definition.faction_id)
        self.assertEqual(
            (map_definition.fields, map_definition.stargates, map_definition.stations, map_definition.highways),
            ((), (), (), ()),
        )
        self.assertEqual(len(map_definition.highway_instances), 2)
        highway = map_definition.highway_instances[0]
        self.assertEqual(highway.instance_id, "highway_test_loop")
        self.assertEqual(
            tuple(
                (
                    route.instance_id,
                    route.gate_asset_id,
                    route.max_speed,
                    route.acceleration,
                    route.gate_straight_length,
                    route.curve_strength,
                    route.additional_arcs,
                    tuple(
                        (gate.instance_id, gate.position, gate.rotation_degrees)
                        for gate in route.gates
                    ),
                )
                for route in map_definition.highway_instances
            ),
            (
                (
                    "highway_test_loop", "gate_placeholder", 800.0, 20.0, 6.5, 1.0, 0,
                    (
                        ("highway_test_loop_gate_001", (-120.56847381591797, 33.11832046508789, 8.0), (0.0, 0.0, 0.0)),
                        ("highway_test_loop_gate_002", (78.78272247314453, 280.90814208984375, 7.999997138977051), (-90.0, 0.0, 0.0)),
                        ("highway_test_loop_gate_003", (257.5466613769531, 113.23384094238281, -3.979573648393853e-06), (180.0, 0.0, 0.0)),
                        ("highway_test_loop_gate_005", (347.14654541015625, -270.09002685546875, 8.0), (-90.0, 0.0, 0.0)),
                        ("highway_test_loop_gate_004", (552.125, -251.75460815429688, 8.0), (0.0, 0.0, 0.0)),
                    ),
                ),
                (
                    "highway_001", "gate_placeholder", 800.0, 20.0, 6.5, 1.0, 0,
                    (
                        ("highway_001_gate_001", (603.60107421875, -251.75460815429688, 0.0), (180.0, 0.0, 0.0)),
                        ("highway_001_gate_002", (273.54718017578125, -433.6434631347656, 0.0), (90.0, 0.0, 0.0)),
                        ("highway_001_gate_003", (218.53076171875, 98.15182495117188, -3.979573648393853e-06), (0.0, 0.0, 0.0)),
                        ("highway_001_gate_008", (211.78053283691406, 93.08125305175781, -3.979573648393853e-06), (0.0, 0.0, 0.0)),
                        ("highway_001_gate_007", (167.6289520263672, 191.55343627929688, -3.979573648393853e-06), (0.0, 0.0, 0.0)),
                        ("highway_001_gate_004", (78.78272247314453, 219.26364135742188, -2.785704282359802e-06), (90.0, 0.0, 0.0)),
                        ("highway_001_gate_005", (-66.2665786743164, 33.11832046508789, 0.0), (180.0, 0.0, 0.0)),
                        ("highway_001_gate_006", (-120.56847381591797, 13.11832046508789, 0.0), (180.0, 180.0, 0.0)),
                    ),
                ),
            ),
        )
        self.assertEqual(
            map_definition.skybox_path,
            project_root / "content/textures/skyboxes/purple-glow.png",
        )

    def test_highway_gate_asset_metadata_overrides_and_access(self) -> None:
        root = Path(__file__).resolve().parents[1]
        gate = load_highway_gate_definition(root, "gate_placeholder")
        self.assertEqual(gate.metadata_passage_radius, 24.0)
        self.assertEqual((gate.capture_radius, gate.passage_radius), (25.0, 24.0))
        self.assertTrue(gate.persistent)
        self.assertEqual(
            gate.configs["recovery"],
            {"shield_regeneration_rate": 2.0, "hull_regeneration_rate": 1.0},
        )
        self.assertTrue(highway_access_allowed(gate.access, "ship", "S"))
        self.assertFalse(highway_access_allowed(gate.access, "ship", "L"))
        self.assertFalse(highway_access_allowed(gate.access, "ship"))
        self.assertFalse(highway_access_allowed(None, "ship", "S"))
        project_root = Path(__file__).resolve().parents[1]
        self.assertTrue(highway_ship_access_allowed(
            project_root, {"allowed_types": ["ship"], "ship_classes": ["S"]}, "interceptor_mk1"
        ))
        self.assertFalse(highway_ship_access_allowed(
            project_root, {"allowed_types": ["ship"], "ship_classes": ["M"]}, "interceptor_mk1"
        ))

    def test_gate_loader_checks_references_but_does_not_parse_mesh_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            asset_path, metadata_path = self._copy_gate_fixture(root)
            asset = json.loads(asset_path.read_text(encoding="utf-8"))
            asset["anchors"] = "content/models/missing.anchors.json"
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Anker-Metadaten fehlt"):
                load_highway_gate_definition(root, "gate_placeholder")
            asset["anchors"] = "content/models/infrastructure/highway_gates/HighwayGate-Mk2/HighwayGate-Mk2.anchors.json"
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            metadata_path = root / asset["anchors"]
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata.pop("passage_radius")
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Anchor-Metadaten"):
                load_highway_gate_definition(root, "gate_placeholder")
            metadata["passage_radius"] = 24.0
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            mesh_path = root / asset["model"]
            mesh_path.write_text("not an OBJ mesh, but the file exists", encoding="utf-8")
            self.assertEqual(load_highway_gate_definition(root, "gate_placeholder").passage_radius, 24.0)

    def test_gate_radius_fallbacks_are_independent_and_invalid_values_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            asset_path, metadata_path = self._copy_gate_fixture(root)
            asset = json.loads(asset_path.read_text(encoding="utf-8"))
            asset["configs"].pop("passage_radius")
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            gate = load_highway_gate_definition(root, "gate_placeholder")
            self.assertEqual((gate.capture_radius, gate.passage_radius), (25.0, 24.0))
            asset["configs"].pop("capture_radius")
            asset["configs"]["passage_radius"] = 24.0
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            gate = load_highway_gate_definition(root, "gate_placeholder")
            self.assertEqual((gate.capture_radius, gate.passage_radius), (24.0, 24.0))
            asset["configs"]["capture_radius"] = 26.0
            asset["configs"]["passage_radius"] = 25.0
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "überschreitet"):
                load_highway_gate_definition(root, "gate_placeholder")
            asset["configs"]["capture_radius"] = 0.0
            asset["configs"]["passage_radius"] = 24.0
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "capture_radius"):
                load_highway_gate_definition(root, "gate_placeholder")
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["passage_radius"] = 0.0
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Anchor-Metadaten"):
                load_highway_gate_definition(root, "gate_placeholder")

    def test_gate_requires_typed_access_and_persistent_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            asset_path, _ = self._copy_gate_fixture(root)
            asset = json.loads(asset_path.read_text(encoding="utf-8"))
            asset["access"] = {"allowed_types": ["ship"]}
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "ship_classes"):
                load_highway_gate_definition(root, "gate_placeholder")
            asset["access"] = {"allowed_types": ["station"]}
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "access"):
                load_highway_gate_definition(root, "gate_placeholder")
            asset["access"] = {"allowed_types": ["ship"], "ship_classes": ["S", "M"]}
            asset["configs"]["recovery"]["hull_regeneration_rate"] = 0.0
            asset_path.write_text(json.dumps(asset), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "hull_regeneration_rate"):
                load_highway_gate_definition(root, "gate_placeholder")

    def test_map_schema_v2_loads_stable_gate_ids_and_validates_highways(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            map_path = root / "assets/sols/test_map/map.json"
            map_path.parent.mkdir(parents=True)
            definition = {
                "id": "test_map", "name": "Test", "asset_type": "map", "schema_version": 3,
                "faction_id": None, "visible_by_default": True,
                "galaxy_position": {"x": 0, "y": 0, "z": 0}, "fields": [], "stargates": [], "stations": [],
                "objects": [], "highways": [{
                    "instance_id": "highway_alpha", "gate_asset_id": "gate_placeholder",
                    "max_speed": 300.0, "acceleration": 20.0,
                    "gates": [
                        {"instance_id": "gate_alpha", "position": {"x": 0, "y": 0, "z": 0}, "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0}},
                        {"instance_id": "gate_beta", "position": {"x": 100, "y": 0, "z": 0}, "rotation_degrees": {"heading": 180, "pitch": 0, "roll": 0}},
                    ],
                }],
            }
            self._copy_gate_fixture(root)
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded = load_map_definition(root, "test_map")
            self.assertEqual(loaded.highways, ())
            self.assertEqual(loaded.highway_instances[0].gates[0].instance_id, "gate_alpha")
            self.assertEqual(loaded.highway_instances[0].gates[1].instance_id, "gate_beta")
            self.assertEqual(
                loaded.highway_instances[0].gate_straight_length,
                default_highway_gate_straight_length(),
            )
            self.assertEqual(loaded.highway_instances[0].curve_strength, 1.0)
            self.assertEqual(loaded.highway_instances[0].additional_arcs, 0)
            definition["highways"][0].update({
                "gate_straight_length": 9.0,
                "curve_strength": 1.5,
                "additional_arcs": 2,
            })
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            configured = load_map_definition(root, "test_map").highway_instances[0]
            self.assertEqual(configured.gate_straight_length, 9.0)
            self.assertEqual(configured.curve_strength, 1.5)
            self.assertEqual(configured.additional_arcs, 2)
            for field, invalid in (
                ("gate_straight_length", 0.0),
                ("curve_strength", 0.0),
                ("additional_arcs", -1),
                ("additional_arcs", True),
            ):
                with self.subTest(field=field, invalid=invalid):
                    definition["highways"][0][field] = invalid
                    map_path.write_text(json.dumps(definition), encoding="utf-8")
                    with self.assertRaises(AssetLoadError):
                        load_map_definition(root, "test_map")
                    definition["highways"][0][field] = {
                        "gate_straight_length": 9.0,
                        "curve_strength": 1.5,
                        "additional_arcs": 2,
                    }[field]
            definition["highways"][0]["max_speed"] = 0
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "max_speed"):
                load_map_definition(root, "test_map")
            definition["highways"][0]["max_speed"] = 300.0
            definition["highways"][0]["acceleration"] = None
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "acceleration"):
                load_map_definition(root, "test_map")
            definition["highways"][0]["acceleration"] = 20.0
            definition["highways"][0]["gate_asset_id"] = "missing_gate"
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "nicht gefunden"):
                load_map_definition(root, "test_map")

    def test_map_field_references_resolve_and_generate_owned_objects(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            object_dir = root / "assets/objects/test_object"
            object_dir.mkdir(parents=True)
            for resource in (
                "content/models/test.obj",
                "content/textures/test.png",
                "content/materials/test.mtl",
            ):
                path = root / resource
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("", encoding="utf-8")
            object_asset = {
                "id": "test_object",
                "name": "Test Object",
                "asset_type": "object",
                "schema_version": 1,
                "category": "asteroid",
                "model": "content/models/test.obj",
                "textures": {"diffuse": "content/textures/test.png"},
                "materials": {"mtl": "content/materials/test.mtl"},
                "configs": {"collision_radius": 2.0},
            }
            (object_dir / "object.json").write_text(
                json.dumps(object_asset), encoding="utf-8"
            )
            field_dir = root / "assets/fields/asteroid_belt"
            field_dir.mkdir(parents=True)
            field_asset = {
                "id": "asteroid_belt",
                "name": "Asteroid Belt",
                "asset_type": "field",
                "schema_version": 2,
                "functions": {
                    "objects": {
                        "assets": [{
                            "asset_id": "test_object",
                            "weight": 1,
                            "minimum_scale": 0.75,
                            "maximum_scale": 1.25,
                        }],
                    },
                    "nebula": {
                        "density": 0.5,
                        "color": {"r": 0.2, "g": 0.4, "b": 0.8},
                    },
                },
            }
            (field_dir / "field.json").write_text(
                json.dumps(field_asset), encoding="utf-8"
            )
            map_dir = root / "assets/sols/test_map"
            map_dir.mkdir(parents=True)
            map_data = {
                "id": "test_map",
                "name": "Test",
                "asset_type": "map",
                "schema_version": 3,
                "faction_id": None,
                "visible_by_default": True,
                "galaxy_position": {"x": 0, "y": 0, "z": 0},
                "fields": [{
                    "instance_id": "asteroid_belt",
                    "asset_id": "asteroid_belt",
                    "position": {"x": 0, "y": 0, "z": 0},
                    "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0},
                    "size": {"x": 100, "y": 100, "z": 100},
                    "seed": 52,
                    "object_max_count": 3,
                    "object_spacing": 20,
                }],
                "stargates": [],
                "stations": [],
                "objects": [],
                "highways": [],
            }
            (map_dir / "map.json").write_text(
                json.dumps(map_data), encoding="utf-8"
            )

            loaded = load_map_definition(root, "test_map")

            self.assertEqual(tuple(field.id for field in loaded.field_definitions), ("asteroid_belt",))
            self.assertEqual(loaded.field_definitions[0].object_max_count, 3)
            self.assertEqual(
                loaded.field_definitions[0].object_spacing_mm, 20_000
            )
            self.assertEqual(len(loaded.objects), 3)
            self.assertTrue(all(item.field_id == "asteroid_belt" for item in loaded.objects))
            self.assertEqual(
                tuple(item.instance_id for item in loaded.objects),
                tuple(f"field_asteroid_belt_slot_{index:04d}" for index in range(3)),
            )
            self.assertTrue(all(item.generation_signature for item in loaded.objects))

    def test_generic_object_asset_and_map_instances_load_with_real_resources(self) -> None:
        project_root = Path(__file__).resolve().parents[1]

        asteroid = load_object_definition(project_root, "asteroid_mk1")
        map_definition = load_map_definition(project_root, "sol")

        self.assertEqual(asteroid.model_path.name, "Asteroid-Mk1.obj")
        self.assertEqual(asteroid.textures["diffuse"].name, "Asteroid-Mk1.png")
        self.assertEqual(asteroid.materials["mtl"].name, "Asteroid-Mk1.mtl")
        self.assertEqual(asteroid.configs["damage"]["maximum_shield"], 0.0)
        self.assertEqual(asteroid.configs["damage"]["maximum_hull"], 100.0)
        self.assertEqual(asteroid.configs["collision_radius"], 1.322)
        mesh_vertices = (
            tuple(map(float, line.split()[1:4]))
            for line in asteroid.model_path.read_text(encoding="utf-8").splitlines()
            if line.startswith("v ")
        )
        mesh_radius = max(
            math.sqrt(sum(value * value for value in vertex))
            for vertex in mesh_vertices
        )
        self.assertLessEqual(mesh_radius, asteroid.configs["collision_radius"])
        self.assertLess(asteroid.configs["collision_radius"] - mesh_radius, 0.002)
        self.assertEqual(asteroid.asset_type, "object")
        self.assertEqual(asteroid.category, "asteroid")
        self.assertEqual(asteroid.configs["scale"], 1.0)
        self.assertGreater(len(map_definition.objects), 100)
        self.assertEqual(
            len({item.instance_id for item in map_definition.objects}),
            len(map_definition.objects),
        )
        self.assertEqual({item.asset_id for item in map_definition.objects}, {"asteroid_mk1"})
        generated_slots = tuple(
            int(item.instance_id.rsplit("_", 1)[1])
            for item in map_definition.objects
        )
        self.assertEqual(generated_slots, tuple(sorted(set(generated_slots))))
        self.assertLess(
            max(generated_slots),
            map_definition.field_definitions[0].object_max_count,
        )
        self.assertEqual(
            {item.field_id for item in map_definition.objects},
            {"asteroid_belt_01"},
        )

    def test_map_schema_v3_requires_xyz_and_rejects_invalid_object_instances(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            map_path = root / "assets/sols/test_map/map.json"
            map_path.parent.mkdir(parents=True)
            definition = {
                "id": "test_map",
                "name": "Test Map",
                "asset_type": "map",
                "schema_version": 3,
                "faction_id": None,
                "visible_by_default": True,
                "galaxy_position": {"x": 0, "y": 0, "z": 0},
                "fields": [],
                "stargates": [],
                "stations": [],
                "objects": [],
                "highways": [],
            }
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded_map = load_map_definition(root, "test_map")
            self.assertEqual(loaded_map.objects, ())
            self.assertEqual(loaded_map.galaxy_position, (0, 0, 0))

            definition["galaxy_position"] = {"x": 2, "y": -3, "z": 4}
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            self.assertEqual(load_map_definition(root, "test_map").galaxy_position, (2, -3, 4))

            definition["galaxy_position"] = {"x": 2, "y": -3, "z": 4.5}
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "galaxy_position"):
                load_map_definition(root, "test_map")

            definition["galaxy_position"] = {"x": 0, "y": 0, "z": 0}
            definition["objects"] = [
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 0, "y": 0, "z": 0}, "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0}},
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 1, "y": 0, "z": 0}, "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0}},
            ]
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Doppelte map-lokale Instanz-ID"):
                load_map_definition(root, "test_map")

            definition["objects"] = [
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 0, "y": 0, "z": 0}, "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0}},
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": 1, "y": 0, "z": 0}, "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0}},
            ]
            asteroid_path = root / "assets/objects/missing_asteroid/object.json"
            asteroid_path.parent.mkdir(parents=True)
            for resource in (
                "content/models/test.obj",
                "content/textures/test.png",
                "content/materials/test.mtl",
            ):
                resource_path = root / resource
                resource_path.parent.mkdir(parents=True, exist_ok=True)
                resource_path.write_text("", encoding="utf-8")
            asteroid_path.write_text(
                json.dumps(
                    {
                        "id": "missing_asteroid",
                        "name": "Test Asteroid",
                        "asset_type": "object",
                        "schema_version": 1,
                        "category": "asteroid",
                        "model": "content/models/test.obj",
                        "textures": {"diffuse": "content/textures/test.png"},
                        "materials": {"mtl": "content/materials/test.mtl"},
                        "targetable": True,
                        "configs": {
                            "collision_radius": 2.0,
                            "damage": {"maximum_shield": 0.0, "maximum_hull": 10.0},
                        },
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(AssetLoadError, "Doppelte map-lokale Instanz-ID"):
                load_map_definition(root, "test_map")

            definition["objects"] = [
                {"instance_id": "asteroid_001", "asset_id": "missing_asteroid", "position": {"x": "0", "y": 0, "z": 0}, "rotation_degrees": {"heading": 0, "pitch": 0, "roll": 0}}
            ]
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, r"objects\[0\]\.position"):
                load_map_definition(root, "test_map")

            definition["schema_version"] = 2
            map_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "schema_version"):
                load_map_definition(root, "test_map")

    def test_object_asset_defaults_invalid_values_and_missing_resources(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            asset_path = root / "assets/objects/test_object/object.json"
            asset_path.parent.mkdir(parents=True)
            for resource in (
                "content/models/test.obj",
                "content/textures/test.png",
                "content/materials/test.mtl",
            ):
                resource_path = root / resource
                resource_path.parent.mkdir(parents=True, exist_ok=True)
                resource_path.write_text("", encoding="utf-8")
            definition = {
                "id": "test_object",
                "name": "Test Object",
                "asset_type": "object",
                "schema_version": 1,
                "category": "decoration",
                "model": "content/models/test.obj",
                "textures": {"diffuse": "content/textures/test.png"},
                "materials": {"mtl": "content/materials/test.mtl"},
                "configs": {"collision_radius": 2.0},
            }
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded = load_object_definition(root, "test_object")
            self.assertEqual(loaded.category, "decoration")
            self.assertTrue(loaded.targetable)
            self.assertEqual(loaded.configs["scale"], 1.0)
            self.assertEqual(loaded.configs["respawn"], {"min_seconds": 3600.0, "max_seconds": 7200.0})
            self.assertNotIn("damage", loaded.configs)

            for field, path, error in (
                ("textures", {"diffuse": "content/textures/missing.png"}, "Textur 'diffuse' fehlt"),
                ("materials", {"mtl": "content/materials/missing.mtl"}, "Material 'mtl' fehlt"),
            ):
                with self.subTest(resource_field=field):
                    invalid = dict(definition)
                    invalid[field] = path
                    asset_path.write_text(json.dumps(invalid), encoding="utf-8")
                    with self.assertRaisesRegex(AssetLoadError, error):
                        load_object_definition(root, "test_object")

            invalid_definitions = (
                ({"category": ""}, "category"),
                ({"targetable": "true"}, "targetable"),
                ({"asset_type": "asteroid"}, "asset_type"),
                ({"configs": {"collision_radius": 0.0}}, "collision_radius"),
                ({"configs": {"collision_radius": 1.0, "scale": -1.0}}, "scale"),
                ({"configs": {"collision_radius": 1.0, "damage": {"maximum_shield": -1.0}}}, "maximum_shield"),
                ({"configs": {"collision_radius": 1.0, "damage": {"maximum_hull": "10"}}}, "maximum_hull"),
                ({"configs": {"collision_radius": 1.0, "respawn": {"min_seconds": 10.0, "max_seconds": 1.0}}}, "respawn"),
            )
            for changes, error in invalid_definitions:
                with self.subTest(changes=changes):
                    invalid = dict(definition)
                    invalid.update(changes)
                    asset_path.write_text(json.dumps(invalid), encoding="utf-8")
                    with self.assertRaisesRegex(AssetLoadError, error):
                        load_object_definition(root, "test_object")

            definition["model"] = "content/models/missing.obj"
            asset_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "Modell fehlt"):
                load_object_definition(root, "test_object")

    def test_map_rejects_missing_skybox_resource(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            map_path = root / "assets/sols/test_map/map.json"
            map_path.parent.mkdir(parents=True)
            map_path.write_text(
                json.dumps(
                    {
                        "id": "test_map",
                        "name": "Test Map",
                        "asset_type": "map",
                        "schema_version": 3,
                        "faction_id": None,
                        "visible_by_default": True,
                        "galaxy_position": {"x": 0, "y": 0, "z": 0},
                        "fields": [],
                        "stargates": [],
                        "stations": [],
                        "objects": [],
                        "highways": [],
                        "skybox": "content/textures/missing.png",
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AssetLoadError, "Skybox fehlt"):
                load_map_definition(root, "test_map")

    def test_existing_ship_and_module_definitions_load_by_id(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        ship = load_asset_definition(project_root, "interceptor_mk1", "ship")
        blaster = load_asset_definition(project_root, "blaster_mk1", "module")

        self.assertEqual(ship.name, "Interceptor-Mk1")
        self.assertEqual(ship.schema_version, 2)
        self.assertEqual(len(ship.modules), 5)
        self.assertEqual(ship.modules[0].module_id, blaster.id)
        self.assertEqual(ship.model_path.name, "Interceptor-Mk1.obj")
        self.assertEqual(ship.materials["mtl"].name, "Interceptor-Mk1.mtl")
        self.assertEqual(blaster.model_path.name, "Blaster-Mk1.obj")
        self.assertEqual(blaster.textures["diffuse"].name, "Blaster-Mk1.png")
        self.assertEqual(blaster.materials["mtl"].name, "Blaster-Mk1.mtl")
        self.assertEqual(blaster.configs["effect_id"], "blaster_pulse")
        self.assertEqual(blaster.schema_version, 2)
        self.assertEqual(blaster.configs["level"], 1)
        self.assertEqual(blaster.configs["shield_damage"], 12.0)
        self.assertEqual(blaster.configs["hull_damage"], 12.0)
        self.assertEqual(blaster.configs["energy_per_shot"], 5.0)
        self.assertEqual(blaster.sounds["fire"].name, "laserSmall_000.ogg")
        booster = load_asset_definition(project_root, "booster_mk1", "module")
        self.assertEqual(booster.schema_version, 1)
        self.assertEqual(booster.sounds["engine_loop"].name, "thrusterFire_000.ogg")
        self.assertEqual(booster.configs["effect_id"], "thrust_test")
        self.assertEqual(booster.configs["projectile_speed"], 0.1)
        self.assertEqual(booster.configs["emission_rate"], 10.0)
        self.assertEqual(booster.configs["force_min"], 0.2)
        self.assertEqual(booster.configs["force_max"], 1.5)
        self.assertEqual(booster.configs["force_travel"], 2.0)
        with self.assertRaises(TypeError):
            ship.configs["flight"] = {}

    def test_emitter_effect_assets_have_distinct_valid_visual_definitions(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        blaster = load_emitter_effect_definition(project_root, "blaster_pulse")
        sentinel = load_emitter_effect_definition(project_root, "sentinel_burst")

        self.assertEqual(blaster.visual["emitters"][0]["shape"], "sphere")
        self.assertEqual(blaster.visual["events"]["muzzle_flash"]["lifetime_seconds"], 0.055)
        self.assertEqual(blaster.visual["events"]["impacts"]["shield"]["shape"], "ring")
        self.assertGreater(blaster.visual["events"]["impacts"]["destruction"]["growth_scale"], 1.0)
        self.assertEqual(sentinel.visual["emitters"][0]["trail"]["lifetime"], 0.5)
        self.assertNotEqual(blaster.visual["emitters"][0]["color"], sentinel.visual["emitters"][0]["color"])

    def test_emitter_effect_does_not_require_weapon_header_or_events(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        visual = {
            "emitters": [{
                "id": "thruster",
                "shape": "sphere",
                "emission": {"mode": "rate", "count": 1, "rate": 3.0, "immediate": True},
                "size": 0.5,
                "lifetime": 1.0,
                "binding": "free",
                "orientation": "velocity",
                "color": {"rgb": [1.0, 0.5, 0.2], "opacity": 1.0},
            }],
        }
        definition = validate_emitter_effect_data(
            project_root,
            {
                "id": "generic_test",
                "name": "Generic Test",
                "asset_type": "emitter_effect",
                "schema_version": 1,
                "visual": visual,
            },
            context="generic_test",
        )

        self.assertEqual(definition.visual["emitters"][0]["id"], "thruster")
        self.assertNotIn("header", definition.visual)
        self.assertNotIn("events", definition.visual)

    def test_thruster_force_scales_above_one_are_valid(self) -> None:
        config = {
            "effect_id": "thrust_test",
            "projectile_speed": 4.0,
            "emission_rate": 3.0,
            "force_travel": 2.5,
            "force_max": 2.0,
            "force_min": 1.25,
        }
        _validate_engine_config(config, Path("booster/module.json"))

        for field, value in (
            ("force_min", -0.1),
            ("force_max", float("inf")),
            ("force_travel", True),
        ):
            invalid = dict(config, **{field: value})
            with self.subTest(field=field), self.assertRaises(AssetLoadError):
                _validate_engine_config(invalid, Path("booster/module.json"))

        with self.assertRaisesRegex(AssetLoadError, "force_max"):
            _validate_engine_config(
                dict(config, force_min=2.5, force_max=2.0),
                Path("booster/module.json"),
            )

    def test_missing_emitter_effect_reference_is_rejected(self) -> None:
        valid_configs = {
            "effect_id": "missing_effect",
            "fire_rate": 3.0,
            "level": 1,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self._write_weapon_asset(root, valid_configs)

            with self.assertRaisesRegex(AssetLoadError, "Emitter-Effekt 'missing_effect' nicht gefunden"):
                load_asset_definition(root, "test_weapon", "module")

    def test_module_without_optional_sound_block_remains_compatible(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "fire_rate": 3.0,
            "level": 1,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self._write_weapon_asset(root, valid_configs)
            definition_path = root / "assets/ships/modules/test_weapon/module.json"
            definition = json.loads(definition_path.read_text(encoding="utf-8"))
            definition.pop("sounds")
            definition_path.write_text(json.dumps(definition), encoding="utf-8")

            module = load_asset_definition(root, "test_weapon", "module")

            self.assertEqual(dict(module.sounds), {})

    def test_weapon_fire_rate_and_firing_cone_are_separate_config_values(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        expected_cones = {"blaster_mk1": 30.0, "sentinel_mk1": 120.0}
        for asset_id, expected_cone in expected_cones.items():
            weapon = load_asset_definition(project_root, asset_id, "module")
            self.assertEqual(weapon.configs["fire_rate"], 3.0)
            self.assertEqual(weapon.configs["firing_cone_angle"], expected_cone)
            self.assertNotEqual(weapon.configs["fire_rate"], weapon.configs["firing_cone_angle"])

    def test_weapon_schema_rejects_legacy_damage_fields_and_invalid_level(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "level": 1,
            "fire_rate": 3.0,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            self._write_weapon_asset(root, valid_configs)
            definition_path = root / "assets/ships/modules/test_weapon/module.json"
            definition = json.loads(definition_path.read_text(encoding="utf-8"))
            definition["schema_version"] = 1
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "schema_version 2"):
                load_asset_definition(root, "test_weapon", "module")

            definition["schema_version"] = 2
            definition["configs"]["level"] = 1.5
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "level"):
                load_asset_definition(root, "test_weapon", "module")

            definition["configs"]["damage"] = 12.0
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "damage"):
                load_asset_definition(root, "test_weapon", "module")

    def test_invalid_weapon_values_are_rejected(self) -> None:
        valid_configs = {
            "effect_id": "test_effect",
            "fire_rate": 3.0,
            "level": 1,
            "shield_damage": 12.0,
            "hull_damage": 12.0,
            "projectile_speed": 220.0,
            "range": 900.0,
            "projectile_lifetime": 4.5,
            "firing_cone_angle": 30.0,
            "energy_per_shot": 0.0,
        }
        for field, value in (("fire_rate", 0), ("firing_cone_angle", 181), ("shield_damage", 10**500)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temporary_directory:
                configs = dict(valid_configs)
                configs[field] = value
                root = Path(temporary_directory)
                self._write_weapon_asset(root, configs)
                with self.assertRaisesRegex(AssetLoadError, field):
                    load_asset_definition(root, "test_weapon", "module")

    def test_missing_required_field_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            definition_path = root / "assets/ships/example_ship/ship.json"
            definition_path.parent.mkdir(parents=True)
            definition_path.write_text(
                json.dumps(
                    {
                        "id": "example_ship",
                        "name": "Example Ship",
                        "asset_type": "ship",
                        "schema_version": 2,
                        "model": "content/models/example.obj",
                        "anchors": "content/models/example.anchors.json",
                        "modules": [{"anchor_id": "slot_01", "module_id": "example_module"}],
                        "configs": {},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AssetLoadError, "textures"):
                load_asset_definition(root, "example_ship", "ship")

    def test_optional_ship_recovery_is_validated_and_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            for resource in (
                "content/models/example.obj",
                "content/textures/example.png",
                "content/materials/example.mtl",
                "content/models/example.anchors.json",
            ):
                resource_path = root / resource
                resource_path.parent.mkdir(parents=True, exist_ok=True)
                resource_path.write_text("{}", encoding="utf-8")
            definition = {
                "id": "example_ship",
                "name": "Example Ship",
                "asset_type": "ship",
                "schema_version": 2,
                "model": "content/models/example.obj",
                "textures": {"diffuse": "content/textures/example.png"},
                "materials": {"mtl": "content/materials/example.mtl"},
                "anchors": "content/models/example.anchors.json",
                "modules": [{"anchor_id": "slot_01", "module_id": "example_module"}],
                "configs": {
                    "capacities": {"maximum_energy_units": 10.0, "maximum_cargo_units": 0.0}
                },
            }
            definition_path = root / "assets/ships/example_ship/ship.json"
            definition_path.parent.mkdir(parents=True)
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded = load_asset_definition(root, "example_ship", "ship")
            self.assertNotIn("recovery", loaded.configs)

            definition["configs"]["recovery"] = {
                "energy_regeneration_rate": 2.0,
                "shield_regeneration_rate": 0.5,
            }
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            loaded = load_asset_definition(root, "example_ship", "ship")
            self.assertEqual(loaded.configs["recovery"]["energy_regeneration_rate"], 2.0)

            definition["configs"]["recovery"]["shield_regeneration_rate"] = -1.0
            definition_path.write_text(json.dumps(definition), encoding="utf-8")
            with self.assertRaisesRegex(AssetLoadError, "shield_regeneration_rate"):
                load_asset_definition(root, "example_ship", "ship")

    def test_missing_model_reference_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            definition_path = root / "assets/ships/example_ship/ship.json"
            definition_path.parent.mkdir(parents=True)
            definition_path.write_text(
                json.dumps(
                    {
                        "id": "example_ship",
                        "name": "Example Ship",
                        "asset_type": "ship",
                        "schema_version": 2,
                        "model": "content/models/missing.obj",
                        "textures": {"diffuse": "content/textures/missing.png"},
                        "materials": {"mtl": "content/materials/missing.mtl"},
                        "anchors": "content/models/example.anchors.json",
                        "modules": [{"anchor_id": "slot_01", "module_id": "example_module"}],
                        "configs": {},
                    }
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AssetLoadError, "Modell fehlt"):
                load_asset_definition(root, "example_ship", "ship")

    def test_unknown_asset_id_is_reported(self) -> None:
        with self.assertRaisesRegex(AssetLoadError, "nicht gefunden"):
            load_asset_definition(Path(__file__).resolve().parents[1], "missing_ship", "ship")


if __name__ == "__main__":
    unittest.main()
