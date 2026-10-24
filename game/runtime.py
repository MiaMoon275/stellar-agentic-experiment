"""Panda3D startup, scene ownership, and the static player-ship presentation."""

from __future__ import annotations

import math
import random
import time
from datetime import datetime, timezone

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from direct.particles.ParticleEffect import ParticleEffect
from direct.particles.Particles import Particles
from direct.showbase.ShowBase import ShowBase
from panda3d.core import (
    AmbientLight,
    AudioSound,
    ClockObject,
    CullFaceAttrib,
    DirectionalLight,
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    LODNode,
    NodePath,
    Point2,
    TransparencyAttrib,
    Texture,
    Vec2,
    Vec3,
    Vec4,
    WindowProperties,
    loadPrcFileData,
)
from panda3d.physics import BaseParticleEmitter, SphereVolumeEmitter

from game.flight import (
    FlightConfig,
    FlightInput,
    FlightState,
    adjust_speed_input,
    emergency_stop,
    toggle_horizon_recovery,
    toggle_travel_drive,
    update_flight,
)
from game.debug_overlay import FlightDebugOverlay
from game.hud import StatusHud
from game.targeting_ui import TargetingDisplay
from game.follow_camera import FollowCamera
from game.damage import DamageResult, DamageSystem
from game.engine_effects import engine_effect_output, engine_plume_mesh
from game.asset_loader import (
    MapDefinition,
    highway_ship_access_allowed,
    load_object_definition,
    load_highway_gate_definition,
    load_map_definition,
)
from game.highway_geometry import RouteGate, build_route, transform_local_point
from game.highway_traversal import (
    HighwayGate,
    HighwayRoute,
    HighwayTraversalController,
    project_route,
)
from game.geometry import Triangle, TriangleMesh, ray_aabb_distance, ray_sphere_distance
from game.interaction import (
    camera_world_ray,
    mouse_moved_beyond_click_threshold,
    select_from_ray,
    viewport_screen_point,
)
from game.obj_pipeline import (
    ModelLoadError,
    clear_texture_cache,
    load_low_detail_model,
    load_obj_model,
    load_obj_data,
    resolve_obj_diffuse_texture,
)
from game.ship_assembly import MountedModule, ShipAssembly, resolve_interceptor_assembly
from game.target_system import TargetManager, TargetObject
from game.map_presentation import (
    build_route_visualization,
    create_equirectangular_skybox,
    create_nebula_noise_texture,
    create_nebula_volume_node,
    create_nebula_volume_shader,
)
from game.targeting import (
    MountInterceptInput,
    ShooterLaunchState,
    TargetMotionSnapshot,
    calculate_mount_intercept,
    calculate_shared_lead,
)
from game.user_config import load_user_config
from game.video_config import load_video_config
from game.vfx import VisualEffectManager
from game.shooting_vfx import ShootingRenderer, Shot
from game.world_object_state import (
    InMemoryWorldObjectStateStore,
    WorldObjectState,
    apply_world_object_damage,
    create_world_object_state,
    process_due_respawn,
    register_object_damage_state,
)
from game.weapons import (
    ProjectileTarget,
    ProjectileHit,
    ProjectileVisualConfig,
    WeaponConfig,
    WeaponMount,
    WeaponSystem,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
START_MAP_ID = "sol"
PLAYER_SHIP_POSITION = Vec3(0, 0, 8)
INITIAL_CAMERA_POSITION = Vec3(26, -44, 32)
INITIAL_CAMERA_TARGET = Vec3(0, 14, 1)
ENGINE_PARTICLE_POOL_CAPACITY = 512


@dataclass(frozen=True)
class EngineParticleLayer:
    particles: Particles
    renderer: Any
    emitter: Any


@dataclass
class EngineEffectNodes:
    anchor_id: str
    config: Mapping[str, Any]
    effect: ParticleEffect
    layers: Mapping[str, EngineParticleLayer]
    plume_layers: Mapping[str, NodePath]
    throttle_fraction: float = 0.0


@dataclass
class VfxDemoProjectile:
    shot: Shot
    origin: Vec3
    direction: Vec3
    speed: float


class GameRuntime(ShowBase):
    """Own one reproducible presentation scene and its Panda3D window lifecycle."""

    def __init__(self, headless: bool = False, project_root: Path = PROJECT_ROOT) -> None:
        startup_started = time.perf_counter()

        def report_startup_phase(name: str, elapsed: float) -> None:
            print(f"[Startup] {name}: {elapsed:.3f} s")

        self.project_root = project_root.resolve()
        self.headless = headless
        phase_started = time.perf_counter()
        self.map_definition: MapDefinition = load_map_definition(
            self.project_root,
            START_MAP_ID,
            phase_callback=report_startup_phase,
        )
        report_startup_phase("map_definition_total", time.perf_counter() - phase_started)
        print(
            "[Startup] generated_field_objects: "
            f"{sum(item.field_id is not None for item in self.map_definition.objects)}"
        )
        if any((self.map_definition.stargates, self.map_definition.stations)):
            raise RuntimeError(
                f"Map '{self.map_definition.id}' enthält noch nicht unterstützte Inhalte"
            )
        phase_started = time.perf_counter()
        self.user_config = load_user_config(self.project_root / "userconfig.json")
        self.video_config = load_video_config(self.project_root / "video_settings.json")
        report_startup_phase("configuration", time.perf_counter() - phase_started)
        fullscreen = self.user_config.window_mode == "fullscreen"
        undecorated = self.user_config.window_mode == "borderless"
        loadPrcFileData(
            "spacegame-startup-settings",
            "\n".join((
                f"sync-video {'#t' if self.video_config.vsync else '#f'}",
                f"win-size {self.user_config.resolution_width} {self.user_config.resolution_height}",
                f"fullscreen {'#t' if fullscreen else '#f'}",
                f"undecorated {'#t' if undecorated else '#f'}",
            )),
        )
        loadPrcFileData("spacegame-audio", "audio-library-name p3openal_audio")
        phase_started = time.perf_counter()
        self.ship_assembly = resolve_interceptor_assembly(self.project_root)
        report_startup_phase("ship_assembly", time.perf_counter() - phase_started)
        self._weapon_mount_active = {
            module.anchor_id: True
            for module in self.ship_assembly.modules
            if module.weapon_config is not None
        }
        self.scene_root: NodePath | None = None
        self.skybox: NodePath | None = None
        self.player_ship: NodePath | None = None
        self.module_nodes: dict[str, NodePath] = {}
        self.object_nodes: dict[str, NodePath] = {}
        self.nebula_fields: tuple[Any, ...] = ()
        self.nebula_nodes: dict[str, NodePath] = {}
        self._nebula_camera_inside: dict[str, bool] = {}
        self._nebula_last_camera_position: tuple[float, float, float] | None = None
        self._nebula_noise_texture: Texture | None = None
        self.asteroid_nodes = self.object_nodes
        self.object_definitions: dict[str, Any] = {}
        self.object_states: dict[str, WorldObjectState] = {}
        self.world_object_state_store = InMemoryWorldObjectStateStore()
        self._utc_now = lambda: datetime.now(timezone.utc)
        self._choose_respawn_delay = random.uniform
        self.highway_gate_nodes: dict[str, NodePath] = {}
        self._highway_gate_definitions: dict[str, Any] = {}
        self.highway_route_nodes: dict[str, NodePath] = {}
        self.highway_routes: tuple[HighwayRoute, ...] = ()
        self.highway_traversal = HighwayTraversalController()
        self.model_texture_paths: dict[str, Path] = {}
        self.field_lod_nodes: dict[str, LODNode] = {}
        self.cube_ids: tuple[str, ...] = ()
        self.test_world_root: NodePath | None = None
        self.ship_collision_radius = 0.0
        self.collision_obstacles: tuple[tuple[str, Vec3, float], ...] = ()
        self.world_bounds: None = None
        self.target_manager = TargetManager()
        self.damage_system = DamageSystem()
        self.weapon_system = WeaponSystem()
        self.projectile_visuals: dict[int, Shot] = {}
        self.shooting_vfx: ShootingRenderer | None = None
        self.engine_effects: dict[str, EngineEffectNodes] = {}
        self.module_sounds: dict[str, AudioSound] = {}
        self.vfx: VisualEffectManager | None = None
        self._vfx_demo_projectiles: list[VfxDemoProjectile] = []
        self.targeting_display: TargetingDisplay | None = None
        self.self_ship_triangles: tuple[Triangle, ...] = ()
        self.self_ship_bounds: tuple[Vec3, Vec3] | None = None
        self.self_ship_mesh: TriangleMesh | None = None
        self.player_destroyed = False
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
        self._left_mouse_dragged = False
        self._left_press_pixels: tuple[float, float] | None = None
        self._hud_pointer_left_captured = False
        self._hud_pointer_fire_captured = False
        self._fire_held = False
        self._window_focused = True
        self._actual_acceleration = Vec3(0, 0, 0)
        self.debug_overlay: FlightDebugOverlay | None = None
        self.hud: StatusHud | None = None
        phase_started = time.perf_counter()
        if headless:
            super().__init__(windowType="none")
        else:
            super().__init__()
        report_startup_phase("panda3d_and_hud_initialization", time.perf_counter() - phase_started)
        self.enableParticles()
        self.disableMouse()
        if not headless:
            self.debug_overlay = FlightDebugOverlay(self.aspect2d)
            self._initialize_hud()
        self.follow_camera = (
            FollowCamera(self.camera, self.camLens)
            if not headless and self.camera is not None
            else None
        )
        if not headless and self.win is not None:
            properties = WindowProperties()
            properties.setTitle(f"SpaceGamePrototype | {self.map_definition.name}")
            properties.setMouseMode(WindowProperties.M_absolute)
            properties.setCursorHidden(True)
            self.win.requestProperties(properties)
        self.setBackgroundColor(0.008, 0.016, 0.03, 1.0)
        try:
            phase_started = time.perf_counter()
            self.rebuild_scene()
            report_startup_phase("scene_construction", time.perf_counter() - phase_started)
            report_startup_phase("total_before_run", time.perf_counter() - startup_started)
            self.accept("escape", self.userExit)
            self._bind_flight_input()
            if not headless:
                self.taskMgr.add(self._update_flight, "flight-and-camera-update")
        except Exception:
            self.close_runtime()
            raise

    def _initialize_hud(self) -> None:
        try:
            viewport_height = self.win.getYSize() if self.win is not None else self.user_config.resolution_height
            self.hud = StatusHud(
                self.aspect2d,
                self.loader,
                self.project_root,
                ui_scale=self.user_config.ui_scale,
                text_scale=self.user_config.text_scale,
                viewport_height=viewport_height,
                panel_opacity=self.user_config.panel_opacity,
            )
            self.targeting_display = TargetingDisplay(
                self.aspect2d,
                self.loader,
                self.render,
                self.project_root,
                self.win.getXSize() if self.win is not None else self.user_config.resolution_width,
                viewport_height,
                self.win.getXSize() / viewport_height if self.win is not None and viewport_height else 1.0,
            )
            if self.win is not None and self.win.getYSize() > 0:
                self.hud.layout(
                    self.win.getXSize() / self.win.getYSize(),
                    self.win.getYSize(),
                )
        except Exception:
            self.close_runtime()
            raise

    def rebuild_scene(self) -> None:
        """Replace all owned scene nodes with one fresh, deterministic scene."""
        self._clear_nebula_volumes()
        self._clear_vfx_showcase()
        self._clear_runtime_effects()
        if self.scene_root is not None and not self.scene_root.isEmpty():
            self.scene_root.removeNode()
        self.module_nodes.clear()
        self.object_nodes.clear()
        self.nebula_fields = ()
        self._nebula_camera_inside.clear()
        self._nebula_last_camera_position = None
        self.object_definitions.clear()
        self.highway_gate_nodes.clear()
        self._highway_gate_definitions.clear()
        self.highway_route_nodes.clear()
        self.highway_routes = ()
        self.highway_traversal = HighwayTraversalController()
        self.model_texture_paths.clear()
        self.field_lod_nodes.clear()
        self.scene_root = self.render.attachNewNode("runtime-scene")
        self.vfx = VisualEffectManager(self.scene_root)
        self.shooting_vfx = ShootingRenderer(
            self.scene_root, self.vfx.texture, self.project_root,
            bool(self.win and self.win.getFbProperties().getSrgbColor()),
        )
        self.test_world_root = None
        self.cube_ids = ()
        self.flight_state = FlightState(
            position=Vec3(PLAYER_SHIP_POSITION),
            speed_limit=self.flight_config.maximum_normal_speed,
            horizon_recovery_enabled=self.user_config.auto_level_enabled,
        )
        self.held_flight_keys.clear()
        self._left_mouse_held = False
        self._left_mouse_dragged = False
        self._left_press_pixels = None
        self._actual_acceleration = Vec3(0, 0, 0)
        self._install_lighting(self.scene_root)
        self.skybox = create_equirectangular_skybox(
            self.loader, self.scene_root, self.map_definition.skybox_path
        )
        self.target_manager = TargetManager()
        self.damage_system = DamageSystem()
        self.weapon_system = WeaponSystem()
        self.projectile_visuals.clear()
        self.player_destroyed = False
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
        self.ship_collision_radius = _node_bounds_radius(self.player_ship)
        self._build_self_collision_mesh(assembly, hull_center)
        player_target = TargetObject(
            id="player_ship_01",
            name=assembly.ship_name,
            category="player_ship",
            position=tuple(self.flight_state.position),
            collision_radius=self.ship_collision_radius,
            asset_id=assembly.ship_id,
            scene_node=self.player_ship,
            faction="player",
            targetable=False,
        )
        self.target_manager.register(player_target)
        self.damage_system.register(
            "player_ship_01",
            assembly.damage_profile.maximum_shield,
            assembly.damage_profile.maximum_hull,
            maximum_energy_units=assembly.capacity_profile.maximum_energy_units,
            energy_regeneration_rate=assembly.recovery_profile.energy_regeneration_rate,
            shield_regeneration_rate=assembly.recovery_profile.shield_regeneration_rate,
        )
        player_target.damage_state = self.damage_system.get("player_ship_01")
        self._build_map_objects()
        self._build_map_highways()
        self.nebula_fields = tuple(
            field for field in self.map_definition.field_definitions
            if field.nebula is not None and field.nebula.density > 0
        )
        if self.follow_camera is not None:
            self.follow_camera.reset(self.flight_state)
        self._sync_skybox_to_camera()
        if self.nebula_fields and self.user_config.nebula_enabled and not self.headless:
            self._setup_nebula_volumes()
        self._sync_nebula_volumes()

    def _build_map_objects(self) -> None:
        if self.scene_root is None:
            raise RuntimeError("Szenenwurzel fehlt für Map-Objekte")
        generated_signatures = {
            instance.instance_id: instance.generation_signature
            for instance in self.map_definition.objects
            if instance.field_id is not None
        }
        if any(signature is None for signature in generated_signatures.values()):
            raise RuntimeError("Generierte Field-Instanz besitzt keine Signatur")
        self.world_object_state_store.validate_generated_slots(
            self.map_definition.id,
            {key: value for key, value in generated_signatures.items() if value is not None},
        )
        definitions = {}
        for instance in self.map_definition.objects:
            definition = definitions.get(instance.asset_id)
            if definition is None:
                definition = load_object_definition(self.project_root, instance.asset_id)
                definitions[instance.asset_id] = definition
            self.object_definitions[instance.asset_id] = definition
            diffuse_texture = definition.textures.get("diffuse")
            if diffuse_texture is None:
                raise ModelLoadError(
                    f"Objekt-Asset '{definition.id}' besitzt keine diffuse Textur"
                )
            state = self.world_object_state_store.read(
                self.map_definition.id, instance.instance_id
            )
            if state is None:
                state = create_world_object_state(
                    self.map_definition.id,
                    instance.instance_id,
                    definition.configs.get("damage"),
                )
                self.world_object_state_store.write(state)
            self.object_states[instance.instance_id] = state
            if state.active:
                self._present_map_object(instance, definition, state)

    def _present_map_object(self, instance: Any, definition: Any, state: WorldObjectState) -> None:
        if self.scene_root is None or not state.active:
            return
        diffuse_texture = definition.textures["diffuse"]
        object_node = self.scene_root.attachNewNode(f"object-{instance.instance_id}")
        object_node.setPos(Vec3(*instance.position))
        object_node.setHpr(Vec3(*instance.rotation_degrees))
        scale = definition.configs["scale"] * instance.scale_multiplier
        object_node.setScale(scale)
        if instance.field_id is not None:
            lod_node = LODNode(f"field-lod-{instance.instance_id}")
            lod_node.setCenter(Vec3(0, 0, 0))
            lod_distance = self.video_config.field_visibility_distance * 0.35
            lod_path = object_node.attachNewNode(lod_node)
            if self.video_config.field_lod_enabled:
                lod_node.addSwitch(lod_distance, 0.0)
                lod_node.addSwitch(
                    self.video_config.field_visibility_distance, lod_distance
                )
            else:
                lod_node.addSwitch(self.video_config.field_visibility_distance, 0.0)
            model_parent = lod_path
            self.field_lod_nodes[instance.instance_id] = lod_node
        else:
            model_parent = object_node
        model, center, texture_path = load_obj_model(
            self.loader,
            model_parent,
            definition.model_path,
            f"{definition.name}-model",
            diffuse_texture_path=diffuse_texture,
        )
        model.setPos(-center)
        if instance.field_id is not None and self.video_config.field_lod_enabled:
            load_low_detail_model(
                model_parent,
                definition.model_path,
                f"{definition.name}-low-detail",
                center,
                model.getTexture(),
            )
        if texture_path != diffuse_texture:
            raise ModelLoadError(
                f"Falsche Objekt-Textur für Instanz '{instance.instance_id}': "
                f"{texture_path} statt {diffuse_texture}"
            )
        self.object_nodes[instance.instance_id] = object_node
        if (
            definition.configs.get("damage") is not None
            and self.damage_system.get(instance.instance_id) is None
        ):
            register_object_damage_state(
                self.damage_system, state, instance.instance_id
            )
        target = TargetObject(
            id=instance.instance_id,
            asset_id=definition.id,
            name=definition.name,
            category=definition.category,
            position=instance.position,
            collision_radius=definition.configs["collision_radius"] * scale,
            scene_node=object_node,
            targetable=definition.targetable,
        )
        instance_ids = tuple(item.instance_id for item in self.map_definition.objects)
        current_index = instance_ids.index(instance.instance_id)
        next_id = next(
            (
                instance_id for instance_id in instance_ids[current_index + 1:]
                if self.target_manager.get(instance_id) is not None
            ),
            None,
        )
        if next_id is None:
            next_id = next(
                (
                    registered.id for registered in self.target_manager.objects()
                    if registered.id != "player_ship_01"
                    and registered.id not in instance_ids
                ),
                None,
            )
        self.target_manager.register(target, before_id=next_id)
        ordered_nodes = {
            item.instance_id: self.object_nodes[item.instance_id]
            for item in self.map_definition.objects
            if item.instance_id in self.object_nodes
        }
        self.object_nodes.clear()
        self.object_nodes.update(ordered_nodes)
        target.damage_state = self.damage_system.get(instance.instance_id)

    def _build_map_highways(self) -> None:
        if self.scene_root is None:
            raise RuntimeError("Szenenwurzel fehlt für Highways")
        definitions = {}
        routes = []
        for highway in self.map_definition.highway_instances:
            definition = definitions.get(highway.gate_asset_id)
            if definition is None:
                definition = load_highway_gate_definition(self.project_root, highway.gate_asset_id)
                definitions[highway.gate_asset_id] = definition
            for gate in highway.gates:
                self._highway_gate_definitions[gate.instance_id] = definition
                self._register_highway_gate(gate, definition)
            route_gates = tuple(
                RouteGate(
                    transform_local_point(definition.passage_center, gate.position, gate.rotation_degrees),
                    gate.rotation_degrees,
                )
                for gate in highway.gates
            )
            samples = build_route(
                route_gates,
                gate_straight_length=highway.gate_straight_length,
                curve_strength=highway.curve_strength,
                additional_arcs=highway.additional_arcs,
            )
            route_gate_states = tuple(
                HighwayGate(
                    gate.instance_id,
                    project_route(samples, Vec3(*transform_local_point(
                        definition.passage_center, gate.position, gate.rotation_degrees
                    ))).distance,
                    definition.configs["damage"]["maximum_hull"],
                )
                for gate in highway.gates
            )
            routes.append(HighwayRoute(
                highway.instance_id,
                samples,
                route_gate_states,
                definition.capture_radius,
                highway.max_speed,
                highway.acceleration,
                highway_ship_access_allowed(
                    self.project_root, definition.access, self.ship_assembly.ship_id
                ),
            ))
            route_node = build_route_visualization(
                self.scene_root, samples
            )
            self.highway_route_nodes[highway.instance_id] = route_node
            if self.user_config.highway_path_lines_enabled:
                route_node.show()
            else:
                route_node.hide()
        self.highway_routes = tuple(routes)

    def activate_highway_gate(self, gate_instance_id: str) -> bool:
        """Explicitly recreate a destroyed, non-persistent map gate at full health."""
        if (
            not isinstance(gate_instance_id, str)
            or self.scene_root is None
            or self.scene_root.isEmpty()
            or self.target_manager.get(gate_instance_id) is not None
        ):
            return False
        definition = self._highway_gate_definitions.get(gate_instance_id)
        if definition is None or definition.persistent:
            return False
        gate_instance = next(
            (
                gate
                for highway in self.map_definition.highway_instances
                for gate in highway.gates
                if gate.instance_id == gate_instance_id
            ),
            None,
        )
        if gate_instance is None:
            return False
        ordered_gate_ids = tuple(
            gate.instance_id
            for highway in self.map_definition.highway_instances
            for gate in highway.gates
        )
        gate_index = ordered_gate_ids.index(gate_instance_id)
        before_id = next(
            (
                candidate_id
                for candidate_id in ordered_gate_ids[gate_index + 1:]
                if self.target_manager.get(candidate_id) is not None
            ),
            None,
        )
        self._register_highway_gate(gate_instance, definition, before_id=before_id)
        return True

    def _register_highway_gate(
        self, gate: Any, definition: Any, before_id: str | None = None
    ) -> None:
        if self.scene_root is None:
            raise RuntimeError("Szenenwurzel fehlt für Highway-Gates")
        passage_center = transform_local_point(
            definition.passage_center, gate.position, gate.rotation_degrees
        )
        gate_node = self.scene_root.attachNewNode(f"highway-gate-{gate.instance_id}")
        gate_node.setPos(*gate.position)
        gate_node.setHpr(*gate.rotation_degrees)
        load_obj_model(
            self.loader, gate_node, definition.model_path,
            f"{definition.name}-model",
            diffuse_texture_path=definition.textures.get("diffuse"),
        )
        if before_id is None or before_id not in self.highway_gate_nodes:
            self.highway_gate_nodes[gate.instance_id] = gate_node
        else:
            ordered_nodes: dict[str, NodePath] = {}
            for instance_id, existing_node in self.highway_gate_nodes.items():
                if instance_id == before_id:
                    ordered_nodes[gate.instance_id] = gate_node
                ordered_nodes[instance_id] = existing_node
            self.highway_gate_nodes.clear()
            self.highway_gate_nodes.update(ordered_nodes)
        target = TargetObject(
            id=gate.instance_id, name=definition.name, category="highway_gate",
            position=passage_center, collision_radius=definition.passage_radius,
            asset_id=definition.id, scene_node=gate_node,
        )
        self.target_manager.register(target, before_id=before_id)
        damage = definition.configs["damage"]
        recovery = definition.configs["recovery"]
        self.damage_system.register(
            gate.instance_id, damage["maximum_shield"], damage["maximum_hull"],
            shield_regeneration_rate=recovery["shield_regeneration_rate"],
            hull_regeneration_rate=recovery["hull_regeneration_rate"],
            persistent=definition.persistent,
        )
        target.damage_state = self.damage_system.get(gate.instance_id)

    def _sync_skybox_to_camera(self) -> None:
        if self.skybox is not None and self.camera is not None:
            self.skybox.setPos(self.camera.getPos(self.render))

    def _setup_nebula_volumes(self) -> None:
        if self.scene_root is None or self.win is None or self.camera is None:
            raise RuntimeError("Raymarching des Nebels benötigt eine aktive 3D-Szene")
        self._nebula_noise_texture = create_nebula_noise_texture()
        shader = create_nebula_volume_shader()
        for field in self.nebula_fields:
            self.nebula_nodes[field.id] = create_nebula_volume_node(
                self.scene_root, field, self._nebula_noise_texture, shader
            )

    def _sync_nebula_volumes(self) -> None:
        if not self.nebula_nodes or self.camera is None:
            return
        camera_position = self.camera.getPos(self.render)
        camera_position_key = tuple(camera_position)
        if camera_position_key != self._nebula_last_camera_position:
            for node in self.nebula_nodes.values():
                node.setShaderInput("cameraOrigin", camera_position)
            self._nebula_last_camera_position = camera_position_key
        for field in self.nebula_fields:
            node = self.nebula_nodes.get(field.id)
            if node is None:
                continue
            camera_local = node.getRelativePoint(self.render, camera_position)
            camera_inside = camera_local.lengthSquared() < 1.0
            if self._nebula_camera_inside.get(field.id) != camera_inside:
                node.setDepthTest(not camera_inside)
                node.setAttrib(CullFaceAttrib.make(
                    CullFaceAttrib.MCullCounterClockwise
                    if camera_inside
                    else CullFaceAttrib.MCullClockwise
                ))
                self._nebula_camera_inside[field.id] = camera_inside

    def _clear_nebula_volumes(self) -> None:
        for node in self.nebula_nodes.values():
            if not node.isEmpty():
                node.removeNode()
        self.nebula_nodes.clear()
        self._nebula_camera_inside.clear()
        self._nebula_last_camera_position = None
        self._nebula_noise_texture = None
        self._nebula_noise_texture = None

    def _bind_flight_input(self) -> None:
        for key in ("w", "a", "s", "d", "q", "e"):
            self.accept(key, self._set_flight_key, [key, True])
            self.accept(f"{key}-up", self._set_flight_key, [key, False])
        self.accept("mouse1", self._set_left_mouse, [True])
        self.accept("mouse1-up", self._set_left_mouse, [False])
        self.accept("mouse3", self._set_fire_held, [True])
        self.accept("mouse3-up", self._set_fire_held, [False])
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
        if pressed:
            if not self._window_focused:
                return
            self._hud_pointer_left_captured = self._hud_owns_pointer()
            if self._hud_pointer_left_captured:
                return
            self._left_mouse_held = True
            self._left_mouse_dragged = False
            self._left_press_pixels = self._current_pointer_pixels()
        else:
            if self._hud_pointer_left_captured:
                self._hud_pointer_left_captured = False
                return
            if not self._left_mouse_held:
                return
            end_pixels = self._current_pointer_pixels()
            dragged = self._left_mouse_dragged or (
                self._left_press_pixels is None
                or end_pixels is None
                or mouse_moved_beyond_click_threshold(self._left_press_pixels, end_pixels)
            )
            self._left_mouse_held = False
            self._left_mouse_dragged = False
            if not dragged and end_pixels is not None and self._window_focused:
                screen_point = viewport_screen_point(
                    end_pixels[0], end_pixels[1], self.win.getXSize(), self.win.getYSize()
                )
                if screen_point is not None:
                    self._select_target_at(screen_point)
            self._left_press_pixels = None

    def _set_fire_held(self, pressed: bool) -> None:
        if pressed:
            self._hud_pointer_fire_captured = self._hud_owns_pointer()
        if self._hud_pointer_fire_captured:
            if not pressed:
                self._hud_pointer_fire_captured = False
            self._fire_held = False
            return
        self._fire_held = pressed and self._window_focused

    def _hud_owns_pointer(self) -> bool:
        if self.hud is None:
            return False
        point = self._current_screen_point()
        return point is not None and self.hud.pointer_over_weapon_panel((point.x, point.y))

    def _set_weapon_mount_active(self, mount_id: str, active: bool) -> None:
        if mount_id in self._weapon_mount_active:
            self._weapon_mount_active[mount_id] = bool(active)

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

    def _on_window_event(self, window: NodePath) -> None:
        if window != self.win:
            return
        if not self.win.isActive():
            self._clear_flight_input()
        if self.win.getYSize() > 0:
            aspect_ratio = self.win.getXSize() / self.win.getYSize()
            if self.debug_overlay is not None:
                self.debug_overlay.layout(aspect_ratio)
            if self.hud is not None:
                self.hud.layout(aspect_ratio, self.win.getYSize())
            if self.targeting_display is not None:
                self.targeting_display.layout(aspect_ratio, self.win.getXSize(), self.win.getYSize())

    def _clear_flight_input(self) -> None:
        self.held_flight_keys.clear()
        self._left_mouse_held = False
        self._left_mouse_dragged = False
        self._left_press_pixels = None
        self._hud_pointer_left_captured = False
        self._hud_pointer_fire_captured = False
        self._fire_held = False
        self.flight_state.mouse_was_held = False
        self.flight_state.horizon_recovery_active = False
        self.flight_state.forward_speed = 0.0
        self.flight_state.emergency_braking_deceleration = None
        self.flight_state.strafe_velocity = Vec3(0, 0, 0)
        self.flight_state.velocity = Vec3(0, 0, 0)
        self.flight_state.displacement = Vec3(0, 0, 0)
        self._actual_acceleration = Vec3(0, 0, 0)

    def _update_flight(self, task):
        if hasattr(self, "_vfx_demo_templates"):
            return task.cont
        if self.win is None or not self.win.isActive():
            if self._window_focused:
                self._clear_flight_input()
            self._window_focused = False
            return task.cont
        if not self._window_focused:
            self._window_focused = True
            self._clear_flight_input()

        if self.player_ship is None or self.player_destroyed:
            return task.cont
        frame_dt = max(ClockObject.getGlobalClock().getDt(), 0.0)
        dt = min(frame_dt, 0.1)
        self._advance_damage(dt)
        screen_point = self._current_screen_point()
        pointer_pixels = self._current_pointer_pixels()
        if (
            self._left_mouse_held
            and self._left_press_pixels is not None
            and pointer_pixels is not None
            and mouse_moved_beyond_click_threshold(self._left_press_pixels, pointer_pixels)
        ):
            self._left_mouse_dragged = True
        keys = self.held_flight_keys
        mouse_aim_x = screen_point.x if self._left_mouse_dragged and screen_point is not None else 0.0
        mouse_aim_y = screen_point.y if self._left_mouse_dragged and screen_point is not None else 0.0
        controls = FlightInput(
            up="w" in keys,
            down="s" in keys,
            left="a" in keys,
            right="d" in keys,
            roll_left="q" in keys,
            roll_right="e" in keys,
            mouse_held=self._left_mouse_dragged,
            mouse_aim_x=mouse_aim_x,
            mouse_aim_y=mouse_aim_y,
        )
        previous_velocity = Vec3(self.flight_state.velocity)
        if not self.highway_traversal.traversing:
            update_flight(self.flight_state, controls, dt, self.flight_config)
        gate_hulls = {
            gate_id: (state.hull, state.maximum_hull)
            for gate_id in self.highway_gate_nodes
            if (state := self.damage_system.get(gate_id)) is not None
        }
        self.highway_traversal.update(
            self.flight_state,
            self.highway_routes,
            dt,
            mouse_look_active=self._left_mouse_dragged,
            active_speed_limit=self.flight_state.speed_limit,
            ship_collision_radius=self.ship_collision_radius,
            gate_hulls=gate_hulls,
            emergency_stop_seconds=self.flight_config.emergency_stop_seconds,
        )
        if dt > 0.0:
            self._actual_acceleration = (self.flight_state.velocity - previous_velocity) / dt
        else:
            self._actual_acceleration = Vec3(0, 0, 0)
        self.player_ship.setQuat(self.flight_state.orientation)
        self.player_ship.setPos(self.flight_state.position)
        self._update_engine_effects(dt)
        self.target_manager.update_position("player_ship_01", tuple(self.flight_state.position))
        if self.follow_camera is not None:
            self.follow_camera.update(self.flight_state, dt)
        self._sync_skybox_to_camera()
        self._sync_nebula_volumes()
        self._update_weapons(dt)
        self._update_targeting_display()
        self._update_debug_overlay(frame_dt)
        self._update_hud()
        return task.cont

    def _update_hud(self) -> None:
        if self.hud is None:
            return
        player_status = self.damage_system.get("player_ship_01")
        self.hud.update(
            ship_name=self.ship_assembly.ship_name,
            player_status=player_status,
            target=self.target_manager.current_target(),
            speed=self.flight_state.velocity.length(),
        )
        self.hud.update_weapon_mounts(
            self._weapon_hud_entries(), self._set_weapon_mount_active
        )

    def _weapon_hud_entries(self) -> tuple[tuple[str, str, bool], ...]:
        return tuple(
            (
                module.anchor_id,
                f"{module.module_id.replace('_', ' ').title()} | "
                f"{module.anchor_id.removeprefix('weapon_').replace('_', ' ').title()}",
                self._weapon_mount_active[module.anchor_id],
            )
            for module in self.ship_assembly.modules
            if module.weapon_config is not None
        )

    def _update_targeting_display(self) -> None:
        if self.targeting_display is None:
            return
        self.targeting_display.update(
            self.target_manager.current_target(),
            self.camera,
            self.camLens,
            self._current_screen_point(),
        )
        self.targeting_display.set_lead_intercept(self._current_shared_lead())

    def _current_shared_lead(self) -> Vec3 | None:
        target = self.target_manager.current_target()
        if (
            target is None
            or target.category != "asteroid"
            or not target.active
            or target.destroyed
        ):
            return None
        target_motion = TargetMotionSnapshot(target.id, target.position, (0.0, 0.0, 0.0))
        launch = ShooterLaunchState(tuple(self.flight_state.velocity))
        player_status = self.damage_system.get("player_ship_01")
        del player_status
        candidates: list[MountInterceptInput] = []
        for mount in self._mounted_weapons():
            if not mount.active:
                continue
            candidate = MountInterceptInput(
                mount_id=mount.id,
                muzzle_position=tuple(mount.position),
                forward=tuple(mount.forward),
                projectile_speed=mount.config.projectile_speed,
                maximum_range=mount.config.range,
                projectile_lifetime=mount.config.projectile_lifetime,
                firing_cone_angle=mount.config.firing_cone_angle,
                active=True,
                ready=True,
            )
            solution = calculate_mount_intercept(target_motion, candidate, launch)
            if solution is None:
                continue
            direction = Vec3(*solution.position) - mount.position
            if not self.weapon_system.can_mount_fire(
                mount,
                direction,
                self._own_ship_path_blocked,
                check_readiness=False,
            ):
                continue
            candidates.append(candidate)
        shared_lead = calculate_shared_lead(target_motion, candidates, launch)
        return Vec3(*shared_lead.position) if shared_lead is not None else None

    def _current_screen_point(self) -> Point2 | None:
        pointer_pixels = self._current_pointer_pixels()
        if pointer_pixels is None or self.win is None:
            return None
        return viewport_screen_point(
            pointer_pixels[0], pointer_pixels[1], self.win.getXSize(), self.win.getYSize()
        )

    def _current_pointer_pixels(self) -> tuple[float, float] | None:
        if (
            self.win is None
            or not hasattr(self.win, "getXSize")
            or not hasattr(self.win, "getYSize")
            or not hasattr(self.win, "getPointer")
            or self.win.getXSize() <= 0
            or self.win.getYSize() <= 0
        ):
            return None
        pointer = self.win.getPointer(0)
        return float(pointer.getX()), float(pointer.getY())

    def _select_target_at(self, screen_point: Point2) -> None:
        if self.camera is None:
            self.target_manager.clear_target()
            return
        ray = camera_world_ray(self.camera, self.camLens, screen_point, self.render)
        if ray is None:
            self.target_manager.clear_target()
            return
        select_from_ray(self.target_manager, ray[0], ray[1], 1000.0)

    def _mounted_weapons(self) -> tuple[WeaponMount, ...]:
        if self.player_ship is None:
            return ()
        mounts: list[WeaponMount] = []
        for module in self.ship_assembly.modules:
            if module.weapon_config is None:
                continue
            module_node = self.module_nodes[module.anchor_id]
            orientation = module_node.getQuat(self.render)
            config = WeaponConfig.from_asset_config(module.weapon_config)
            muzzle = module_node.getPos(self.render) + orientation.xform(Vec3(*config.muzzle_offset))
            forward = orientation.xform(Vec3(*module.module_forward))
            if forward.lengthSquared() <= 1e-12:
                continue
            forward.normalize()
            mounts.append(
                WeaponMount(
                    module.anchor_id,
                    muzzle,
                    forward,
                    config,
                    active=self._weapon_mount_active[module.anchor_id],
                    owner_id="player_ship_01",
                )
            )
        return tuple(mounts)

    def _update_weapons(self, dt: float) -> None:
        if self.vfx is not None:
            self.vfx.update(dt)
        screen_point = self._current_screen_point()
        ray = (
            camera_world_ray(self.camera, self.camLens, screen_point, self.render)
            if self.camera is not None and screen_point is not None
            else None
        )
        aim_direction = ray[1] if ray is not None else Vec3(0, 0, 0)
        aim_target = None
        if ray is not None:
            nearest_distance = 1000.0
            for target in self.target_manager.objects():
                if (
                    target.id == "player_ship_01"
                    or not target.interactive
                    or not target.active
                    or target.destroyed
                ):
                    continue
                hit_distance = ray_sphere_distance(
                    ray[0],
                    aim_direction,
                    Vec3(*target.position),
                    target.collision_radius,
                    nearest_distance,
                )
                if hit_distance is not None:
                    nearest_distance = hit_distance
            aim_target = ray[0] + aim_direction * nearest_distance
        player_status = self.damage_system.get("player_ship_01")
        available_energy = (
            player_status.energy if player_status is not None and player_status.energy is not None
            else None
        )
        spawned = self.weapon_system.request_fire(
            self._fire_held and ray is not None and self._window_focused,
            aim_direction,
            self._mounted_weapons(),
            dt,
            self._own_ship_path_blocked,
            aim_target,
            available_energy,
        )
        total_energy_cost = math.fsum(projectile.energy_cost for projectile in spawned)
        if total_energy_cost > 0.0 and not self.damage_system.consume_energy(
            "player_ship_01", total_energy_cost
        ):
            raise RuntimeError("Energiereserve änderte sich während der autorisierten Schussanfrage")
        for projectile in spawned:
            if self.shooting_vfx is not None:
                shot = self.shooting_vfx.start(
                    projectile.visual.shooting, projectile.id, projectile.position,
                    projectile.direction, projectile.speed, projectile.id,
                )
                if shot is not None:
                    self.projectile_visuals[projectile.id] = shot
            muzzle = projectile.visual.muzzle_flash
            if muzzle.enabled and self.vfx is not None:
                muzzle_core = _scaled_effect_color(muzzle.core_color, projectile.visual.glow_intensity)
                muzzle_shell = _scaled_effect_color(muzzle.shell_color, projectile.visual.glow_intensity)
                self.vfx.spawn_flash(
                    projectile.position,
                    muzzle_core,
                    muzzle_shell,
                    projectile.visual.size * muzzle.size_scale,
                    muzzle.shell_scale,
                    muzzle.core_scale,
                    muzzle.lifetime_seconds,
                    muzzle.fade_power,
                )
            if projectile.mount_id is not None:
                sound = self.module_sounds.get(projectile.mount_id)
                if sound is not None:
                    sound.play()
        targets = tuple(
            ProjectileTarget(
                target.id,
                Vec3(*target.position),
                target.collision_radius,
            )
            for target in self.target_manager.objects()
            if target.interactive and target.active and not target.destroyed
        )
        observed_projectiles = tuple(self.weapon_system.projectiles)
        for hit in self.weapon_system.advance_projectiles(dt, targets):
            self._apply_projectile_hit(hit)
        self._update_projectile_visuals(dt, observed_projectiles)

    def _apply_projectile_hit(self, hit: ProjectileHit) -> DamageResult | None:
        object_state = self.object_states.get(hit.target_id)
        if object_state is None:
            result = self.damage_system.apply(
                hit.target_id,
                hit.shield_damage,
                hit.hull_damage,
            )
        else:
            definition = next(
                (
                    item for item in self.map_definition.objects
                    if item.instance_id == hit.target_id
                ),
                None,
            )
            if definition is None:
                return None
            object_definition = self.object_definitions[definition.asset_id]
            respawn = object_definition.configs["respawn"]
            result = apply_world_object_damage(
                object_state,
                self.damage_system,
                hit.target_id,
                hit.shield_damage,
                hit.hull_damage,
                self._utc_now(),
                self._choose_respawn_delay,
                respawn["min_seconds"],
                respawn["max_seconds"],
            )
            self.world_object_state_store.write(object_state)
        if result is None:
            return None
        self._sync_highway_gate_visibility(hit.target_id)
        if self.vfx is not None:
            if result.component == "shield" and result.shield_damage > 0.0:
                self._spawn_impact_flash(hit.position, hit.visual, hit.visual.shield_impact)
            elif result.component == "hull" and result.hull_damage > 0.0:
                self._spawn_impact_flash(hit.position, hit.visual, hit.visual.hull_impact)
            if result.destroyed and hit.visual.destruction is not None:
                self._spawn_impact_flash(hit.position, hit.visual, hit.visual.destruction)
        if result.destroyed:
            self._remove_destroyed_target(hit.target_id)
        return result

    def _spawn_impact_flash(
        self,
        position: Vec3,
        visual: ProjectileVisualConfig,
        impact: Any,
    ) -> None:
        if self.vfx is None:
            return
        glow_core = _scaled_effect_color(impact.core_color, visual.glow_intensity)
        glow_shell = _scaled_effect_color(impact.shell_color, visual.glow_intensity)
        self.vfx.spawn_flash(
            position,
            glow_core,
            glow_shell,
            visual.size * impact.size_scale,
            impact.shell_scale,
            impact.core_scale,
            impact.lifetime_seconds,
            impact.fade_power,
            impact.shape,
            impact.growth_scale,
        )

    def _own_ship_path_blocked(self, muzzle: Vec3, direction: Vec3, maximum_range: float) -> bool:
        if self.player_ship is None or self.self_ship_bounds is None:
            return True
        local_origin = self.player_ship.getRelativePoint(self.render, muzzle)
        local_direction = self.player_ship.getRelativeVector(self.render, direction)
        if local_direction.lengthSquared() <= 1e-12:
            return True
        local_direction.normalize()
        minimum, maximum = self.self_ship_bounds
        if ray_aabb_distance(local_origin, local_direction, minimum, maximum, maximum_range) is None:
            return False
        return (
            self.self_ship_mesh is None
            or self.self_ship_mesh.ray_hit_distance(
                local_origin, local_direction, maximum_range
            )
            is not None
        )

    def _remove_destroyed_target(self, target_id: str) -> None:
        state = self.damage_system.get(target_id)
        if state is not None and state.persistent:
            return
        registered_target = self.target_manager.get(target_id)
        if registered_target is not None:
            registered_target.destroyed = True
            registered_target.active = False
        target = self.target_manager.unregister(target_id)
        target_node = target.scene_node if target is not None else None
        self.damage_system.unregister(target_id)
        if target_node is not None and not target_node.isEmpty():
            if target_id == "player_ship_01":
                self.player_destroyed = True
                self._clear_flight_input()
                target_node.hide()
            else:
                self.object_nodes.pop(target_id, None)
                self.highway_gate_nodes.pop(target_id, None)
                target_node.removeNode()

    def _advance_damage(self, dt: float) -> None:
        self.damage_system.advance(dt)
        self._sync_highway_gate_visibility()
        now = self._utc_now()
        for instance in self.map_definition.objects:
            state = self.object_states.get(instance.instance_id)
            if state is None or not process_due_respawn(
                state, self.damage_system, instance.instance_id, now
            ):
                continue
            self.world_object_state_store.write(state)
            self._present_map_object(
                instance,
                self.object_definitions[instance.asset_id],
                state,
            )

    def _sync_highway_gate_visibility(self, gate_id: str | None = None) -> None:
        gate_ids = (gate_id,) if gate_id is not None else tuple(self.highway_gate_nodes)
        for current_id in gate_ids:
            node = self.highway_gate_nodes.get(current_id)
            state = self.damage_system.get(current_id)
            if node is None or state is None or node.isEmpty():
                continue
            node.show()

    def _update_projectile_visuals(self, dt: float = 0.0, observed=None) -> None:
        renderer = self.shooting_vfx
        if renderer is None:
            return
        active = {p.id for p in self.weapon_system.projectiles}
        updated = set()
        for projectile in observed if observed is not None else self.weapon_system.projectiles:
            shot = self.projectile_visuals.get(projectile.id)
            if shot is None:
                # Only successful request_fire spawns create presentation headers.
                continue
            updated.add(id(shot))
            previous_age = shot.age
            elapsed = min(dt, (projectile.position-shot.position).length()/max(1e-9,projectile.speed))
            renderer.advance(shot, previous_age+elapsed, projectile.position, projectile.direction, projectile.speed)
            if projectile.id not in active:
                renderer.end(shot)
                self.projectile_visuals.pop(projectile.id, None)
            if elapsed < dt:
                renderer.advance(shot, previous_age+dt, projectile.position, projectile.direction, projectile.speed)
        for shot in tuple(renderer.shots):
            if id(shot) not in updated and shot.key is not None:
                if not shot.ended:
                    renderer.end(shot)
                    self.projectile_visuals.pop(shot.key, None)
                renderer.advance(shot, shot.age+dt, shot.position, shot.direction, shot.speed)
        renderer.render(self.camera)

    def create_vfx_showcase(self, speed: float = 20.0, seed: int = 1, stress: int = 1,
                            isolate: str | None = None) -> int:
        """Synthetic projectiles use the exact gameplay validator/simulation/renderer."""
        from game.asset_loader import load_weapon_effect_definition
        if self.vfx is None or self.shooting_vfx is None or self.scene_root is None:
            raise RuntimeError("VFX-Verwaltung fehlt für Profilvorschau")
        self._clear_vfx_showcase()
        self._clear_flight_input()
        self._vfx_demo_paused = False
        self._vfx_demo_scale = 1.
        self._vfx_demo_step = 0.
        self._vfx_demo_seed = seed
        self._vfx_demo_speed = speed
        self._vfx_demo_stress = max(1, min(64, stress))
        self._vfx_demo_isolate = isolate
        self._vfx_demo_repeat = stress > 1
        self._vfx_demo_since_repeat = 0.
        self._vfx_demo_sequence = 0
        self._vfx_demo_templates = []
        if self.camera is not None:
            self.camera.setPos(0,-18,10)
            self.camera.lookAt(0,10,2)
        self.flight_state.speed_input_percent = 100.0
        self._update_engine_effects()
        for path in sorted((self.project_root/"assets"/"weapon_effects").glob("*/effect.json")):
            definition = load_weapon_effect_definition(self.project_root,path.parent.name)
            visual = definition.visual
            if isolate:
                visual = dict(visual, emitters=tuple(e for e in visual["emitters"] if e["id"] == isolate))
                if not visual["emitters"]:
                    continue
            self._vfx_demo_templates.append(visual)
        self._spawn_vfx_demo()
        if not self.headless:
            from direct.gui.OnscreenText import OnscreenText
            self._vfx_demo_label = OnscreenText(text="", pos=(-1.3,.88), scale=.035, align=0)
            for key, action in (
                ("p", "pause"), ("o", "slow"), ("n", "step"), ("r", "repeat"),
                ("h", "hit"), ("u", "hull"), ("d", "destruction"), ("e", "expiry"),
                ("b", "background"), ("v", "camera"), ("j", "single"),
            ):
                self.accept(key,self._vfx_demo_control,[action])
            self.taskMgr.add(self._update_vfx_showcase, "vfx-showcase-update")
        return len(self._vfx_demo_templates)

    def _spawn_vfx_demo(self) -> None:
        for i, definition in enumerate(self._vfx_demo_templates):
            for j in range(self._vfx_demo_stress):
                origin=Vec3((i-(len(self._vfx_demo_templates)-1)/2)*4, 0, 2+j*.15)
                direction=Vec3(0,1,0)
                seed=self._vfx_demo_seed+self._vfx_demo_sequence
                self._vfx_demo_sequence+=1
                shot=self.shooting_vfx.start(definition,seed,origin,direction,self._vfx_demo_speed)
                if shot is not None:
                    self._vfx_demo_projectiles.append(VfxDemoProjectile(shot,origin,direction,self._vfx_demo_speed))
                    event=definition["events"]["muzzle_flash"]
                    if event["enabled"]:
                        self.vfx.spawn_flash(origin,tuple(event["core_color"]),tuple(event["shell_color"]),
                            definition["events"]["size"]*event["size_scale"],event["shell_scale"],
                            event["core_scale"],event["lifetime_seconds"],event["fade_power"])
        self.shooting_vfx.render(self.camera)

    def _vfx_demo_control(self, action: str) -> None:
        if action == "pause":
            self._vfx_demo_paused=not self._vfx_demo_paused
        elif action == "slow":
            self._vfx_demo_scale=.1 if self._vfx_demo_scale == 1 else 1
        elif action == "step":
            self._vfx_demo_paused=True
            self._vfx_demo_step=1/60
        elif action == "repeat":
            self._vfx_demo_repeat=not self._vfx_demo_repeat
        elif action == "single":
            self._spawn_vfx_demo()
        elif action in {"hit","hull","destruction","expiry"}:
            for p in self._vfx_demo_projectiles:
                if not p.shot.ended:
                    self.shooting_vfx.end(p.shot)
            # Synthetic confirmed hit is explicit, never inferred from header ending.
            if action != "expiry":
                for definition in self._vfx_demo_templates:
                    event=definition["events"]["impacts"].get(
                        {"hit":"shield","hull":"hull","destruction":"destruction"}[action])
                    if event is None:
                        continue
                    self.vfx.spawn_flash(Vec3(0,5,2),tuple(event["core_color"]),tuple(event["shell_color"]),
                        definition["events"]["size"]*event["size_scale"],event["shell_scale"],
                        event["core_scale"],event["lifetime_seconds"],event["fade_power"],event["shape"],
                        event["growth_scale"])
        elif action == "background":
            self._vfx_demo_bright=not getattr(self,"_vfx_demo_bright",False)
            self.setBackgroundColor(*((.7,.7,.7,1) if self._vfx_demo_bright else (.01,.01,.025,1)))
        elif action == "camera" and self.camera is not None:
            self._vfx_demo_side=not getattr(self,"_vfx_demo_side",False)
            self.camera.setPos(18,8,12) if self._vfx_demo_side else self.camera.setPos(0,-18,10)
            self.camera.lookAt(0,10,2)

    def _clear_vfx_showcase(self) -> None:
        if hasattr(self, "taskMgr"):
            self.taskMgr.remove("vfx-showcase-update")
        if self.vfx is not None:
            self.vfx.clear_transient()
        if self.shooting_vfx is not None:
            for projectile in self._vfx_demo_projectiles:
                self.shooting_vfx.discard(projectile.shot)
        self._vfx_demo_projectiles.clear()
        if hasattr(self,"_vfx_demo_templates"):
            del self._vfx_demo_templates
            for key in ("p","o","n","r","h","u","d","e","b","v","j"):
                self.ignore(key)
            if not self.headless:
                self._bind_flight_input()
        if hasattr(self,"_vfx_demo_label"):
            self._vfx_demo_label.destroy()
            del self._vfx_demo_label

    def _update_vfx_showcase(self, task: Any) -> Any:
        dt = self._vfx_demo_step if self._vfx_demo_paused else max(0.0, ClockObject.getGlobalClock().getDt())*self._vfx_demo_scale
        self._vfx_demo_step=0.
        self.vfx.update(dt)
        for p in tuple(self._vfx_demo_projectiles):
            age=p.shot.age+dt
            if not p.shot.ended:
                active_age=min(age,2.)
                position=p.origin+p.direction*(p.speed*active_age)
                self.shooting_vfx.advance(p.shot,active_age,position,p.direction,p.speed)
                if age>=2:
                    self.shooting_vfx.end(p.shot)
            self.shooting_vfx.advance(p.shot,age,p.shot.position,p.direction,p.speed)
            if p.shot.ended and not p.shot.elements:
                self._vfx_demo_projectiles.remove(p)
        self._vfx_demo_since_repeat+=dt
        if self._vfx_demo_repeat and self._vfx_demo_since_repeat>=.25:
            self._vfx_demo_since_repeat=0
            self._spawn_vfx_demo()
        self.shooting_vfx.render(self.camera)
        if hasattr(self,"_vfx_demo_label"):
            renderer=self.shooting_vfx
            self._vfx_demo_label.setText(
                f"P pause O slow N step J single R repeat H shield U hull D destroy E expiry B background V angle\n"
                f"shots {len(renderer.shots)} elements {renderer.element_count} segments {renderer.segment_count} "
                f"dropped births {renderer.dropped_births} segments {renderer.dropped_segments}")
        return task.cont

    def _create_engine_effect(
        self,
        module_node: NodePath,
        anchor_id: str,
        config: Mapping[str, Any],
    ) -> EngineEffectNodes:
        particle_config = config["particles"]
        if self.vfx is None:
            raise RuntimeError("VFX-Verwaltung fehlt für Engine-Partikel")
        effect = ParticleEffect()
        layers: dict[str, EngineParticleLayer] = {}
        plume_layers: dict[str, NodePath] = {}
        for layer_name, layer_config in config["layers"].items():
            particles = Particles(f"engine-{layer_name}-{module_node.getName()}")
            particles.setFactory("PointParticleFactory")
            factory = particles.getFactory()
            factory.setLifespanBase(float(particle_config["lifetime_seconds"]))
            factory.setLifespanSpread(float(particle_config["lifetime_spread_seconds"]))
            particles.setEmitter("SphereVolumeEmitter")
            emitter = particles.getEmitter()
            emitter.setEmissionType(BaseParticleEmitter.ET_EXPLICIT)
            emitter.setExplicitLaunchVector(Vec3(0, -1, 0))
            emitter.setRadius(float(particle_config["emitter_radius_meters"]))
            velocity_scale = float(layer_config["velocity_scale"])
            emitter.setAmplitude(float(particle_config["velocity_mps"]) * 0.35 * velocity_scale)
            emitter.setAmplitudeSpread(float(particle_config["velocity_spread_mps"]) * velocity_scale)
            particles.setRenderer("SpriteParticleRenderer")
            renderer = particles.getRenderer()
            renderer.setTexture(self.vfx.texture(), 1.0)
            size = float(particle_config["size_meters"]) * float(layer_config["size_scale"])
            renderer.setSize(size, size)
            renderer.setAlphaMode(renderer.PRALPHAOUT)
            layer_color = layer_config["color"]
            idle_intensity = float(config["idle_intensity"])
            renderer.setColor(
                Vec4(
                    layer_color[0] * idle_intensity * float(config["glow_intensity"]),
                    layer_color[1] * idle_intensity * float(config["glow_intensity"]),
                    layer_color[2] * idle_intensity * float(config["glow_intensity"]),
                    layer_color[3] * float(layer_config["opacity"]) * idle_intensity,
                )
            )
            particles.setLocalVelocityFlag(True)
            maximum_rate = (
                float(particle_config["birth_rate_maximum"])
                * float(layer_config["birth_rate_scale"])
            )
            particles.setPoolSize(
                min(
                    ENGINE_PARTICLE_POOL_CAPACITY,
                    max(1, int(maximum_rate * float(particle_config["lifetime_seconds"]) * 2)),
                )
            )
            idle_rate = float(particle_config["birth_rate_idle"]) * float(layer_config["birth_rate_scale"])
            particles.setBirthRate(1.0 / idle_rate if idle_rate > 0.0 else 1e9)
            effect.addParticles(particles)
            layers[layer_name] = EngineParticleLayer(particles, renderer, emitter)

        plume_config = config.get("plume")
        if plume_config is not None and plume_config["enabled"]:
            for layer_name, layer_config in config["layers"].items():
                width_scale = (
                    float(plume_config["core_width_scale"])
                    if layer_name == "core"
                    else 1.0
                )
                vertices, triangles = engine_plume_mesh(
                    float(plume_config["width_meters"]) * width_scale,
                    float(plume_config["length_meters"]),
                    plume_config["shape"],
                )
                vertex_data = GeomVertexData(
                    f"engine-plume-{layer_name}-{module_node.getName()}",
                    GeomVertexFormat.getV3c4(),
                    Geom.UHStatic,
                )
                vertex_data.setNumRows(len(vertices))
                vertex_writer = GeomVertexWriter(vertex_data, "vertex")
                color_writer = GeomVertexWriter(vertex_data, "color")
                color = layer_config["color"]
                opacity = float(layer_config["opacity"])
                fade_power = float(plume_config["fade_power"])
                radial_segments = 16
                longitudinal_segments = 8
                for vertex_index, vertex in enumerate(vertices):
                    longitudinal_index = vertex_index // radial_segments
                    fraction = longitudinal_index / longitudinal_segments
                    alpha = (1.0 - fraction) ** fade_power * opacity
                    vertex_writer.addData3f(*vertex)
                    color_writer.addData4f(color[0], color[1], color[2], alpha)
                primitive = GeomTriangles(Geom.UHStatic)
                for triangle in triangles:
                    primitive.addVertices(*triangle)
                    primitive.closePrimitive()
                geometry = Geom(vertex_data)
                geometry.addPrimitive(primitive)
                geometry_node = GeomNode(f"engine-plume-{layer_name}")
                geometry_node.addGeom(geometry)
                plume_node = module_node.attachNewNode(geometry_node)
                plume_node.setPos(Vec3(*config["emitter_offset"]))
                plume_node.setTransparency(TransparencyAttrib.M_alpha)
                plume_node.setDepthWrite(False)
                plume_node.setLightOff(1)
                plume_node.setTwoSided(True)
                plume_node.setColorScale(1, 1, 1, 0)
                plume_node.hide()
                plume_layers[layer_name] = plume_node

        effect.start(module_node, renderParent=self.render)
        effect.setName(f"engine-effect-{module_node.getName()}")
        effect.setPos(module_node, Vec3(*config["emitter_offset"]))
        effect.setLightOff(1)
        return EngineEffectNodes(anchor_id, config, effect, layers, plume_layers)

    def _update_engine_effects(self, dt: float = 0.1) -> None:
        target_throttle = self.flight_state.speed_input_percent
        for effect in self.engine_effects.values():
            config = effect.config
            output = engine_effect_output(config, target_throttle)
            response = 1.0 - math.exp(-max(0.0, dt) / 0.16) if dt > 0.0 else 0.0
            effect.throttle_fraction += (
                output.throttle_fraction - effect.throttle_fraction
            ) * response
            throttle_fraction = effect.throttle_fraction
            particle_config = config["particles"]
            birth_rate = 0.0 if output.throttle_fraction == 0.0 else (
                float(particle_config["birth_rate_idle"])
                + (float(particle_config["birth_rate_maximum"])
                   - float(particle_config["birth_rate_idle"]))
                * throttle_fraction
            )
            intensity_value = (
                float(config["idle_intensity"])
                + (float(config["maximum_intensity"]) - float(config["idle_intensity"]))
                * throttle_fraction
            )
            intensity = intensity_value * float(config["glow_intensity"])
            for layer_name, layer in effect.layers.items():
                layer_config = config["layers"][layer_name]
                layer_rate = birth_rate * float(layer_config["birth_rate_scale"])
                layer.particles.setBirthRate(1.0 / layer_rate if layer_rate > 0.0 else 1e9)
                layer.emitter.setAmplitude(
                    float(particle_config["velocity_mps"])
                    * (0.35 + 0.65 * throttle_fraction)
                    * float(layer_config["velocity_scale"])
                )
                color = layer_config["color"]
                layer.renderer.setColor(
                    Vec4(
                        color[0] * intensity,
                        color[1] * intensity,
                        color[2] * intensity,
                        color[3] * float(layer_config["opacity"]) * intensity_value,
                    )
                )
            for plume in effect.plume_layers.values():
                if throttle_fraction <= 0.005:
                    plume.hide()
                    continue
                plume.setScale(throttle_fraction ** 0.65)
                plume.setColorScale(
                    1.0,
                    1.0,
                    1.0,
                    min(1.0, throttle_fraction * intensity_value),
                )
                plume.show()
            sound = self.module_sounds.get(effect.anchor_id)
            if sound is not None:
                sound.setVolume(intensity_value)

    def _load_module_sound(self, module: MountedModule) -> None:
        for sound_name, sound_path in module.sounds.items():
            panda_path = Filename.fromOsSpecific(str(sound_path)).getFullpath()
            sound = self.loader.loadSfx(panda_path)
            if sound is None:
                raise RuntimeError(f"OpenAL konnte Modul-Sound nicht laden: {sound_path}")
            sound.setVolume(1.0)
            if sound_name == "engine_loop":
                sound.setLoop(True)
                sound.play()
            self.module_sounds[module.anchor_id] = sound

    def _clear_runtime_effects(self) -> None:
        if self.shooting_vfx is not None:
            self.shooting_vfx.cleanup()
            self.shooting_vfx = None
        if self.vfx is not None:
            self.vfx.cleanup()
            self.vfx = None
        for sound in self.module_sounds.values():
            sound.stop()
        self.module_sounds.clear()
        for effect in self.engine_effects.values():
            effect.effect.cleanup()
        self.engine_effects.clear()

    def _build_self_collision_mesh(self, assembly: ShipAssembly, hull_center: Vec3) -> None:
        hull_vertices, hull_faces, _ = load_obj_data(assembly.ship_model_path)
        triangles: list[Triangle] = [
            tuple(hull_vertices[index] - hull_center for index in face)
            for face in hull_faces
        ]
        for module in assembly.modules:
            module_vertices, module_faces, _ = load_obj_data(module.model_path)
            transform = self.module_nodes[module.anchor_id].getMat(self.player_ship)
            transformed_vertices = [transform.xformPoint(vertex) for vertex in module_vertices]
            triangles.extend(
                tuple(transformed_vertices[index] for index in face)
                for face in module_faces
            )
        self.self_ship_triangles = tuple(triangles)
        self.self_ship_mesh = TriangleMesh(self.self_ship_triangles)
        points = [point for triangle in triangles for point in triangle]
        self.self_ship_bounds = (
            Vec3(*(min(point[axis] for point in points) for axis in range(3))),
            Vec3(*(max(point[axis] for point in points) for axis in range(3))),
        )

    def _update_debug_overlay(self, frame_dt: float) -> None:
        if self.debug_overlay is None or not self.debug_overlay.visible:
            return
        screen_point = self._current_screen_point() if self._left_mouse_dragged else None
        self.debug_overlay.update(
            state=self.flight_state,
            config=self.flight_config,
            frame_dt=frame_dt,
            acceleration=self._actual_acceleration,
            held_keys=self.held_flight_keys,
            mouse_held=self._left_mouse_held,
            mouse_aim=Vec2(screen_point.x, screen_point.y)
            if screen_point is not None
            else Vec2(0, 0),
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
        self._load_module_sound(module)
        if module.engine_effect is not None:
            self.engine_effects[module.anchor_id] = self._create_engine_effect(
                module_node,
                module.anchor_id,
                module.engine_effect,
            )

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
        first_object_ids = tuple(self.object_nodes)
        first_object_positions = tuple(
            tuple(self.object_nodes[key].getPos(self.scene_root))
            for key in first_object_ids
        )
        self.rebuild_scene()
        if first_root is None or not first_root.isEmpty():
            raise AssertionError("Alter Szenenbaum blieb nach Wiederaufbau erhalten")
        self._assert_scene()
        second_ids = tuple(self.module_nodes)
        second_positions = tuple(tuple(self.module_nodes[key].getPos(self.player_ship)) for key in second_ids)
        if first_ids != second_ids or first_positions != second_positions:
            raise AssertionError("Wiederholter Szenenaufbau ist nicht deterministisch")
        second_object_ids = tuple(self.object_nodes)
        second_object_positions = tuple(
            tuple(self.object_nodes[key].getPos(self.scene_root))
            for key in second_object_ids
        )
        if (
            first_object_ids != second_object_ids
            or first_object_positions != second_object_positions
        ):
            raise AssertionError("Wiederholter Objektaufbau ist nicht deterministisch")
        scene_roots = self.render.findAllMatches("**/runtime-scene")
        if scene_roots.getNumPaths() != 1:
            raise AssertionError(f"Erwartet genau eine Szenenwurzel, gefunden: {scene_roots.getNumPaths()}")
        return len(self.module_nodes), len(self.model_texture_paths)

    def _assert_scene(self) -> None:
        assembly: ShipAssembly = resolve_interceptor_assembly(self.project_root)
        expected_ids = tuple(module.anchor_id for module in assembly.modules)
        if self.map_definition.id != START_MAP_ID or self.map_definition.galaxy_position != (0, 0, 0):
            raise AssertionError("Start-Map-ID oder Galaxy-Position weicht von der geladenen Map ab")
        if self.map_definition.stargates or self.map_definition.stations:
            raise AssertionError("Start-Map enthält noch nicht unterstützte Inhalte")
        if self.test_world_root is not None or self.cube_ids:
            raise AssertionError("Die Start-Map enthält unerwartet Testweltgeometrie")
        if self.collision_obstacles or self.world_bounds is not None:
            raise AssertionError("Die Start-Map besitzt unerwartete Flug-Constraints")
        if self.skybox is None or self.skybox.isEmpty() or self.skybox.getName() != "map-skybox":
            raise AssertionError("Die konfigurierte Map-Skybox wurde nicht gerendert")
        if self.skybox.getTexture() is None or self.map_definition.skybox_path is None:
            raise AssertionError("Die Map-Skybox besitzt keine geladene Textur")
        object_ids = tuple(instance.instance_id for instance in self.map_definition.objects)
        active_object_ids = tuple(
            instance_id for instance_id in object_ids
            if self.object_states[instance_id].active
        )
        gate_ids = tuple(
            gate.instance_id
            for highway in self.map_definition.highway_instances
            for gate in highway.gates
        )
        active_gate_ids = tuple(
            gate_id for gate_id in gate_ids
            if self.target_manager.get(gate_id) is not None
        )
        expected_target_ids = ("player_ship_01", *active_object_ids, *active_gate_ids)
        if tuple(target.id for target in self.target_manager.objects()) != expected_target_ids:
            raise AssertionError("Ziele stimmen nicht mit Spielerschiff und aktiven Map-Objekten überein")
        if tuple(self.object_nodes) != active_object_ids:
            raise AssertionError(f"Falsche Objekt-Instanzknoten: {tuple(self.object_nodes)}")
        if tuple(self.highway_gate_nodes) != active_gate_ids:
            raise AssertionError(f"Falsche Highway-Gate-Instanzknoten: {tuple(self.highway_gate_nodes)}")
        if len(self.module_nodes) != 5 or tuple(self.module_nodes) != expected_ids:
            raise AssertionError(f"Falsche Modul-IDs: {tuple(self.module_nodes)}")
        if len(set(self.module_nodes)) != 5:
            raise AssertionError("Anchor-IDs sind nicht eindeutig")
        player_damage = self.damage_system.get("player_ship_01")
        player_target = self.target_manager.get("player_ship_01")
        if (
            player_target is None
            or player_target.asset_id != assembly.ship_id
            or player_target.scene_node != self.player_ship
            or player_target.category != "player_ship"
            or player_target.targetable
            or player_target.damage_state is not player_damage
        ):
            raise AssertionError("Spielerschiff ist nicht korrekt als Asset-Instanz registriert")
        if (
            player_damage is None
            or player_damage.maximum_shield != assembly.damage_profile.maximum_shield
            or player_damage.maximum_hull != assembly.damage_profile.maximum_hull
        ):
            raise AssertionError("Spielerschadenwerte weichen vom Assetprofil ab")
        if len(self.model_texture_paths) != 6:
            raise AssertionError(f"Erwartet sechs Hull-/Modultexturen, gefunden: {len(self.model_texture_paths)}")
        for texture_path in self.model_texture_paths.values():
            if not texture_path.is_file():
                raise AssertionError(f"Texturdatei fehlt: {texture_path}")

        object_states = []
        for instance in self.map_definition.objects:
            definition = self.object_definitions[instance.asset_id]
            state_record = self.object_states[instance.instance_id]
            if not state_record.active:
                if (
                    self.target_manager.get(instance.instance_id) is not None
                    or instance.instance_id in self.object_nodes
                    or state_record.respawn_at is None
                ):
                    raise AssertionError(f"Inaktive Objekt-Instanz '{instance.instance_id}' ist inkonsistent")
                object_states.append(state_record)
                continue
            target = self.target_manager.get(instance.instance_id)
            state = self.damage_system.get(instance.instance_id)
            node = self.object_nodes[instance.instance_id]
            model = node.find(f"**/{definition.name}-model")
            generated_position_matches = (
                instance.field_id is not None
                and _vector_matches(
                    tuple(node.getPos(self.scene_root)), instance.position, 0.001
                )
            )
            generated_rotation_matches = (
                instance.field_id is not None
                and _vector_matches(
                    tuple(node.getHpr(self.scene_root)), instance.rotation_degrees, 0.001
                )
            )
            generated_scale_matches = (
                instance.field_id is not None
                and _vector_matches(
                    tuple(node.getScale()),
                    (definition.configs["scale"] * instance.scale_multiplier,) * 3,
                    0.000001,
                )
            )
            field_lod = self.field_lod_nodes.get(instance.instance_id)
            field_lod_valid = (
                instance.field_id is None
                or (
                    field_lod is not None
                    and field_lod.getNumSwitches()
                    == (2 if self.video_config.field_lod_enabled else 1)
                )
            )
            if (
                target is None
                or target.asset_id != definition.id
                or target.name != definition.name
                or target.category != definition.category
                or target.targetable != definition.targetable
                or target.position != instance.position
                or target.collision_radius != definition.configs["collision_radius"] * definition.configs["scale"] * instance.scale_multiplier
                or target.scene_node != node
                or node.isEmpty()
                or node.getParent() != self.scene_root
                or not (
                    tuple(node.getPos(self.scene_root)) == instance.position
                    or generated_position_matches
                )
                or not (
                    tuple(node.getHpr(self.scene_root)) == instance.rotation_degrees
                    or generated_rotation_matches
                )
                or not (
                    tuple(node.getScale()) == (
                        definition.configs["scale"] * instance.scale_multiplier,
                    ) * 3
                    or generated_scale_matches
                )
                or model.isEmpty()
                or model.getTexture() is None
                or model.getTexture().getName() != definition.textures["diffuse"].stem
                or not field_lod_valid
                or target.damage_state is not state
            ):
                raise AssertionError(f"Objekt-Instanz '{instance.instance_id}' ist unvollständig")
            damage_config = definition.configs.get("damage")
            if damage_config is None:
                if state is not None or target.damage_state is not None:
                    raise AssertionError(f"Nichtschadensfähiges Objekt '{instance.instance_id}' hat Damage-State")
            elif (
                state is None
                or state.maximum_shield != state_record.maximum_shield
                or state.maximum_hull != (state_record.maximum_hull or 0.0)
                or state.shield != state_record.shield
                or state.hull != (state_record.hull or 0.0)
            ):
                raise AssertionError(f"Damage-State für Objekt '{instance.instance_id}' weicht ab")
            if (
                not definition.model_path.is_file()
                or any(not path.is_file() for path in definition.textures.values())
                or any(not path.is_file() for path in definition.materials.values())
            ):
                raise AssertionError(f"Objekt-Ressource fehlt für Asset '{definition.id}'")
            object_states.append(state)
        damage_states = [item for item in object_states if item is not None]
        if len({id(state) for state in damage_states}) != len(damage_states):
            raise AssertionError("Objekte teilen unerwartet einen Damage-State")

        hull_center = _model_center(load_obj_data(assembly.ship_model_path)[0])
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
            expected_texture = resolve_obj_diffuse_texture(descriptor.model_path)
            if self.model_texture_paths[descriptor.anchor_id] != expected_texture:
                raise AssertionError(f"Falsche Textur für Anchor {descriptor.anchor_id}")

        expected_hull_texture = assembly.ship_texture_path
        if self.model_texture_paths["hull"] != expected_hull_texture:
            raise AssertionError("Falsche Hull-Textur")

    def close_runtime(self) -> None:
        """Remove the owned scene before releasing Panda3D resources."""
        self._clear_nebula_volumes()
        if self.targeting_display is not None:
            self.targeting_display.destroy()
            self.targeting_display = None
        if self.hud is not None:
            self.hud.destroy()
            self.hud = None
        self._clear_vfx_showcase()
        self._clear_runtime_effects()
        if self.scene_root is not None and not self.scene_root.isEmpty():
            self.scene_root.removeNode()
        self.scene_root = None
        self.skybox = None
        clear_texture_cache(self.loader)
        self.destroy()


def _model_center(vertices: list[Vec3]) -> Vec3:
    minimum = Vec3(*(min(vertex[index] for vertex in vertices) for index in range(3)))
    maximum = Vec3(*(max(vertex[index] for vertex in vertices) for index in range(3)))
    return (minimum + maximum) * 0.5


def _vector_matches(
    actual: tuple[float, ...], expected: tuple[float, ...], tolerance: float
) -> bool:
    return len(actual) == len(expected) and all(
        math.isclose(left, right, rel_tol=0.0, abs_tol=tolerance)
        for left, right in zip(actual, expected)
    )


def _node_bounds_radius(node: NodePath) -> float:
    bounds = node.getTightBounds(node)
    if bounds is None:
        raise RuntimeError(f"Keine Modellgrenzen für Kollisionsform von {node.getName()}")
    minimum, maximum = bounds
    return max(
        Vec3(x, y, z).length()
        for x in (minimum.x, maximum.x)
        for y in (minimum.y, maximum.y)
        for z in (minimum.z, maximum.z)
    )


def _angle_degrees(first: Vec3, second: Vec3) -> float:
    first = Vec3(first)
    second = Vec3(second)
    first.normalize()
    second.normalize()
    return math.degrees(math.acos(max(-1.0, min(1.0, first.dot(second)))))


def _scaled_effect_color(
    color: tuple[float, float, float, float],
    intensity: float,
) -> tuple[float, float, float, float]:
    return color[0] * intensity, color[1] * intensity, color[2] * intensity, color[3]
