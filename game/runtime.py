"""Panda3D startup, scene ownership, and the static player-ship presentation."""

from __future__ import annotations

import math
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import (
    AmbientLight,
    ClockObject,
    DirectionalLight,
    LineSegs,
    NodePath,
    TransparencyAttrib,
    Vec2,
    Vec3,
    Vec4,
    WindowProperties,
    loadPrcFileData,
)

from game.flight import (
    FlightConfig,
    FlightInput,
    FlightState,
    adjust_speed_input,
    emergency_stop,
    ease_joystick_to_center,
    move_virtual_joystick,
    toggle_horizon_recovery,
    toggle_travel_drive,
    update_flight,
)
from game.debug_overlay import FlightDebugOverlay
from game.follow_camera import FollowCamera
from game.obj_pipeline import ModelLoadError, find_diffuse_texture, load_obj_model, parse_obj_data
from game.ship_assembly import MountedModule, ShipAssembly, resolve_interceptor_assembly
from game.test_world import SCALE_CUBES, build_test_world
from game.user_config import load_user_config
from game.video_config import load_video_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]
PLAYER_SHIP_POSITION = Vec3(0, 0, 8)
INITIAL_CAMERA_POSITION = Vec3(26, -44, 32)
INITIAL_CAMERA_TARGET = Vec3(0, 14, 1)


class GameRuntime(ShowBase):
    """Own one reproducible presentation scene and its Panda3D window lifecycle."""

    def __init__(self, headless: bool = False, project_root: Path = PROJECT_ROOT) -> None:
        self.project_root = project_root.resolve()
        self.headless = headless
        self.user_config = load_user_config(self.project_root / "userconfig.json")
        self.video_config = load_video_config(self.project_root / "video_settings.json")
        loadPrcFileData(
            "spacegame-video-settings",
            f"sync-video {'#t' if self.video_config.vsync else '#f'}",
        )
        self.ship_assembly = resolve_interceptor_assembly(self.project_root)
        self.scene_root: NodePath | None = None
        self.player_ship: NodePath | None = None
        self.module_nodes: dict[str, NodePath] = {}
        self.model_texture_paths: dict[str, Path] = {}
        self.cube_ids: tuple[str, ...] = ()
        flight_profile = self.ship_assembly.flight_profile
        self.flight_config = FlightConfig(
            maximum_normal_speed=flight_profile.maximum_normal_speed,
            maximum_travel_speed=flight_profile.maximum_travel_speed,
            normal_acceleration=flight_profile.normal_acceleration,
            travel_acceleration=flight_profile.travel_acceleration,
            normal_deceleration=flight_profile.normal_deceleration,
            travel_deceleration=flight_profile.travel_deceleration,
            emergency_stop_seconds=flight_profile.emergency_stop_seconds,
            maximum_strafe_speed=flight_profile.maximum_strafe_speed,
            strafe_acceleration=flight_profile.strafe_acceleration,
            strafe_damping=flight_profile.strafe_damping,
        )
        self.flight_state = FlightState(
            position=Vec3(PLAYER_SHIP_POSITION),
            speed_limit=self.flight_config.maximum_normal_speed,
            horizon_recovery_enabled=self.user_config.auto_level_enabled,
        )
        self.held_flight_keys: set[str] = set()
        self._left_mouse_held = False
        self._mouse_captured = False
        self._window_focused = True
        self._virtual_joystick = Vec2(0, 0)
        self._joystick_return_active = False
        self._joystick_marker: NodePath | None = None
        self._actual_acceleration = Vec3(0, 0, 0)
        self.debug_overlay: FlightDebugOverlay | None = None
        if headless:
            super().__init__(windowType="none")
        else:
            super().__init__()
        self.disableMouse()
        if not headless:
            self._create_joystick_indicator()
            self.debug_overlay = FlightDebugOverlay(self.aspect2d)
        self.follow_camera = (
            FollowCamera(self.camera, self.camLens)
            if not headless and self.camera is not None
            else None
        )
        if not headless and self.win is not None:
            properties = WindowProperties()
            properties.setTitle("SpaceGamePrototype | Runtime Test World")
            properties.setSize(1280, 800)
            self.win.requestProperties(properties)
        self.setBackgroundColor(0.008, 0.016, 0.03, 1.0)
        try:
            self.rebuild_scene()
            self.accept("escape", self.userExit)
            self._bind_flight_input()
            if not headless:
                self.taskMgr.add(self._update_flight, "flight-and-camera-update")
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
        self.flight_state = FlightState(
            position=Vec3(PLAYER_SHIP_POSITION),
            speed_limit=self.flight_config.maximum_normal_speed,
            horizon_recovery_enabled=self.user_config.auto_level_enabled,
        )
        self.held_flight_keys.clear()
        self._left_mouse_held = False
        self._virtual_joystick = Vec2(0, 0)
        self._joystick_return_active = False
        self._actual_acceleration = Vec3(0, 0, 0)
        self._release_mouse_capture()
        self._install_lighting(self.scene_root)
        _, self.cube_ids = build_test_world(self.scene_root)

        assembly = self.ship_assembly
        self.player_ship = self.scene_root.attachNewNode(f"player-ship-{self.ship_assembly.ship_id}")
        self.player_ship.setPos(PLAYER_SHIP_POSITION)
        hull, hull_center, hull_texture = load_obj_model(
            self.loader,
            self.player_ship,
            assembly.ship_model_path,
            f"{self.ship_assembly.ship_name}-hull",
            diffuse_texture_path=assembly.ship_texture_path,
        )
        hull.setPos(-hull_center)
        self.model_texture_paths["hull"] = hull_texture

        for module in assembly.modules:
            self._mount_module(module, hull_center)
        if self.follow_camera is not None:
            self.follow_camera.reset(self.flight_state)

    def _bind_flight_input(self) -> None:
        for key in ("w", "a", "s", "d", "q", "e"):
            self.accept(key, self._set_flight_key, [key, True])
            self.accept(f"{key}-up", self._set_flight_key, [key, False])
        self.accept("mouse1", self._set_left_mouse, [True])
        self.accept("mouse1-up", self._set_left_mouse, [False])
        self.accept("wheel_up", self._adjust_speed_input, [1])
        self.accept("wheel_down", self._adjust_speed_input, [-1])
        self.accept(self.user_config.travel_toggle_key, self._toggle_travel_drive)
        self.accept(self.user_config.emergency_stop_key, self._emergency_stop)
        self.accept(self.user_config.auto_level_toggle_key, self._toggle_horizon_recovery)
        self.accept("f11", self._toggle_debug_overlay)
        self.accept("window-event", self._on_window_event)

    def _set_flight_key(self, key: str, pressed: bool) -> None:
        if pressed:
            self.held_flight_keys.add(key)
        else:
            self.held_flight_keys.discard(key)

    def _set_left_mouse(self, pressed: bool) -> None:
        self._left_mouse_held = pressed
        if pressed:
            self._joystick_return_active = False
            self._virtual_joystick = Vec2(0, 0)
            self._update_joystick_indicator()
            self._capture_mouse()
        else:
            self._joystick_return_active = True
            self._release_mouse_capture()

    def _create_joystick_indicator(self) -> None:
        indicator_root = self.aspect2d.attachNewNode("mouse-joystick-indicator")
        indicator_root.setScale(self.user_config.joystick_visual_scale)
        indicator_root.setColorScale(1, 1, 1, self.user_config.joystick_opacity)
        indicator_root.setTransparency(TransparencyAttrib.M_alpha)
        marker = LineSegs("mouse-joystick-marker")
        marker.setThickness(2.0)
        marker.setColor(0.95, 0.75, 0.36, 0.9)
        marker.moveTo(-0.018, 0, 0)
        marker.drawTo(0.018, 0, 0)
        marker.moveTo(0, 0, -0.018)
        marker.drawTo(0, 0, 0.018)
        self._joystick_marker = indicator_root.attachNewNode(marker.create())
        self._joystick_marker.setTransparency(TransparencyAttrib.M_alpha)

    def _update_joystick_indicator(self) -> None:
        if self._joystick_marker is not None:
            self._joystick_marker.setPos(self._virtual_joystick.x, 0, self._virtual_joystick.y)

    def _adjust_speed_input(self, direction: int) -> None:
        adjust_speed_input(self.flight_state, direction, self.flight_config)

    def _emergency_stop(self) -> None:
        emergency_stop(self.flight_state, self.flight_config)

    def _toggle_travel_drive(self) -> None:
        toggle_travel_drive(self.flight_state)

    def _toggle_horizon_recovery(self) -> None:
        toggle_horizon_recovery(self.flight_state)

    def _toggle_debug_overlay(self) -> None:
        if self.debug_overlay is not None:
            self.debug_overlay.toggle()
            self._update_debug_overlay(0.0)

    def _capture_mouse(self) -> None:
        if self.win is None or not self.win.isActive():
            return
        properties = WindowProperties()
        properties.setMouseMode(WindowProperties.M_confined)
        properties.setCursorHidden(True)
        self.win.requestProperties(properties)
        self._center_mouse_pointer()
        self._mouse_captured = True

    def _release_mouse_capture(self) -> None:
        if self.win is None or not self._mouse_captured:
            return
        properties = WindowProperties()
        properties.setMouseMode(WindowProperties.M_absolute)
        properties.setCursorHidden(False)
        self.win.requestProperties(properties)
        self._mouse_captured = False

    def _center_mouse_pointer(self) -> None:
        if self.win is None:
            return
        self.win.movePointer(0, self.win.getXSize() // 2, self.win.getYSize() // 2)

    def _on_window_event(self, window: NodePath) -> None:
        if window != self.win:
            return
        if not self.win.isActive():
            self._clear_flight_input()
        if self.debug_overlay is not None and self.win.getYSize() > 0:
            aspect_ratio = self.win.getXSize() / self.win.getYSize()
            self.debug_overlay.layout(aspect_ratio)

    def _clear_flight_input(self) -> None:
        self.held_flight_keys.clear()
        self._left_mouse_held = False
        self._virtual_joystick = Vec2(0, 0)
        self._joystick_return_active = False
        self._update_joystick_indicator()
        self._release_mouse_capture()
        self.flight_state.mouse_was_held = False
        self.flight_state.horizon_recovery_active = False
        self.flight_state.forward_speed = 0.0
        self.flight_state.emergency_braking_deceleration = None
        self.flight_state.strafe_velocity = Vec3(0, 0, 0)
        self.flight_state.velocity = Vec3(0, 0, 0)
        self.flight_state.displacement = Vec3(0, 0, 0)
        self._actual_acceleration = Vec3(0, 0, 0)

    def _update_flight(self, task):
        if self.win is None or not self.win.isActive():
            if self._window_focused:
                self._clear_flight_input()
            self._window_focused = False
            return task.cont
        if not self._window_focused:
            self._window_focused = True
            self._clear_flight_input()

        if self.player_ship is None:
            return task.cont
        frame_dt = max(ClockObject.getGlobalClock().getDt(), 0.0)
        dt = min(frame_dt, 0.1)
        mouse_delta_x = 0.0
        mouse_delta_y = 0.0
        if self._mouse_captured:
            center_x = self.win.getXSize() // 2
            center_y = self.win.getYSize() // 2
            pointer = self.win.getPointer(0)
            mouse_delta_x = pointer.getX() - center_x
            mouse_delta_y = pointer.getY() - center_y
            joystick_x, joystick_y = move_virtual_joystick(
                self._virtual_joystick.x,
                self._virtual_joystick.y,
                mouse_delta_x,
                mouse_delta_y,
                self.win.getYSize(),
                self.flight_config.joystick_radius_aspect2d,
            )
            self._virtual_joystick = Vec2(joystick_x, joystick_y)
            self._center_mouse_pointer()
        keys = self.held_flight_keys
        controls = FlightInput(
            up="w" in keys,
            down="s" in keys,
            left="a" in keys,
            right="d" in keys,
            roll_left="q" in keys,
            roll_right="e" in keys,
            mouse_held=self._left_mouse_held,
            joystick_x=self._virtual_joystick.x if self._left_mouse_held else 0.0,
            joystick_y=self._virtual_joystick.y if self._left_mouse_held else 0.0,
        )
        previous_velocity = Vec3(self.flight_state.velocity)
        update_flight(self.flight_state, controls, dt, self.flight_config)
        if dt > 0.0:
            self._actual_acceleration = (self.flight_state.velocity - previous_velocity) / dt
        else:
            self._actual_acceleration = Vec3(0, 0, 0)
        if self._joystick_return_active:
            self._virtual_joystick = ease_joystick_to_center(
                self._virtual_joystick,
                dt,
                self.flight_config.attitude_recovery_seconds,
            )
            if self._virtual_joystick.lengthSquared() == 0.0:
                self._joystick_return_active = False
        self._update_joystick_indicator()
        self.player_ship.setQuat(self.flight_state.orientation)
        self.player_ship.setPos(self.player_ship, self.flight_state.displacement)
        self.flight_state.position = self.player_ship.getPos()
        if self.follow_camera is not None:
            self.follow_camera.update(self.flight_state, dt)
        self._update_debug_overlay(frame_dt)
        return task.cont

    def _update_debug_overlay(self, frame_dt: float) -> None:
        if self.debug_overlay is None or not self.debug_overlay.visible:
            return
        self.debug_overlay.update(
            state=self.flight_state,
            config=self.flight_config,
            frame_dt=frame_dt,
            acceleration=self._actual_acceleration,
            held_keys=self.held_flight_keys,
            mouse_held=self._left_mouse_held,
            joystick=self._virtual_joystick,
            ship_name=self.ship_assembly.ship_name,
        )

    def _mount_module(self, module: MountedModule, hull_center: Vec3) -> None:
        if self.player_ship is None:
            raise RuntimeError("Player-Schiffwurzel wurde nicht erstellt")
        module_node, _, texture_path = load_obj_model(
            self.loader,
            self.player_ship,
            module.model_path,
            f"module-{module.anchor_id}",
            diffuse_texture_path=module.texture_path,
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

        hull_source = assembly.ship_model_path.read_text(encoding="utf-8-sig")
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

        expected_hull_texture = assembly.ship_texture_path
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
