"""Panda3D startup, scene ownership, and the static player-ship presentation."""

from __future__ import annotations

import math
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import AmbientLight, DirectionalLight, NodePath, Vec3, Vec4, WindowProperties

from game.obj_pipeline import ModelLoadError, find_diffuse_texture, load_obj_model, parse_obj_data
from game.ship_assembly import MountedModule, ShipAssembly, resolve_interceptor_assembly
from game.test_world import SCALE_CUBES, build_test_world


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLAYER_SHIP_POSITION = Vec3(0, 0, 8)
INITIAL_CAMERA_POSITION = Vec3(26, -44, 32)
INITIAL_CAMERA_TARGET = Vec3(0, 14, 1)


class GameRuntime(ShowBase):
    """Own one reproducible presentation scene and its Panda3D window lifecycle."""

    def __init__(self, headless: bool = False, project_root: Path = PROJECT_ROOT) -> None:
        self.project_root = project_root.resolve()
        self.headless = headless
        self.scene_root: NodePath | None = None
        self.player_ship: NodePath | None = None
        self.module_nodes: dict[str, NodePath] = {}
        self.model_texture_paths: dict[str, Path] = {}
        self.cube_ids: tuple[str, ...] = ()
        if headless:
            super().__init__(windowType="none")
        else:
            super().__init__()
        self.disableMouse()
        if not headless and self.win is not None:
            properties = WindowProperties()
            properties.setTitle("SpaceGamePrototype | Runtime Test World")
            properties.setSize(1280, 800)
            self.win.requestProperties(properties)
        self.setBackgroundColor(0.008, 0.016, 0.03, 1.0)
        try:
            self.rebuild_scene()
            self.accept("escape", self.userExit)
        except Exception:
            self.close_runtime()
            raise

    def rebuild_scene(self) -> None:
        """Replace all owned scene nodes with one fresh, deterministic scene."""
        if self.scene_root is not None and not self.scene_root.isEmpty():
            self.scene_root.removeNode()
        self.module_nodes.clear()
        self.model_texture_paths.clear()
        self.scene_root = self.render.attachNewNode("runtime-scene")
        self._install_lighting(self.scene_root)
        _, self.cube_ids = build_test_world(self.scene_root)

        assembly = resolve_interceptor_assembly(self.project_root)
        self.player_ship = self.scene_root.attachNewNode("player-ship-interceptor-mk1")
        self.player_ship.setPos(PLAYER_SHIP_POSITION)
        hull, hull_center, hull_texture = load_obj_model(
            self.loader,
            self.player_ship,
            assembly.ship_model_path,
            "Interceptor-Mk1-hull",
        )
        hull.setPos(-hull_center)
        self.model_texture_paths["hull"] = hull_texture

        for module in assembly.modules:
            self._mount_module(module, hull_center)
        self._position_initial_view()

    def _mount_module(self, module: MountedModule, hull_center: Vec3) -> None:
        if self.player_ship is None:
            raise RuntimeError("Player-Schiffwurzel wurde nicht erstellt")
        module_node, _, texture_path = load_obj_model(
            self.loader,
            self.player_ship,
            module.model_path,
            f"module-{module.anchor_id}",
        )
        local_position = Vec3(*module.pose.position) - hull_center
        module_node.setPos(local_position)
        module_node.lookAt(
            local_position + Vec3(*module.pose.forward),
            Vec3(*module.pose.up),
        )
        rotation = module_node.getQuat(self.player_ship)
        module_node.setPos(local_position - rotation.xform(Vec3(*module.pivot)))
        self.module_nodes[module.anchor_id] = module_node
        self.model_texture_paths[module.anchor_id] = texture_path

    def _install_lighting(self, root: NodePath) -> None:
        ambient = AmbientLight("test-world-ambient")
        ambient.setColor(Vec4(0.42, 0.48, 0.56, 1.0))
        root.setLight(root.attachNewNode(ambient))

        key = DirectionalLight("test-world-key")
        key.setColor(Vec4(0.9, 0.86, 0.76, 1.0))
        key.setSpecularColor(Vec4(0.55, 0.58, 0.62, 1.0))
        key_path = root.attachNewNode(key)
        key_path.setHpr(25, -48, 0)
        root.setLight(key_path)

    def _position_initial_view(self) -> None:
        if self.camera is None:
            return
        self.camera.setPos(INITIAL_CAMERA_POSITION)
        self.camera.lookAt(INITIAL_CAMERA_TARGET, Vec3(0, 0, 1))

    def validate_scene(self) -> tuple[int, int]:
        """Check resources, loadout transforms, and clean deterministic reconstruction."""
        first_root = self.scene_root
        self._assert_scene()
        first_ids = tuple(self.module_nodes)
        first_positions = tuple(tuple(self.module_nodes[key].getPos(self.player_ship)) for key in first_ids)
        self.rebuild_scene()
        if first_root is None or not first_root.isEmpty():
            raise AssertionError("Alter Szenenbaum blieb nach Wiederaufbau erhalten")
        self._assert_scene()
        second_ids = tuple(self.module_nodes)
        second_positions = tuple(tuple(self.module_nodes[key].getPos(self.player_ship)) for key in second_ids)
        if first_ids != second_ids or first_positions != second_positions:
            raise AssertionError("Wiederholter Szenenaufbau ist nicht deterministisch")
        scene_roots = self.render.findAllMatches("**/runtime-scene")
        if scene_roots.getNumPaths() != 1:
            raise AssertionError(f"Erwartet genau eine Szenenwurzel, gefunden: {scene_roots.getNumPaths()}")
        return len(self.module_nodes), len(self.model_texture_paths)

    def _assert_scene(self) -> None:
        assembly: ShipAssembly = resolve_interceptor_assembly(self.project_root)
        expected_ids = tuple(module.anchor_id for module in assembly.modules)
        if len(self.module_nodes) != 5 or tuple(self.module_nodes) != expected_ids:
            raise AssertionError(f"Falsche Modul-IDs: {tuple(self.module_nodes)}")
        if len(set(self.module_nodes)) != 5:
            raise AssertionError("Anchor-IDs sind nicht eindeutig")
        if tuple(spec[0] for spec in SCALE_CUBES) != self.cube_ids:
            raise AssertionError("Skalenwürfel-IDs stimmen nicht mit den festen Testdaten überein")
        if len(self.model_texture_paths) != 6:
            raise AssertionError(f"Erwartet sechs Hull-/Modultexturen, gefunden: {len(self.model_texture_paths)}")
        for texture_path in self.model_texture_paths.values():
            if not texture_path.is_file():
                raise AssertionError(f"Texturdatei fehlt: {texture_path}")

        hull_path = self.project_root / "models/ships/Interceptor-Mk1/Interceptor-Mk1.obj"
        hull_source = hull_path.read_text(encoding="utf-8-sig")
        hull_center = _model_center(parse_obj_data(hull_source)[0])
        for descriptor in assembly.modules:
            node = self.module_nodes[descriptor.anchor_id]
            expected_position = Vec3(*descriptor.pose.position) - hull_center
            orientation = node.getQuat(self.player_ship)
            actual_anchor = node.getPos(self.player_ship) + orientation.xform(Vec3(*descriptor.pivot))
            if (actual_anchor - expected_position).length() > 0.01:
                raise AssertionError(f"Position von Anchor {descriptor.anchor_id} weicht ab")
            actual_forward = orientation.xform(Vec3(*descriptor.module_forward))
            actual_up = orientation.xform(Vec3(*descriptor.module_up))
            if _angle_degrees(actual_forward, Vec3(*descriptor.pose.forward)) > 1.0:
                raise AssertionError(f"Forward-Ausrichtung von Anchor {descriptor.anchor_id} weicht ab")
            if _angle_degrees(actual_up, Vec3(*descriptor.pose.up)) > 1.0:
                raise AssertionError(f"Up-Ausrichtung von Anchor {descriptor.anchor_id} weicht ab")
            expected_texture = find_diffuse_texture(
                descriptor.model_path,
                descriptor.model_path.read_text(encoding="utf-8-sig"),
            )
            if self.model_texture_paths[descriptor.anchor_id] != expected_texture:
                raise AssertionError(f"Falsche Textur für Anchor {descriptor.anchor_id}")

        expected_hull_texture = find_diffuse_texture(hull_path, hull_source)
        if self.model_texture_paths["hull"] != expected_hull_texture:
            raise AssertionError("Falsche Hull-Textur")

    def close_runtime(self) -> None:
        """Remove the owned scene before releasing Panda3D resources."""
        if self.scene_root is not None and not self.scene_root.isEmpty():
            self.scene_root.removeNode()
        self.scene_root = None
        self.destroy()


def _model_center(vertices: list[Vec3]) -> Vec3:
    minimum = Vec3(*(min(vertex[index] for vertex in vertices) for index in range(3)))
    maximum = Vec3(*(max(vertex[index] for vertex in vertices) for index in range(3)))
    return (minimum + maximum) * 0.5


def _angle_degrees(first: Vec3, second: Vec3) -> float:
    first = Vec3(first)
    second = Vec3(second)
    first.normalize()
    second.normalize()
    return math.degrees(math.acos(max(-1.0, min(1.0, first.dot(second)))))
