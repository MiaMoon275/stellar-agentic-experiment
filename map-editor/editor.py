"""Standalone Tkinter map authoring tool with an embedded Panda3D viewport."""

from __future__ import annotations

import math
import re
import sys
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import messagebox, ttk

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from direct.showbase.ShowBase import ShowBase
from panda3d.core import (
    AmbientLight,
    ClockObject,
    CollisionHandlerQueue,
    CollisionNode,
    CollisionRay,
    CollisionSphere,
    CollisionTraverser,
    DirectionalLight,
    LineSegs,
    MouseButton,
    NodePath,
    OrthographicLens,
    PerspectiveLens,
    Point2,
    Vec3,
    Vec4,
    WindowProperties,
)

from editor_state import EditorState
from game.asset_loader import (
    AssetLoadError,
    load_asteroid_definition,
    load_highway_gate_definition,
    validate_map_document_assets,
)
from game.highway_geometry import RouteGate, build_route, transform_local_point
from game.map_presentation import build_route_visualization, create_equirectangular_skybox
from game.map_repository import (
    MapRepositoryError,
    load_map_catalog,
    save_map_catalog_atomic,
)
from game.map_schema import MapAsteroid, MapDocument, MapHighway, MapHighwayGate
from game.obj_pipeline import ModelLoadError, load_obj_model
from game.scales import default_highway_gate_straight_length


class MapEditor(ShowBase):
    def __init__(self) -> None:
        self.project_root = PROJECT_ROOT
        documents = load_map_catalog(self.project_root)
        self.state = EditorState(self.project_root, documents)
        self.mode = "galaxy"
        self.galaxy_zoom = 1.0
        self.galaxy_pan = [0.0, 0.0]
        self._pan_start: tuple[int, int] | None = None
        self._form: dict[str, tk.Variable] = {}
        self._tree_records: dict[str, tuple[str, str, str | None]] = {}
        self._instance_items: dict[str, str] = {}
        self._tree_select_job: str | None = None
        self._selected_kind = "map"
        self._selected_id: str | None = self.state.selected_map_id
        self._hidden_instance_ids: set[str] = set()
        self._scene_root: NodePath | None = None
        self._skybox: NodePath | None = None
        self._visual_nodes: dict[str, NodePath] = {}
        self._picker_nodes: list[NodePath] = []
        self._orbit_last: tuple[float, float] | None = None
        self._held_camera_keys: set[str] = set()
        self._gizmo_root: NodePath | None = None
        self._gizmo_drag: dict | None = None
        self._camera_target = Vec3(0, 0, 0)
        self._camera_distance = 450.0
        self._free_heading = 0.65
        self._free_pitch = 0.45
        self._camera_mode = "top"

        self.root = tk.Tk()
        self.snap_enabled = tk.BooleanVar(value=False)
        self.snap_step = tk.StringVar(value="1")
        self.selected_visible = tk.BooleanVar(value=True)
        self.root.title("Space Map Editor")
        self.root.geometry("1440x900")
        self.root.minsize(1080, 680)
        self._build_ui()
        self.root.update_idletasks()

        super().__init__(windowType="none")
        properties = WindowProperties()
        properties.setParentWindow(self.viewport.winfo_id())
        properties.setOrigin(0, 0)
        properties.setSize(
            max(self.viewport.winfo_width(), 1),
            max(self.viewport.winfo_height(), 1),
        )
        properties.setUndecorated(True)
        self.win = self.openWindow(props=properties, makeCamera=True)
        if self.win is None:
            raise RuntimeError("Panda3D konnte das Map-Editor-Viewport nicht erstellen")
        self.setupMouse(self.win)
        self.disableMouse()
        self.setBackgroundColor(0.035, 0.055, 0.064, 1.0)
        self._setup_lighting()
        self._setup_picker()
        self._setup_camera_lenses()
        self.accept("mouse1", self._pick_instance)
        self.accept("mouse1-up", self._end_gizmo_drag)
        self.accept("wheel_up", self._zoom_view, [-1])
        self.accept("wheel_down", self._zoom_view, [1])
        for key in "wasd":
            self.accept(key, self._set_camera_key, [key, True])
            self.accept(f"{key}-up", self._set_camera_key, [key, False])
        self.viewport.bind("<Configure>", self._resize_viewport)
        self.root.bind("<Control-s>", lambda _event: self._save_all())
        self.root.bind("<Control-z>", lambda _event: self._undo())
        self.root.bind("<Control-y>", lambda _event: self._redo())
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh_all()
        self.root.after(16, self._step_panda)

    def _build_ui(self) -> None:
        self.root.configure(background="#202625")
        toolbar = tk.Frame(self.root, background="#252d2b", padx=8, pady=7)
        toolbar.pack(fill="x")
        self._button(toolbar, "New Map", self._new_map)
        self._button(toolbar, "Delete Map", self._delete_map)
        self._button(toolbar, "Open Map", self._open_map)
        self._button(toolbar, "Galaxy", self._show_galaxy)
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=7)
        self._button(toolbar, "Add Asteroid", self._add_asteroid)
        self._button(toolbar, "Add Highway", self._add_highway)
        self._button(toolbar, "Add Gate", self._add_gate)
        self._button(toolbar, "Delete Object", self._delete_object)
        self._button(toolbar, "Gate Up", lambda: self._move_gate(-1))
        self._button(toolbar, "Gate Down", lambda: self._move_gate(1))
        ttk.Separator(toolbar, orient="vertical").pack(side="left", fill="y", padx=7)
        self._button(toolbar, "Top", lambda: self._set_camera_mode("top"))
        self._button(toolbar, "Front", lambda: self._set_camera_mode("front"))
        self._button(toolbar, "Side", lambda: self._set_camera_mode("side"))
        self._button(toolbar, "Free", lambda: self._set_camera_mode("free"))
        self._button(toolbar, "Focus", self._focus_selection)
        ttk.Checkbutton(toolbar, text="Snap", variable=self.snap_enabled).pack(side="left", padx=(5, 2))
        ttk.Combobox(
            toolbar, textvariable=self.snap_step, values=("0.1", "1", "10", "50"),
            width=4, state="readonly",
        ).pack(side="left", padx=2)
        ttk.Checkbutton(
            toolbar, text="Show selected", variable=self.selected_visible,
            command=self._toggle_selected_visibility,
        ).pack(side="left", padx=5)
        self._button(toolbar, "Undo", self._undo)
        self._button(toolbar, "Redo", self._redo)
        self._button(toolbar, "Reload", self._reload_all)
        self._button(toolbar, "Save", self._save_all)

        panes = tk.PanedWindow(
            self.root, orient=tk.HORIZONTAL, sashwidth=5, background="#47514c", bd=0
        )
        panes.pack(fill="both", expand=True)
        left = tk.Frame(panes, width=245, background="#252d2b")
        left.pack_propagate(False)
        center = tk.Frame(panes, background="#0e1618")
        right = tk.Frame(panes, width=295, background="#252d2b")
        right.pack_propagate(False)
        panes.add(left, minsize=215, width=245)
        panes.add(center, minsize=460, stretch="always")
        panes.add(right, minsize=270, width=295)

        tk.Label(
            left, text="MAPS / CONTENT", anchor="w", background="#252d2b",
            foreground="#d9e3dc", font=("Segoe UI", 10, "bold"), padx=12, pady=10,
        ).pack(fill="x")
        self.object_tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.object_tree.pack(fill="both", expand=True, padx=7, pady=(0, 8))
        self.object_tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        self.galaxy_canvas = tk.Canvas(
            center, background="#10191a", highlightthickness=0, borderwidth=0,
        )
        self.galaxy_canvas.bind("<Configure>", lambda _event: self._draw_galaxy())
        self.galaxy_canvas.bind("<Button-3>", self._begin_pan)
        self.galaxy_canvas.bind("<B3-Motion>", self._drag_pan)
        self.galaxy_canvas.bind("<MouseWheel>", self._galaxy_wheel)
        self.viewport = tk.Frame(center, background="#0e1618")

        tk.Label(
            right, text="INSPECTOR", anchor="w", background="#252d2b",
            foreground="#d9e3dc", font=("Segoe UI", 10, "bold"), padx=12, pady=10,
        ).pack(fill="x")
        self.inspector = tk.Frame(right, background="#252d2b", padx=10, pady=5)
        self.inspector.pack(fill="both", expand=True)

        self.status_var = tk.StringVar(value="Bereit")
        self.status_bar = tk.Label(
            self.root, textvariable=self.status_var, anchor="w", background="#252d2b",
            foreground="#b8c5bd", padx=10, pady=5,
        )
        self.status_bar.pack(fill="x")
        self.galaxy_canvas.pack(fill="both", expand=True)

    @staticmethod
    def _button(parent: tk.Widget, text: str, command) -> ttk.Button:
        button = ttk.Button(parent, text=text, command=command)
        button.pack(side="left", padx=2)
        return button

    def _setup_lighting(self) -> None:
        ambient = AmbientLight("map-editor-ambient")
        ambient.setColor(Vec4(0.47, 0.51, 0.5, 1.0))
        ambient_node = self.render.attachNewNode(ambient)
        self.render.setLight(ambient_node)
        key = DirectionalLight("map-editor-key")
        key.setColor(Vec4(0.94, 0.9, 0.78, 1.0))
        key_path = self.render.attachNewNode(key)
        key_path.setHpr(28, -48, 0)
        self.render.setLight(key_path)

    def _setup_picker(self) -> None:
        self._pick_traverser = CollisionTraverser("map-editor-picker")
        self._pick_queue = CollisionHandlerQueue()
        ray = CollisionRay()
        ray_node = CollisionNode("map-editor-ray")
        ray_node.setFromCollideMask(0x2 | 0x4)
        ray_node.addSolid(ray)
        self._ray_path = self.cam.attachNewNode(ray_node)
        self._pick_traverser.addCollider(self._ray_path, self._pick_queue)

    def _setup_camera_lenses(self) -> None:
        self._perspective_lens = self.cam.node().getLens()
        self._orthographic_lens = OrthographicLens()
        self._orthographic_lens.setNearFar(-5000, 5000)
        self._apply_orthographic_film_size()
        self._set_camera_mode("top")

    def _apply_orthographic_film_size(self) -> None:
        aspect = max(self.getAspectRatio(), 0.1)
        size = self._camera_distance * 1.15
        self._orthographic_lens.setFilmSize(size * aspect, size)
        self._orthographic_lens.setAspectRatio(aspect)

    def _set_camera_mode(self, mode: str) -> None:
        if mode not in {"top", "front", "side", "free"}:
            raise ValueError(mode)
        self._camera_mode = mode
        if mode == "free":
            self.cam.node().setLens(self._perspective_lens)
            self._position_free_camera()
        else:
            self.cam.node().setLens(self._orthographic_lens)
            self._apply_orthographic_film_size()
            target = self._camera_target
            if mode == "top":
                self.camera.setPos(target + Vec3(0, 0, self._camera_distance))
                self.camera.lookAt(target, Vec3(0, 1, 0))
            elif mode == "front":
                self.camera.setPos(target + Vec3(0, -self._camera_distance, 0))
                self.camera.lookAt(target, Vec3(0, 0, 1))
            else:
                self.camera.setPos(target + Vec3(-self._camera_distance, 0, 0))
                self.camera.lookAt(target, Vec3(0, 0, 1))

    def _position_free_camera(self) -> None:
        cosine_pitch = math.cos(self._free_pitch)
        offset = Vec3(
            math.sin(self._free_heading) * cosine_pitch,
            -math.cos(self._free_heading) * cosine_pitch,
            math.sin(self._free_pitch),
        ) * self._camera_distance
        self.camera.setPos(self._camera_target + offset)
        self.camera.lookAt(self._camera_target)

    def _zoom_view(self, direction: int) -> None:
        factor = 0.86 if direction < 0 else 1.16
        self._camera_distance = min(5000.0, max(10.0, self._camera_distance * factor))
        if self._camera_mode == "free":
            self._position_free_camera()
        else:
            self._set_camera_mode(self._camera_mode)

    def _resize_viewport(self, event) -> None:
        if self.win is None or event.width < 2 or event.height < 2:
            return
        properties = WindowProperties()
        properties.setSize(event.width, event.height)
        self.win.requestProperties(properties)
        if self._camera_mode != "free":
            self._apply_orthographic_film_size()

    def _step_panda(self) -> None:
        if not self.root.winfo_exists():
            return
        if self.mode == "map" and self._skybox is not None:
            self._skybox.setPos(self.camera.getPos(self.render))
        self._move_camera_from_keys()
        if self._gizmo_drag is not None:
            if self.mouseWatcherNode.hasMouse() and self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                self._update_gizmo_drag()
            else:
                self._end_gizmo_drag()
        if self._camera_mode == "free" and self.mouseWatcherNode.hasMouse():
            mouse = self.mouseWatcherNode.getMouse()
            if self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                if self._orbit_last is not None:
                    self._free_heading -= (mouse.x - self._orbit_last[0]) * 2.8
                    self._free_pitch = min(
                        1.45, max(-1.45, self._free_pitch + (mouse.y - self._orbit_last[1]) * 2.2)
                    )
                    self._position_free_camera()
                self._orbit_last = (mouse.x, mouse.y)
            else:
                self._orbit_last = None
        self.taskMgr.step()
        self.root.after(16, self._step_panda)

    def _set_camera_key(self, key: str, pressed: bool) -> None:
        if pressed:
            self._held_camera_keys.add(key)
        else:
            self._held_camera_keys.discard(key)

    def _move_camera_from_keys(self) -> None:
        if not self._held_camera_keys or self.mode != "map" or self._gizmo_drag is not None:
            return
        try:
            focus = self.root.focus_get()
        except KeyError:
            self._held_camera_keys.clear()
            return
        if isinstance(focus, (tk.Entry, ttk.Entry, ttk.Combobox, ttk.Spinbox)):
            self._held_camera_keys.clear()
            return
        frame_dt = min(ClockObject.getGlobalClock().getDt(), 0.1)
        if frame_dt <= 0.0:
            return
        camera_quat = self.camera.getQuat(self.render)
        if self._camera_mode == "free":
            forward = camera_quat.getForward()
            forward.z = 0.0
            if forward.lengthSquared() > 1e-8:
                forward.normalize()
            right = camera_quat.getRight()
            right.z = 0.0
            if right.lengthSquared() > 1e-8:
                right.normalize()
        else:
            forward = camera_quat.getUp()
            right = camera_quat.getRight()
        movement = Vec3(0, 0, 0)
        if "w" in self._held_camera_keys:
            movement += forward
        if "s" in self._held_camera_keys:
            movement -= forward
        if "d" in self._held_camera_keys:
            movement += right
        if "a" in self._held_camera_keys:
            movement -= right
        if movement.lengthSquared() <= 1e-8:
            return
        movement.normalize()
        movement *= max(25.0, self._camera_distance * 0.6) * frame_dt
        self._camera_target += movement
        self.camera.setPos(self.render, self.camera.getPos(self.render) + movement)
        self._update_gizmo()

    def _render_map(self, document: MapDocument) -> None:
        self._clear_preview()
        self._scene_root = self.render.attachNewNode(f"map-preview-{document.id}")
        self._draw_preview_grid(self._scene_root)
        self._skybox = create_equirectangular_skybox(
            self.loader,
            self._scene_root,
            validate_map_document_assets(self.project_root, document),
        )
        for asteroid in document.asteroids:
            definition = load_asteroid_definition(self.project_root, asteroid.asset_id)
            node = self._scene_root.attachNewNode(f"asteroid-{asteroid.instance_id}")
            node.setPos(*asteroid.position)
            node.setPythonTag("map-instance-id", asteroid.instance_id)
            model, center, _ = load_obj_model(
                self.loader, node, definition.model_path,
                f"{definition.name}-model", definition.textures.get("diffuse"),
            )
            model.setPos(-center)
            self._add_picker(node, asteroid.instance_id, definition.configs["collision_radius"])
            self._visual_nodes[asteroid.instance_id] = node
            if asteroid.instance_id in self._hidden_instance_ids:
                node.hide()

        for highway in document.highways:
            gate_definition = load_highway_gate_definition(
                self.project_root, highway.gate_asset_id
            )
            route_gates = []
            for gate in highway.gates:
                node = self._scene_root.attachNewNode(f"highway-gate-{gate.instance_id}")
                node.setPos(*gate.position)
                node.setHpr(*gate.rotation_degrees)
                node.setPythonTag("map-instance-id", gate.instance_id)
                load_obj_model(
                    self.loader, node, gate_definition.model_path,
                    f"{gate_definition.name}-model",
                    gate_definition.textures.get("diffuse"),
                )
                self._add_picker(node, gate.instance_id, gate_definition.passage_radius)
                self._visual_nodes[gate.instance_id] = node
                if gate.instance_id in self._hidden_instance_ids:
                    node.hide()
                route_gates.append(RouteGate(
                    transform_local_point(
                        gate_definition.passage_center, gate.position, gate.rotation_degrees
                    ),
                    gate.rotation_degrees,
                ))
            samples = build_route(
                tuple(route_gates),
                gate_straight_length=highway.gate_straight_length,
                curve_strength=highway.curve_strength,
                additional_arcs=highway.additional_arcs,
            )
            build_route_visualization(
                self._scene_root, samples,
                name=f"route-{highway.instance_id}",
            )
        self._highlight_selected()

    def _clear_preview(self) -> None:
        for picker in self._picker_nodes:
            self._pick_traverser.removeCollider(picker)
            picker.removeNode()
        self._picker_nodes.clear()
        self._visual_nodes.clear()
        self._gizmo_root = None
        self._gizmo_drag = None
        if self._scene_root is not None and not self._scene_root.isEmpty():
            self._scene_root.removeNode()
        self._scene_root = None
        self._skybox = None

    def _draw_preview_grid(self, parent: NodePath) -> None:
        lines = LineSegs("map-editor-xy-grid")
        lines.setThickness(1.0)
        lines.setColor(Vec4(0.25, 0.34, 0.33, 0.45))
        for coordinate in range(-250, 251, 10):
            lines.moveTo(-250, coordinate, -1)
            lines.drawTo(250, coordinate, -1)
            lines.moveTo(coordinate, -250, -1)
            lines.drawTo(coordinate, 250, -1)
        grid = parent.attachNewNode(lines.create())
        grid.setLightOff(1)
        grid.setDepthWrite(False)

    def _add_picker(self, parent: NodePath, instance_id: str, radius: float) -> None:
        collision = CollisionNode(f"pick-{instance_id}")
        collision.setFromCollideMask(0)
        collision.setIntoCollideMask(0x2)
        collision.addSolid(CollisionSphere(0, 0, 0, max(float(radius), 0.5)))
        path = parent.attachNewNode(collision)
        self._picker_nodes.append(path)

    def _update_gizmo(self) -> None:
        if self._gizmo_root is not None and not self._gizmo_root.isEmpty():
            self._gizmo_root.removeNode()
        self._gizmo_root = None
        if (
            self.mode != "map"
            or self._scene_root is None
            or self.state.selected_object_id is None
            or self._selected_kind not in {"asteroid", "gate"}
        ):
            return
        selected = self._visual_nodes.get(self.state.selected_object_id)
        if selected is None:
            return
        length = min(120.0, max(16.0, self._camera_distance * 0.12))
        self._gizmo_root = self._scene_root.attachNewNode("editor-translate-gizmo")
        self._gizmo_root.setPos(self._scene_root, selected.getPos(self._scene_root))
        axes = (
            ("x", Vec3(1, 0, 0), Vec3(0, 1, 0), Vec4(0.96, 0.3, 0.25, 1)),
            ("y", Vec3(0, 1, 0), Vec3(0, 0, 1), Vec4(0.35, 0.88, 0.48, 1)),
            ("z", Vec3(0, 0, 1), Vec3(1, 0, 0), Vec4(0.34, 0.62, 1, 1)),
        )
        for axis_name, direction, perpendicular, color in axes:
            lines = LineSegs(f"editor-gizmo-{axis_name}")
            lines.setThickness(4.0)
            lines.setColor(color)
            tip = direction * length
            head = direction * (length * 0.78)
            side = perpendicular * (length * 0.055)
            lines.moveTo(0, 0, 0)
            lines.drawTo(tip)
            lines.moveTo(tip)
            lines.drawTo(head + side)
            lines.moveTo(tip)
            lines.drawTo(head - side)
            self._gizmo_root.attachNewNode(lines.create()).setLightOff(1)

            handle = CollisionNode(f"editor-gizmo-handle-{axis_name}")
            handle.setFromCollideMask(0)
            handle.setIntoCollideMask(0x4)
            handle.addSolid(CollisionSphere(*tip, length * 0.12))
            handle_path = self._gizmo_root.attachNewNode(handle)
            handle_path.setPythonTag("editor-gizmo-axis", axis_name)

    def _project_to_viewport(self, world_position: Vec3) -> tuple[float, float] | None:
        camera_position = self.cam.getRelativePoint(self.render, world_position)
        projected = Point2()
        if not self.camNode.getLens().project(camera_position, projected):
            return None
        width = max(self.win.getXSize(), 1)
        height = max(self.win.getYSize(), 1)
        return ((projected.x + 1.0) * width * 0.5, (1.0 - projected.y) * height * 0.5)

    def _mouse_pixel_position(self) -> tuple[float, float]:
        mouse = self.mouseWatcherNode.getMouse()
        return (
            (mouse.x + 1.0) * max(self.win.getXSize(), 1) * 0.5,
            (1.0 - mouse.y) * max(self.win.getYSize(), 1) * 0.5,
        )

    def _begin_gizmo_drag(self, axis_name: str) -> bool:
        instance_id = self.state.selected_object_id
        if instance_id is None or self._scene_root is None or not self.mouseWatcherNode.hasMouse():
            return False
        if self._selected_kind not in {"asteroid", "gate"}:
            return False
        node = self._visual_nodes.get(instance_id)
        if node is None:
            return False
        axis = {"x": Vec3(1, 0, 0), "y": Vec3(0, 1, 0), "z": Vec3(0, 0, 1)}[axis_name]
        start_position = node.getPos(self.render)
        screen_start = self._project_to_viewport(start_position)
        screen_end = self._project_to_viewport(start_position + axis)
        if screen_start is None or screen_end is None:
            return False
        screen_axis = (screen_end[0] - screen_start[0], screen_end[1] - screen_start[1])
        if screen_axis[0] * screen_axis[0] + screen_axis[1] * screen_axis[1] < 0.01:
            return False
        self._gizmo_drag = {
            "instance_id": instance_id,
            "axis": axis,
            "screen_axis": screen_axis,
            "start_mouse": self._mouse_pixel_position(),
            "start_position": Vec3(start_position),
        }
        self._held_camera_keys.clear()
        return True

    def _update_gizmo_drag(self) -> None:
        drag = self._gizmo_drag
        if drag is None or self._scene_root is None:
            return
        mouse_x, mouse_y = self._mouse_pixel_position()
        delta_x = mouse_x - drag["start_mouse"][0]
        delta_y = mouse_y - drag["start_mouse"][1]
        axis_x, axis_y = drag["screen_axis"]
        pixels_squared = axis_x * axis_x + axis_y * axis_y
        distance = (delta_x * axis_x + delta_y * axis_y) / pixels_squared
        position = drag["start_position"] + drag["axis"] * distance
        node = self._visual_nodes.get(drag["instance_id"])
        if node is None:
            return
        node.setPos(self.render, position)
        if self._gizmo_root is not None and not self._gizmo_root.isEmpty():
            self._gizmo_root.setPos(self._scene_root, node.getPos(self._scene_root))

    def _end_gizmo_drag(self) -> None:
        drag = self._gizmo_drag
        self._gizmo_drag = None
        if drag is None or self._scene_root is None:
            return
        node = self._visual_nodes.get(drag["instance_id"])
        if node is None:
            return
        position = tuple(float(value) for value in node.getPos(self._scene_root))
        position = self._snap_position(position)
        initial = tuple(float(value) for value in drag["start_position"])
        if all(abs(left - right) < 1e-5 for left, right in zip(position, initial)):
            self._update_gizmo()
            return
        document = self.state.get_map(self.state.selected_map_id)
        instance_id = drag["instance_id"]
        try:
            if self._selected_kind == "asteroid":
                asteroids = tuple(
                    replace(item, position=position) if item.instance_id == instance_id else item
                    for item in document.asteroids
                )
                changed = replace(document, asteroids=asteroids)
            else:
                highways = tuple(
                    replace(
                        highway,
                        gates=tuple(
                            replace(gate, position=position) if gate.instance_id == instance_id else gate
                            for gate in highway.gates
                        ),
                    )
                    for highway in document.highways
                )
                changed = replace(document, highways=highways)
            self.state.update_map(changed, "Instanz verschieben")
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _pick_instance(self) -> None:
        if self.mode != "map" or not self.mouseWatcherNode.hasMouse():
            return
        mouse = self.mouseWatcherNode.getMouse()
        self._ray_path.node().modifySolid(0).setFromLens(self.camNode, mouse.x, mouse.y)
        self._pick_queue.clearEntries()
        if self._scene_root is None:
            return
        self._pick_traverser.traverse(self._scene_root)
        if not self._pick_queue.getNumEntries():
            return
        self._pick_queue.sortEntries()
        path = self._pick_queue.getEntry(0).getIntoNodePath()
        gizmo_axis = path.findNetPythonTag("editor-gizmo-axis")
        if not gizmo_axis.isEmpty() and self._begin_gizmo_drag(
            gizmo_axis.getPythonTag("editor-gizmo-axis")
        ):
            return
        instance = path.findNetPythonTag("map-instance-id")
        if not instance.isEmpty():
            self._select_instance(instance.getPythonTag("map-instance-id"))

    def _highlight_selected(self) -> None:
        for instance_id, node in self._visual_nodes.items():
            if instance_id == self.state.selected_object_id:
                node.setColorScale(1.0, 0.82, 0.43, 1.0)
            else:
                node.clearColorScale()
        self._update_gizmo()

    def _refresh_all(self) -> None:
        self._refresh_tree()
        self._draw_galaxy()
        self._refresh_inspector()
        if self.mode == "map" and self.state.selected_map_id is not None:
            self._render_map(self.state.get_map(self.state.selected_map_id))
        self._update_status()

    def _refresh_tree(self) -> None:
        selected = self.object_tree.selection()
        selected_iid = selected[0] if selected else None
        self.object_tree.delete(*self.object_tree.get_children())
        self._tree_records.clear()
        self._instance_items.clear()
        if self.mode == "galaxy":
            for document in self.state.maps:
                iid = f"map|{document.id}"
                dirty = " *" if document.id in self.state.dirty_map_ids else ""
                self.object_tree.insert("", "end", iid=iid, text=f"{document.name}{dirty}")
                self._tree_records[iid] = ("map", document.id, None)
        elif self.state.selected_map_id is not None:
            document = self.state.get_map(self.state.selected_map_id)
            root_iid = f"map|{document.id}"
            self.object_tree.insert("", "end", iid=root_iid, text=document.name, open=True)
            self._tree_records[root_iid] = ("map", document.id, None)
            for asteroid in document.asteroids:
                iid = f"asteroid|{asteroid.instance_id}"
                self.object_tree.insert(root_iid, "end", iid=iid, text=f"Asteroid: {asteroid.instance_id}")
                self._tree_records[iid] = ("asteroid", document.id, asteroid.instance_id)
                self._instance_items[asteroid.instance_id] = iid
            for highway in document.highways:
                iid = f"highway|{highway.instance_id}"
                self.object_tree.insert(root_iid, "end", iid=iid, text=f"Highway: {highway.instance_id}", open=True)
                self._tree_records[iid] = ("highway", document.id, highway.instance_id)
                self._instance_items[highway.instance_id] = iid
                for gate in highway.gates:
                    gate_iid = f"gate|{gate.instance_id}"
                    self.object_tree.insert(iid, "end", iid=gate_iid, text=f"Gate: {gate.instance_id}")
                    self._tree_records[gate_iid] = ("gate", document.id, gate.instance_id)
                    self._instance_items[gate.instance_id] = gate_iid
        target = selected_iid
        if target not in self._tree_records:
            if self.mode == "map" and self.state.selected_object_id:
                target = self._instance_items.get(self.state.selected_object_id)
            elif self.state.selected_map_id is not None:
                target = f"map|{self.state.selected_map_id}"
        if target in self._tree_records:
            self.object_tree.selection_set(target)
            self.object_tree.focus(target)
            self._selected_kind, _map_id, object_id = self._tree_records[target]
            self._selected_id = object_id or _map_id

    def _on_tree_selected(self, _event=None) -> None:
        if self._tree_select_job is not None:
            self.root.after_cancel(self._tree_select_job)
        self._tree_select_job = self.root.after_idle(self._apply_tree_selection)

    def _apply_tree_selection(self) -> None:
        self._tree_select_job = None
        selection = self.object_tree.selection()
        if not selection or selection[0] not in self._tree_records:
            return
        kind, map_id, object_id = self._tree_records[selection[0]]
        selected_id = object_id or map_id
        if (
            self.state.selected_map_id == map_id
            and self.state.selected_object_id == object_id
            and self._selected_kind == kind
            and self._selected_id == selected_id
        ):
            return
        if self.state.selected_map_id != map_id:
            self.state.select_map(map_id)
        self._selected_kind = kind
        self._selected_id = selected_id
        if object_id is not None:
            self.state.select_object(object_id)
            self.selected_visible.set(object_id not in self._hidden_instance_ids)
        else:
            self.state.select_object(None)
            self.selected_visible.set(True)
        self._refresh_inspector()
        self._highlight_selected()
        if self.mode == "galaxy":
            self._draw_galaxy()

    def _select_instance(self, instance_id: str) -> None:
        iid = self._instance_items.get(instance_id)
        if iid is None:
            return
        self.object_tree.selection_set(iid)
        self.object_tree.focus(iid)
        self.object_tree.see(iid)
        self._apply_tree_selection()

    def _draw_galaxy(self) -> None:
        canvas = self.galaxy_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 1)
        height = max(canvas.winfo_height(), 1)
        spacing = 72.0 * self.galaxy_zoom
        origin_x = width * 0.5 + self.galaxy_pan[0]
        origin_y = height * 0.5 + self.galaxy_pan[1]
        extent_x = int(width / spacing) + 2
        extent_y = int(height / spacing) + 2
        for offset in range(-extent_x, extent_x + 1):
            x = origin_x + offset * spacing
            color = "#4e5d56" if offset == 0 else "#273430"
            canvas.create_line(x, 0, x, height, fill=color, tags="grid")
        for offset in range(-extent_y, extent_y + 1):
            y = origin_y + offset * spacing
            color = "#4e5d56" if offset == 0 else "#273430"
            canvas.create_line(0, y, width, y, fill=color, tags="grid")
        canvas.create_text(
            14, 14, anchor="nw", fill="#b8c7bd",
            text="GALAXY GRID  |  X / Y cells; Z shown per map",
            font=("Segoe UI", 10, "bold"),
        )
        for document in self.state.maps:
            grid_x, grid_y, grid_z = document.galaxy_position
            x = origin_x + grid_x * spacing
            y = origin_y - grid_y * spacing
            selected = document.id == self.state.selected_map_id
            fill = "#d0a55a" if selected else "#5da99b"
            outline = "#f3d18b" if selected else "#a2d7c6"
            tag = f"map_{document.id}"
            canvas.create_oval(x - 10, y - 10, x + 10, y + 10, fill=fill, outline=outline, width=2, tags=(tag,))
            canvas.create_text(x + 16, y - 3, anchor="w", fill="#e4ece6", text=document.name, tags=(tag,))
            canvas.create_text(x + 16, y + 14, anchor="w", fill="#99aaa0", text=f"({grid_x}, {grid_y}, {grid_z})", tags=(tag,))
            canvas.tag_bind(tag, "<Button-1>", lambda _event, mid=document.id: self._select_map(mid))

    def _begin_pan(self, event) -> None:
        self._pan_start = (event.x, event.y)

    def _drag_pan(self, event) -> None:
        if self._pan_start is None:
            return
        self.galaxy_pan[0] += event.x - self._pan_start[0]
        self.galaxy_pan[1] += event.y - self._pan_start[1]
        self._pan_start = (event.x, event.y)
        self._draw_galaxy()

    def _galaxy_wheel(self, event) -> None:
        self.galaxy_zoom = min(2.5, max(0.35, self.galaxy_zoom * (1.12 if event.delta > 0 else 0.89)))
        self._draw_galaxy()

    def _select_map(self, map_id: str) -> None:
        self.state.select_map(map_id)
        self._selected_kind = "map"
        self._selected_id = map_id
        self._refresh_all()

    def _refresh_inspector(self) -> None:
        for child in self.inspector.winfo_children():
            child.destroy()
        self._form = {}
        if self.state.selected_map_id is None:
            tk.Label(self.inspector, text="Keine Map vorhanden", background="#252d2b", foreground="#c1ccc4").pack(anchor="w")
            return
        document = self.state.get_map(self.state.selected_map_id)
        if self.mode == "galaxy" or self._selected_kind == "map":
            self._add_map_form(document)
        elif self._selected_kind == "asteroid":
            item = next(item for item in document.asteroids if item.instance_id == self._selected_id)
            self._add_heading(f"Asteroid  {item.instance_id}")
            self._add_combo("Asset", "asset_id", item.asset_id, self._asset_ids("asteroid"))
            definition = load_asteroid_definition(self.project_root, item.asset_id)
            self._add_asset_details(
                f"{definition.name}\n{definition.model_path.relative_to(self.project_root).as_posix()}\n"
                f"Collision radius: {definition.configs['collision_radius']:g} m\n"
                f"Maximum hull: {definition.configs['damage']['maximum_hull']:g}"
            )
            for label, axis, value in zip(("X m", "Y m", "Z m"), "xyz", item.position):
                self._add_entry(label, axis, value)
            self._add_apply_button("Asteroid anwenden")
        elif self._selected_kind == "highway":
            item = next(item for item in document.highways if item.instance_id == self._selected_id)
            self._add_heading(f"Highway  {item.instance_id}")
            self._add_combo("Gate Asset", "gate_asset_id", item.gate_asset_id, self._asset_ids("highway"))
            self._add_gate_asset_details(item.gate_asset_id)
            for label, key, value in (
                ("Max Speed", "max_speed", item.max_speed),
                ("Acceleration", "acceleration", item.acceleration),
                ("Gate Straight", "gate_straight_length", item.gate_straight_length),
                ("Curve Strength", "curve_strength", item.curve_strength),
                ("Additional Arcs", "additional_arcs", item.additional_arcs),
            ):
                self._add_entry(label, key, value)
            self._add_apply_button("Highway anwenden")
        elif self._selected_kind == "gate":
            highway, item = self._find_gate(document, self._selected_id)
            self._add_heading(f"Highway Gate  {item.instance_id}")
            self._add_gate_asset_details(highway.gate_asset_id)
            for label, key, value in zip(
                ("X m", "Y m", "Z m", "Heading", "Pitch", "Roll"),
                ("x", "y", "z", "heading", "pitch", "roll"),
                (*item.position, *item.rotation_degrees),
            ):
                self._add_entry(label, key, value)
            self._add_heading(f"Route: {highway.instance_id}")
            self._add_apply_button("Gate anwenden")

    def _add_map_form(self, document: MapDocument) -> None:
        self._add_heading(f"Map  {document.id}")
        self._add_entry("Name", "name", document.name)
        for label, axis, value in zip(("Galaxy X", "Galaxy Y", "Galaxy Z"), "xyz", document.galaxy_position):
            self._add_entry(label, axis, value)
        skyboxes = ["None"] + [
            path.relative_to(self.project_root).as_posix()
            for path in sorted((self.project_root / "content/textures/skyboxes").glob("*.png"))
        ]
        current_skybox = document.skybox or "None"
        self._add_combo("Skybox", "skybox", current_skybox, skyboxes)
        self._add_apply_button("Map anwenden")

    def _add_heading(self, text: str) -> None:
        tk.Label(
            self.inspector, text=text, anchor="w", background="#252d2b",
            foreground="#d0a55a", font=("Segoe UI", 10, "bold"),
            wraplength=260, justify="left",
        ).pack(fill="x", pady=(7, 5))

    def _add_gate_asset_details(self, asset_id: str) -> None:
        definition = load_highway_gate_definition(self.project_root, asset_id)
        self._add_asset_details(
            f"{definition.name}\n{definition.model_path.relative_to(self.project_root).as_posix()}\n"
            f"Passage radius: {definition.passage_radius:g} m\n"
            f"Capture radius: {definition.capture_radius:g} m"
        )

    def _add_asset_details(self, text: str) -> None:
        tk.Label(
            self.inspector,
            text=text,
            anchor="w",
            justify="left",
            wraplength=260,
            background="#252d2b",
            foreground="#9fb5a8",
            font=("Segoe UI", 9),
        ).pack(fill="x", pady=(2, 8))

    def _add_entry(self, label: str, key: str, value) -> None:
        row = tk.Frame(self.inspector, background="#252d2b")
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, width=15, anchor="w", background="#252d2b", foreground="#bdc8c0").pack(side="left")
        variable = tk.StringVar(value=str(value))
        entry = ttk.Entry(row, textvariable=variable, takefocus=True)
        entry.pack(side="right", fill="x", expand=True)
        entry.bind("<Button-1>", self._focus_text_field, add="+")
        self._form[key] = variable

    def _add_combo(self, label: str, key: str, value: str, options: tuple[str, ...] | list[str]) -> None:
        row = tk.Frame(self.inspector, background="#252d2b")
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, width=15, anchor="w", background="#252d2b", foreground="#bdc8c0").pack(side="left")
        variable = tk.StringVar(value=value)
        combo = ttk.Combobox(
            row, textvariable=variable, values=options, state="readonly", takefocus=True
        )
        combo.pack(side="right", fill="x", expand=True)
        combo.bind("<Button-1>", self._focus_text_field, add="+")
        self._form[key] = variable

    def _focus_text_field(self, event) -> None:
        self._held_camera_keys.clear()
        self._orbit_last = None
        event.widget.after_idle(event.widget.focus_force)

    def _add_apply_button(self, label: str) -> None:
        ttk.Button(self.inspector, text=label, command=self._apply_inspector).pack(anchor="e", pady=10)

    def _snap_position(self, position: tuple[float, float, float]) -> tuple[float, float, float]:
        if not self.snap_enabled.get():
            return position
        step = float(self.snap_step.get())
        return tuple(round(value / step) * step for value in position)

    def _apply_inspector(self) -> None:
        try:
            document = self.state.get_map(self.state.selected_map_id)
            if self.mode == "galaxy" or self._selected_kind == "map":
                name = self._form["name"].get().strip()
                if not name:
                    raise ValueError("Map-Name darf nicht leer sein")
                position = tuple(int(self._form[axis].get()) for axis in "xyz")
                skybox_value = self._form["skybox"].get()
                document = replace(
                    document,
                    name=name,
                    galaxy_position=position,
                    skybox=None if skybox_value == "None" else skybox_value,
                )
                label = "Map-Eigenschaften ändern"
            elif self._selected_kind == "asteroid":
                object_id = self._selected_id
                position = self._snap_position(
                    tuple(float(self._form[axis].get()) for axis in "xyz")
                )
                asteroid = next(item for item in document.asteroids if item.instance_id == object_id)
                changed = replace(asteroid, asset_id=self._form["asset_id"].get(), position=position)
                document = replace(document, asteroids=tuple(changed if item.instance_id == object_id else item for item in document.asteroids))
                label = "Asteroid ändern"
            elif self._selected_kind == "highway":
                object_id = self._selected_id
                highway = next(item for item in document.highways if item.instance_id == object_id)
                arcs_text = self._form["additional_arcs"].get()
                if not re.fullmatch(r"[0-9]+", arcs_text):
                    raise ValueError("Additional Arcs muss eine nichtnegative Ganzzahl sein")
                changed = replace(
                    highway,
                    gate_asset_id=self._form["gate_asset_id"].get(),
                    max_speed=float(self._form["max_speed"].get()),
                    acceleration=float(self._form["acceleration"].get()),
                    gate_straight_length=float(self._form["gate_straight_length"].get()),
                    curve_strength=float(self._form["curve_strength"].get()),
                    additional_arcs=int(arcs_text),
                )
                document = replace(document, highways=tuple(changed if item.instance_id == object_id else item for item in document.highways))
                label = "Highway ändern"
            else:
                object_id = self._selected_id
                gate = MapHighwayGate(
                    object_id,
                    self._snap_position(
                        tuple(float(self._form[axis].get()) for axis in "xyz")
                    ),
                    tuple(float(self._form[key].get()) for key in ("heading", "pitch", "roll")),
                )
                highways = []
                for highway in document.highways:
                    gates = tuple(gate if item.instance_id == object_id else item for item in highway.gates)
                    highways.append(replace(highway, gates=gates))
                document = replace(document, highways=tuple(highways))
                label = "Gate-Transform ändern"
            self.state.update_map(document, label)
            self._refresh_all()
            self.status_var.set(f"{label} (ungespeichert)")
        except (ValueError, KeyError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _asset_ids(self, asset_type: str) -> tuple[str, ...]:
        if asset_type == "asteroid":
            root = self.project_root / "assets" / "asteroids"
        else:
            root = self.project_root / "assets" / "infrastructure" / "highway_gates"
        return tuple(sorted(path.name for path in root.iterdir() if path.is_dir()))

    @staticmethod
    def _find_gate(document: MapDocument, instance_id: str | None) -> tuple[MapHighway, MapHighwayGate]:
        for highway in document.highways:
            for gate in highway.gates:
                if gate.instance_id == instance_id:
                    return highway, gate
        raise KeyError(instance_id)

    def _new_map(self) -> None:
        used_ids = {document.id for document in self.state.maps}
        base = re.sub(r"[^a-z0-9]+", "_", "new_map").strip("_") or "map"
        map_id = base
        suffix = 2
        while map_id in used_ids:
            map_id = f"{base}_{suffix}"
            suffix += 1
        occupied = {document.galaxy_position[:2] for document in self.state.maps}
        x = 0
        while (x, 0) in occupied:
            x += 1
        document = MapDocument(
            id=map_id, name="New Map", faction_id=None, visible_by_default=True,
            galaxy_position=(x, 0, 0), fields=(), stargates=(), stations=(),
            asteroids=(), highways=(),
        )
        try:
            self.state.create_map(document)
            self._selected_kind, self._selected_id = "map", map_id
            self._refresh_all()
            self.status_var.set(f"Map '{map_id}' erstellt (ungespeichert)")
        except (ValueError, MapRepositoryError, AssetLoadError) as error:
            self._show_error(str(error))

    def _delete_map(self) -> None:
        map_id = self.state.selected_map_id
        if map_id is None:
            return
        document = self.state.get_map(map_id)
        if not messagebox.askyesno("Map löschen", f"'{document.name}' aus dem Projekt entfernen?", parent=self.root):
            return
        try:
            self.state.delete_map(map_id)
            self._selected_kind = "map"
            self._selected_id = self.state.selected_map_id
            self._refresh_all()
            self.status_var.set(f"Map '{map_id}' gelöscht (ungespeichert)")
        except (ValueError, MapRepositoryError, AssetLoadError) as error:
            self._show_error(str(error))

    def _open_map(self) -> None:
        if self.state.selected_map_id is None:
            self._show_error("Zuerst eine Map auswählen oder erstellen")
            return
        self.mode = "map"
        self.galaxy_canvas.pack_forget()
        self.viewport.pack(fill="both", expand=True)
        self._selected_kind, self._selected_id = "map", self.state.selected_map_id
        self._refresh_all()
        self._focus_camera()
        self._set_camera_mode("top")

    def _show_galaxy(self) -> None:
        self.mode = "galaxy"
        self.viewport.pack_forget()
        self.galaxy_canvas.pack(fill="both", expand=True)
        self.state.select_object(None)
        self._selected_kind, self._selected_id = "map", self.state.selected_map_id
        self._refresh_all()

    def _add_asteroid(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        document = self.state.get_map(self.state.selected_map_id)
        assets = self._asset_ids("asteroid")
        if not assets:
            self._show_error("Kein Asteroiden-Asset vorhanden")
            return
        instance_id = self._next_instance_id("asteroid", self._all_instance_ids(document))
        item = MapAsteroid(instance_id, assets[0], (0.0, 40.0, 0.0))
        try:
            self.state.update_map(replace(document, asteroids=(*document.asteroids, item)), "Asteroid erstellen")
            self.state.select_object(instance_id)
            self._selected_kind, self._selected_id = "asteroid", instance_id
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _add_highway(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        document = self.state.get_map(self.state.selected_map_id)
        assets = self._asset_ids("highway")
        if not assets:
            self._show_error("Kein Highway-Gate-Asset vorhanden")
            return
        used = self._all_instance_ids(document)
        highway_id = self._next_instance_id("highway", used)
        gate_a_id = self._next_instance_id(f"{highway_id}_gate", used)
        used.add(gate_a_id)
        gate_b_id = self._next_instance_id(f"{highway_id}_gate", used)
        gates = (
            MapHighwayGate(gate_a_id, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            MapHighwayGate(gate_b_id, (0.0, 100.0, 0.0), (0.0, 0.0, 0.0)),
        )
        highway = MapHighway(
            highway_id, assets[0], 800.0, 20.0, gates,
            default_highway_gate_straight_length(), 1.0, 0,
        )
        try:
            self.state.update_map(replace(document, highways=(*document.highways, highway)), "Highway erstellen")
            self.state.select_object(highway_id)
            self._selected_kind, self._selected_id = "highway", highway_id
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _add_gate(self) -> None:
        if self.mode != "map" or self._selected_kind not in {"highway", "gate"}:
            return
        document = self.state.get_map(self.state.selected_map_id)
        selected_highway_id = self._selected_id
        if self._selected_kind == "gate":
            selected_highway_id = self._find_gate(document, self._selected_id)[0].instance_id
        highway = next(item for item in document.highways if item.instance_id == selected_highway_id)
        used = self._all_instance_ids(document)
        gate_id = self._next_instance_id(f"{highway.instance_id}_gate", used)
        last = highway.gates[-1]
        position = (last.position[0], last.position[1] + 100.0, last.position[2])
        gate = MapHighwayGate(gate_id, position, last.rotation_degrees)
        changed = replace(highway, gates=(*highway.gates, gate))
        try:
            self._replace_highway(document, changed, "Highway-Gate erstellen")
            self.state.select_object(gate_id)
            self._selected_kind, self._selected_id = "gate", gate_id
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _delete_object(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None or self._selected_kind == "map":
            return
        document = self.state.get_map(self.state.selected_map_id)
        object_id = self._selected_id
        try:
            if self._selected_kind == "asteroid":
                changed = replace(document, asteroids=tuple(item for item in document.asteroids if item.instance_id != object_id))
                self.state.update_map(changed, "Asteroid löschen")
            elif self._selected_kind == "highway":
                changed = replace(document, highways=tuple(item for item in document.highways if item.instance_id != object_id))
                self.state.update_map(changed, "Highway löschen")
            else:
                highway, _gate = self._find_gate(document, object_id)
                if len(highway.gates) <= 2:
                    raise ValueError("Ein Highway benötigt mindestens zwei Gates")
                changed_highway = replace(
                    highway, gates=tuple(gate for gate in highway.gates if gate.instance_id != object_id)
                )
                self._replace_highway(document, changed_highway, "Highway-Gate löschen")
            self.state.select_object(None)
            self._selected_kind, self._selected_id = "map", document.id
            self._refresh_all()
        except (ValueError, KeyError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _move_gate(self, direction: int) -> None:
        if self.mode != "map" or self._selected_kind != "gate":
            return
        document = self.state.get_map(self.state.selected_map_id)
        highway, _gate = self._find_gate(document, self._selected_id)
        gates = list(highway.gates)
        index = next(index for index, gate in enumerate(gates) if gate.instance_id == self._selected_id)
        target = index + direction
        if not 0 <= target < len(gates):
            return
        gates[index], gates[target] = gates[target], gates[index]
        try:
            self._replace_highway(document, replace(highway, gates=tuple(gates)), "Gate-Reihenfolge ändern")
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _replace_highway(self, document: MapDocument, highway: MapHighway, label: str) -> None:
        changed = replace(
            document,
            highways=tuple(highway if item.instance_id == highway.instance_id else item for item in document.highways),
        )
        self.state.update_map(changed, label)

    @staticmethod
    def _all_instance_ids(document: MapDocument) -> set[str]:
        return (
            {item.instance_id for item in document.asteroids}
            | {highway.instance_id for highway in document.highways}
            | {gate.instance_id for highway in document.highways for gate in highway.gates}
        )

    @staticmethod
    def _next_instance_id(prefix: str, existing: set[str]) -> str:
        index = 1
        while f"{prefix}_{index:03d}" in existing:
            index += 1
        return f"{prefix}_{index:03d}"

    def _undo(self) -> None:
        if self.state.can_undo:
            self.state.undo()
            self._refresh_all()

    def _redo(self) -> None:
        if self.state.can_redo:
            self.state.redo()
            self._refresh_all()

    def _save_all(self) -> None:
        try:
            dirty_ids = self.state.dirty_map_ids
            if not dirty_ids:
                self.status_var.set("Keine ungespeicherten Änderungen")
                return
            save_map_catalog_atomic(self.project_root, self.state.maps)
            current_ids = {document.id for document in self.state.maps}
            for map_id in dirty_ids:
                if map_id in current_ids:
                    self.state.mark_saved(map_id)
                else:
                    self.state.mark_deleted_saved(map_id)
            self._refresh_all()
            self.status_var.set("Alle Änderungen gespeichert")
        except (MapRepositoryError, AssetLoadError, OSError) as error:
            self._show_error(str(error))

    def _reload_all(self) -> None:
        if self.state.is_dirty and not messagebox.askyesno(
            "Ungespeicherte Änderungen",
            "Alle ungespeicherten Änderungen verwerfen und Maps neu laden?",
            parent=self.root,
        ):
            return
        try:
            catalog = load_map_catalog(self.project_root)
            selected_map_id = self.state.selected_map_id
            self._clear_preview()
            self.state = EditorState(self.project_root, catalog)
            if selected_map_id in {document.id for document in catalog}:
                self.state.select_map(selected_map_id)
            self._selected_kind = "map"
            self._selected_id = self.state.selected_map_id
            self._refresh_all()
            self.status_var.set("Maps aus Projektdateien neu geladen")
        except (MapRepositoryError, AssetLoadError) as error:
            self._show_error(str(error))

    def _update_status(self) -> None:
        if self.state.is_dirty:
            self.root.title("Space Map Editor *")
            dirty = ", ".join(sorted(self.state.dirty_map_ids))
            self.status_var.set(f"Ungespeichert: {dirty}")
        else:
            self.root.title("Space Map Editor")

    def _focus_camera(self) -> None:
        if self.state.selected_map_id is None:
            self._camera_target = Vec3(0, 0, 0)
            return
        document = self.state.get_map(self.state.selected_map_id)
        points = [Vec3(*item.position) for item in document.asteroids]
        points.extend(Vec3(*gate.position) for highway in document.highways for gate in highway.gates)
        if points:
            total = Vec3(0, 0, 0)
            for point in points:
                total += point
            self._camera_target = total / len(points)
        else:
            self._camera_target = Vec3(0, 0, 0)

    def _focus_selection(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        document = self.state.get_map(self.state.selected_map_id)
        instance_id = self.state.selected_object_id
        if instance_id is None:
            self._focus_camera()
        elif instance_id in self._visual_nodes and self._scene_root is not None:
            self._camera_target = self._visual_nodes[instance_id].getPos(self._scene_root)
        else:
            asteroid = next(
                (item for item in document.asteroids if item.instance_id == instance_id),
                None,
            )
            if asteroid is not None:
                self._camera_target = Vec3(*asteroid.position)
            else:
                _highway, gate = self._find_gate(document, instance_id)
                self._camera_target = Vec3(*gate.position)
        if self._camera_mode == "free":
            self._position_free_camera()
        else:
            self._set_camera_mode(self._camera_mode)

    def _toggle_selected_visibility(self) -> None:
        instance_id = self.state.selected_object_id
        node = self._visual_nodes.get(instance_id) if instance_id is not None else None
        if node is None:
            self.selected_visible.set(True)
            return
        if self.selected_visible.get():
            self._hidden_instance_ids.discard(instance_id)
            node.show()
        else:
            self._hidden_instance_ids.add(instance_id)
            node.hide()

    def _show_error(self, text: str) -> None:
        self.status_var.set(text)
        messagebox.showerror("Map Editor", text, parent=self.root)

    def _close(self) -> None:
        if self.state.is_dirty:
            choice = messagebox.askyesnocancel(
                "Ungespeicherte Änderungen",
                "Änderungen vor dem Schließen speichern?",
                parent=self.root,
            )
            if choice is None:
                return
            if choice:
                self._save_all()
                if self.state.is_dirty:
                    return
        self.destroy()
        self.root.destroy()


def main() -> None:
    try:
        editor = MapEditor()
    except (MapRepositoryError, AssetLoadError, ModelLoadError, RuntimeError) as error:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Map Editor konnte nicht starten", str(error), parent=root)
        root.destroy()
        raise
    editor.root.mainloop()


if __name__ == "__main__":
    main()
