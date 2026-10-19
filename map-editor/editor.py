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

from editor_state import (
    EditorState,
    delete_map_objects,
    discover_skyboxes,
    insert_gate_after,
    is_text_input_focus,
    menu_command_enabled,
    move_map_objects,
)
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
        self._refreshing_tree = False
        self._tree_selection_expected: frozenset[str] = frozenset()
        self._last_opened_map_id: str | None = None
        self._galaxy_drag: dict | None = None
        self._galaxy_selection_box = None
        self._viewport_selection_box = None
        self._viewport_drag: dict | None = None
        self._last_mouse_modifiers = (False, False)
        self._menu_refs: dict[str, tk.Menu] = {}
        self._objects_menu_attached = False
        self._resize_job: str | None = None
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
        self.show_grid = tk.BooleanVar(value=True)
        self.selected_visible = tk.BooleanVar(value=True)
        self._skybox_choices = self._discover_skyboxes()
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
        self.accept("mouse1-up", self._end_mouse_drag)
        self.accept("control", self._set_mouse_modifier, [0, True])
        self.accept("control-up", self._set_mouse_modifier, [0, False])
        self.accept("shift", self._set_mouse_modifier, [1, True])
        self.accept("shift-up", self._set_mouse_modifier, [1, False])
        self.accept("wheel_up", self._zoom_view, [-1])
        self.accept("wheel_down", self._zoom_view, [1])
        for key in "wasd":
            self.accept(key, self._set_camera_key, [key, True])
            self.accept(f"{key}-up", self._set_camera_key, [key, False])
        self.viewport.bind("<Configure>", self._resize_viewport)
        self.root.bind_all("<KeyPress>", self._dispatch_shortcut, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh_all()
        self.root.after(16, self._step_panda)

    def _build_ui(self) -> None:
        self.root.configure(background="#202625")
        self._build_menus()
        self.command_bar = tk.Frame(self.root, background="#252d2b", padx=10, pady=6)
        self.command_bar.pack(fill="x")
        self.selection_heading = tk.Label(
            self.command_bar, text="", anchor="w", background="#252d2b",
            foreground="#d0a55a", font=("Segoe UI", 10, "bold"),
        )
        self.selection_heading.pack(side="left", fill="x", expand=True)
        self.open_map_button = ttk.Button(self.command_bar, text="Open Map", command=self._open_map)
        self.open_map_button.pack(side="right")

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
        self.object_tree = ttk.Treeview(left, show="tree", selectmode="extended")
        self.object_tree.pack(fill="both", expand=True, padx=7, pady=(0, 8))
        self.object_tree.bind("<Button-1>", self._tree_click, add="+")
        self.object_tree.bind("<Double-Button-1>", self._tree_double_click, add="+")
        self.object_tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        self.galaxy_canvas = tk.Canvas(
            center, background="#10191a", highlightthickness=0, borderwidth=0,
        )
        self.galaxy_canvas.bind("<Configure>", lambda _event: self._draw_galaxy())
        self.galaxy_canvas.bind("<Button-1>", self._galaxy_press)
        self.galaxy_canvas.bind("<B1-Motion>", self._galaxy_motion)
        self.galaxy_canvas.bind("<ButtonRelease-1>", self._galaxy_release)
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

    def _build_menus(self) -> None:
        menubar = tk.Menu(self.root)
        file_menu = tk.Menu(menubar, tearoff=False)
        file_menu.add_command(label="New Map", command=self._new_map, accelerator="Ctrl+N")
        file_menu.add_command(label="Reload", command=self._reload_all, accelerator="Ctrl+R")
        file_menu.add_command(label="Save", command=self._save_all, accelerator="Ctrl+S")
        menubar.add_cascade(label="File", menu=file_menu)
        edit_menu = tk.Menu(menubar, tearoff=False)
        edit_menu.add_command(label="Undo", command=self._undo, accelerator="Ctrl+Z")
        edit_menu.add_command(label="Redo", command=self._redo, accelerator="Ctrl+Y")
        edit_menu.add_command(label="Delete", command=self._delete_selection, accelerator="Delete")
        menubar.add_cascade(label="Edit", menu=edit_menu)
        view_menu = tk.Menu(menubar, tearoff=False)
        view_menu.add_command(label="Galaxy", command=self._show_galaxy, accelerator="F1")
        view_menu.add_command(label="Map", command=self._open_last_map, accelerator="F2")
        view_menu.add_separator()
        for label, mode, shortcut in (
            ("Top", "top", "KP_5"), ("Front", "front", "KP_Up"),
            ("Side", "side", "KP_Right"), ("Free", "free", "KP_Subtract"),
        ):
            view_menu.add_command(
                label=f"{label} ({shortcut})",
                command=lambda selected_mode=mode: self._set_camera_mode(selected_mode),
            )
        view_menu.add_command(label="Focus (KP_Add)", command=self._focus_selection)
        view_menu.add_separator()
        view_menu.add_checkbutton(label="Show Grid", variable=self.show_grid, command=self._toggle_grid)
        view_menu.add_checkbutton(label="Snap", variable=self.snap_enabled)
        spacing_menu = tk.Menu(view_menu, tearoff=False)
        for value in ("0.1", "1", "10", "50"):
            spacing_menu.add_radiobutton(
                label=value, value=value, variable=self.snap_step,
                command=self._grid_spacing_changed,
            )
        view_menu.add_cascade(label="Grid spacing", menu=spacing_menu)
        view_menu.add_checkbutton(
            label="Show selected", variable=self.selected_visible,
            command=self._toggle_selected_visibility,
        )
        menubar.add_cascade(label="View", menu=view_menu)
        objects_menu = tk.Menu(menubar, tearoff=False)
        objects_menu.add_command(label="New Asteroid", command=self._add_asteroid, accelerator="Ctrl+A")
        objects_menu.add_command(label="New Highway", command=self._add_highway, accelerator="Ctrl+H")
        objects_menu.add_command(label="New Gate", command=self._add_gate, accelerator="Ctrl+G")
        self.root.configure(menu=menubar)
        self._menu_refs = {
            "file": file_menu, "edit": edit_menu, "view": view_menu,
            "objects": objects_menu, "menubar": menubar,
        }

    def _dispatch_shortcut(self, event):
        focus = self.root.focus_get()
        if is_text_input_focus(focus):
            return None
        key = event.keysym.lower()
        control = bool(event.state & 0x4)
        commands = {
            (True, "n"): self._new_map,
            (True, "r"): self._reload_all,
            (True, "s"): self._save_all,
            (True, "z"): self._undo,
            (True, "y"): self._redo,
            (True, "a"): self._add_asteroid,
            (True, "h"): self._add_highway,
            (True, "g"): self._add_gate,
            (False, "Delete"): self._delete_selection,
            (False, "F1"): self._show_galaxy,
            (False, "F2"): self._open_last_map,
            (False, "KP_5"): lambda: self._set_camera_mode("top"),
            (False, "KP_Up"): lambda: self._set_camera_mode("front"),
            (False, "KP_Right"): lambda: self._set_camera_mode("side"),
            (False, "KP_Subtract"): lambda: self._set_camera_mode("free"),
            (False, "KP_Add"): self._focus_selection,
        }
        command = commands.get((control, event.keysym if not control else key))
        if command is None or (key.startswith("kp_") and self.mode != "map"):
            return None
        command()
        return "break"

    def _refresh_menu_context(self) -> None:
        map_state = "normal" if menu_command_enabled("objects_menu", self.mode) else "disabled"
        view = self._menu_refs["view"]
        for index in (3, 4, 5, 6, 7, 9, 10, 11, 12):
            view.entryconfigure(index, state=map_state)
        self._menu_refs["objects"].entryconfigure(0, state="normal" if menu_command_enabled("new_asteroid", self.mode) else "disabled")
        self._menu_refs["objects"].entryconfigure(1, state="normal" if menu_command_enabled("new_highway", self.mode) else "disabled")
        self._menu_refs["objects"].entryconfigure(
            2, state="normal" if menu_command_enabled("new_gate", self.mode, selected_kind=self._selected_kind) else "disabled"
        )
        self._menu_refs["edit"].entryconfigure(
            2,
            state="normal" if menu_command_enabled(
                "delete", self.mode,
                selected_map_count=len(self.state.selected_map_ids),
                selected_object_count=len(self.state.selected_object_ids),
            ) else "disabled",
        )
        menubar = self._menu_refs["menubar"]
        if self.mode == "map" and not self._objects_menu_attached:
            menubar.add_cascade(label="Objects", menu=self._menu_refs["objects"])
            self._objects_menu_attached = True
        elif self.mode != "map" and self._objects_menu_attached:
            menubar.delete(3)
            self._objects_menu_attached = False
        self.open_map_button.pack_forget()
        if self.mode == "galaxy":
            self.open_map_button.pack(side="right")
            self.open_map_button.configure(state="normal" if menu_command_enabled(
                "open_map", self.mode, selected_map_count=len(self.state.selected_map_ids)
            ) else "disabled")

    def _has_deletable_selection(self) -> bool:
        if self.mode == "galaxy":
            return bool(self.state.selected_map_ids)
        return bool(self.state.selected_object_ids)

    def _delete_selection(self) -> None:
        if self.mode == "galaxy":
            self._delete_map()
        else:
            self._delete_object()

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
        if self._resize_job is not None:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after_idle(self._apply_viewport_geometry)

    def _apply_viewport_geometry(self) -> None:
        self._resize_job = None
        width, height = self.viewport.winfo_width(), self.viewport.winfo_height()
        if self.win is None or width < 2 or height < 2:
            return
        properties = WindowProperties()
        properties.setParentWindow(self.viewport.winfo_id())
        properties.setOrigin(0, 0)
        properties.setSize(width, height)
        self.win.requestProperties(properties)
        if self._camera_mode != "free":
            aspect = max(width / height, 0.1)
            size = self._camera_distance * 1.15
            self._orthographic_lens.setFilmSize(size * aspect, size)
            self._orthographic_lens.setAspectRatio(aspect)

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
        elif self._viewport_drag is not None:
            if self.mouseWatcherNode.hasMouse() and self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                self._update_viewport_drag()
            else:
                self._end_viewport_drag()
        if self._camera_mode == "free" and self.mouseWatcherNode.hasMouse() and self._viewport_drag is None and self._gizmo_drag is None:
            mouse = self.mouseWatcherNode.getMouse()
            if self.mouseWatcherNode.isButtonDown(MouseButton.three()):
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

    def _set_mouse_modifier(self, index: int, pressed: bool) -> None:
        modifiers = list(self._last_mouse_modifiers)
        modifiers[index] = pressed
        self._last_mouse_modifiers = tuple(modifiers)

    def _move_camera_from_keys(self) -> None:
        if not self._held_camera_keys or self.mode != "map" or self._gizmo_drag is not None:
            return
        try:
            focus = self.root.focus_get()
        except KeyError:
            self._held_camera_keys.clear()
            return
        if is_text_input_focus(focus):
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
        self._viewport_drag = None
        if self._viewport_selection_box is not None and not self._viewport_selection_box.isEmpty():
            self._viewport_selection_box.removeNode()
        self._viewport_selection_box = None
        if self._scene_root is not None and not self._scene_root.isEmpty():
            self._scene_root.removeNode()
        self._scene_root = None
        self._skybox = None

    def _draw_preview_grid(self, parent: NodePath) -> None:
        if not self.show_grid.get():
            return
        lines = LineSegs("map-editor-xy-grid")
        lines.setThickness(1.0)
        lines.setColor(Vec4(0.25, 0.34, 0.33, 0.45))
        spacing = float(self.snap_step.get())
        extent = spacing * 50
        for index in range(-50, 51):
            coordinate = index * spacing
            lines.moveTo(-extent, coordinate, -1)
            lines.drawTo(extent, coordinate, -1)
            lines.moveTo(coordinate, -extent, -1)
            lines.drawTo(coordinate, extent, -1)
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
        if self._camera_mode == "free":
            lens = self.camNode.getLens()
            camera_position = self.cam.getRelativePoint(self.render, selected.getPos(self.render))
            depth = max(1.0, camera_position.y)
            length = 2.0 * depth * math.tan(math.radians(lens.getFov().y * 0.5)) * 0.075
        else:
            length = self._camera_distance * 1.15 * 0.075
        length = max(0.1, length)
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
        if self._camera_mode != "free":
            camera_quat = self.camera.getQuat(self._scene_root)
            right, up = camera_quat.getRight(), camera_quat.getUp()
            center_lines = LineSegs("editor-gizmo-center")
            center_lines.setThickness(5.0)
            center_lines.setColor(Vec4(0.98, 0.92, 0.68, 1))
            extent = length * 0.12
            center_lines.moveTo(-right * extent)
            center_lines.drawTo(right * extent)
            center_lines.moveTo(-up * extent)
            center_lines.drawTo(up * extent)
            self._gizmo_root.attachNewNode(center_lines.create()).setLightOff(1)
            handle = CollisionNode("editor-gizmo-handle-view-plane")
            handle.setFromCollideMask(0)
            handle.setIntoCollideMask(0x4)
            handle.addSolid(CollisionSphere(0, 0, 0, length * 0.13))
            handle_path = self._gizmo_root.attachNewNode(handle)
            handle_path.setPythonTag("editor-gizmo-axis", "view-plane")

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
        start_positions = {
            selected_id: Vec3(self._visual_nodes[selected_id].getPos(self.render))
            for selected_id in self.state.selected_object_ids
            if selected_id in self._visual_nodes
        }
        if axis_name == "view-plane":
            camera_quat = self.camera.getQuat(self.render)
            axes = (camera_quat.getRight(), camera_quat.getUp())
        else:
            axes = ({"x": Vec3(1, 0, 0), "y": Vec3(0, 1, 0), "z": Vec3(0, 0, 1)}[axis_name],)
        start_position = node.getPos(self.render)
        screen_start = self._project_to_viewport(start_position)
        if screen_start is None:
            return False
        screen_axes = []
        for axis in axes:
            screen_end = self._project_to_viewport(start_position + axis)
            if screen_end is None:
                return False
            screen_axis = (screen_end[0] - screen_start[0], screen_end[1] - screen_start[1])
            if screen_axis[0] * screen_axis[0] + screen_axis[1] * screen_axis[1] < 0.01:
                return False
            screen_axes.append((axis, screen_axis))
        self._gizmo_drag = {
            "instance_ids": tuple(start_positions),
            "axes": tuple(screen_axes),
            "start_mouse": self._mouse_pixel_position(),
            "start_positions": start_positions,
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
        translation = Vec3(0, 0, 0)
        for axis, (axis_x, axis_y) in drag["axes"]:
            pixels_squared = axis_x * axis_x + axis_y * axis_y
            distance = (delta_x * axis_x + delta_y * axis_y) / pixels_squared
            translation += axis * distance
        for instance_id, start_position in drag["start_positions"].items():
            node = self._visual_nodes.get(instance_id)
            if node is not None:
                node.setPos(self.render, start_position + translation)
        if self._gizmo_root is not None and not self._gizmo_root.isEmpty():
            self._gizmo_root.setPos(self._scene_root, self._visual_nodes[drag["instance_ids"][0]].getPos(self._scene_root))

    def _end_gizmo_drag(self) -> None:
        drag = self._gizmo_drag
        self._gizmo_drag = None
        if drag is None or self._scene_root is None:
            return
        positions = {
            instance_id: self._snap_position(tuple(float(value) for value in self._visual_nodes[instance_id].getPos(self._scene_root)))
            for instance_id in drag["instance_ids"] if instance_id in self._visual_nodes
        }
        if all(
            all(abs(left - right) < 1e-5 for left, right in zip(positions.get(instance_id, ()), initial))
            for instance_id, initial in drag["start_positions"].items()
        ):
            self._update_gizmo()
            return
        document = self.state.get_map(self.state.selected_map_id)
        try:
            changed = self._document_with_object_positions(document, positions)
            self.state.update_map(changed, "Instanz verschieben")
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))
            self._refresh_all()

    def _end_mouse_drag(self) -> None:
        if self._gizmo_drag is not None:
            self._end_gizmo_drag()
        elif self._viewport_drag is not None:
            self._end_viewport_drag()

    def _document_with_object_positions(self, document: MapDocument, positions: dict[str, tuple[float, float, float]]) -> MapDocument:
        return move_map_objects(document, positions)

    def _pick_instance(self) -> None:
        if self.mode != "map" or not self.mouseWatcherNode.hasMouse():
            return
        self._ray_path.node().modifySolid(0).setFromLens(self.camNode, *self.mouseWatcherNode.getMouse())
        self._pick_queue.clearEntries()
        if self._scene_root is None:
            return
        self._pick_traverser.traverse(self._scene_root)
        self._pick_queue.sortEntries()
        gizmo_entry = next((
            self._pick_queue.getEntry(index)
            for index in range(self._pick_queue.getNumEntries())
            if not self._pick_queue.getEntry(index).getIntoNodePath().findNetPythonTag("editor-gizmo-axis").isEmpty()
        ), None)
        if gizmo_entry is not None:
            handle = gizmo_entry.getIntoNodePath().findNetPythonTag("editor-gizmo-axis")
            if not self._commit_inspector_before_selection():
                return
            if self._begin_gizmo_drag(handle.getPythonTag("editor-gizmo-axis")):
                return
        object_entry = next((
            self._pick_queue.getEntry(index)
            for index in range(self._pick_queue.getNumEntries())
            if not self._pick_queue.getEntry(index).getIntoNodePath().findNetPythonTag("map-instance-id").isEmpty()
        ), None)
        if object_entry is None:
            if not self._commit_inspector_before_selection():
                return
            pixel = self._mouse_pixel_position()
            self._viewport_drag = {"kind": "box", "start": pixel, "current": pixel}
            self._draw_viewport_selection_box()
            return
        instance = object_entry.getIntoNodePath().findNetPythonTag("map-instance-id")
        instance_id = instance.getPythonTag("map-instance-id")
        if not self._commit_inspector_before_selection():
            return
        modifiers = self._last_mouse_modifiers
        control, shift = modifiers
        self._select_instance(instance_id, control=control, shift=shift)
        if instance_id not in self.state.selected_object_ids:
            return
        start_positions = {
            selected_id: Vec3(self._visual_nodes[selected_id].getPos(self.render))
            for selected_id in self.state.selected_object_ids if selected_id in self._visual_nodes
        }
        self._viewport_drag = {
            "kind": "move", "start": self._mouse_pixel_position(),
            "start_positions": start_positions,
        }

    def _update_viewport_drag(self) -> None:
        drag = self._viewport_drag
        if drag is None or self._scene_root is None:
            return
        current = self._mouse_pixel_position()
        drag["current"] = current
        if drag["kind"] == "box":
            self._draw_viewport_selection_box()
            return
        dx, dy = current[0] - drag["start"][0], current[1] - drag["start"][1]
        height = max(self.win.getYSize(), 1)
        if self._camera_mode == "free":
            fov = math.radians(self.camNode.getLens().getFov().y)
            units_per_pixel = 2.0 * self._camera_distance * math.tan(fov * 0.5) / height
        else:
            units_per_pixel = self._camera_distance * 2.3 / height
        camera_quat = self.camera.getQuat(self.render)
        horizontal = camera_quat.getRight()
        horizontal.z = 0.0
        if horizontal.lengthSquared() < 1e-8:
            horizontal = Vec3(1, 0, 0)
        else:
            horizontal.normalize()
        vertical = Vec3(-horizontal.y, horizontal.x, 0)
        translation = horizontal * (dx * units_per_pixel) + vertical * (-dy * units_per_pixel)
        for instance_id, start_position in drag["start_positions"].items():
            node = self._visual_nodes.get(instance_id)
            if node is not None:
                node.setPos(self.render, start_position + translation)
        self._update_gizmo()

    def _draw_viewport_selection_box(self) -> None:
        if self._viewport_selection_box is not None and not self._viewport_selection_box.isEmpty():
            self._viewport_selection_box.removeNode()
        drag = self._viewport_drag
        if drag is None or drag["kind"] != "box":
            self._viewport_selection_box = None
            return
        width, height = max(self.win.getXSize(), 1), max(self.win.getYSize(), 1)
        x0, y0 = drag["start"]
        x1, y1 = drag["current"]
        lines = LineSegs("editor-selection-box")
        lines.setThickness(1.5)
        lines.setColor(Vec4(0.85, 0.66, 0.31, 1))
        points = (
            (x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0),
        )
        for index, (x, y) in enumerate(points):
            point = Vec3(2.0 * x / width - 1.0, 0, 1.0 - 2.0 * y / height)
            if index == 0:
                lines.moveTo(point)
            else:
                lines.drawTo(point)
        self._viewport_selection_box = self.render2d.attachNewNode(lines.create())
        self._viewport_selection_box.setDepthTest(False)
        self._viewport_selection_box.setDepthWrite(False)

    def _end_viewport_drag(self) -> None:
        drag, self._viewport_drag = self._viewport_drag, None
        if drag is None:
            return
        if self._viewport_selection_box is not None and not self._viewport_selection_box.isEmpty():
            self._viewport_selection_box.removeNode()
        self._viewport_selection_box = None
        if drag["kind"] == "box":
            x0, y0 = drag["start"]
            x1, y1 = drag["current"]
            if abs(x1 - x0) < 3 and abs(y1 - y0) < 3:
                self.state.select_objects(())
            else:
                bounds = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
                selected = []
                for instance_id, node in self._visual_nodes.items():
                    point = self._project_to_viewport(node.getPos(self.render))
                    if point and bounds[0] <= point[0] <= bounds[2] and bounds[1] <= point[1] <= bounds[3]:
                        selected.append(instance_id)
                self.state.select_objects(tuple(selected))
        else:
            positions = {
                instance_id: self._snap_position(tuple(float(value) for value in self._visual_nodes[instance_id].getPos(self._scene_root)))
                for instance_id in drag["start_positions"] if instance_id in self._visual_nodes
            }
            changed = self._document_with_object_positions(self.state.get_map(self.state.selected_map_id), positions)
            try:
                self.state.update_map(changed, "Instanzen verschieben")
            except (ValueError, AssetLoadError, MapRepositoryError) as error:
                self._show_error(str(error))
        self._refresh_all()

    def _highlight_selected(self) -> None:
        for instance_id, node in self._visual_nodes.items():
            if instance_id in self.state.selected_object_ids:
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
        self._refresh_selection_heading()
        self._refresh_menu_context()
        self._update_status()

    def _refresh_tree(self) -> None:
        self._refreshing_tree = True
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
        if self.mode == "galaxy":
            targets = tuple(f"map|{map_id}" for map_id in self.state.selected_map_ids)
            focus = f"map|{self.state.selected_map_id}" if self.state.selected_map_id else ""
        else:
            targets = tuple(self._instance_items[item_id] for item_id in self.state.selected_object_ids if item_id in self._instance_items)
            focus = self._instance_items.get(self.state.selected_object_id, "")
            if not targets and self.state.selected_map_id is not None:
                focus = f"map|{self.state.selected_map_id}"
                targets = (focus,)
        targets = tuple(target for target in targets if target in self._tree_records)
        if targets:
            self.object_tree.selection_set(*targets)
            if focus in self._tree_records:
                self.object_tree.focus(focus)
                kind, map_id, object_id = self._tree_records[focus]
                self._selected_kind = kind
                self._selected_id = object_id or map_id
        self._tree_selection_expected = frozenset(targets)
        self._refreshing_tree = False

    def _on_tree_selected(self, _event=None) -> None:
        if self._refreshing_tree or frozenset(self.object_tree.selection()) == self._tree_selection_expected:
            return
        if self._tree_select_job is not None:
            self.root.after_cancel(self._tree_select_job)
        self._tree_select_job = self.root.after_idle(self._apply_tree_selection)

    def _tree_click(self, event):
        iid = self.object_tree.identify_row(event.y)
        if not iid or iid not in self._tree_records:
            return None
        kind, map_id, object_id = self._tree_records[iid]
        control = bool(event.state & 0x4)
        shift = bool(event.state & 0x1)
        if not self._commit_inspector_before_selection():
            return "break"
        try:
            if self.mode == "galaxy":
                order = tuple(document.id for document in self.state.maps)
                self.state.select_map(map_id, control=control, shift=shift, order=order)
            elif object_id is None:
                if self.state.selected_map_id != map_id:
                    self.state.select_map(map_id)
                else:
                    self.state.select_objects(())
            else:
                if self.state.selected_map_id != map_id:
                    self.state.select_map(map_id)
                order = self.state._object_ids(map_id)
                self.state.select_object(object_id, control=control, shift=shift, order=order)
                self.selected_visible.set(object_id not in self._hidden_instance_ids)
            self._selected_kind = kind if self.mode == "map" else "map"
            self._selected_id = object_id or map_id
            self._refresh_all()
        except (KeyError, ValueError) as error:
            self._show_error(str(error))
        return "break"

    def _tree_double_click(self, event):
        iid = self.object_tree.identify_row(event.y)
        record = self._tree_records.get(iid)
        if self.mode == "galaxy" and record is not None and record[0] == "map":
            self._tree_click(event)
            if len(self.state.selected_map_ids) == 1:
                self._open_map()
            return "break"
        return None

    def _apply_tree_selection(self) -> None:
        self._tree_select_job = None
        selection = self.object_tree.selection()
        if not selection:
            return
        focused = self.object_tree.focus()
        focus_record = self._tree_records.get(focused)
        records = [self._tree_records[item] for item in selection if item in self._tree_records]
        if self.mode == "galaxy":
            map_ids = [record[1] for record in records if record[0] == "map"]
            if focus_record and focus_record[0] == "map" and focus_record[1] in map_ids:
                map_ids.remove(focus_record[1])
                map_ids.append(focus_record[1])
            self.state.select_maps(tuple(map_ids))
            self._selected_kind = "map"
            self._selected_id = self.state.selected_map_id
        else:
            if focus_record and focus_record[1] != self.state.selected_map_id:
                self.state.select_map(focus_record[1])
            object_ids = tuple(record[2] for record in records if record[2] is not None)
            if focus_record and focus_record[2] in object_ids:
                object_ids = tuple(item_id for item_id in object_ids if item_id != focus_record[2]) + (focus_record[2],)
            self.state.select_objects(object_ids)
            if focus_record:
                self._selected_kind = focus_record[0]
                self._selected_id = focus_record[2] or focus_record[1]
            if self.state.selected_object_id:
                self.selected_visible.set(self.state.selected_object_id not in self._hidden_instance_ids)
        self._refresh_inspector()
        self._refresh_selection_heading()
        self._refresh_menu_context()
        self._highlight_selected()
        if self.mode == "galaxy":
            self._draw_galaxy()
        self._tree_selection_expected = frozenset(self.object_tree.selection())

    def _select_instance(self, instance_id: str, *, control: bool = False, shift: bool = False) -> None:
        iid = self._instance_items.get(instance_id)
        if iid is None:
            return
        order = self.state._object_ids(self.state.selected_map_id)
        if instance_id in self.state.selected_object_ids and not control and not shift:
            self.state.last_selected_object_id = instance_id
        else:
            self.state.select_object(instance_id, control=control, shift=shift, order=order)
        self.object_tree.selection_set(*(
            self._instance_items[selected_id]
            for selected_id in self.state.selected_object_ids
            if selected_id in self._instance_items
        ))
        self._tree_selection_expected = frozenset(self.object_tree.selection())
        self.object_tree.focus(iid)
        self.object_tree.see(iid)
        self._selected_kind, _map_id, object_id = self._tree_records[iid]
        self._selected_id = object_id
        self._refresh_inspector()
        self._refresh_selection_heading()
        self._refresh_menu_context()
        self._highlight_selected()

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
        if self._galaxy_drag and self._galaxy_drag.get("kind") == "move":
            preview = self._galaxy_drag.get("preview", {})
        else:
            preview = {}
        for document in self.state.maps:
            grid_x, grid_y, grid_z = preview.get(document.id, document.galaxy_position)
            x = origin_x + grid_x * spacing
            y = origin_y - grid_y * spacing
            selected = document.id in self.state.selected_map_ids
            fill = "#d0a55a" if selected else "#5da99b"
            outline = "#f3d18b" if selected else "#a2d7c6"
            tag = f"map_{document.id}"
            canvas.create_oval(x - 10, y - 10, x + 10, y + 10, fill=fill, outline=outline, width=2, tags=(tag,))
            canvas.create_text(x + 16, y - 3, anchor="w", fill="#e4ece6", text=document.name, tags=(tag,))
            canvas.create_text(x + 16, y + 14, anchor="w", fill="#99aaa0", text=f"({grid_x}, {grid_y}, {grid_z})", tags=(tag,))

    def _galaxy_point(self, map_id: str) -> tuple[float, float]:
        width = max(self.galaxy_canvas.winfo_width(), 1)
        height = max(self.galaxy_canvas.winfo_height(), 1)
        grid_x, grid_y, _ = self.state.get_map(map_id).galaxy_position
        spacing = 72.0 * self.galaxy_zoom
        return (
            width * 0.5 + self.galaxy_pan[0] + grid_x * spacing,
            height * 0.5 + self.galaxy_pan[1] - grid_y * spacing,
        )

    def _galaxy_press(self, event):
        overlapping = self.galaxy_canvas.find_overlapping(event.x - 2, event.y - 2, event.x + 2, event.y + 2)
        map_id = None
        for item in reversed(overlapping):
            tags = self.galaxy_canvas.gettags(item)
            map_id = next((tag[4:] for tag in tags if tag.startswith("map_")), None)
            if map_id in {document.id for document in self.state.maps}:
                break
            map_id = None
        control, shift = bool(event.state & 0x4), bool(event.state & 0x1)
        if map_id is not None:
            if not self._commit_inspector_before_selection():
                return "break"
            if (
                map_id == getattr(self, "_last_galaxy_click_id", None)
                and event.time - getattr(self, "_last_galaxy_click_time", -1000) <= 400
            ):
                self._open_map_from_double_click(map_id)
                self._last_galaxy_click_id = None
                return "break"
            self._last_galaxy_click_id = map_id
            self._last_galaxy_click_time = event.time
            self.state.select_map(
                map_id, control=control, shift=shift,
                order=tuple(document.id for document in self.state.maps),
            )
            self._selected_kind, self._selected_id = "map", map_id
            if map_id in self.state.selected_map_ids:
                self._galaxy_drag = {
                    "kind": "move", "start": (event.x, event.y),
                    "positions": {item: self.state.get_map(item).galaxy_position for item in self.state.selected_map_ids},
                    "preview": {}, "moved": False,
                }
        else:
            if not self._commit_inspector_before_selection():
                return "break"
            if not control and not shift:
                self.state.select_maps(())
            self._galaxy_drag = {
                "kind": "box", "start": (event.x, event.y), "current": (event.x, event.y),
            }
        self._draw_galaxy()
        self._refresh_tree()
        self._refresh_inspector()
        self._refresh_selection_heading()
        self._refresh_menu_context()
        return "break"

    def _galaxy_motion(self, event) -> None:
        drag = self._galaxy_drag
        if drag is None:
            return
        drag["current"] = (event.x, event.y)
        if drag["kind"] == "move":
            dx = event.x - drag["start"][0]
            dy = event.y - drag["start"][1]
            spacing = 72.0 * self.galaxy_zoom
            delta_x, delta_y = round(dx / spacing), round(-dy / spacing)
            drag["preview"] = {
                map_id: (position[0] + delta_x, position[1] + delta_y, position[2])
                for map_id, position in drag["positions"].items()
            }
            drag["moved"] = drag["moved"] or abs(dx) > 3 or abs(dy) > 3
        self._draw_galaxy()
        if drag["kind"] == "box":
            self._galaxy_selection_box = self.galaxy_canvas.create_rectangle(
                *drag["start"], *drag["current"], outline="#d0a55a", dash=(4, 3),
            )

    def _galaxy_release(self, event) -> None:
        drag, self._galaxy_drag = self._galaxy_drag, None
        if drag is None:
            return
        if drag["kind"] == "move" and drag["moved"]:
            self._last_galaxy_click_id = None
        try:
            if drag["kind"] == "move" and drag["moved"]:
                updates = tuple(
                    replace(self.state.get_map(map_id), galaxy_position=position)
                    for map_id, position in drag["preview"].items()
                )
                self.state.update_maps(updates, "Maps verschieben")
            elif drag["kind"] == "box":
                x0, y0 = drag["start"]
                x1, y1 = drag["current"]
                bounds = min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)
                ids = tuple(
                    document.id for document in self.state.maps
                    if bounds[0] <= self._galaxy_point(document.id)[0] <= bounds[2]
                    and bounds[1] <= self._galaxy_point(document.id)[1] <= bounds[3]
                )
                self.state.select_maps(ids)
        except (ValueError, MapRepositoryError) as error:
            self._show_error(str(error))
        if self._galaxy_selection_box is not None:
            self.galaxy_canvas.delete(self._galaxy_selection_box)
            self._galaxy_selection_box = None
        self._refresh_all()

    def _open_map_from_double_click(self, map_id: str) -> None:
        self.state.select_map(map_id)
        self._refresh_tree()
        self._open_map()

    def _open_last_map(self) -> None:
        if self._last_opened_map_id not in {document.id for document in self.state.maps}:
            self.status_var.set("In dieser Sitzung wurde noch keine Map geöffnet")
            return
        if not self._commit_inspector_before_selection():
            return
        self.state.select_map(self._last_opened_map_id)
        if self.mode == "map":
            self._selected_kind, self._selected_id = "map", self._last_opened_map_id
            self._refresh_all()
        else:
            self._open_map()

    def _refresh_selection_heading(self) -> None:
        if self.mode == "map" and self.state.selected_object_id is not None:
            document = self.state.get_map(self.state.selected_map_id)
            item_id = self.state.selected_object_id
            asteroid = next((item for item in document.asteroids if item.instance_id == item_id), None)
            if asteroid is not None:
                name = f"Asteroid: {item_id}"
            else:
                highway = next((item for item in document.highways if item.instance_id == item_id), None)
                name = f"Highway: {item_id}" if highway else f"Gate: {item_id}"
            count = len(self.state.selected_object_ids)
            self.selection_heading.configure(text=name + (f" + [{count}]" if count > 1 else ""))
        elif self.state.selected_map_id is not None:
            document = self.state.get_map(self.state.selected_map_id)
            count = len(self.state.selected_map_ids)
            self.selection_heading.configure(
                text=document.name + (f" + [{count}]" if self.mode == "galaxy" and count > 1 else "")
            )
        else:
            self.selection_heading.configure(text="")

    def _discover_skyboxes(self) -> tuple[str, ...]:
        return discover_skyboxes(self.project_root)

    def _toggle_grid(self) -> None:
        if self.mode == "map" and self.state.selected_map_id is not None:
            self._render_map(self.state.get_map(self.state.selected_map_id))

    def _grid_spacing_changed(self) -> None:
        if self.mode == "map" and self.state.selected_map_id is not None:
            self._render_map(self.state.get_map(self.state.selected_map_id))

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
        self._refresh_tree()
        self._refresh_inspector()
        self._refresh_selection_heading()
        self._refresh_menu_context()
        self._draw_galaxy()

    def _refresh_inspector(self) -> None:
        for child in self.inspector.winfo_children():
            child.destroy()
        self._form = {}
        self._inspector_error = ""
        self.inspector_error_var = tk.StringVar(value="")
        tk.Label(
            self.inspector, textvariable=self.inspector_error_var, anchor="w",
            justify="left", wraplength=260, background="#252d2b", foreground="#ff9584",
        ).pack(fill="x")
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
            self._add_delete_inspector_action()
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
            self._add_inspector_action("Add Gate", self._add_gate)
            self._add_delete_inspector_action()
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
            self._add_inspector_action("Gate Up", lambda: self._move_gate(-1))
            self._add_inspector_action("Gate Down", lambda: self._move_gate(1))
            self._add_inspector_action("Add Gate", self._add_gate)
            self._add_delete_inspector_action()

    def _add_map_form(self, document: MapDocument) -> None:
        self._add_heading(f"Map  {document.id}")
        self._add_entry("Name", "name", document.name)
        for label, axis, value in zip(("Galaxy X", "Galaxy Y", "Galaxy Z"), "xyz", document.galaxy_position):
            self._add_entry(label, axis, value)
        skyboxes = ["None", *self._skybox_choices]
        current_skybox = document.skybox or "None"
        self._add_combo("Skybox", "skybox", current_skybox, skyboxes)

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
        entry.bind("<Return>", self._commit_entry)
        entry.bind("<FocusOut>", self._commit_entry)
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
        combo.bind("<<ComboboxSelected>>", self._commit_combo)
        self._form[key] = variable

    def _focus_text_field(self, event) -> None:
        self._held_camera_keys.clear()
        self._orbit_last = None
        event.widget.after_idle(event.widget.focus_force)

    def _add_inspector_action(self, label: str, command) -> None:
        ttk.Button(self.inspector, text=label, command=command).pack(anchor="e", pady=3)

    def _add_delete_inspector_action(self) -> None:
        if self.state.selected_object_ids:
            self._add_inspector_action("Delete selected", self._delete_object)

    def _commit_entry(self, _event=None):
        self._apply_inspector(refresh=False)
        return "break" if _event is not None and _event.type == tk.EventType.KeyPress else None

    def _commit_combo(self, _event=None):
        self._apply_inspector(refresh=True)

    def _commit_inspector_before_selection(self) -> bool:
        if not self._form:
            return True
        return self._apply_inspector(refresh=False)

    def _snap_position(self, position: tuple[float, float, float]) -> tuple[float, float, float]:
        if not self.snap_enabled.get():
            return position
        step = float(self.snap_step.get())
        return tuple(round(value / step) * step for value in position)

    def _apply_inspector(self, *, refresh: bool = True) -> bool:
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
            self._inspector_error = ""
            if hasattr(self, "inspector_error_var"):
                self.inspector_error_var.set("")
            if refresh:
                self._refresh_all()
            else:
                self._refresh_tree()
                self._draw_galaxy()
                self._refresh_selection_heading()
                self._update_status()
            self.status_var.set(f"{label} (ungespeichert)")
            return True
        except (ValueError, KeyError, AssetLoadError, MapRepositoryError) as error:
            self._inspector_error = str(error)
            if hasattr(self, "inspector_error_var"):
                self.inspector_error_var.set(str(error))
            self.status_var.set(str(error))
            return False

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
        if not self._commit_inspector_before_selection():
            return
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
        map_ids = self.state.selected_map_ids
        if not map_ids:
            return
        if not self._commit_inspector_before_selection():
            return
        names = [self.state.get_map(map_id).name for map_id in map_ids]
        prompt = f"{names[0]!r} aus dem Projekt entfernen?" if len(names) == 1 else f"{len(names)} ausgewählte Maps aus dem Projekt entfernen?"
        if not messagebox.askyesno("Map löschen", prompt, parent=self.root):
            return
        try:
            self.state.delete_maps(map_ids)
            self._selected_kind = "map"
            self._selected_id = self.state.selected_map_id
            self._refresh_all()
            self.status_var.set(f"{len(map_ids)} Map(s) gelöscht (ungespeichert)")
        except (ValueError, MapRepositoryError, AssetLoadError) as error:
            self._show_error(str(error))

    def _open_map(self) -> None:
        if self.mode != "galaxy" or len(self.state.selected_map_ids) != 1:
            return
        if self.state.selected_map_id is None:
            return
        if not self._commit_inspector_before_selection():
            return
        self.mode = "map"
        self._last_opened_map_id = self.state.selected_map_id
        self.galaxy_canvas.pack_forget()
        self.viewport.pack(fill="both", expand=True)
        self._selected_kind, self._selected_id = "map", self.state.selected_map_id
        self._refresh_all()
        self._focus_camera()
        self._set_camera_mode("top")

    def _show_galaxy(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        self.mode = "galaxy"
        self.viewport.pack_forget()
        self.galaxy_canvas.pack(fill="both", expand=True)
        self.state.select_objects(())
        self._selected_kind, self._selected_id = "map", self.state.selected_map_id
        self._refresh_all()

    def _add_asteroid(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        if not self._commit_inspector_before_selection():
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
        if not self._commit_inspector_before_selection():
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
        if not self._commit_inspector_before_selection():
            return
        document = self.state.get_map(self.state.selected_map_id)
        selected_highway_id = self._selected_id
        if self._selected_kind == "gate":
            selected_highway_id = self._find_gate(document, self._selected_id)[0].instance_id
        highway = next(item for item in document.highways if item.instance_id == selected_highway_id)
        used = self._all_instance_ids(document)
        gate_id = self._next_instance_id(f"{highway.instance_id}_gate", used)
        selected_index = next(
            (index for index, item in enumerate(highway.gates) if item.instance_id == self._selected_id),
            len(highway.gates) - 1,
        )
        reference = highway.gates[selected_index]
        position = (reference.position[0], reference.position[1] + 100.0, reference.position[2])
        gate = MapHighwayGate(gate_id, position, reference.rotation_degrees)
        changed = replace(
            highway,
            gates=insert_gate_after(highway.gates, self._selected_id, gate),
        )
        try:
            self._replace_highway(document, changed, "Highway-Gate erstellen")
            self.state.select_object(gate_id)
            self._selected_kind, self._selected_id = "gate", gate_id
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _delete_object(self) -> None:
        selected_ids = set(self.state.selected_object_ids)
        if self.mode != "map" or self.state.selected_map_id is None or not selected_ids:
            return
        if not self._commit_inspector_before_selection():
            return
        document = self.state.get_map(self.state.selected_map_id)
        try:
            changed = delete_map_objects(document, tuple(selected_ids))
            self.state.update_map(changed, "Objekte löschen")
            self.state.select_objects(())
            self._selected_kind, self._selected_id = "map", document.id
            self._refresh_all()
        except (ValueError, KeyError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _move_gate(self, direction: int) -> None:
        if self.mode != "map" or self._selected_kind != "gate":
            return
        if not self._commit_inspector_before_selection():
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
        if not self._commit_inspector_before_selection():
            return
        if self.state.can_undo:
            self.state.undo()
            self._refresh_all()

    def _redo(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        if self.state.can_redo:
            self.state.redo()
            self._refresh_all()

    def _save_all(self) -> None:
        if not self._commit_inspector_before_selection():
            return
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
        if not self._commit_inspector_before_selection():
            return
        if self.state.is_dirty and not messagebox.askyesno(
            "Ungespeicherte Änderungen",
            "Alle ungespeicherten Änderungen verwerfen und Maps neu laden?",
            parent=self.root,
        ):
            return
        try:
            catalog = load_map_catalog(self.project_root)
            self._skybox_choices = self._discover_skyboxes()
            selected_map_id = self.state.selected_map_id
            self._clear_preview()
            self.state = EditorState(self.project_root, catalog)
            if self._last_opened_map_id not in {document.id for document in catalog}:
                self._last_opened_map_id = None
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
        if not self._commit_inspector_before_selection():
            return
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
