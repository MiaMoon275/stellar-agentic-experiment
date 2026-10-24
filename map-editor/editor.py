"""Standalone Tkinter map authoring tool with an embedded Panda3D viewport."""

from __future__ import annotations

import math
import faulthandler
import re
import sys
import tkinter as tk
import traceback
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
    CullFaceAttrib,
    CollisionNode,
    CollisionRay,
    CollisionSphere,
    CollisionTraverser,
    DirectionalLight,
    KeyboardButton,
    LineSegs,
    MouseButton,
    ModifierButtons,
    NodePath,
    OrthographicLens,
    PerspectiveLens,
    Point2,
    Point3,
    Quat,
    Shader,
    TextNode,
    Texture,
    Vec3,
    Vec4,
    WindowProperties,
    loadPrcFileData,
)

from editor_state import (
    EditorState,
    DUPLICATE_DRAG_THRESHOLD,
    delete_map_objects,
    discover_object_assets,
    discover_skyboxes,
    duplicate_map_document,
    duplicate_map_objects,
    gate_position_after,
    grid_line_coordinates,
    highway_rotation_pivot,
    insert_gate_after,
    insert_gate_before,
    is_text_input_focus,
    menu_command_enabled,
    move_map_objects,
    pixels_to_world_translation,
    rotate_hpr,
    rotate_map_objects,
    rotate_position,
)
from field_asset_editor import FieldAssetEditor
from field_preview_cache import FieldPreviewCache
from vfx_asset_editor import VFXAssetEditor
from editor_picking import MapPickQueue
from editor_logging import create_session_logger, log_event, log_exception
from transform_gizmo import (
    ProjectedSegment,
    clip_segment_to_rect,
    pick_gizmo_handle,
    ray_axis_parameter,
    ray_plane_intersection,
    signed_angle_between,
    visible_gizmo_axes,
)
from game.asset_loader import (
    AssetLoadError,
    load_object_definition,
    load_field_definition,
    load_highway_gate_definition,
    validate_map_document_assets,
)
from game.highway_geometry import RouteGate, build_route, transform_local_point
from game.field_generation import FieldDefinition, instantiate_field
from game.map_presentation import (
    build_route_visualization,
    create_equirectangular_skybox,
    create_nebula_noise_texture,
    create_nebula_volume_node,
    create_nebula_volume_shader,
)
from game.map_repository import (
    MapRepositoryError,
    load_map_catalog,
    save_map_catalog_atomic,
)
from game.map_schema import MapDocument, MapFieldInstance, MapHighway, MapHighwayGate, MapObject
from game.obj_pipeline import ModelLoadError, load_obj_model
from game.scales import default_highway_gate_straight_length


class MapEditor(ShowBase):
    def __init__(self) -> None:
        self.project_root = PROJECT_ROOT
        self._logger, self._log_path = create_session_logger(self.project_root)
        # Keep the descriptor alive through Panda teardown. This captures Python's
        # native-fault header/stack in the *matching* session, not an older log.
        self._fault_stream = None
        if self._logger.handlers:
            self._fault_stream = self._log_path.with_suffix(".fault.log").open("w")
            faulthandler.enable(file=self._fault_stream, all_threads=True)
        self._log("session_start", log_file=str(self._log_path))
        print(f"Map Editor session log: {self._log_path}")
        try:
            documents = load_map_catalog(self.project_root)
        except (AssetLoadError, MapRepositoryError) as error:
            log_exception(
                self._logger, "startup_map_load_failed", error,
                project_root=str(self.project_root),
            )
            raise
        self.state = EditorState(self.project_root, documents)
        self._log("maps_loaded", map_ids=[document.id for document in documents])
        self.mode = "galaxy"
        self._log("editor_mode_initialized", mode=self.mode)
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
        self._map_pan_drag: dict | None = None
        self._context_click_start: tuple[float, float] | None = None
        self._preview_duplicate_nodes: list[NodePath] = []
        self._last_mouse_modifiers = (False, False)
        self._held_modifier_keys: set[str] = set()
        self._rotation_mode = False
        self._pending_rotation_mode: bool | None = None
        self._alt_down_sources: set[str] = set()
        self._rotation_drag: dict | None = None
        self._menu_refs: dict[str, tk.Frame] = {}
        self._menu_buttons: dict[str, ttk.Button] = {}
        self._menu_controls: dict[str, dict[str, tk.Widget]] = {}
        self._active_menu: str | None = None
        self._objects_menu_attached = False
        self._resize_job: str | None = None
        self._selected_kind = "map"
        self._selected_id: str | None = self.state.selected_map_id
        self._hidden_instance_ids: set[str] = set()
        self._scene_root: NodePath | None = None
        self._rendered_document: MapDocument | None = None
        self._grid_node: NodePath | None = None
        self._grid_signature: tuple | None = None
        self._skybox: NodePath | None = None
        self._visual_nodes: dict[str, NodePath] = {}
        self._highway_route_nodes: dict[str, NodePath] = {}
        self._picker_nodes: list[NodePath] = []
        self._orbit_last: tuple[float, float] | None = None
        self._held_camera_keys: set[str] = set()
        self._gizmo_root: NodePath | None = None
        self._gizmo_drag: dict | None = None
        self._gizmo_segments: tuple[ProjectedSegment, ...] = ()
        self._gizmo_center: tuple[float, float] | None = None
        self._gizmo_hover: str | None = None
        self._gizmo_world_geometry: dict[str, dict] = {}
        self._context_menus: dict[str, tk.Menu] = {}
        self._camera_target = Vec3(0, 0, 0)
        self._camera_distance = 450.0
        self._free_heading = 0.65
        self._free_pitch = 0.45
        self._camera_mode = "top"

        self.root = tk.Tk()
        self.root.report_callback_exception = self._report_callback_exception
        self.snap_enabled = tk.BooleanVar(value=False)
        self.snap_step = tk.StringVar(value="50")
        self.show_grid = tk.BooleanVar(value=True)
        self.selected_visible = tk.BooleanVar(value=True)
        self.show_field_preview = tk.BooleanVar(value=True)
        self.show_field_collisions = tk.BooleanVar(value=False)
        self.show_field_nebula = tk.BooleanVar(value=True)
        self.show_field_area_boundaries = tk.BooleanVar(value=False)
        self.show_highway_path_lines = tk.BooleanVar(value=True)
        self._field_preview_cache = FieldPreviewCache()
        self._field_scene_roots: dict[str, dict[str, NodePath]] = {}
        self._field_boundary_roots: dict[tuple[str, str], NodePath] = {}
        self._field_area_boundary_roots: dict[tuple[str, str], NodePath] = {}
        self._field_content_roots: dict[tuple[str, str], NodePath] = {}
        self._field_boundary_signatures: dict[tuple[str, str], tuple] = {}
        self._field_root_picker_nodes: dict[tuple[str, str], NodePath] = {}
        self._field_generated_nodes: dict[tuple[str, str], list[NodePath]] = {}
        self._field_preview_nodes: dict[tuple[str, str], list[NodePath]] = {}
        self._field_collision_nodes: dict[tuple[str, str], list[NodePath]] = {}
        self._field_nebula_nodes: dict[tuple[str, str], NodePath] = {}
        self._field_nebula_camera_inside: dict[tuple[str, str], bool] = {}
        self._field_nebula_noise_texture: Texture | None = None
        self._field_nebula_shader: Shader | None = None
        self._field_preview_counts: dict[str, tuple[int, int] | None] = {}
        self._field_asset_editor: FieldAssetEditor | None = None
        self._vfx_asset_editor: VFXAssetEditor | None = None
        self._skybox_choices = self._discover_skyboxes()
        self._object_asset_errors: tuple[str, ...] = ()
        self.root.title("Space Map Editor")
        self.root.geometry("1440x900")
        self.root.minsize(1080, 680)
        self._build_ui()
        self.root.update_idletasks()

        self._log(
            "panda_window_create_start",
            parent_window_id=self.viewport.winfo_id(),
            viewport_size=[self.viewport.winfo_width(), self.viewport.winfo_height()],
        )
        # Tk must dispatch Windows messages; Panda's competing pump can enter
        # Tcl callbacks while renderFrame has released the Python GIL.
        loadPrcFileData("map-editor", "disable-message-loop true")
        super().__init__(windowType="none")
        properties = WindowProperties()
        properties.setParentWindow(self.viewport.winfo_id())
        properties.setOrigin(0, 0)
        properties.setSize(
            max(self.viewport.winfo_width(), 1),
            max(self.viewport.winfo_height(), 1),
        )
        properties.setUndecorated(True)
        properties.setForeground(False)
        self.win = self.openWindow(props=properties, makeCamera=True)
        if self.win is None:
            error = RuntimeError("Panda3D could not create the Map Editor viewport")
            self._log_error("panda_window_create_failed", error)
            raise error
        self.setupMouse(self.win)
        self._disable_button_modifier_prefixes()
        self._log(
            "panda_window_created",
            width=self.win.getXSize(),
            height=self.win.getYSize(),
        )
        self.disableMouse()
        self.setBackgroundColor(0.035, 0.055, 0.064, 1.0)
        self._setup_lighting()
        self._setup_picker()
        self._setup_camera_lenses()
        self.accept("mouse1", self._pick_instance)
        self.accept("mouse1-up", self._end_mouse_drag)
        self.accept("escape", self._cancel_transform_gesture)
        self.accept("mouse2", self._begin_viewport_pan)
        self.accept("mouse2-up", self._end_viewport_pan)
        self.accept("mouse3", self._begin_context_click)
        self.accept("mouse3-up", self._end_context_click)
        self.accept("control", self._set_mouse_modifier, [0, True])
        self.accept("control-up", self._set_mouse_modifier, [0, False])
        self.accept("shift", self._set_mouse_modifier, [1, True])
        self.accept("shift-up", self._set_mouse_modifier, [1, False])
        self.accept("alt", self._set_alt_key_state, [True, "panda"])
        self.accept("alt-up", self._set_alt_key_state, [False, "panda"])
        for key in "ahgnrsyz":
            self.accept(key, self._dispatch_viewport_key, [key])
        for key in ("w", "a", "s", "d", "c", "space"):
            self.accept(key, self._handle_viewport_key, [key])
            self.accept(f"{key}-up", self._set_camera_key, [key, False])
        for key in (
            "delete", "f1", "f2", "arrow_up", "arrow_right",
            "5", "6", "8", "+", "-",
        ):
            self.accept(key, self._dispatch_viewport_key, [key])
        self.accept("wheel_up", self._zoom_view, [-1])
        self.accept("wheel_down", self._zoom_view, [1])
        self.viewport.bind("<Configure>", self._resize_viewport)
        self.root.bind_all("<KeyPress>", self._dispatch_shortcut, add="+")
        self.root.bind_all("<KeyRelease>", self._dispatch_key_release, add="+")
        self.root.bind_all("<ButtonPress>", self._log_tk_pointer_event, add="+")
        self.root.bind_all("<ButtonRelease>", self._log_tk_pointer_event, add="+")
        self.root.bind("<Deactivate>", self._on_toplevel_deactivate, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self._refresh_all()
        self._log("editor_ready", map_count=len(self.state.maps))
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
        self.object_tree.bind("<Button-3>", self._tree_context_menu, add="+")
        self.object_tree.bind("<Double-Button-1>", self._tree_double_click, add="+")
        self.object_tree.bind("<<TreeviewSelect>>", self._on_tree_selected)

        self.galaxy_canvas = tk.Canvas(
            center, background="#10191a", highlightthickness=0, borderwidth=0,
        )
        self.galaxy_canvas.bind("<Configure>", lambda _event: self._draw_galaxy())
        self.galaxy_canvas.bind("<Button-1>", self._galaxy_press)
        self.galaxy_canvas.bind("<B1-Motion>", self._galaxy_motion)
        self.galaxy_canvas.bind("<ButtonRelease-1>", self._galaxy_release)
        self.galaxy_canvas.bind("<Button-2>", self._begin_pan)
        self.galaxy_canvas.bind("<B2-Motion>", self._drag_pan)
        self.galaxy_canvas.bind("<ButtonRelease-2>", self._end_pan)
        self.galaxy_canvas.bind("<Button-3>", self._galaxy_context_menu)
        self.galaxy_canvas.bind("<MouseWheel>", self._galaxy_wheel)
        self.viewport = tk.Frame(center, background="#0e1618")

        tk.Label(
            right, text="INSPECTOR", anchor="w", background="#252d2b",
            foreground="#d9e3dc", font=("Segoe UI", 10, "bold"), padx=12, pady=10,
        ).pack(fill="x")
        self.inspector = tk.Frame(right, background="#252d2b", padx=10, pady=5)
        self.inspector.pack(fill="both", expand=True)

        self.status_var = tk.StringVar(value="Ready")
        self.status_bar = tk.Frame(
            self.root, background="#252d2b", height=26, padx=10,
        )
        self.status_bar.pack(fill="x")
        self.status_bar.pack_propagate(False)
        self.status_message_label = tk.Label(
            self.status_bar, textvariable=self.status_var, anchor="w",
            background="#252d2b", foreground="#b8c5bd",
        )
        self.status_message_label.pack(side="left", fill="both", expand=True)
        self.editor_mode_var = tk.StringVar(value="")
        self.editor_mode_label = tk.Label(
            self.status_bar, textvariable=self.editor_mode_var, anchor="e",
            background="#252d2b", foreground="#d0a55a", padx=10,
        )
        self.editor_mode_label.pack(side="right")
        self.galaxy_canvas.pack(fill="both", expand=True)

    def _log(self, event: str, **details) -> None:
        state = getattr(self, "state", None)
        record = {
            "mode": getattr(self, "mode", None),
            "camera": getattr(self, "_camera_mode", None),
            "selected_map": state.selected_map_id if state is not None else None,
            "selected_kind": getattr(self, "_selected_kind", None),
            "selected_id": getattr(self, "_selected_id", None),
            "selected_instances": (
                list(state.selected_object_ids) if state is not None else []
            ),
            "modifiers": list(getattr(self, "_last_mouse_modifiers", (False, False))),
            "rotation_mode": getattr(self, "_rotation_mode", False),
        }
        if hasattr(self, "snap_enabled"):
            record["snap_enabled"] = self.snap_enabled.get()
            record["snap_spacing"] = self.snap_step.get()
        record.update(details)
        log_event(self._logger, event, **record)

    def _log_error(self, event: str, error: BaseException, **details) -> None:
        record = {
            "mode": getattr(self, "mode", None),
            "camera": getattr(self, "_camera_mode", None),
            "selected_map": (
                self.state.selected_map_id if hasattr(self, "state") else None
            ),
            "selected_id": getattr(self, "_selected_id", None),
            **details,
        }
        log_exception(self._logger, event, error, **record)

    def _report_callback_exception(self, exception_type, error, tb) -> None:
        self._log_error(
            "tk_callback_exception",
            error,
            exception_type=exception_type.__name__,
        )
        traceback.print_exception(exception_type, error, tb)

    def _build_menus(self) -> None:
        self.menu_bar = tk.Frame(self.root, background="#252d2b", padx=4, pady=3)
        self.menu_bar.pack(fill="x")
        definitions = {
            "file": (
                ("command", "new_map", "New Map", "Ctrl+N", self._new_map),
                ("command", "reload", "Reload", "Ctrl+R", self._reload_all),
                ("command", "save", "Save", "Ctrl+S", self._save_all),
            ),
            "edit": (
                ("command", "undo", "Undo", "Ctrl+Z", self._undo),
                ("command", "redo", "Redo", "Ctrl+Y", self._redo),
                ("command", "delete", "Delete", "Delete", self._delete_selection),
            ),
            "view": (
                ("command", "galaxy", "Galaxy", "F1", self._show_galaxy),
                ("command", "map", "Map", "F2", self._open_last_map),
                ("separator",),
                ("command", "top", "Top (KP_5/5)", "", lambda: self._set_camera_mode("top")),
                ("command", "front", "Front (KP_Up/8)", "", lambda: self._set_camera_mode("front")),
                ("command", "side", "Side (KP_Right/6)", "", lambda: self._set_camera_mode("side")),
                ("command", "free", "Free (KP_Subtract/-)", "", lambda: self._set_camera_mode("free")),
                ("command", "focus", "Focus (KP_Add/+)", "", self._focus_selection),
                ("separator",),
                ("check", "show_grid", "Show Grid", self.show_grid, self._toggle_grid),
                ("check", "snap", "Snap", self.snap_enabled, self._toggle_snap),
                ("label", "grid_spacing_label", "Grid spacing"),
                ("radio", "spacing_0.1", "0.1", self.snap_step, "0.1", self._grid_spacing_changed),
                ("radio", "spacing_1", "1", self.snap_step, "1", self._grid_spacing_changed),
                ("radio", "spacing_10", "10", self.snap_step, "10", self._grid_spacing_changed),
                ("radio", "spacing_50", "50", self.snap_step, "50", self._grid_spacing_changed),
                ("check", "selected_visible", "Show selected", self.selected_visible,
                 self._toggle_selected_visibility),
                ("check", "field_preview", "Generated field preview", self.show_field_preview,
                 self._toggle_field_preview),
                ("check", "field_collisions", "Field collision radii", self.show_field_collisions,
                 self._toggle_field_collisions),
                ("check", "field_nebula", "Field Nebula",
                 self.show_field_nebula, self._toggle_field_nebula),
                ("check", "field_area_boundaries", "Field area boundaries",
                 self.show_field_area_boundaries, self._toggle_field_area_boundaries),
                ("check", "highway_path_lines", "Highway path lines",
                 self.show_highway_path_lines, self._toggle_highway_path_lines),
            ),
            "tools": (
                ("command", "field_asset_editor", "Field Asset Editor…", "",
                 self._open_field_asset_editor),
                ("command", "vfx_asset_editor", "VFX Asset Editor…", "",
                 self._open_vfx_asset_editor),
            ),
            "objects": (
                ("command", "new_object", "New Object", "Ctrl+A", self._add_object_from_menu),
                ("command", "new_highway", "New Highway", "Ctrl+H", self._add_highway),
                ("command", "new_gate", "New Gate", "Ctrl+G", self._add_gate),
            ),
            "help": (
                ("command", "keyboard_help", "Keyboard and mouse controls", "", self._show_help),
                ("command", "session_log", "Show session log location", "", self._show_log_location),
            ),
        }
        self._menu_refs = {}
        self._menu_buttons = {}
        self._menu_controls = {}
        self._menu_order = ("file", "edit", "view", "tools", "objects", "help")
        labels = {
            "file": "File", "edit": "Edit", "view": "View", "tools": "Tools",
            "objects": "Objects", "help": "Help",
        }
        for name in self._menu_order:
            button = ttk.Button(
                self.menu_bar, text=labels[name], style="Editor.Menu.TButton",
                command=lambda menu_name=name: self._toggle_menu(menu_name),
            )
            button.pack(side="left", padx=1)
            button.bind("<Enter>", lambda _event, menu_name=name: self._hover_menu(menu_name))
            self._menu_buttons[name] = button
            popup = tk.Frame(
                self.root, background="#252d2b", borderwidth=1, relief="solid",
                takefocus=True,
            )
            self._menu_refs[name] = popup
            self._menu_controls[name] = {}
            for definition in definitions[name]:
                self._create_menu_control(name, popup, definition)
            popup.bind("<Escape>", self._close_menu_event)
            popup.bind("<Left>", lambda _event: self._switch_menu(-1))
            popup.bind("<Right>", lambda _event: self._switch_menu(1))
            popup.bind("<Up>", lambda _event: self._focus_menu_control(-1))
            popup.bind("<Down>", lambda _event: self._focus_menu_control(1))
        self._menu_buttons["objects"].pack_forget()
        self.root.bind_all("<ButtonPress-1>", self._dismiss_menu, add="+")
        self._build_context_menus()

    def _create_menu_control(self, menu_name: str, popup: tk.Frame, definition: tuple) -> None:
        kind = definition[0]
        if kind == "separator":
            ttk.Separator(popup, orient="horizontal").pack(fill="x", pady=3)
            return
        if kind == "label":
            _, key, label = definition
            control = ttk.Label(popup, text=label, anchor="w")
        elif kind == "command":
            _, key, label, accelerator, callback = definition
            text = f"{label}    {accelerator}" if accelerator else label
            control = ttk.Button(
                popup, text=text, style="Editor.MenuItem.TButton",
                command=lambda action=callback: self._invoke_menu_command(action),
            )
        elif kind == "check":
            _, key, label, variable, callback = definition
            control = ttk.Checkbutton(
                popup, text=label, variable=variable,
                command=lambda action=callback: self._invoke_menu_command(action),
            )
        elif kind == "radio":
            _, key, label, variable, value, callback = definition
            control = ttk.Radiobutton(
                popup, text=f"    {label}", variable=variable, value=value,
                command=lambda action=callback: self._invoke_menu_command(action),
            )
        else:
            raise ValueError(f"Unsupported menu control: {kind}")
        control.pack(fill="x", padx=3, pady=1)
        self._menu_controls[menu_name][key] = control

    def _invoke_menu_command(self, callback) -> None:
        self._close_menu()
        callback()

    def _toggle_menu(self, menu_name: str) -> None:
        if self._active_menu == menu_name:
            self._close_menu()
        else:
            self._open_menu(menu_name)

    def _open_menu(self, menu_name: str) -> None:
        if menu_name == "objects" and self.mode != "map":
            return
        self._close_menu()
        button = self._menu_buttons[menu_name]
        popup = self._menu_refs[menu_name]
        x = button.winfo_rootx() - self.root.winfo_rootx()
        y = button.winfo_rooty() - self.root.winfo_rooty() + button.winfo_height()
        popup.update_idletasks()
        x = min(x, max(0, self.root.winfo_width() - popup.winfo_reqwidth()))
        popup.place(x=x, y=y)
        popup.lift()
        self._active_menu = menu_name
        self._focus_menu_control(1, first=True)

    def _hover_menu(self, menu_name: str) -> None:
        if getattr(self, "_active_menu", None) is not None:
            self._open_menu(menu_name)

    def _close_menu(self) -> None:
        if self._active_menu is None:
            return
        self._menu_refs[self._active_menu].place_forget()
        self._active_menu = None

    def _close_menu_event(self, _event=None):
        self._close_menu()
        return "break"

    def _dismiss_menu(self, event):
        if self._active_menu is None:
            return
        widget = event.widget
        current = widget
        while current is not None and current is not self._menu_refs[self._active_menu]:
            current = getattr(current, "master", None)
        if current is self._menu_refs[self._active_menu]:
            return
        if widget == self._menu_buttons[self._active_menu] or widget in self._menu_buttons.values():
            return
        self._close_menu()

    def _focus_menu_control(self, direction: int, first: bool = False):
        if self._active_menu is None:
            return "break"
        popup = self._menu_refs[self._active_menu]
        controls = [
            child for child in popup.winfo_children()
            if child.winfo_class() in {"TButton", "TCheckbutton", "TRadiobutton"}
            and str(child.cget("state")) != "disabled"
        ]
        if not controls:
            return "break"
        current = popup.focus_get()
        if first or current not in controls:
            index = 0 if direction > 0 else len(controls) - 1
        else:
            index = (controls.index(current) + direction) % len(controls)
        controls[index].focus_set()
        return "break"

    def _switch_menu(self, direction: int):
        if self._active_menu is None:
            return "break"
        available = [
            name for name in self._menu_order
            if name != "objects" or self.mode == "map"
        ]
        index = available.index(self._active_menu)
        self._open_menu(available[(index + direction) % len(available)])
        return "break"

    def _dispatch_shortcut(self, event):
        self._update_keyboard_modifiers(event.keysym, True, event.state)
        if getattr(self, "_active_menu", None) is not None:
            menu_keys = {
                "Escape": self._close_menu_event,
                "Up": lambda: self._focus_menu_control(-1),
                "Down": lambda: self._focus_menu_control(1),
                "Left": lambda: self._switch_menu(-1),
                "Right": lambda: self._switch_menu(1),
            }
            if event.keysym in menu_keys:
                result = menu_keys[event.keysym]()
                return result if result is not None else "break"
        if event.keysym == "F10":
            if self._active_menu is None:
                self._open_menu("file")
            else:
                self._close_menu()
            return "break"
        if event.state & 0x8 and not event.state & 0x4:
            menu_mnemonics = {
                "f": "file", "e": "edit", "v": "view",
                "t": "tools", "o": "objects", "h": "help",
            }
            menu_name = menu_mnemonics.get(event.keysym.lower())
            if menu_name is not None:
                self._open_menu(menu_name)
                return "break"
        focus = self.root.focus_get()
        if is_text_input_focus(focus):
            return None
        key = event.keysym.lower()
        control = bool(event.state & 0x4)
        shift = bool(event.state & 0x1)
        commands = {
            (True, False, "n"): self._new_map,
            (True, False, "r"): self._reload_all,
            (True, False, "s"): self._save_all,
            (True, False, "z"): self._undo,
            (True, False, "y"): self._redo,
            (True, False, "a"): self._add_object,
            (True, False, "h"): self._add_highway,
            (True, False, "g"): self._add_gate,
            (False, False, "delete"): self._delete_selection,
            (False, False, "f1"): self._show_galaxy,
            (False, False, "f2"): self._open_last_map,
            (False, False, "kp_5"): lambda: self._set_camera_mode("top"),
            (False, False, "kp_8"): lambda: self._set_camera_mode("front"),
            (False, False, "kp_6"): lambda: self._set_camera_mode("side"),
            (False, False, "kp_up"): lambda: self._set_camera_mode("front"),
            (False, False, "kp_right"): lambda: self._set_camera_mode("side"),
            (False, False, "kp_subtract"): lambda: self._set_camera_mode("free"),
            (False, False, "kp_add"): self._focus_selection,
        }
        if event.keysym in {"Alt_L", "Alt_R"}:
            self._set_alt_key_state(True, "tk")
            return "break"
        command = commands.get((control, shift, key))
        if command is None or (key.startswith("kp_") and self.mode != "map"):
            return None
        self._log(
            "shortcut",
            source="tk",
            key=event.keysym,
            control=control,
            shift=shift,
            action=getattr(command, "__name__", "camera_command"),
            focus_class=focus.winfo_class() if focus is not None else None,
        )
        command()
        return "break"

    def _dispatch_key_release(self, event):
        self._update_keyboard_modifiers(event.keysym, False, event.state)
        if event.keysym in {"Alt_L", "Alt_R"}:
            self._set_alt_key_state(False, "tk")
        return None

    def _log_tk_pointer_event(self, event) -> None:
        widget = event.widget
        is_tk_widget = isinstance(widget, tk.Misc)
        self._log(
            "tk_pointer_event",
            phase="press" if event.type == tk.EventType.ButtonPress else "release",
            button=event.num,
            widget_class=widget.winfo_class() if is_tk_widget else None,
            widget=widget.winfo_name() if is_tk_widget else str(widget),
            pointer=[event.x_root, event.y_root],
            control=bool(event.state & 0x4),
            shift=bool(event.state & 0x1),
        )

    def _dispatch_viewport_key(self, key: str) -> None:
        key = {
            "arrow_up": "kp_up",
            "arrow_right": "kp_right",
            "5": "kp_5",
            "6": "kp_right",
            "8": "kp_up",
            "+": "kp_add",
            "-": "kp_subtract",
        }.get(key, key)
        control = (
            self._last_mouse_modifiers[0]
            or self.mouseWatcherNode.isButtonDown(KeyboardButton.control())
        )
        shift = (
            self._last_mouse_modifiers[1]
            or self.mouseWatcherNode.isButtonDown(KeyboardButton.shift())
        )
        command = None
        if control and not shift:
            command = {
                "n": "new_map", "r": "reload", "s": "save",
                "z": "undo", "y": "redo",
            }.get(key)
            if command is None and self.mode == "map":
                command = {
                    "a": "new_object", "h": "new_highway", "g": "new_gate",
                }.get(key)
        elif shift and not control:
            command = None
        elif not control and not shift:
            command = {
                "delete": "delete", "f1": "galaxy", "f2": "map",
            }.get(key)
            if command is None and self.mode == "map":
                command = {
                    "kp_5": "top", "kp_up": "front", "kp_right": "side",
                    "kp_subtract": "free", "kp_add": "focus",
                }.get(key)
        if command is None:
            return
        self._log(
            "shortcut",
            source="panda_viewport",
            key=key,
            command=command,
            control=control,
            shift=shift,
            pointer=(
                self._mouse_pixel_position()
                if self.mouseWatcherNode.hasMouse() else None
            ),
        )
        actions = {
            "new_object": self._add_object,
            "new_highway": self._add_highway,
            "new_gate": self._add_gate,
            "new_map": self._new_map,
            "reload": self._reload_all,
            "save": self._save_all,
            "undo": self._undo,
            "redo": self._redo,
            "delete": self._delete_selection,
            "galaxy": self._show_galaxy,
            "map": self._open_last_map,
            "top": lambda: self._set_camera_mode("top"),
            "front": lambda: self._set_camera_mode("front"),
            "side": lambda: self._set_camera_mode("side"),
            "free": lambda: self._set_camera_mode("free"),
            "focus": self._focus_selection,
        }
        actions[command]()

    def _handle_viewport_key(self, key: str) -> None:
        self._dispatch_viewport_key(key)
        self._set_camera_key(key, True)

    def _update_keyboard_modifiers(self, keysym: str, pressed: bool, state: int) -> None:
        previous = self._last_mouse_modifiers
        if keysym in {"Shift_L", "Shift_R", "Control_L", "Control_R"}:
            if pressed:
                self._held_modifier_keys.add(keysym)
            else:
                self._held_modifier_keys.discard(keysym)
        shift_down = bool(self._held_modifier_keys & {"Shift_L", "Shift_R"})
        control_down = bool(self._held_modifier_keys & {"Control_L", "Control_R"})
        if keysym not in {"Shift_L", "Shift_R"}:
            shift_down = shift_down or bool(state & 0x1)
        if keysym not in {"Control_L", "Control_R"}:
            control_down = control_down or bool(state & 0x4)
        self._last_mouse_modifiers = control_down, shift_down
        if self._last_mouse_modifiers != previous:
            self._log(
                "modifier_change",
                source="tk",
                keysym=keysym,
                pressed=pressed,
                control=control_down,
                shift=shift_down,
            )
            if shift_down and not previous[1]:
                self._arm_shift_copy_drag()

    def _on_toplevel_deactivate(self, _event) -> None:
        self._log("window_focus_lost")
        self._cancel_transform_gesture()
        self._map_pan_drag = None
        self._held_modifier_keys.clear()
        self._last_mouse_modifiers = (False, False)
        self._held_camera_keys.clear()
        self._orbit_last = None
        self._alt_down_sources.clear()

    def _refresh_menu_context(self) -> None:
        map_state = "normal" if menu_command_enabled("objects_menu", self.mode) else "disabled"
        view = self._menu_controls["view"]
        for key in (
            "top", "front", "side", "free", "focus", "show_grid", "snap",
            "grid_spacing_label", "spacing_0.1", "spacing_1", "spacing_10",
            "spacing_50", "selected_visible", "field_preview", "field_collisions",
            "field_area_boundaries", "highway_path_lines",
        ):
            view[key].configure(state=map_state)
        objects = self._menu_controls["objects"]
        objects["new_object"].configure(
            state="normal" if menu_command_enabled("new_object", self.mode) else "disabled"
        )
        objects["new_highway"].configure(
            state="normal" if menu_command_enabled("new_highway", self.mode) else "disabled"
        )
        objects["new_gate"].configure(
            state="normal" if menu_command_enabled(
                "new_gate", self.mode, selected_kind=self._selected_kind
            ) else "disabled"
        )
        self._menu_controls["edit"]["delete"].configure(
            state="normal" if menu_command_enabled(
                "delete", self.mode,
                selected_map_count=len(self.state.selected_map_ids),
                selected_object_count=len(self.state.selected_object_ids),
            ) else "disabled",
        )
        if self.mode == "map" and not self._objects_menu_attached:
            self._menu_buttons["objects"].pack(side="left", padx=1, before=self._menu_buttons["help"])
            self._objects_menu_attached = True
        elif self.mode != "map" and self._objects_menu_attached:
            self._menu_buttons["objects"].pack_forget()
            self._objects_menu_attached = False
            if self._active_menu == "objects":
                self._close_menu()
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

    def _build_context_menus(self) -> None:
        galaxy = tk.Menu(self.root, tearoff=False)
        galaxy.add_command(label="New Map", command=self._new_map)
        galaxy.add_command(label="Open Map", command=self._open_map)
        galaxy.add_command(label="Delete selected map(s)", command=self._delete_map)
        hierarchy = tk.Menu(self.root, tearoff=False)
        hierarchy.add_command(label="New Object", command=self._add_object_from_menu)
        hierarchy.add_command(label="New Highway", command=self._add_highway)
        hierarchy.add_command(label="New Gate", command=self._add_gate)
        hierarchy.add_separator()
        hierarchy.add_command(label="Gate Up", command=lambda: self._move_gate(-1))
        hierarchy.add_command(label="Gate Down", command=lambda: self._move_gate(1))
        hierarchy.add_command(label="Delete selected", command=self._delete_object)
        hierarchy.add_command(label="Clone selected", command=self._clone_selected_objects)
        viewport = tk.Menu(self.root, tearoff=False)
        viewport.add_command(label="New Object", command=self._add_object_from_menu)
        viewport.add_command(label="New Highway", command=self._add_highway)
        viewport.add_command(label="New Gate", command=self._add_gate)
        viewport.add_separator()
        viewport.add_command(label="Gate Up", command=lambda: self._move_gate(-1))
        viewport.add_command(label="Gate Down", command=lambda: self._move_gate(1))
        viewport.add_command(label="Delete selected", command=self._delete_object)
        self._context_menus = {
            "galaxy": galaxy, "hierarchy": hierarchy, "viewport": viewport,
        }

    def _traverse_map_pickers(self) -> None:
        self._pick_queue.clearEntries()
        if self._scene_root is not None and not self._scene_root.isEmpty():
            self._pick_traverser.traverse(self._scene_root)
            self._pick_queue.collect()
        map_id = self.state.selected_map_id
        if map_id is None:
            return
        for root in self._field_scene_roots.get(map_id, {}).values():
            if not root.isEmpty() and not root.isHidden():
                self._pick_traverser.traverse(root)
                self._pick_queue.collect()

    def _disable_button_modifier_prefixes(self) -> None:
        for button_thrower in self.buttonThrowers:
            button_thrower.node().setModifierButtons(ModifierButtons())

    def _show_help(self) -> None:
        self._log("help_opened")
        messagebox.showinfo(
            "Map Editor – Controls",
            "Ctrl+A: New Object    Ctrl+H: New Highway    Ctrl+G: New Gate\n"
            "F1: Galaxy    F2: last opened map    Delete: delete selection\n"
            "Ctrl+Z / Ctrl+Y: Undo / Redo\n"
            "NumPad 5/8/6: Top/Front/Side    NumPad +/-: Focus/Free\n"
            "WASD: move camera    Free: Space/C up/down    Shift: 5x speed\n"
            "Mouse wheel: zoom\n"
            "Middle-drag: pan view    Right-drag: orbit Free camera\n"
            "Shift-click: extend selection    Shift-drag: duplicate and move\n"
            "Alt: toggle Move/Rotate    Snap uses the displayed grid spacing\n"
            "View: toggle field area boundaries and Highway path lines",
            parent=self.root,
        )

    def _show_log_location(self) -> None:
        self._log("log_location_opened", log_file=str(self._log_path))
        messagebox.showinfo(
            "Editor session log",
            f"Session log file:\n{self._log_path}",
            parent=self.root,
        )

    def _set_context_menu_state(self, menu: tk.Menu, galaxy: bool = False) -> None:
        if galaxy:
            menu.entryconfigure(0, state="normal")
            menu.entryconfigure(
                1,
                state="normal" if menu_command_enabled(
                    "open_map", self.mode, selected_map_count=len(self.state.selected_map_ids)
                ) else "disabled",
            )
            menu.entryconfigure(
                2,
                state="normal" if self.state.selected_map_ids else "disabled",
            )
            return
        new_object_state = "normal" if self.mode == "map" else "disabled"
        menu.entryconfigure(0, state=new_object_state)
        menu.entryconfigure(1, state=new_object_state)
        menu.entryconfigure(
            2,
            state="normal" if menu_command_enabled(
                "new_gate", self.mode, selected_kind=self._selected_kind
            ) else "disabled",
        )
        if menu.index("end") is not None:
            menu.entryconfigure(
                4, state="normal" if self._gate_move_available(-1) else "disabled"
            )
            menu.entryconfigure(
                5, state="normal" if self._gate_move_available(1) else "disabled"
            )
        menu.entryconfigure(
            6,
            state="normal" if self.mode == "map" and self.state.selected_object_ids else "disabled",
        )
        if menu is self._context_menus["hierarchy"]:
            menu.entryconfigure(
                7,
                state="normal" if self.mode == "map" and self.state.selected_object_ids else "disabled",
            )

    def _gate_move_available(self, direction: int) -> bool:
        if self.mode != "map" or self._selected_kind != "gate":
            return False
        try:
            document = self.state.get_map(self.state.selected_map_id)
            highway, gate = self._find_gate(document, self.state.selected_object_id)
        except KeyError:
            return False
        index = next(
            index for index, item in enumerate(highway.gates)
            if item.instance_id == gate.instance_id
        )
        return index > 0 if direction < 0 else index < len(highway.gates) - 1

    def _tree_context_menu(self, event) -> str:
        iid = self.object_tree.identify_row(event.y)
        if iid in self._tree_records:
            if iid not in self.object_tree.selection():
                self._tree_click(event)
            else:
                record = self._tree_records[iid]
                if record[2] is not None:
                    if not self._commit_inspector_before_selection():
                        return "break"
                    self._select_instance(record[2])
        menu = self._context_menus["hierarchy"]
        self._set_context_menu_state(menu)
        self._log(
            "context_menu_opened",
            context="hierarchy",
            item=self._tree_records.get(iid),
        )
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _galaxy_context_menu(self, event) -> str:
        overlapping = self.galaxy_canvas.find_overlapping(
            event.x - 2, event.y - 2, event.x + 2, event.y + 2
        )
        map_id = None
        for item in reversed(overlapping):
            map_id = next(
                (tag[4:] for tag in self.galaxy_canvas.gettags(item) if tag.startswith("map_")),
                None,
            )
            if map_id in {document.id for document in self.state.maps}:
                break
            map_id = None
        if map_id is not None:
            if not self._commit_inspector_before_selection():
                return "break"
            self.state.select_map(map_id)
            self._selected_kind, self._selected_id = "map", map_id
            self._refresh_all()
        menu = self._context_menus["galaxy"]
        self._set_context_menu_state(menu, galaxy=True)
        self._log("context_menu_opened", context="galaxy", target_map=map_id)
        menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _begin_context_click(self) -> None:
        if self.mode == "map" and self.mouseWatcherNode.hasMouse():
            self._context_click_start = self._mouse_pixel_position()
            self._log("viewport_context_click_start", pointer=self._context_click_start)

    def _end_context_click(self) -> None:
        start, self._context_click_start = self._context_click_start, None
        if start is None or self.mode != "map" or not self.mouseWatcherNode.hasMouse():
            return
        current = self._mouse_pixel_position()
        if math.dist(start, current) > 5.0:
            return
        self._ray_path.node().modifySolid(0).setFromLens(
            self.camNode, *self.mouseWatcherNode.getMouse()
        )
        self._pick_queue.clearEntries()
        if self._scene_root is not None:
            self._traverse_map_pickers()
            self._pick_queue.sortEntries()
            tagged_entries = tuple(
                self._pick_queue.getEntry(index)
                for index in range(self._pick_queue.getNumEntries())
                if not self._pick_queue.getEntry(index).getIntoNodePath().findNetPythonTag(
                    "map-instance-id"
                ).isEmpty()
            )
            item_entry = next((
                entry for entry in tagged_entries
                if entry.getIntoNodePath().findNetPythonTag(
                    "field-preview-content"
                ).isEmpty()
            ), tagged_entries[0] if tagged_entries else None)
            if item_entry is not None:
                tag = item_entry.getIntoNodePath().findNetPythonTag("map-instance-id")
                instance_id = tag.getPythonTag("map-instance-id")
                if instance_id not in self.state.selected_object_ids:
                    self._select_instance(instance_id)
        menu = self._context_menus["viewport"]
        self._set_context_menu_state(menu)
        x = self.viewport.winfo_rootx() + int(current[0])
        y = self.viewport.winfo_rooty() + int(current[1])
        self._log(
            "context_menu_opened",
            context="viewport",
            pointer=current,
            selected_ids=list(self.state.selected_object_ids),
        )
        menu.tk_popup(x, y)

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
        ray = CollisionRay()
        ray_node = CollisionNode("map-editor-ray")
        ray_node.setFromCollideMask(0x2 | 0x4)
        ray_node.addSolid(ray)
        self._ray_path = self.cam.attachNewNode(ray_node)
        self._pick_queue = MapPickQueue(self._ray_path)
        self._pick_traverser.addCollider(self._ray_path, self._pick_queue.handler)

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
        if self._transform_gesture_active():
            self._log("camera_mode_change_blocked", requested=mode)
            return
        previous_mode = self._camera_mode
        if mode != previous_mode:
            self._log(
                "camera_mode_change_started",
                previous=previous_mode,
                requested=mode,
            )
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
        self._refresh_grid_for_view()
        self._update_gizmo()
        self._update_status()
        if mode != previous_mode:
            self._log("camera_mode_changed", previous=previous_mode, current=mode)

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
        if self._transform_gesture_active():
            return
        previous_distance = self._camera_distance
        self._log(
            "camera_zoom_started",
            direction="in" if direction < 0 else "out",
            camera_distance=previous_distance,
        )
        factor = 0.86 if direction < 0 else 1.16
        self._camera_distance = min(5000.0, max(10.0, self._camera_distance * factor))
        if self._camera_mode == "free":
            self._position_free_camera()
        else:
            self._set_camera_mode(self._camera_mode)
        self._refresh_grid_for_view()
        self._update_gizmo()
        self._log(
            "camera_zoom",
            direction="in" if direction < 0 else "out",
            previous_distance=previous_distance,
            camera_distance=self._camera_distance,
        )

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
        if self._transform_gesture_active():
            self._cancel_transform_gesture()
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
        self._refresh_grid_for_view()

    def _step_panda(self) -> None:
        if not self.root.winfo_exists():
            return
        if self.mode == "map" and self._skybox is not None:
            self._skybox.setPos(self.camera.getPos(self.render))
        if self._gizmo_drag is None and self._rotation_drag is None:
            self._move_camera_from_keys()
        if self._gizmo_drag is not None:
            if self.mouseWatcherNode.hasMouse() and self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                self._update_gizmo_drag()
            else:
                self._end_gizmo_drag()
        elif self._rotation_drag is not None:
            if self.mouseWatcherNode.hasMouse() and self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                self._update_rotation_drag()
            else:
                self._end_rotation_drag()
        elif self._map_pan_drag is not None:
            if self.mouseWatcherNode.hasMouse() and self.mouseWatcherNode.isButtonDown(MouseButton.two()):
                self._update_map_pan()
            else:
                self._end_viewport_pan()
        elif self._viewport_drag is not None:
            if self.mouseWatcherNode.hasMouse() and self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                self._update_viewport_drag()
            else:
                self._end_viewport_drag()
        if (
            self._camera_mode == "free"
            and self.mouseWatcherNode.hasMouse()
            and self._viewport_drag is None
            and self._gizmo_drag is None
            and self._rotation_drag is None
            and self._map_pan_drag is None
        ):
            mouse = self.mouseWatcherNode.getMouse()
            if self.mouseWatcherNode.isButtonDown(MouseButton.three()):
                if self._orbit_last is not None:
                    self._free_heading -= (mouse.x - self._orbit_last[0]) * 2.8
                    self._free_pitch = min(
                        1.45, max(-1.45, self._free_pitch - (mouse.y - self._orbit_last[1]) * 2.2)
                    )
                    self._position_free_camera()
                    self._refresh_grid_for_view()
                self._orbit_last = (mouse.x, mouse.y)
            else:
                if self._orbit_last is not None:
                    self._log(
                        "free_camera_orbit_end",
                        heading=self._free_heading,
                        pitch=self._free_pitch,
                        camera_distance=self._camera_distance,
                    )
                self._orbit_last = None
        if self.mode == "map":
            self._sync_field_nebula_volumes()
        self._update_gizmo_hover()
        self.taskMgr.step()
        self.root.after(16, self._step_panda)

    def _set_camera_key(self, key: str, pressed: bool) -> None:
        if pressed:
            shift_down = (
                self._last_mouse_modifiers[1]
                or self.mouseWatcherNode.isButtonDown(KeyboardButton.shift())
            )
            control_down = (
                self._last_mouse_modifiers[0]
                or self.mouseWatcherNode.isButtonDown(KeyboardButton.control())
            )
            if not control_down and (
                not shift_down or self._camera_mode == "free"
            ):
                was_held = key in self._held_camera_keys
                self._held_camera_keys.add(key)
                if not was_held:
                    self._log("camera_key_down", source="panda_viewport", key=key)
        else:
            was_held = key in self._held_camera_keys
            self._held_camera_keys.discard(key)
            if was_held:
                self._log("camera_key_up", source="panda_viewport", key=key)

    def _set_mouse_modifier(self, index: int, pressed: bool) -> None:
        previous = self._last_mouse_modifiers
        modifiers = list(self._last_mouse_modifiers)
        modifiers[index] = pressed
        self._last_mouse_modifiers = tuple(modifiers)
        if self._last_mouse_modifiers != previous:
            self._log(
                "modifier_change",
                source="panda",
                key="control" if index == 0 else "shift",
                pressed=pressed,
            )
            if index == 1 and pressed:
                self._arm_shift_copy_drag()

    def _modifier_is_down(self, index: int) -> bool:
        if self._last_mouse_modifiers[index]:
            return True
        if not self.mouseWatcherNode.hasMouse():
            return False
        key = KeyboardButton.control() if index == 0 else KeyboardButton.shift()
        return self.mouseWatcherNode.isButtonDown(key)

    def _arm_shift_copy_drag(self) -> None:
        drag = self._viewport_drag
        if (
            drag is None
            or not self.mouseWatcherNode.hasMouse()
            or not self.mouseWatcherNode.isButtonDown(MouseButton.one())
        ):
            return
        current = self._mouse_pixel_position()
        if math.dist(drag["start"], current) < DUPLICATE_DRAG_THRESHOLD:
            return
        if drag["kind"] == "box":
            if not self.state.selected_object_ids:
                return
            drag["kind"] = "move"
            drag["selected_ids"] = tuple(self.state.selected_object_ids)
            drag["start_positions"] = {
                instance_id: Vec3(self._visual_nodes[instance_id].getPos(self.render))
                for instance_id in self._selected_transform_ids()
                if instance_id in self._visual_nodes
            }
            drag["target_id"] = self.state.selected_object_id
            if self._viewport_selection_box is not None and not self._viewport_selection_box.isEmpty():
                self._viewport_selection_box.removeNode()
            self._viewport_selection_box = None
        if drag["kind"] != "move" or not drag["start_positions"]:
            return
        if drag.get("shift"):
            return
        drag["shift"] = True
        drag["current"] = current
        self._show_object_duplicate_previews(drag)
        self._log(
            "shift_duplicate_armed",
            target_id=drag.get("target_id"),
            selected_ids=list(drag.get("selected_ids", ())),
            start_pointer=drag["start"],
            current_pointer=current,
        )

    def _move_camera_from_keys(self) -> None:
        if (
            not self._held_camera_keys
            or self.mode != "map"
            or self._transform_gesture_active()
        ):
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
            right = camera_quat.getRight()
            right.z = 0.0
            if right.lengthSquared() > 1e-8:
                right.normalize()
            up = camera_quat.getUp()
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
        if self._camera_mode == "free":
            if "space" in self._held_camera_keys:
                movement += up
            if "c" in self._held_camera_keys:
                movement -= up
        if movement.lengthSquared() <= 1e-8:
            return
        movement.normalize()
        speed_multiplier = (
            5.0 if self._camera_mode == "free" and self._modifier_is_down(1) else 1.0
        )
        movement *= max(25.0, self._camera_distance * 0.6) * frame_dt * speed_multiplier
        self._camera_target += movement
        self.camera.setPos(self.render, self.camera.getPos(self.render) + movement)
        self._update_gizmo()
        self._refresh_grid_for_view()

    def _render_map(self, document: MapDocument) -> None:
        self._clear_preview()
        self._scene_root = self.render.attachNewNode(f"map-preview-{document.id}")
        self._draw_preview_grid(self._scene_root)
        self._skybox = create_equirectangular_skybox(
            self.loader,
            self._scene_root,
            validate_map_document_assets(self.project_root, document),
        )
        for item in document.objects:
            definition = load_object_definition(self.project_root, item.asset_id)
            node = self._scene_root.attachNewNode(f"object-{item.instance_id}")
            node.setPos(*item.position)
            node.setHpr(*item.rotation_degrees)
            node.setPythonTag("map-instance-id", item.instance_id)
            model, center, _ = load_obj_model(
                self.loader, node, definition.model_path,
                f"{definition.name}-model", definition.textures.get("diffuse"),
            )
            model.setPos(-center)
            scale = definition.configs["scale"]
            model.setScale(scale)
            self._add_picker(
                node, item.instance_id,
                definition.configs["collision_radius"] * scale,
            )
            self._visual_nodes[item.instance_id] = node
            if item.instance_id in self._hidden_instance_ids:
                node.hide()

        self._render_field_previews(document)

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
            route_node = build_route_visualization(
                self._scene_root, samples,
                name=f"route-{highway.instance_id}",
            )
            self._highway_route_nodes[highway.instance_id] = route_node
            if self.show_highway_path_lines.get():
                route_node.show()
            else:
                route_node.hide()
        self._highlight_selected()
        self._rendered_document = document

    @staticmethod
    def _draw_field_ellipsoid(
        parent: NodePath,
        name: str,
        semi_axes: tuple[float, float, float],
        fraction: float,
        color: Vec4,
        thickness: float,
    ) -> None:
        axes = tuple(axis * fraction for axis in semi_axes)
        lines = LineSegs(name)
        lines.setThickness(thickness)
        lines.setColor(color)
        samples = 64
        for first, second in ((0, 1), (0, 2), (1, 2)):
            for sample in range(samples + 1):
                angle = 2.0 * math.pi * sample / samples
                point = [0.0, 0.0, 0.0]
                point[first] = axes[first] * math.cos(angle)
                point[second] = axes[second] * math.sin(angle)
                if sample == 0:
                    lines.moveTo(*point)
                else:
                    lines.drawTo(*point)
        parent.attachNewNode(lines.create()).setLightOff(1)

    def _render_field_previews(self, document: MapDocument) -> None:
        changed = self._field_preview_cache.reconcile(
            document.id, self.state.field_lifetimes(document)
        )
        for field_id in changed:
            key = (document.id, field_id)
            root = self._field_scene_roots.get(document.id, {}).pop(field_id, None)
            if root is not None and not root.isEmpty():
                root.removeNode()
            self._field_nebula_nodes.pop(key, None)
            self._field_nebula_camera_inside.pop(key, None)
            for mapping in (
                self._field_content_roots, self._field_boundary_roots,
                self._field_area_boundary_roots,
                self._field_boundary_signatures, self._field_root_picker_nodes,
                self._field_generated_nodes, self._field_preview_nodes,
                self._field_collision_nodes,
            ):
                mapping.pop(key, None)
        previews = self._field_preview_cache.load_map(self.project_root, document)
        active_ids = {field.instance_id for field in document.fields}
        for map_id, roots in self._field_scene_roots.items():
            for field_id, root in roots.items():
                if map_id == document.id and field_id in active_ids:
                    root.show()
                else:
                    root.hide()

        self._field_preview_counts = {}
        for instance in document.fields:
            key = (document.id, instance.instance_id)
            asset = load_field_definition(self.project_root, instance.asset_id)
            root = self._field_scene_roots.get(document.id, {}).get(instance.instance_id)
            if root is None:
                root = self.render.attachNewNode(
                    f"field-{document.id}-{instance.instance_id}"
                )
                root.setPythonTag("map-instance-id", instance.instance_id)
                root.setPythonTag("field-preview-content", True)
                self._field_scene_roots.setdefault(document.id, {})[
                    instance.instance_id
                ] = root
                self._field_content_roots[key] = root.attachNewNode(
                    f"field-generated-{instance.instance_id}"
                )
                self._field_generated_nodes[key] = []
                self._field_preview_nodes[key] = []
                self._field_collision_nodes[key] = []
                root.show()
            root.setPos(*instance.position)
            root.setHpr(*instance.rotation_degrees)
            if instance.instance_id in self._hidden_instance_ids:
                root.hide()
            self._visual_nodes[instance.instance_id] = root
            self._update_field_boundary(root, instance, asset, key)
            self._create_field_nebula_preview(
                key, root, instantiate_field(asset, instance)
            )

            cached = previews.get(instance.instance_id)
            if cached is None:
                self._field_preview_counts[instance.instance_id] = None
            else:
                if (
                    self.show_field_preview.get() or self.show_field_collisions.get()
                ) and not self._field_generated_nodes.get(key) and cached.objects:
                    self._build_field_preview_content(key, cached)
                self._field_preview_counts[instance.instance_id] = (
                    len(cached.objects), cached.definition.object_max_count
                )
        self._sync_field_nebula_volumes()

    def _create_field_nebula_preview(
        self,
        key: tuple[str, str],
        root: NodePath,
        field: FieldDefinition,
    ) -> None:
        previous = self._field_nebula_nodes.pop(key, None)
        if previous is not None and not previous.isEmpty():
            previous.removeNode()
        self._field_nebula_camera_inside.pop(key, None)
        if field.nebula is None or field.nebula.density <= 0:
            return
        if self._field_nebula_noise_texture is None:
            self._field_nebula_noise_texture = create_nebula_noise_texture()
        if self._field_nebula_shader is None:
            self._field_nebula_shader = create_nebula_volume_shader()
        local_field = replace(
            field,
            position_mm=(0, 0, 0),
            rotation_millidegrees=(0, 0, 0),
        )
        node = create_nebula_volume_node(
            root,
            local_field,
            self._field_nebula_noise_texture,
            self._field_nebula_shader,
        )
        node.setColorScaleOff()
        if not self.show_field_nebula.get():
            node.hide()
        self._field_nebula_nodes[key] = node

    def _sync_field_nebula_volumes(self) -> None:
        if not self._field_nebula_nodes:
            return
        camera_position = self.camera.getPos(self.render)
        for key, node in self._field_nebula_nodes.items():
            if node.isEmpty():
                continue
            root = self._field_scene_roots.get(key[0], {}).get(key[1])
            if root is None or root.isEmpty():
                continue
            orientation = root.getQuat(self.render)
            node.setShaderInput("cameraOrigin", camera_position)
            node.setShaderInput("fieldCenter", root.getPos(self.render))
            node.setShaderInput(
                "fieldAxisX", orientation.xform(Vec3(1.0, 0.0, 0.0))
            )
            node.setShaderInput(
                "fieldAxisY", orientation.xform(Vec3(0.0, 1.0, 0.0))
            )
            node.setShaderInput(
                "fieldAxisZ", orientation.xform(Vec3(0.0, 0.0, 1.0))
            )
            camera_local = node.getRelativePoint(self.render, camera_position)
            camera_inside = camera_local.lengthSquared() < 1.0
            if self._field_nebula_camera_inside.get(key) != camera_inside:
                node.setDepthTest(not camera_inside)
                node.setAttrib(CullFaceAttrib.make(
                    CullFaceAttrib.MCullCounterClockwise
                    if camera_inside
                    else CullFaceAttrib.MCullClockwise
                ))
                self._field_nebula_camera_inside[key] = camera_inside

    def _update_field_boundary(
        self, root: NodePath, instance, asset, key: tuple[str, str]
    ) -> None:
        signature = (
            instance.size,
            asset.id,
            bool(asset.object_choices),
            asset.nebula,
            instance.object_area,
            instance.nebula_intensity_area,
        )
        if self._field_boundary_signatures.get(key) == signature:
            return
        previous = self._field_boundary_roots.get(key)
        if previous is not None and not previous.isEmpty():
            previous.removeNode()
        boundary = root.attachNewNode(f"field-boundaries-{instance.instance_id}")
        self._draw_field_ellipsoid(
            boundary, f"field-boundary-{instance.instance_id}",
            instance.size, 1.0, Vec4(0.30, 0.78, 0.96, 0.9), 2.0,
        )
        area_boundaries = boundary.attachNewNode(
            f"field-area-boundaries-{instance.instance_id}"
        )
        if asset.object_choices and asset.nebula is not None:
            self._draw_field_ellipsoid(
                area_boundaries, f"object-area-{instance.instance_id}",
                instance.size, instance.object_area,
                Vec4(0.95, 0.67, 0.24, 0.85), 1.5,
            )
        if asset.nebula is not None:
            self._draw_field_ellipsoid(
                area_boundaries, f"nebula-fade-{instance.instance_id}",
                instance.size, instance.nebula_intensity_area,
                Vec4(*map(float, asset.nebula.color), 0.75), 1.5,
            )
        if self.show_field_area_boundaries.get():
            area_boundaries.show()
        else:
            area_boundaries.hide()
        self._field_boundary_roots[key] = boundary
        self._field_area_boundary_roots[key] = area_boundaries
        self._update_field_boundary_visibility()

        old_picker = self._field_root_picker_nodes.get(key)
        if old_picker is not None:
            old_picker.removeNode()
        collision = CollisionNode(f"field-pick-{instance.instance_id}")
        collision.setFromCollideMask(0)
        collision.setIntoCollideMask(0x2)
        collision.addSolid(CollisionSphere(0, 0, 0, max(instance.size)))
        picker = root.attachNewNode(collision)
        picker.setPythonTag("field-pick-size", instance.size)
        self._field_root_picker_nodes[key] = picker
        self._field_boundary_signatures[key] = signature

    def _update_field_boundary_visibility(self) -> None:
        show_areas = self.show_field_area_boundaries.get()
        selected_field_key = (
            (self.state.selected_map_id, self._selected_id)
            if self._selected_kind == "field"
            else None
        )
        for key, boundary in self._field_boundary_roots.items():
            if boundary.isEmpty():
                continue
            if show_areas or key == selected_field_key:
                boundary.show()
            else:
                boundary.hide()
            area_boundary = self._field_area_boundary_roots.get(key)
            if area_boundary is None or area_boundary.isEmpty():
                continue
            if show_areas:
                area_boundary.show()
            else:
                area_boundary.hide()

    def _build_field_preview_content(self, key, cached) -> None:
        content = self._field_content_roots.get(key)
        if content is None or content.isEmpty():
            return
        # Generator output is world-space in the frame captured at Renew, not
        # in the current (possibly moved/rotated) placement frame.
        frame = NodePath("field-generation-frame")
        frame.setPos(*cached.definition.position)
        frame.setHpr(*cached.definition.rotation_degrees)
        for item in cached.objects:
            if not self.show_field_preview.get() and not self.show_field_collisions.get():
                break
            definition = load_object_definition(self.project_root, item.asset_id)
            node = content.attachNewNode(f"field-object-{item.instance_id}")
            generated = NodePath("generated-transform")
            generated.setPos(*item.position)
            generated.setHpr(*item.rotation_degrees)
            node.setMat(generated.getMat(frame))
            node.setPythonTag("map-instance-id", item.field_id)
            node.setPythonTag("field-preview-content", True)
            self._field_generated_nodes[key].append(node)
            if self.show_field_preview.get():
                model, center, _ = load_obj_model(
                    self.loader, node, definition.model_path,
                    f"{definition.name}-preview", definition.textures.get("diffuse"),
                )
                model.setPos(-center)
                model.setScale(
                    definition.configs["scale"] * item.scale_multiplier
                )
                self._field_preview_nodes[key].append(model)
            if self.show_field_collisions.get():
                radius = (
                    definition.configs["collision_radius"]
                    * definition.configs["scale"]
                    * item.scale_multiplier
                )
                collision = node.attachNewNode(f"field-collision-{item.instance_id}")
                self._draw_field_ellipsoid(
                    collision, f"field-collision-radius-{item.instance_id}",
                    (radius, radius, radius), 1.0,
                    Vec4(1.0, 0.38, 0.24, 0.7), 1.0,
                )
                self._field_collision_nodes[key].append(collision)

    def _clear_field_preview_content(self, key: tuple[str, str]) -> None:
        content = self._field_content_roots.get(key)
        if content is not None and not content.isEmpty():
            content.removeNode()
        self._field_generated_nodes[key] = []
        self._field_preview_nodes[key] = []
        self._field_collision_nodes[key] = []
        map_roots = self._field_scene_roots.get(key[0], {})
        root = map_roots.get(key[1])
        if root is not None and not root.isEmpty():
            self._field_content_roots[key] = root.attachNewNode(
                f"field-generated-{key[1]}"
            )

    def _clear_field_preview_scene(self) -> None:
        for picker in self._field_root_picker_nodes.values():
            picker.removeNode()
        for roots in self._field_scene_roots.values():
            for root in roots.values():
                if not root.isEmpty():
                    root.removeNode()
        self._field_preview_cache.clear()
        self._field_scene_roots.clear()
        self._field_boundary_roots.clear()
        self._field_area_boundary_roots.clear()
        self._field_content_roots.clear()
        self._field_boundary_signatures.clear()
        self._field_root_picker_nodes.clear()
        self._field_generated_nodes.clear()
        self._field_preview_nodes.clear()
        self._field_collision_nodes.clear()
        self._field_nebula_nodes.clear()
        self._field_nebula_camera_inside.clear()
        self._visual_nodes.clear()

    def _clear_preview(self) -> None:
        if self._transform_gesture_active():
            self._cancel_transform_gesture()
        for picker in self._picker_nodes:
            self._pick_traverser.removeCollider(picker)
            picker.removeNode()
        self._picker_nodes.clear()
        self._visual_nodes.clear()
        for roots in self._field_scene_roots.values():
            for root in roots.values():
                if not root.isEmpty():
                    root.hide()
        self._field_preview_counts.clear()
        self._gizmo_root = None
        self._gizmo_drag = None
        self._rotation_drag = None
        self._gizmo_segments = ()
        self._gizmo_center = None
        self._gizmo_hover = None
        self._gizmo_world_geometry.clear()
        self._viewport_drag = None
        self._preview_duplicate_nodes.clear()
        if self._viewport_selection_box is not None and not self._viewport_selection_box.isEmpty():
            self._viewport_selection_box.removeNode()
        self._viewport_selection_box = None
        if self._scene_root is not None and not self._scene_root.isEmpty():
            self._scene_root.removeNode()
        self._scene_root = None
        self._highway_route_nodes.clear()
        self._grid_node = None
        self._grid_signature = None
        self._rendered_document = None
        self._skybox = None

    def _draw_preview_grid(self, parent: NodePath) -> None:
        if not self.show_grid.get():
            self._grid_signature = None
            return
        lines = LineSegs("map-editor-xy-grid")
        lines.setThickness(1.0)
        lines.setColor(Vec4(0.25, 0.34, 0.33, 0.45))
        spacing = float(self.snap_step.get())
        origin, axis_u, axis_v = self._grid_plane()
        bounds = self._grid_plane_view_bounds(origin, axis_u, axis_v)
        if bounds is None:
            self._grid_signature = None
            return
        coordinates_u, coordinates_v = grid_line_coordinates(bounds, spacing)
        min_u, min_v, max_u, max_v = bounds
        for coordinate in coordinates_u:
            lines.moveTo(origin + axis_u * coordinate + axis_v * min_v)
            lines.drawTo(origin + axis_u * coordinate + axis_v * max_v)
        for coordinate in coordinates_v:
            lines.moveTo(origin + axis_u * min_u + axis_v * coordinate)
            lines.drawTo(origin + axis_u * max_u + axis_v * coordinate)
        self._grid_node = parent.attachNewNode(lines.create())
        self._grid_node.setLightOff(1)
        self._grid_node.setDepthWrite(False)
        self._grid_node.setDepthTest(True)
        self._grid_signature = self._current_grid_signature()

    def _grid_plane(self) -> tuple[Vec3, Vec3, Vec3]:
        if self._camera_mode == "front":
            return Vec3(0, 0, 0), Vec3(1, 0, 0), Vec3(0, 0, 1)
        if self._camera_mode == "side":
            return Vec3(0, 0, 0), Vec3(0, 1, 0), Vec3(0, 0, 1)
        return Vec3(0, 0, 0), Vec3(1, 0, 0), Vec3(0, 1, 0)

    def _grid_plane_view_bounds(
        self, origin: Vec3, axis_u: Vec3, axis_v: Vec3
    ) -> tuple[float, float, float, float] | None:
        lens = self.camNode.getLens()
        normal = axis_u.cross(axis_v)
        projected = []
        for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            near, far = Point3(), Point3()
            if not lens.extrude(Point2(x, y), near, far):
                continue
            near_world = self.render.getRelativePoint(self.cam, near)
            far_world = self.render.getRelativePoint(self.cam, far)
            direction = far_world - near_world
            denominator = direction.dot(normal)
            if abs(denominator) < 1e-7:
                continue
            amount = (origin - near_world).dot(normal) / denominator
            if not 0.0 <= amount <= 1.0:
                continue
            point = near_world + direction * amount
            offset = point - origin
            projected.append((offset.dot(axis_u), offset.dot(axis_v)))
        if len(projected) < 3:
            return None
        return (
            min(point[0] for point in projected),
            min(point[1] for point in projected),
            max(point[0] for point in projected),
            max(point[1] for point in projected),
        )

    def _current_grid_signature(self) -> tuple:
        spacing = max(float(self.snap_step.get()), 1e-6)
        return (
            self._camera_mode,
            round(self._camera_distance, 1),
            round(self._free_heading, 3),
            round(self._free_pitch, 3),
            max(self.win.getXSize(), 1),
            max(self.win.getYSize(), 1),
            tuple(round(value / spacing) for value in self._camera_target),
            spacing,
        )

    def _refresh_grid_for_view(self) -> None:
        if getattr(self, "mode", None) != "map" or self._scene_root is None:
            return
        if not self.show_grid.get():
            if self._grid_node is not None and not self._grid_node.isEmpty():
                self._grid_node.removeNode()
            self._grid_node = None
            self._grid_signature = None
            return
        signature = self._current_grid_signature()
        if signature == self._grid_signature:
            return
        if self._grid_node is not None and not self._grid_node.isEmpty():
            self._grid_node.removeNode()
        self._grid_node = None
        self._draw_preview_grid(self._scene_root)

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
        self._gizmo_segments = ()
        self._gizmo_center = None
        self._gizmo_world_geometry.clear()
        if (
            self.mode != "map"
            or self._scene_root is None
            or self.state.selected_object_id is None
            or self._selected_kind not in {"object", "field", "gate", "highway"}
        ):
            return
        pivot = self._selected_gizmo_pivot()
        if self._rotation_drag is not None:
            pivot = self._scene_root.getRelativePoint(
                self.render, Point3(*self._rotation_drag["pivot"])
            )
        if pivot is None:
            return
        length = self._gizmo_world_length(pivot)
        mode_name = "rotate" if self._rotation_mode else "translate"
        self._gizmo_root = self._scene_root.attachNewNode(f"editor-{mode_name}-gizmo")
        self._gizmo_root.setPos(self._scene_root, pivot)
        colors = {
            "x": Vec4(0.96, 0.3, 0.25, 1),
            "y": Vec4(0.35, 0.88, 0.48, 1),
            "z": Vec4(0.34, 0.62, 1, 1),
        }
        axes = {
            "x": Vec3(1, 0, 0),
            "y": Vec3(0, 1, 0),
            "z": Vec3(0, 0, 1),
        }
        camera_quat = self.camera.getQuat(self._scene_root)
        camera_forward = camera_quat.getForward()
        camera_right = camera_quat.getRight()
        camera_up = camera_quat.getUp()
        visible_axes = visible_gizmo_axes(self._camera_mode, self._rotation_mode)
        world_segments: list[tuple[str, Vec3, Vec3, int, float | None, float | None]] = []

        if self._rotation_mode:
            for axis_name in visible_axes:
                normal = axes[axis_name]
                first = Vec3(0, 1, 0) if axis_name == "x" else Vec3(1, 0, 0)
                if abs(first.dot(normal)) > 0.9:
                    first = Vec3(0, 0, 1)
                second = normal.cross(first)
                ring_points = tuple(
                    (first * math.cos(math.tau * index / 64)
                     + second * math.sin(math.tau * index / 64)) * length
                    for index in range(65)
                )
                handle_id = f"rotate:{axis_name}"
                lines = LineSegs(f"editor-rotation-ring-{axis_name}")
                lines.setThickness(6.0 if self._gizmo_hover == handle_id else 5.0)
                color = colors[axis_name]
                if self._gizmo_hover == handle_id:
                    color = Vec4(min(color.x * 1.25, 1), min(color.y * 1.25, 1),
                                 min(color.z * 1.25, 1), 1)
                lines.setColor(color)
                for index in range(64):
                    start_angle = math.tau * index / 64
                    end_angle = math.tau * (index + 1) / 64
                    start, end = ring_points[index], ring_points[index + 1]
                    lines.moveTo(start)
                    lines.drawTo(end)
                    world_segments.append(
                        (handle_id, start, end, 1, start_angle, end_angle)
                    )
                marker_base = first * length
                marker_tip = marker_base + second * (length * 0.2)
                marker_side = first * (length * 0.08)
                marker_segments = (
                    (marker_base, marker_tip),
                    (marker_tip, marker_tip - second * (length * 0.1) + marker_side),
                    (marker_tip, marker_tip - second * (length * 0.1) - marker_side),
                )
                for start, end in marker_segments:
                    lines.moveTo(start)
                    lines.drawTo(end)
                    world_segments.append(
                        (handle_id, start, end, 0, 0.0, 0.0)
                    )
                self._gizmo_root.attachNewNode(lines.create()).setLightOff(1)
                self._gizmo_world_geometry[handle_id] = {
                    "axis": Vec3(normal),
                    "first": Vec3(first),
                    "second": Vec3(second),
                    "length": length,
                }
                self._add_gizmo_label(
                    f"editor-rotation-label-{axis_name}",
                    {"x": "P", "y": "R", "z": "H"}[axis_name],
                    colors[axis_name],
                    marker_tip * 1.08,
                    length,
                )
        else:
            for axis_name in visible_axes:
                direction = axes[axis_name]
                tip = direction * length
                side = direction.cross(camera_forward)
                if side.lengthSquared() < 1e-8:
                    side = camera_right
                side.normalize()
                head = tip - direction * (length * 0.22)
                head_side = side * (length * 0.09)
                handle_id = f"translate:{axis_name}"
                line_color = colors[axis_name]
                if self._gizmo_hover == handle_id:
                    line_color = Vec4(
                        min(line_color.x * 1.25, 1),
                        min(line_color.y * 1.25, 1),
                        min(line_color.z * 1.25, 1),
                        1,
                    )
                lines = LineSegs(f"editor-gizmo-{axis_name}")
                lines.setThickness(6.0 if self._gizmo_hover == handle_id else 4.0)
                lines.setColor(line_color)
                arrow_segments = (
                    (Vec3(0), tip, 2),
                    (tip, head + head_side, 0),
                    (tip, head - head_side, 0),
                )
                for start, end, priority in arrow_segments:
                    lines.moveTo(start)
                    lines.drawTo(end)
                    world_segments.append(
                        (handle_id, start, end, priority, None, None)
                    )
                self._gizmo_root.attachNewNode(lines.create()).setLightOff(1)
                self._gizmo_world_geometry[handle_id] = {
                    "axis": Vec3(direction),
                    "length": length,
                }
                self._add_gizmo_label(
                    f"editor-gizmo-label-{axis_name}",
                    axis_name.upper(),
                    colors[axis_name],
                    tip + camera_up * (length * 0.04),
                    length,
                )

            if self._camera_mode != "free":
                right, up = camera_right, camera_up
                extent = length * 0.12
                center_lines = LineSegs("editor-gizmo-center")
                center_lines.setThickness(6.0 if self._gizmo_hover == "translate:view-plane" else 5.0)
                center_lines.setColor(Vec4(0.98, 0.92, 0.68, 1))
                center_segments = (
                    (-right * extent, right * extent),
                    (-up * extent, up * extent),
                )
                for start, end in center_segments:
                    center_lines.moveTo(start)
                    center_lines.drawTo(end)
                    world_segments.append(
                        ("translate:view-plane", start, end, 1, None, None)
                    )
                self._gizmo_root.attachNewNode(center_lines.create()).setLightOff(1)

        projected: list[ProjectedSegment] = []
        for handle_id, start, end, priority, angle_start, angle_end in world_segments:
            segment = self._project_gizmo_segment(
                pivot + start,
                pivot + end,
                handle_id,
                priority,
                angle_start,
                angle_end,
            )
            if segment is not None:
                projected.append(segment)
        self._gizmo_segments = tuple(projected)
        if not self._rotation_mode and self._camera_mode != "free":
            self._gizmo_center = self._project_to_viewport(pivot)

    def _add_gizmo_label(
        self, name: str, text: str, color: Vec4, position: Vec3, length: float
    ) -> None:
        label = TextNode(name)
        label.setText(text)
        label.setTextColor(color)
        label_path = self._gizmo_root.attachNewNode(label)
        label_path.setPos(position)
        label_path.setScale(max(0.03, length * 0.09))
        label_path.setBillboardPointEye()
        label_path.setLightOff(1)

    def _project_gizmo_segment(
        self,
        start: Vec3,
        end: Vec3,
        handle_id: str,
        priority: int,
        angle_start: float | None,
        angle_end: float | None,
    ) -> ProjectedSegment | None:
        start_camera = self.cam.getRelativePoint(self.render, start)
        end_camera = self.cam.getRelativePoint(self.render, end)
        near = max(float(self.camNode.getLens().getNear()), 1e-4)
        if start_camera.y < near and end_camera.y < near:
            return None
        if start_camera.y < near:
            fraction = (near - start_camera.y) / (end_camera.y - start_camera.y)
            start = start + (end - start) * fraction
            start_camera = self.cam.getRelativePoint(self.render, start)
            if angle_start is not None and angle_end is not None:
                angle_start += (angle_end - angle_start) * fraction
        elif end_camera.y < near:
            fraction = (near - end_camera.y) / (start_camera.y - end_camera.y)
            end = end + (start - end) * fraction
            end_camera = self.cam.getRelativePoint(self.render, end)
            if angle_start is not None and angle_end is not None:
                angle_end = angle_start + (angle_end - angle_start) * (1.0 - fraction)
        start_screen = self._project_camera_point(start_camera)
        end_screen = self._project_camera_point(end_camera)
        if start_screen is None or end_screen is None:
            return None
        unclipped_start, unclipped_end = start_screen, end_screen
        clipped = clip_segment_to_rect(
            start_screen,
            end_screen,
            max(self.win.getXSize(), 1),
            max(self.win.getYSize(), 1),
        )
        if clipped is None:
            return None
        screen_dx = unclipped_end[0] - unclipped_start[0]
        screen_dy = unclipped_end[1] - unclipped_start[1]
        screen_length_squared = screen_dx * screen_dx + screen_dy * screen_dy
        if screen_length_squared > 1e-12:
            clip_start_fraction = (
                (clipped[0][0] - unclipped_start[0]) * screen_dx
                + (clipped[0][1] - unclipped_start[1]) * screen_dy
            ) / screen_length_squared
            clip_end_fraction = (
                (clipped[1][0] - unclipped_start[0]) * screen_dx
                + (clipped[1][1] - unclipped_start[1]) * screen_dy
            ) / screen_length_squared
            if angle_start is not None and angle_end is not None:
                unclipped_angle_start, unclipped_angle_end = angle_start, angle_end
                angle_start = unclipped_angle_start + (
                    unclipped_angle_end - unclipped_angle_start
                ) * clip_start_fraction
                angle_end = unclipped_angle_start + (
                    unclipped_angle_end - unclipped_angle_start
                ) * clip_end_fraction
        return ProjectedSegment(
            handle_id,
            clipped[0],
            clipped[1],
            (start_camera.y + end_camera.y) * 0.5,
            priority,
            angle_start,
            angle_end,
        )

    def _project_camera_point(self, camera_position: Vec3) -> tuple[float, float] | None:
        projected = Point2()
        if not self.camNode.getLens().project(camera_position, projected):
            return None
        width = max(self.win.getXSize(), 1)
        height = max(self.win.getYSize(), 1)
        return ((projected.x + 1.0) * width * 0.5, (1.0 - projected.y) * height * 0.5)

    def _selected_transform_ids(self) -> tuple[str, ...]:
        selected_ids = list(self.state.selected_object_ids)
        document = self.state.get_map(self.state.selected_map_id)
        for selected_id in tuple(selected_ids):
            highway = next(
                (item for item in document.highways if item.instance_id == selected_id),
                None,
            )
            if highway is not None:
                selected_ids.extend(gate.instance_id for gate in highway.gates)
        return tuple(
            item_id for item_id in dict.fromkeys(selected_ids)
            if item_id in self._visual_nodes
        )

    def _selected_gizmo_pivot(self) -> Vec3 | None:
        document = self.state.get_map(self.state.selected_map_id)
        if self._selected_kind == "highway":
            highway = next(
                (item for item in document.highways if item.instance_id == self.state.selected_object_id),
                None,
            )
            if highway is None or not highway.gates:
                return None
            return Vec3(*highway_rotation_pivot(
                gate.position for gate in highway.gates
            ))
        selected = self._visual_nodes.get(self.state.selected_object_id)
        return selected.getPos(self._scene_root) if selected is not None else None

    def _gizmo_world_length(self, pivot: Vec3) -> float:
        if self._camera_mode == "free":
            lens = self.camNode.getLens()
            camera_position = self.cam.getRelativePoint(self.render, pivot)
            depth = max(1.0, camera_position.y)
            length = 2.0 * depth * math.tan(math.radians(lens.getFov().y * 0.5)) * 0.075
        else:
            length = self._camera_distance * 1.15 * 0.075
        return max(0.1, length)

    def _project_to_viewport(self, world_position: Vec3) -> tuple[float, float] | None:
        camera_position = self.cam.getRelativePoint(self.render, world_position)
        if camera_position.y < max(float(self.camNode.getLens().getNear()), 1e-4):
            return None
        return self._project_camera_point(camera_position)

    def _mouse_pixel_position(self) -> tuple[float, float]:
        mouse = self.mouseWatcherNode.getMouse()
        return (
            (mouse.x + 1.0) * max(self.win.getXSize(), 1) * 0.5,
            (1.0 - mouse.y) * max(self.win.getYSize(), 1) * 0.5,
        )

    def _transform_gesture_active(self) -> bool:
        return self._gizmo_drag is not None or self._rotation_drag is not None

    def _viewport_ray(
        self, pointer: tuple[float, float]
    ) -> tuple[Vec3, Vec3] | None:
        width = max(self.win.getXSize(), 1)
        height = max(self.win.getYSize(), 1)
        normalized = Point2(
            pointer[0] * 2.0 / width - 1.0,
            1.0 - pointer[1] * 2.0 / height,
        )
        near_point, far_point = Point3(), Point3()
        if not self.camNode.getLens().extrude(normalized, near_point, far_point):
            return None
        origin = self.render.getRelativePoint(self.cam, near_point)
        far_world = self.render.getRelativePoint(self.cam, far_point)
        direction = far_world - origin
        if direction.lengthSquared() <= 1e-12:
            return None
        direction.normalize()
        return Vec3(origin), Vec3(direction)

    def _pick_gizmo_handle(self, pointer: tuple[float, float]):
        if not self._gizmo_segments:
            return None
        return pick_gizmo_handle(
            pointer,
            self._gizmo_segments,
            self._gizmo_center if not self._rotation_mode else None,
        )

    def _update_gizmo_hover(self) -> None:
        if (
            self.mode != "map"
            or not hasattr(self, "win")
            or not hasattr(self, "_gizmo_segments")
            or not self.mouseWatcherNode.hasMouse()
            or self._transform_gesture_active()
            or self._map_pan_drag is not None
        ):
            return
        hit = self._pick_gizmo_handle(self._mouse_pixel_position())
        handle_id = hit.handle_id if hit is not None else None
        if handle_id != self._gizmo_hover:
            self._gizmo_hover = handle_id
            self._update_gizmo()

    def _begin_gizmo_drag(self, axis_name: str) -> bool:
        instance_id = self.state.selected_object_id
        if instance_id is None or self._scene_root is None or not self.mouseWatcherNode.hasMouse():
            return False
        if self._selected_kind not in {"object", "field", "gate", "highway"}:
            return False
        if axis_name.startswith("translate:"):
            axis_name = axis_name.split(":", 1)[1]
        if (
            self._rotation_mode
            or (
                axis_name != "view-plane"
                and axis_name not in visible_gizmo_axes(self._camera_mode, False)
            )
        ):
            return False
        pivot = self._selected_gizmo_pivot()
        if pivot is None:
            return False
        start_positions = {
            selected_id: Vec3(self._visual_nodes[selected_id].getPos(self.render))
            for selected_id in self._selected_transform_ids()
            if selected_id in self._visual_nodes
            and not self._visual_nodes[selected_id].isEmpty()
        }
        if not start_positions:
            return False
        pointer = self._mouse_pixel_position()
        pivot_world = self.render.getRelativePoint(self._scene_root, Point3(*pivot))
        if axis_name == "view-plane":
            camera_quat = self.camera.getQuat(self.render)
            axis = None
            initial_parameter = None
            fallback = False
        else:
            axis = Vec3({"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[axis_name])
            ray = self._viewport_ray(pointer)
            if ray is None:
                return False
            initial_parameter = ray_axis_parameter(
                tuple(ray[0]), tuple(ray[1]), tuple(pivot_world), tuple(axis)
            )
            fallback = initial_parameter is None
        if axis_name == "view-plane" and self._camera_mode == "free":
            return False
        self._gizmo_drag = {
            "instance_ids": tuple(start_positions),
            "axis_name": axis_name,
            "axis": axis,
            "pivot": Vec3(pivot_world),
            "fallback": fallback,
            "initial_parameter": initial_parameter,
            "start_mouse": pointer,
            "start_positions": start_positions,
            "translation": Vec3(0),
        }
        self._held_camera_keys.clear()
        self._log(
            "gizmo_drag_start",
            axis=axis_name,
            fallback=fallback,
            pivot=tuple(float(value) for value in pivot_world),
            instance_ids=list(start_positions),
            start_positions={
                key: tuple(float(value) for value in value)
                for key, value in start_positions.items()
            },
        )
        return True

    def _world_units_per_pixel(self, world_position: Vec3) -> float:
        height = max(self.win.getYSize(), 1)
        if self._camera_mode != "free":
            return max(float(self._orthographic_lens.getFilmSize().y) / height, 1e-6)
        camera_position = self.cam.getRelativePoint(self.render, world_position)
        depth = max(camera_position.y, 1.0)
        fov = math.radians(self.camNode.getLens().getFov().y)
        return max(2.0 * depth * math.tan(fov * 0.5) / height, 1e-6)

    def _begin_rotation_drag(self, axis_name: str, hit=None) -> bool:
        if self._scene_root is None or not self.mouseWatcherNode.hasMouse():
            return False
        if self._selected_kind not in {"object", "field", "gate", "highway"}:
            return False
        if (
            not self._rotation_mode
            or axis_name not in visible_gizmo_axes(self._camera_mode, True)
        ):
            return False
        document = self.state.get_map(self.state.selected_map_id)
        instance_ids = self._selected_transform_ids()
        if not instance_ids:
            return False
        pivot = self._selected_gizmo_pivot()
        if pivot is None:
            return False
        start_transforms = {}
        for instance_id in instance_ids:
            item = next(
                (item for item in document.objects if item.instance_id == instance_id),
                None,
            )
            if item is not None:
                start_transforms[instance_id] = (item.position, item.rotation_degrees)
                continue
            field = next(
                (item for item in document.fields if item.instance_id == instance_id),
                None,
            )
            if field is not None:
                start_transforms[instance_id] = (
                    field.position,
                    field.rotation_degrees,
                )
            else:
                _highway, gate = self._find_gate(document, instance_id)
                start_transforms[instance_id] = (
                    gate.position,
                    gate.rotation_degrees,
                )
        handle_id = f"rotate:{axis_name}"
        geometry = self._gizmo_world_geometry.get(handle_id)
        if geometry is None:
            return False
        pivot_world = self.render.getRelativePoint(self._scene_root, Point3(*pivot))
        pointer = self._mouse_pixel_position()
        ray = self._viewport_ray(pointer)
        if ray is None:
            return False
        normal = Vec3(geometry["axis"])
        first = Vec3(geometry["first"])
        second = Vec3(geometry["second"])
        intersection = ray_plane_intersection(
            tuple(ray[0]), tuple(ray[1]), tuple(pivot_world), tuple(normal)
        )
        fallback = intersection is None
        if intersection is not None:
            ring_vector = Vec3(*intersection) - pivot_world
            if ring_vector.lengthSquared() <= 1e-10:
                return False
            ring_vector.normalize()
            start_angle = math.atan2(ring_vector.dot(second), ring_vector.dot(first))
        else:
            if hit is None or hit.handle_id != handle_id or hit.segment is None:
                return False
            start_angle = 0.0
            if hit.segment.angle_start is not None and hit.segment.angle_end is not None:
                start_angle = (
                    hit.segment.angle_start
                    + (hit.segment.angle_end - hit.segment.angle_start)
                    * hit.segment_fraction
                )
        tangent, pixels_per_radian = self._rotation_screen_tangent(
            pivot_world, first, second, float(geometry["length"]), start_angle
        )
        if tangent is None or pixels_per_radian <= 1e-4:
            return False
        self._rotation_drag = {
            "axis": axis_name,
            "pivot": tuple(float(value) for value in pivot_world),
            "normal": tuple(float(value) for value in normal),
            "first": tuple(float(value) for value in first),
            "second": tuple(float(value) for value in second),
            "ring_length": float(geometry["length"]),
            "fallback": fallback,
            "last_pointer": pointer,
            "last_ring_vector": (
                tuple(float(value) for value in ring_vector)
                if intersection is not None else None
            ),
            "current_angle": start_angle,
            "total_angle": 0.0,
            "fallback_tangent": tangent,
            "fallback_pixels_per_radian": pixels_per_radian,
            "start_transforms": start_transforms,
            "rotate_positions": self._selected_kind == "highway" or len(instance_ids) > 1,
        }
        self._held_camera_keys.clear()
        self._log(
            "rotation_drag_start",
            axis=axis_name,
            fallback=fallback,
            pivot=tuple(float(value) for value in pivot_world),
            instance_ids=list(start_transforms),
            rotate_positions=self._rotation_drag["rotate_positions"],
        )
        return True

    def _rotation_screen_tangent(
        self,
        pivot: Vec3,
        first: Vec3,
        second: Vec3,
        length: float,
        angle: float,
    ) -> tuple[tuple[float, float] | None, float]:
        step = 0.01

        def project(value: float) -> tuple[float, float] | None:
            point = pivot + (
                first * math.cos(value) + second * math.sin(value)
            ) * length
            return self._project_to_viewport(point)

        before, after = project(angle - step), project(angle + step)
        if before is None or after is None:
            return None, 0.0
        dx = after[0] - before[0]
        dy = after[1] - before[1]
        pixels_per_radian = math.hypot(dx, dy) / (2.0 * step)
        if pixels_per_radian <= 1e-4:
            origin = project(angle)
            if origin is None:
                return None, 0.0
            for probe in (0.02, 0.05, 0.1, 0.2):
                forward = project(angle + probe)
                if forward is None:
                    continue
                dx, dy = forward[0] - origin[0], forward[1] - origin[1]
                pixels_per_radian = math.hypot(dx, dy) / probe
                if pixels_per_radian > 1e-4:
                    break
            else:
                return None, 0.0
        return (dx / math.hypot(dx, dy), dy / math.hypot(dx, dy)), pixels_per_radian

    def _update_rotation_drag(self) -> None:
        drag = self._rotation_drag
        if drag is None:
            return
        pointer = self._mouse_pixel_position()
        ray = self._viewport_ray(pointer)
        delta_angle = 0.0
        if not drag["fallback"]:
            if ray is None:
                return
            intersection = ray_plane_intersection(
                tuple(ray[0]), tuple(ray[1]), drag["pivot"], drag["normal"]
            )
            if intersection is None:
                return
            vector = Vec3(*intersection) - Vec3(*drag["pivot"])
            if vector.lengthSquared() <= 1e-10:
                return
            vector.normalize()
            delta_angle = signed_angle_between(
                drag["last_ring_vector"],
                tuple(float(value) for value in vector),
                drag["normal"],
            )
            drag["last_ring_vector"] = tuple(float(value) for value in vector)
        else:
            tangent, pixels_per_radian = self._rotation_screen_tangent(
                Vec3(*drag["pivot"]),
                Vec3(*drag["first"]),
                Vec3(*drag["second"]),
                drag["ring_length"],
                drag["current_angle"],
            )
            if tangent is not None and pixels_per_radian > 1e-4:
                drag["fallback_tangent"] = tangent
                drag["fallback_pixels_per_radian"] = pixels_per_radian
            motion = (
                pointer[0] - drag["last_pointer"][0],
                pointer[1] - drag["last_pointer"][1],
            )
            delta_angle = (
                motion[0] * drag["fallback_tangent"][0]
                + motion[1] * drag["fallback_tangent"][1]
            ) / drag["fallback_pixels_per_radian"]
        drag["last_pointer"] = pointer
        drag["current_angle"] += delta_angle
        drag["total_angle"] += delta_angle
        degrees = math.degrees(drag["total_angle"])
        pivot = drag["pivot"]
        transforms = {}
        for instance_id, (position, rotation) in drag["start_transforms"].items():
            new_position = (
                rotate_position(position, pivot, drag["axis"], degrees)
                if drag["rotate_positions"] else position
            )
            new_rotation = rotate_hpr(rotation, drag["axis"], degrees)
            transforms[instance_id] = (new_position, new_rotation)
            node = self._visual_nodes.get(instance_id)
            if node is not None:
                node.setPos(*new_position)
                node.setHpr(*new_rotation)
        drag["transforms"] = transforms
        self._update_gizmo()

    def _end_rotation_drag(self) -> None:
        drag, self._rotation_drag = self._rotation_drag, None
        if drag is None:
            return
        transforms = drag.get("transforms")
        unchanged = not transforms or all(
            all(
                abs(current - initial) < 1e-5
                for current, initial in zip(
                    (*transforms[instance_id][0], *transforms[instance_id][1]),
                    (*start[0], *start[1]),
                )
            )
            for instance_id, start in drag["start_transforms"].items()
        )
        if unchanged:
            self._log(
                "rotation_drag_end",
                changed=False,
                axis=drag["axis"],
                instance_ids=list(drag["start_transforms"]),
            )
            self._refresh_all()
            self._apply_pending_rotation_mode()
            return
        try:
            document = self.state.get_map(self.state.selected_map_id)
            changed = rotate_map_objects(document, transforms)
            self.state.update_map(changed, "Rotate instances")
            self._log(
                "rotation_drag_end",
                changed=True,
                axis=drag["axis"],
                transforms=transforms,
            )
            self._refresh_all()
            self._apply_pending_rotation_mode()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))
            self._refresh_all()
            self._apply_pending_rotation_mode()

    def _set_rotation_mode(self, enabled: bool) -> None:
        if self._transform_gesture_active():
            current = (
                self._pending_rotation_mode
                if self._pending_rotation_mode is not None
                else self._rotation_mode
            )
            if current == enabled:
                return
            self._pending_rotation_mode = enabled
            self._log(
                "transform_mode_change_deferred",
                requested="rotate" if enabled else "move",
            )
            return
        if self._rotation_mode == enabled:
            return
        self._rotation_mode = enabled
        self._log(
            "transform_mode_change_started",
            requested="rotate" if enabled else "move",
        )
        self._update_gizmo()
        self._update_status()
        self._log("transform_mode_changed", mode="rotate" if enabled else "move")

    def _apply_pending_rotation_mode(self) -> None:
        if self._transform_gesture_active() or self._pending_rotation_mode is None:
            return
        enabled, self._pending_rotation_mode = self._pending_rotation_mode, None
        self._set_rotation_mode(enabled)

    def _set_alt_key_state(self, pressed: bool, source: str) -> None:
        was_down = bool(self._alt_down_sources)
        if pressed:
            self._alt_down_sources.add(source)
        else:
            self._alt_down_sources.discard(source)
        is_down = bool(self._alt_down_sources)
        if pressed and not was_down and is_down:
            self._log("alt_pressed", source=source)
            current = (
                self._pending_rotation_mode
                if self._pending_rotation_mode is not None
                else self._rotation_mode
            )
            self._set_rotation_mode(not current)
        elif not pressed:
            self._log("alt_released", source=source, still_down=is_down)

    def _update_gizmo_drag(self) -> None:
        drag = self._gizmo_drag
        if drag is None or self._scene_root is None:
            return
        pointer = self._mouse_pixel_position()
        pointer_delta = (
            pointer[0] - drag["start_mouse"][0],
            pointer[1] - drag["start_mouse"][1],
        )
        if drag["axis_name"] == "view-plane":
            camera_quat = self.camera.getQuat(self.render)
            units = self._world_units_per_pixel(drag["pivot"])
            translation = (
                camera_quat.getRight() * (pointer_delta[0] * units)
                - camera_quat.getUp() * (pointer_delta[1] * units)
            )
        elif drag["fallback"]:
            distance = -pointer_delta[1] * self._world_units_per_pixel(drag["pivot"])
            translation = drag["axis"] * distance
        else:
            ray = self._viewport_ray(pointer)
            if ray is None:
                return
            parameter = ray_axis_parameter(
                tuple(ray[0]),
                tuple(ray[1]),
                tuple(drag["pivot"]),
                tuple(drag["axis"]),
            )
            if parameter is None:
                return
            translation = drag["axis"] * (
                parameter - drag["initial_parameter"]
            )
        drag["translation"] = translation
        for instance_id, start_position in drag["start_positions"].items():
            node = self._visual_nodes.get(instance_id)
            if node is not None:
                node.setPos(self.render, start_position + translation)
        if self._gizmo_root is not None and not self._gizmo_root.isEmpty():
            pivot = self._scene_root.getRelativePoint(
                self.render, Point3(*(drag["pivot"] + translation))
            )
            self._gizmo_root.setPos(self._scene_root, pivot)

    def _end_gizmo_drag(self) -> None:
        drag = self._gizmo_drag
        self._gizmo_drag = None
        if drag is None or self._scene_root is None:
            self._apply_pending_rotation_mode()
            return
        translation = Vec3(drag["translation"])
        if self.snap_enabled.get() and translation.lengthSquared() > 1e-12:
            spacing = float(self.snap_step.get())
            if drag["axis_name"] == "view-plane":
                camera_quat = self.camera.getQuat(self.render)
                right, up = camera_quat.getRight(), camera_quat.getUp()
                horizontal = round(translation.dot(right) / spacing) * spacing
                vertical = round(translation.dot(up) / spacing) * spacing
                translation = right * horizontal + up * vertical
            else:
                amount = round(translation.dot(drag["axis"]) / spacing) * spacing
                translation = drag["axis"] * amount
        positions = {
            instance_id: tuple(float(value) for value in start_position + translation)
            for instance_id, start_position in drag["start_positions"].items()
        }
        if translation.lengthSquared() <= 1e-10:
            for instance_id, start_position in drag["start_positions"].items():
                node = self._visual_nodes.get(instance_id)
                if node is not None:
                    node.setPos(self.render, start_position)
            self._log(
                "gizmo_drag_end",
                changed=False,
                instance_ids=list(drag["instance_ids"]),
            )
            self._update_gizmo()
            self._apply_pending_rotation_mode()
            return
        document = self.state.get_map(self.state.selected_map_id)
        try:
            changed = self._document_with_object_positions(document, positions)
            self.state.update_map(changed, "Move instance")
            self._log(
                "gizmo_drag_end",
                changed=True,
                instance_ids=list(drag["instance_ids"]),
                positions=positions,
            )
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))
            self._refresh_all()
        self._apply_pending_rotation_mode()

    def _cancel_transform_gesture(self) -> None:
        translation, self._gizmo_drag = self._gizmo_drag, None
        rotation, self._rotation_drag = self._rotation_drag, None
        if translation is None and rotation is None:
            self._pending_rotation_mode = None
            return
        if translation is not None:
            for instance_id, position in translation["start_positions"].items():
                node = self._visual_nodes.get(instance_id)
                if node is not None and not node.isEmpty():
                    node.setPos(self.render, position)
        if rotation is not None:
            for instance_id, (position, hpr) in rotation["start_transforms"].items():
                node = self._visual_nodes.get(instance_id)
                if node is not None and not node.isEmpty():
                    node.setPos(*position)
                    node.setHpr(*hpr)
        self._log("transform_drag_cancelled")
        self._update_gizmo()
        self._apply_pending_rotation_mode()

    def _end_mouse_drag(self) -> None:
        if self._gizmo_drag is not None:
            self._end_gizmo_drag()
        elif self._rotation_drag is not None:
            self._end_rotation_drag()
        elif self._viewport_drag is not None:
            self._end_viewport_drag()

    def _document_with_object_positions(self, document: MapDocument, positions: dict[str, tuple[float, float, float]]) -> MapDocument:
        return move_map_objects(document, positions)

    def _pick_instance(self) -> None:
        if self.mode != "map" or not self.mouseWatcherNode.hasMouse():
            return
        control, shift = self._last_mouse_modifiers
        if self.mouseWatcherNode.hasMouse():
            control = control or self.mouseWatcherNode.isButtonDown(KeyboardButton.control())
            shift = shift or self.mouseWatcherNode.isButtonDown(KeyboardButton.shift())
        self._log(
            "viewport_click",
            pointer=self._mouse_pixel_position(),
            control=control,
            shift=shift,
        )
        if self._scene_root is None:
            return
        pointer = self._mouse_pixel_position()
        gizmo_hit = self._pick_gizmo_handle(pointer)
        if gizmo_hit is not None:
            self._log(
                "gizmo_handle_pick",
                handle=gizmo_hit.handle_id,
                distance=gizmo_hit.distance,
            )
            if (
                shift
                and self._selected_kind != "field"
                and self.state.selected_object_ids
            ):
                if not self._commit_inspector_before_selection():
                    return
                self._start_selected_group_drag(source="gizmo")
                return
            if not self._commit_inspector_before_selection():
                return
            if gizmo_hit.handle_id.startswith("rotate:"):
                started = self._begin_rotation_drag(
                    gizmo_hit.handle_id.split(":", 1)[1],
                    gizmo_hit,
                )
            else:
                started = self._begin_gizmo_drag(
                    gizmo_hit.handle_id.split(":", 1)[1]
                )
            if not started:
                self.status_var.set(
                    "The selected handle could not start a stable transform; "
                    "the object was not moved."
                )
            return
        self._ray_path.node().modifySolid(0).setFromLens(
            self.camNode, *self.mouseWatcherNode.getMouse()
        )
        self._pick_queue.clearEntries()
        self._traverse_map_pickers()
        self._pick_queue.sortEntries()
        tagged_entries = tuple(
            self._pick_queue.getEntry(index)
            for index in range(self._pick_queue.getNumEntries())
            if not self._pick_queue.getEntry(index).getIntoNodePath().findNetPythonTag(
                "map-instance-id"
            ).isEmpty()
        )
        object_entry = next((
            entry for entry in tagged_entries
            if entry.getIntoNodePath().findNetPythonTag(
                "field-preview-content"
            ).isEmpty()
        ), tagged_entries[0] if tagged_entries else None)
        if object_entry is None:
            self._log("viewport_pick_miss")
            if not self._commit_inspector_before_selection():
                return
            if shift and self.state.selected_object_ids:
                self._start_selected_group_drag(source="empty_viewport")
                return
            pixel = self._mouse_pixel_position()
            self._viewport_drag = {"kind": "box", "start": pixel, "current": pixel}
            self._draw_viewport_selection_box()
            return
        instance = object_entry.getIntoNodePath().findNetPythonTag("map-instance-id")
        instance_id = instance.getPythonTag("map-instance-id")
        self._log("viewport_pick_hit", instance_id=instance_id)
        if not self._commit_inspector_before_selection():
            return
        pending_shift_click = shift and instance_id in self.state.selected_object_ids
        if not pending_shift_click:
            self._select_instance(instance_id, control=control, shift=shift)
        if instance_id not in self.state.selected_object_ids:
            return
        start_positions = {
            selected_id: Vec3(self._visual_nodes[selected_id].getPos(self.render))
            for selected_id in self._selected_transform_ids()
            if selected_id in self._visual_nodes
        }
        self._start_selected_group_drag(
            start_positions=start_positions,
            shift=shift,
            pending_shift_click=pending_shift_click,
            target_id=instance_id,
            control=control,
            source="object",
        )

    def _start_selected_group_drag(
        self,
        *,
        start_positions: dict[str, Vec3] | None = None,
        shift: bool = True,
        pending_shift_click: bool = False,
        target_id: str | None = None,
        control: bool = False,
        source: str = "selected_group",
    ) -> None:
        if start_positions is None:
            start_positions = {
                selected_id: Vec3(self._visual_nodes[selected_id].getPos(self.render))
                for selected_id in self._selected_transform_ids()
                if selected_id in self._visual_nodes
            }
        if not start_positions:
            return
        pointer = self._mouse_pixel_position()
        self._viewport_drag = {
            "kind": "move",
            "start": pointer,
            "current": pointer,
            "start_positions": start_positions,
            "shift": shift,
            "selected_ids": tuple(self.state.selected_object_ids),
            "pending_shift_click": pending_shift_click,
            "target_id": target_id or self.state.selected_object_id,
        }
        self._log(
            "object_drag_start",
            target_id=self._viewport_drag["target_id"],
            shift=shift,
            control=control,
            source=source,
            selected_ids=list(self.state.selected_object_ids),
            start_positions={
                key: tuple(float(value) for value in value)
                for key, value in start_positions.items()
            },
        )

    def _update_viewport_drag(self) -> None:
        drag = self._viewport_drag
        if drag is None or self._scene_root is None:
            return
        current = self._mouse_pixel_position()
        drag["current"] = current
        if drag["kind"] == "box":
            if (
                self.state.selected_object_ids
                and self._modifier_is_down(1)
                and math.dist(drag["start"], current) >= DUPLICATE_DRAG_THRESHOLD
            ):
                self._arm_shift_copy_drag()
                drag = self._viewport_drag
                if drag is None or drag["kind"] != "move":
                    self._draw_viewport_selection_box()
                    return
                drag["current"] = current
            else:
                self._draw_viewport_selection_box()
                return
        dx, dy = current[0] - drag["start"][0], current[1] - drag["start"][1]
        camera_quat = self.camera.getQuat(self.render)
        selected_position = self._selected_gizmo_pivot()
        if selected_position is None:
            selected_position = Vec3(self._camera_target)
        units_per_pixel = self._world_units_per_pixel(selected_position)
        translation = Vec3(*pixels_to_world_translation(
            dx, dy,
            tuple(camera_quat.getRight()),
            tuple(camera_quat.getUp()),
            units_per_pixel,
        ))
        for instance_id, start_position in drag["start_positions"].items():
            node = self._visual_nodes.get(instance_id)
            if node is not None:
                node.setPos(self.render, start_position + translation)
        self._update_gizmo()
        self._refresh_grid_for_view()
        if (
            math.hypot(dx, dy) >= DUPLICATE_DRAG_THRESHOLD
            and self._modifier_is_down(1)
        ):
            drag["shift"] = True
        if drag.get("shift") and math.hypot(dx, dy) >= DUPLICATE_DRAG_THRESHOLD:
            self._show_object_duplicate_previews(drag)
        else:
            self._clear_duplicate_previews()

    def _show_object_duplicate_previews(self, drag: dict) -> None:
        if self._preview_duplicate_nodes:
            return
        for instance_id in drag["start_positions"]:
            original = self._visual_nodes.get(instance_id)
            if original is None:
                continue
            preview = original.copyTo(self._scene_root)
            preview.setPythonTag("map-instance-id", f"preview-{instance_id}")
            preview.setColorScale(0.45, 0.75, 1.0, 0.6)
            for collision_path in preview.findAllMatches("**/+CollisionNode"):
                collision_path.node().setIntoCollideMask(0)
                collision_path.node().setFromCollideMask(0)
            self._preview_duplicate_nodes.append(preview)

    def _clear_duplicate_previews(self) -> None:
        for preview in self._preview_duplicate_nodes:
            if not preview.isEmpty():
                preview.removeNode()
        self._preview_duplicate_nodes.clear()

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
        lines.setColor(Vec4(1.0, 1.0, 1.0, 1.0))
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
        self._viewport_selection_box.setBin("fixed", 100)

    def _end_viewport_drag(self) -> None:
        drag, self._viewport_drag = self._viewport_drag, None
        if drag is None:
            return
        if drag["kind"] == "move" and self.mouseWatcherNode.hasMouse():
            drag["current"] = self._mouse_pixel_position()
        if (
            drag["kind"] == "move"
            and drag.get("pending_shift_click")
            and math.dist(drag["start"], drag["current"]) < DUPLICATE_DRAG_THRESHOLD
        ):
            self._select_instance(drag["target_id"], shift=True)
            self._log(
                "shift_click_selection",
                target_id=drag["target_id"],
                selected_ids=list(self.state.selected_object_ids),
            )
            self._refresh_all()
            return
        if self._viewport_selection_box is not None and not self._viewport_selection_box.isEmpty():
            self._viewport_selection_box.removeNode()
        self._viewport_selection_box = None
        self._clear_duplicate_previews()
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
            self._log(
                "viewport_selection_box",
                bounds=[x0, y0, x1, y1],
                selected_ids=list(self.state.selected_object_ids),
            )
        else:
            positions = {
                instance_id: self._snap_position(tuple(float(value) for value in self._visual_nodes[instance_id].getPos(self._scene_root)))
                for instance_id in drag["start_positions"] if instance_id in self._visual_nodes
            }
            changed = self._document_with_object_positions(self.state.get_map(self.state.selected_map_id), positions)
            try:
                dx = drag["current"][0] - drag["start"][0]
                dy = drag["current"][1] - drag["start"][1]
                duplicate = (
                    (drag.get("shift") or self._modifier_is_down(1))
                    and math.hypot(dx, dy) >= DUPLICATE_DRAG_THRESHOLD
                )
                if duplicate:
                    original = self.state.get_map(self.state.selected_map_id)
                    copies = duplicate_map_objects(
                        original,
                        drag["selected_ids"],
                        self._next_instance_id,
                    )
                    changed = self._document_with_object_positions(copies, positions)
                    self.state.update_map(changed, "Duplicate and move instances")
                    self._log(
                        "object_group_duplicated",
                        source_ids=list(drag["selected_ids"]),
                        new_ids=sorted(self._all_instance_ids(changed) - self._all_instance_ids(original)),
                        delta_pixels=[dx, dy],
                        final_positions=positions,
                    )
                elif positions:
                    self.state.update_map(changed, "Move instances")
                    self._log(
                        "object_group_moved",
                        instance_ids=list(positions),
                        delta_pixels=[dx, dy],
                        final_positions=positions,
                    )
            except (ValueError, AssetLoadError, MapRepositoryError) as error:
                self._show_error(str(error))
        self._refresh_all()

    def _highlight_selected(self) -> None:
        for instance_id, node in self._visual_nodes.items():
            if instance_id in self.state.selected_object_ids:
                node.setColorScale(1.0, 0.82, 0.43, 1.0)
            else:
                node.clearColorScale()
        self._update_field_boundary_visibility()
        self._update_gizmo()

    def _refresh_all(self) -> None:
        self._refresh_tree()
        self._draw_galaxy()
        if self.mode == "map" and self.state.selected_map_id is not None:
            document = self.state.get_map(self.state.selected_map_id)
            if self._rendered_document != document:
                self._render_map(document)
            else:
                self._highlight_selected()
                self._refresh_grid_for_view()
        self._refresh_inspector()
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
            for item in document.objects:
                iid = f"object|{item.instance_id}"
                self.object_tree.insert(root_iid, "end", iid=iid, text=f"Object: {item.instance_id}")
                self._tree_records[iid] = ("object", document.id, item.instance_id)
                self._instance_items[item.instance_id] = iid
            for field in document.fields:
                iid = f"field|{field.instance_id}"
                self.object_tree.insert(root_iid, "end", iid=iid, text=f"Field: {field.instance_id}")
                self._tree_records[iid] = ("field", document.id, field.instance_id)
                self._instance_items[field.instance_id] = iid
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
        self._log(
            "object_selected",
            instance_id=instance_id,
            control=control,
            shift=shift,
            selected_ids=list(self.state.selected_object_ids),
        )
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
        if (
            self._galaxy_drag
            and self._galaxy_drag.get("kind") == "move"
            and self._galaxy_drag.get("shift")
            and self._galaxy_drag.get("duplicate_preview")
        ):
            for position in self._galaxy_drag["positions"].values():
                ghost_x = origin_x + position[0] * spacing
                ghost_y = origin_y - position[1] * spacing
                canvas.create_oval(
                    ghost_x - 10, ghost_y - 10, ghost_x + 10, ghost_y + 10,
                    fill="", outline="#e2f0e8", width=2, dash=(3, 2),
                )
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
        self._log(
            "galaxy_click",
            pointer=[event.x, event.y],
            target_map=map_id,
            control=control,
            shift=shift,
        )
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
                    "preview": {}, "moved": False, "shift": shift,
                    "duplicate_preview": False,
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
            drag["duplicate_preview"] = (
                drag["shift"]
                and math.hypot(dx, dy) >= DUPLICATE_DRAG_THRESHOLD
            )
        self._draw_galaxy()
        if drag["kind"] == "box":
            self._galaxy_selection_box = self.galaxy_canvas.create_rectangle(
                *drag["start"], *drag["current"], outline="#d0a55a", dash=(4, 3),
            )

    def _galaxy_release(self, event) -> None:
        self._galaxy_motion(event)
        drag, self._galaxy_drag = self._galaxy_drag, None
        if drag is None:
            return
        self._log(
            "galaxy_drag_end",
            kind=drag["kind"],
            start=drag["start"],
            end=drag.get("current"),
            shift=drag.get("shift", False),
            moved=drag.get("moved", False),
            final_positions=drag.get("preview", {}),
        )
        if drag["kind"] == "move" and drag["moved"]:
            self._last_galaxy_click_id = None
        try:
            if drag["kind"] == "move" and drag["moved"]:
                if drag["shift"] and drag["duplicate_preview"]:
                    updated = {
                        document.id: replace(
                            document,
                            galaxy_position=drag["preview"].get(
                                document.id, document.galaxy_position
                            ),
                        )
                        for document in self.state.maps
                    }
                    copies = []
                    existing_ids = set(updated)
                    for map_id in drag["positions"]:
                        copy_id = self._next_instance_id("map_copy", existing_ids)
                        existing_ids.add(copy_id)
                        copies.append(
                            duplicate_map_document(
                                self.state.get_map(map_id),
                                copy_id,
                                self._next_instance_id,
                            )
                        )
                    self.state.update_catalog(
                        (*updated.values(), *copies),
                        "Duplicate and move maps",
                    )
                    self._log(
                        "maps_duplicated",
                        source_map_ids=list(drag["positions"]),
                        copied_map_ids=[document.id for document in copies],
                        final_positions=drag["preview"],
                    )
                else:
                    updates = tuple(
                        replace(self.state.get_map(map_id), galaxy_position=position)
                        for map_id, position in drag["preview"].items()
                    )
                    self.state.update_maps(updates, "Move maps")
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
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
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
            self.status_var.set("No map has been opened in this session")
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
            world_object = next((item for item in document.objects if item.instance_id == item_id), None)
            if world_object is not None:
                name = f"Object: {item_id}"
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
        self._log("grid_visibility_changed", visible=self.show_grid.get())
        if self.mode == "map" and self.state.selected_map_id is not None:
            self._grid_signature = None
            self._refresh_grid_for_view()

    def _toggle_field_area_boundaries(self) -> None:
        visible = self.show_field_area_boundaries.get()
        self._log("field_area_boundaries_visibility_changed", visible=visible)
        self._update_field_boundary_visibility()

    def _toggle_highway_path_lines(self) -> None:
        visible = self.show_highway_path_lines.get()
        self._log("highway_path_lines_visibility_changed", visible=visible)
        for node in self._highway_route_nodes.values():
            if node.isEmpty():
                continue
            if visible:
                node.show()
            else:
                node.hide()

    def _toggle_snap(self) -> None:
        self._log(
            "snap_toggled",
            enabled=self.snap_enabled.get(),
            spacing=self.snap_step.get(),
        )
        self._update_status()

    def _grid_spacing_changed(self) -> None:
        self._log(
            "grid_spacing_changed",
            spacing=self.snap_step.get(),
            snap_enabled=self.snap_enabled.get(),
        )
        if self.mode == "map" and self.state.selected_map_id is not None:
            self._grid_signature = None
            self._refresh_grid_for_view()
        self._update_status()

    def _begin_pan(self, event) -> None:
        self._pan_start = (event.x, event.y)
        self._log("galaxy_pan_start", pointer=[event.x, event.y])

    def _drag_pan(self, event) -> None:
        if self._pan_start is None:
            return
        self.galaxy_pan[0] -= event.x - self._pan_start[0]
        self.galaxy_pan[1] -= event.y - self._pan_start[1]
        self._pan_start = (event.x, event.y)
        self._draw_galaxy()

    def _end_pan(self, _event=None) -> None:
        if self._pan_start is not None:
            self._log("galaxy_pan_end", pan=list(self.galaxy_pan))
        self._pan_start = None

    def _begin_viewport_pan(self) -> None:
        if (
            self.mode != "map"
            or not self.mouseWatcherNode.hasMouse()
            or self._transform_gesture_active()
        ):
            return
        pointer = self._mouse_pixel_position()
        self._map_pan_drag = {"start": pointer, "last": pointer}
        self._log(
            "map_pan_start",
            pointer=self._map_pan_drag["last"],
            camera_target=tuple(float(value) for value in self._camera_target),
        )
        self._held_camera_keys.clear()
        self._orbit_last = None

    def _update_map_pan(self) -> None:
        if self._map_pan_drag is None:
            return
        current = self._mouse_pixel_position()
        last = self._map_pan_drag["last"]
        dx, dy = current[0] - last[0], current[1] - last[1]
        self._map_pan_drag["last"] = current
        if abs(dx) < 0.01 and abs(dy) < 0.01:
            return
        pivot = Vec3(self._camera_target)
        units_per_pixel = self._world_units_per_pixel(pivot)
        camera_quat = self.camera.getQuat(self.render)
        translation = Vec3(*pixels_to_world_translation(
            -dx, -dy,
            tuple(camera_quat.getRight()),
            tuple(camera_quat.getUp()),
            units_per_pixel,
        ))
        self._camera_target += translation
        if self._camera_mode == "free":
            self._position_free_camera()
        else:
            self._set_camera_mode(self._camera_mode)
        self._refresh_grid_for_view()

    def _end_viewport_pan(self) -> None:
        if self._map_pan_drag is not None:
            self._log(
                "map_pan_end",
                start_pointer=self._map_pan_drag["start"],
                end_pointer=self._map_pan_drag["last"],
                camera_target=tuple(float(value) for value in self._camera_target),
            )
        self._map_pan_drag = None

    def _galaxy_wheel(self, event) -> None:
        previous_zoom = self.galaxy_zoom
        self.galaxy_zoom = min(2.5, max(0.35, self.galaxy_zoom * (1.12 if event.delta > 0 else 0.89)))
        self._log(
            "galaxy_zoom",
            direction="in" if event.delta > 0 else "out",
            previous_zoom=previous_zoom,
            zoom=self.galaxy_zoom,
        )
        self._draw_galaxy()

    def _select_map(self, map_id: str) -> None:
        self.state.select_map(map_id)
        self._log("map_selected", map_id=map_id)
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
            tk.Label(self.inspector, text="No map available", background="#252d2b", foreground="#c1ccc4").pack(anchor="w")
            return
        document = self.state.get_map(self.state.selected_map_id)
        if self.mode == "galaxy" or self._selected_kind == "map":
            self._add_map_form(document)
        elif self._selected_kind == "object":
            item = next(item for item in document.objects if item.instance_id == self._selected_id)
            self._add_heading(f"Object  {item.instance_id}")
            self._add_combo("Asset", "asset_id", item.asset_id, self._asset_ids("object"))
            definition = load_object_definition(self.project_root, item.asset_id)
            invalid_asset_warning = (
                "\nInvalid object assets:\n" + "\n".join(self._object_asset_errors)
                if self._object_asset_errors else ""
            )
            self._add_asset_details(
                f"{definition.name}\n{definition.model_path.relative_to(self.project_root).as_posix()}\n"
                f"Category: {definition.category}\n"
                f"Targetable: {'yes' if definition.targetable else 'no'}\n"
                f"Scale: {definition.configs['scale']:g}\n"
                f"Collision radius: {definition.configs['collision_radius']:g} m\n"
                f"Maximum hull: {definition.configs.get('damage', {}).get('maximum_hull', 'n/a')}"
                f"{invalid_asset_warning}"
            )
            for label, axis, value in zip(("X m", "Y m", "Z m"), "xyz", item.position):
                self._add_entry(label, axis, value)
            for label, key, value in zip(
                ("Heading", "Pitch", "Roll"),
                ("heading", "pitch", "roll"),
                item.rotation_degrees,
            ):
                self._add_entry(label, key, value)
            self._add_delete_inspector_action()
        elif self._selected_kind == "field":
            item = next(item for item in document.fields if item.instance_id == self._selected_id)
            asset = load_field_definition(self.project_root, item.asset_id)
            has_objects = bool(asset.object_choices)
            has_nebula = asset.nebula is not None
            if has_objects:
                preview_counts = self._field_preview_counts.get(item.instance_id)
                if preview_counts is None:
                    self._add_asset_details(
                        f"{asset.name}\nPreview not generated; use Renew."
                    )
                else:
                    generated, requested = preview_counts
                    outcome = "target reached" if generated == requested else "saturated"
                    self._add_asset_details(
                        f"{asset.name}\nPreview: {generated}/{requested} objects ({outcome})"
                    )
            else:
                self._add_asset_details(asset.name)
            self._add_heading(f"Field  {item.instance_id}")
            self._add_entry("Instance ID", "instance_id", item.instance_id)
            self._add_combo("Field Asset", "asset_id", item.asset_id, self._asset_ids("field"))
            for label, axis, value in zip(("X m", "Y m", "Z m"), "xyz", item.position):
                self._add_entry(label, axis, value)
            for label, key, value in zip(
                ("Heading", "Pitch", "Roll"),
                ("heading", "pitch", "roll"),
                item.rotation_degrees,
            ):
                self._add_entry(label, key, value)
            for label, axis, value in zip(("Size X", "Size Y", "Size Z"), "xyz", item.size):
                self._add_entry(label, f"size_{axis}", value)
            self._add_entry("Seed", "seed", item.seed)
            if has_objects:
                self._add_entry("Requested objects", "object_max_count", item.object_max_count)
                self._add_entry("Object spacing m", "object_spacing", item.object_spacing or 0.0)
                if has_nebula:
                    self._add_entry("Object area", "object_area", item.object_area)
                else:
                    self._add_asset_details("Object area: 1.0 (entire field; not editable without Nebula)")
            if has_nebula:
                self._add_entry(
                    "Nebula fade area", "nebula_intensity_area",
                    item.nebula_intensity_area,
                )
            self._add_inspector_action(
                "Renew", lambda field_id=item.instance_id: self._renew_field_preview(field_id)
            )
            self._add_inspector_action("Duplicate field", self._clone_selected_objects)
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
        if self.mode == "map":
            self._add_inspector_action("Add Field", self._choose_field_to_add)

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
        self._held_modifier_keys.clear()
        self._last_mouse_modifiers = (False, False)
        self._alt_down_sources.clear()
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
                    raise ValueError("Map name cannot be empty")
                position = tuple(int(self._form[axis].get()) for axis in "xyz")
                skybox_value = self._form["skybox"].get()
                document = replace(
                    document,
                    name=name,
                    galaxy_position=position,
                    skybox=None if skybox_value == "None" else skybox_value,
                )
                label = "Edit map properties"
            elif self._selected_kind == "object":
                object_id = self._selected_id
                position = self._snap_position(
                    tuple(float(self._form[axis].get()) for axis in "xyz")
                )
                item = next(item for item in document.objects if item.instance_id == object_id)
                changed = replace(
                    item,
                    asset_id=self._form["asset_id"].get(),
                    position=position,
                    rotation_degrees=tuple(
                        float(self._form[key].get())
                        for key in ("heading", "pitch", "roll")
                    ),
                )
                document = replace(
                    document,
                    asteroids=tuple(
                        changed if value.instance_id == object_id else value
                        for value in document.objects
                    ),
                )
                label = "Edit object"
            elif self._selected_kind == "field":
                field_id = self._selected_id
                current = next(item for item in document.fields if item.instance_id == field_id)
                asset_id = self._form["asset_id"].get()
                asset = load_field_definition(self.project_root, asset_id)
                previous_asset = load_field_definition(
                    self.project_root, current.asset_id
                )
                instance_id = self._form["instance_id"].get().strip()
                if not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", instance_id):
                    raise ValueError("Field instance ID must use lowercase letters, digits, and underscores")
                seed_text = self._form["seed"].get()
                if not re.fullmatch(r"[0-9]+", seed_text):
                    raise ValueError("Seed must be an unsigned 64-bit integer")
                object_max_count = current.object_max_count
                object_spacing = current.object_spacing
                object_area = current.object_area
                if asset.object_choices:
                    if "object_max_count" in self._form:
                        count_text = self._form["object_max_count"].get()
                        if not re.fullmatch(r"[0-9]+", count_text):
                            raise ValueError("Requested object count must be a positive integer")
                        object_max_count = int(count_text)
                    if "object_spacing" in self._form:
                        object_spacing = float(self._form["object_spacing"].get())
                    elif object_spacing is None:
                        object_spacing = 0.0
                    if asset.nebula is None:
                        object_area = 1.0
                    elif previous_asset.nebula is None:
                        object_area = 0.75
                    elif "object_area" not in self._form:
                        object_area = 0.75
                    else:
                        object_area = float(self._form["object_area"].get())
                elif not asset.object_choices:
                    object_spacing = None
                    object_area = 0.75
                changed = replace(
                    current,
                    instance_id=instance_id,
                    asset_id=asset_id,
                    position=self._snap_position(
                        tuple(float(self._form[axis].get()) for axis in "xyz")
                    ),
                    rotation_degrees=tuple(
                        float(self._form[key].get())
                        for key in ("heading", "pitch", "roll")
                    ),
                    size=tuple(
                        float(self._form[f"size_{axis}"].get()) for axis in "xyz"
                    ),
                    seed=int(seed_text),
                    object_max_count=object_max_count,
                    object_spacing=object_spacing,
                    object_area=object_area,
                    nebula_intensity_area=(
                        float(self._form["nebula_intensity_area"].get())
                        if asset.nebula is not None
                        and "nebula_intensity_area" in self._form
                        else current.nebula_intensity_area
                    ),
                )
                fields = tuple(
                    changed if item.instance_id == field_id else item
                    for item in document.fields
                )
                document = replace(document, fields=fields)
                self._selected_id = instance_id
                label = "Edit field"
            elif self._selected_kind == "highway":
                object_id = self._selected_id
                highway = next(item for item in document.highways if item.instance_id == object_id)
                arcs_text = self._form["additional_arcs"].get()
                if not re.fullmatch(r"[0-9]+", arcs_text):
                    raise ValueError("Additional Arcs must be a non-negative integer")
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
                label = "Edit highway"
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
                label = "Edit gate transform"
            self.state.update_map(document, label)
            if self._selected_kind == "field":
                if self.state.selected_object_id != self._selected_id:
                    self.state.select_object(self._selected_id)
            self._log(
                "inspector_commit",
                action=label,
                selected_kind=self._selected_kind,
                selected_id=self._selected_id,
                fields=sorted(self._form),
            )
            self._inspector_error = ""
            if hasattr(self, "inspector_error_var"):
                self.inspector_error_var.set("")
            if refresh:
                self._refresh_all()
            else:
                if self._selected_kind == "field" and self.mode == "map":
                    self._render_map(self.state.get_map(document.id))
                self._refresh_tree()
                self._draw_galaxy()
                self._refresh_selection_heading()
                self._update_status()
            self.status_var.set(f"{label} (unsaved)")
            return True
        except (ValueError, KeyError, AssetLoadError, MapRepositoryError) as error:
            self._log(
                "inspector_validation_failed",
                error_type=type(error).__name__,
                selected_id=self._selected_id,
                fields=sorted(self._form),
            )
            self._inspector_error = str(error)
            if hasattr(self, "inspector_error_var"):
                self.inspector_error_var.set(str(error))
            self.status_var.set(str(error))
            return False

    def _asset_ids(self, asset_type: str) -> tuple[str, ...]:
        if asset_type == "object":
            asset_ids, self._object_asset_errors = discover_object_assets(self.project_root)
            return asset_ids
        if asset_type == "highway":
            root = self.project_root / "assets" / "infrastructure" / "highway_gates"
            if not root.is_dir():
                return ()
            return tuple(sorted(path.name for path in root.iterdir() if path.is_dir()))
        if asset_type == "field":
            from field_asset_state import discover_field_assets

            return discover_field_assets(self.project_root)[0]
        raise ValueError(f"Unknown asset type: {asset_type}")

    def _choose_field_to_add(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        if not self._commit_inspector_before_selection():
            return
        from field_asset_state import discover_field_assets

        asset_ids, asset_errors = discover_field_assets(self.project_root)
        if not asset_ids:
            detail = "\n".join(asset_errors)
            self._show_error(
                "No valid field asset is available"
                + (f":\n{detail}" if detail else "")
            )
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Add Field")
        dialog.transient(self.root)
        dialog.grab_set()
        ttk.Label(dialog, text="Field asset").pack(anchor="w", padx=12, pady=(12, 4))
        selected = tk.StringVar(value=asset_ids[0])
        ttk.Combobox(
            dialog, textvariable=selected, values=asset_ids, state="readonly", width=30
        ).pack(fill="x", padx=12)

        def create() -> None:
            try:
                self._add_field(selected.get())
            except (ValueError, AssetLoadError, MapRepositoryError) as error:
                self._show_error(str(error))
                return
            dialog.destroy()

        actions = ttk.Frame(dialog)
        actions.pack(fill="x", padx=12, pady=12)
        ttk.Button(actions, text="Cancel", command=dialog.destroy).pack(side="right")
        ttk.Button(actions, text="Create", command=create).pack(side="right", padx=4)

    def _add_field(self, asset_id: str) -> None:
        document = self.state.get_map(self.state.selected_map_id)
        asset = load_field_definition(self.project_root, asset_id)
        used_ids = self._all_instance_ids(document)
        instance_id = self._next_instance_id(f"field_{asset_id}", used_ids)
        field = MapFieldInstance(
            instance_id=instance_id,
            asset_id=asset_id,
            position=(0.0, 100.0, 0.0),
            rotation_degrees=(0.0, 0.0, 0.0),
            size=(100.0, 100.0, 100.0),
            seed=0,
            object_max_count=500,
            object_spacing=0.0 if asset.object_choices else None,
            object_area=1.0 if asset.object_choices and asset.nebula is None else 0.75,
            nebula_intensity_area=0.7,
        )
        self.state.update_map(
            replace(document, fields=(*document.fields, field)), "Create field"
        )
        self.state.select_object(instance_id)
        self._selected_kind, self._selected_id = "field", instance_id
        self._log("field_created", instance_id=instance_id, asset_id=asset_id)
        self._refresh_all()

    def _open_field_asset_editor(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        if self._field_asset_editor is not None:
            try:
                if self._field_asset_editor.window.winfo_exists():
                    self._field_asset_editor.window.lift()
                    self._field_asset_editor.window.focus_force()
                    return
            except tk.TclError:
                self._field_asset_editor = None
        self._field_asset_editor = FieldAssetEditor(
            self.root, self.project_root, self._field_assets_changed,
            documents_provider=lambda: self.state.maps,
        )

    def _open_vfx_asset_editor(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        if self._vfx_asset_editor is not None:
            try:
                if self._vfx_asset_editor.window.winfo_exists():
                    self._vfx_asset_editor.window.lift()
                    self._vfx_asset_editor.window.focus_force()
                    return
            except tk.TclError:
                self._vfx_asset_editor = None
        try:
            self._vfx_asset_editor = VFXAssetEditor(
                self.root,
                self.project_root,
                self,
                on_close=self._vfx_asset_editor_closed,
            )
        except (RuntimeError, tk.TclError) as error:
            self._show_error(f"VFX Asset Editor could not be opened: {error}")

    def _vfx_asset_editor_closed(self) -> None:
        self._vfx_asset_editor = None

    def _field_assets_changed(self) -> None:
        if self.mode == "map" and self.state.selected_map_id is not None:
            try:
                document = self.state.get_map(self.state.selected_map_id)
                validate_map_document_assets(self.project_root, document)
                self._rendered_document = None
                self._refresh_all()
            except (AssetLoadError, MapRepositoryError) as error:
                self._show_error(str(error))

    def _toggle_field_preview(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        document = self.state.get_map(self.state.selected_map_id)
        previews = self._field_preview_cache.get_map(document.id)
        for field in document.fields:
            key = (document.id, field.instance_id)
            cached = previews.get(field.instance_id)
            if cached is None:
                continue
            model_nodes = self._field_preview_nodes.get(key, [])
            if self.show_field_preview.get() and len(model_nodes) < len(
                cached.objects
            ):
                self._clear_field_preview_content(key)
                self._build_field_preview_content(key, cached)
                model_nodes = self._field_preview_nodes.get(key, [])
            for node in model_nodes:
                if node.isEmpty():
                    continue
                if self.show_field_preview.get():
                    node.show()
                else:
                    node.hide()

    def _toggle_field_collisions(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        document = self.state.get_map(self.state.selected_map_id)
        previews = self._field_preview_cache.get_map(document.id)
        for field in document.fields:
            key = (document.id, field.instance_id)
            cached = previews.get(field.instance_id)
            if cached is None:
                continue
            current = self._field_collision_nodes.get(key, [])
            if self.show_field_collisions.get():
                if len(current) < len(cached.objects):
                    generated = self._field_generated_nodes.get(key, [])
                    if len(generated) < len(cached.objects):
                        self._clear_field_preview_content(key)
                        self._build_field_preview_content(key, cached)
                        continue
                    for item, parent in zip(cached.objects, generated):
                        definition = load_object_definition(
                            self.project_root, item.asset_id
                        )
                        radius = (
                            definition.configs["collision_radius"]
                            * definition.configs["scale"]
                            * item.scale_multiplier
                        )
                        collision = parent.attachNewNode(
                            f"field-collision-{item.instance_id}"
                        )
                        self._draw_field_ellipsoid(
                            collision, f"field-collision-radius-{item.instance_id}",
                            (radius, radius, radius), 1.0,
                            Vec4(1.0, 0.38, 0.24, 0.7), 1.0,
                        )
                        current.append(collision)
                    self._field_collision_nodes[key] = current
            else:
                for node in current:
                    if not node.isEmpty():
                        node.removeNode()
                self._field_collision_nodes[key] = []

    def _toggle_field_nebula(self) -> None:
        visible = self.show_field_nebula.get()
        self._log("field_nebula_visibility_changed", visible=visible)
        for node in self._field_nebula_nodes.values():
            if node.isEmpty():
                continue
            if visible:
                node.show()
            else:
                node.hide()

    def _renew_field_preview(self, field_id: str) -> None:
        if not self._commit_inspector_before_selection():
            return
        map_id = self.state.selected_map_id
        if map_id is None:
            return
        document = self.state.get_map(map_id)
        selected_id = self.state.selected_object_id
        if selected_id in {field.instance_id for field in document.fields}:
            field_id = selected_id
        instance = next(
            (field for field in document.fields if field.instance_id == field_id),
            None,
        )
        if instance is None:
            self._show_error(f"Field '{field_id}' no longer exists")
            return
        try:
            cached = self._field_preview_cache.renew(
                self.project_root, document, field_id
            )
            key = (map_id, field_id)
            self._clear_field_preview_content(key)
            asset = load_field_definition(self.project_root, instance.asset_id)
            root = self._field_scene_roots[map_id][field_id]
            self._update_field_boundary(root, instance, asset, key)
            self._build_field_preview_content(key, cached)
            self._field_preview_counts[field_id] = (
                len(cached.objects), cached.definition.object_max_count
            )
            self._log(
                "field_preview_renewed",
                field_id=field_id,
                generated_count=len(cached.objects),
                requested_count=cached.definition.object_max_count,
            )
            self._refresh_inspector()
            self._update_status()
            self.status_var.set(f"Field preview renewed: {field_id}")
        except (AssetLoadError, KeyError, ValueError) as error:
            self._show_error(str(error))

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
            self._log(
                "map_created",
                map_id=map_id,
                galaxy_position=document.galaxy_position,
            )
            self._refresh_all()
            self.status_var.set(f"Map '{map_id}' created (unsaved)")
        except (ValueError, MapRepositoryError, AssetLoadError) as error:
            self._show_error(str(error))

    def _delete_map(self) -> None:
        map_ids = self.state.selected_map_ids
        if not map_ids:
            return
        if not self._commit_inspector_before_selection():
            return
        names = [self.state.get_map(map_id).name for map_id in map_ids]
        prompt = f"Remove {names[0]!r} from the project?" if len(names) == 1 else f"Remove {len(names)} selected maps from the project?"
        if not messagebox.askyesno("Delete map", prompt, parent=self.root):
            return
        try:
            self.state.delete_maps(map_ids)
            self._log("maps_deleted", map_ids=list(map_ids))
            self._selected_kind = "map"
            self._selected_id = self.state.selected_map_id
            self._refresh_all()
            self.status_var.set(f"{len(map_ids)} map(s) deleted (unsaved)")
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
        self._log("map_opened", map_id=self.state.selected_map_id)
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
        self._log("galaxy_view_opened")
        self.viewport.pack_forget()
        self.galaxy_canvas.pack(fill="both", expand=True)
        self.state.select_objects(())
        self._selected_kind, self._selected_id = "map", self.state.selected_map_id
        self._refresh_all()

    def _add_object_from_menu(self) -> None:
        self.root.after_idle(self._add_object)

    def _add_object(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        self._log("create_object_requested")
        if not self._commit_inspector_before_selection():
            return
        document = self.state.get_map(self.state.selected_map_id)
        assets = self._asset_ids("object")
        if not assets:
            detail = "\n".join(self._object_asset_errors)
            self._show_error(
                "No valid object asset is available"
                + (f":\n{detail}" if detail else "")
            )
            return
        instance_id = self._next_instance_id("object", self._all_instance_ids(document))
        item = MapObject(instance_id, assets[0], (0.0, 40.0, 0.0))
        try:
            self.state.update_map(replace(document, asteroids=(*document.objects, item)), "Create object")
            self.state.select_object(instance_id)
            self._selected_kind, self._selected_id = "object", instance_id
            self._log(
                "object_created",
                instance_id=instance_id,
                asset_id=item.asset_id,
                position=item.position,
            )
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _add_highway(self) -> None:
        if self.mode != "map" or self.state.selected_map_id is None:
            return
        self._log("create_highway_requested")
        if not self._commit_inspector_before_selection():
            return
        document = self.state.get_map(self.state.selected_map_id)
        assets = self._asset_ids("highway")
        if not assets:
            self._show_error("No Highway Gate asset is available")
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
            self.state.update_map(replace(document, highways=(*document.highways, highway)), "Create Highway")
            self.state.select_object(highway_id)
            self._selected_kind, self._selected_id = "highway", highway_id
            self._log(
                "highway_created",
                highway_id=highway_id,
                gate_ids=[gate.instance_id for gate in gates],
                asset_id=highway.gate_asset_id,
            )
            self._refresh_all()
        except (ValueError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _add_gate(self) -> None:
        if self.mode != "map" or self._selected_kind not in {"highway", "gate"}:
            return
        self._log("create_gate_requested", highway_or_gate_id=self._selected_id)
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
        gate_definition = load_highway_gate_definition(
            self.project_root, highway.gate_asset_id
        )
        gate_centers = tuple(
            transform_local_point(
                gate_definition.passage_center,
                gate.position,
                gate.rotation_degrees,
            )
            for gate in highway.gates
        )
        local_passage_offset = transform_local_point(
            gate_definition.passage_center,
            (0.0, 0.0, 0.0),
            reference.rotation_degrees,
        )
        position = gate_position_after(
            gate_centers, selected_index, local_passage_offset
        )
        gate = MapHighwayGate(gate_id, position, reference.rotation_degrees)
        changed = replace(
            highway,
            gates=insert_gate_after(highway.gates, self._selected_id, gate),
        )
        try:
            self._replace_highway(document, changed, "Create Highway Gate")
            self.state.select_object(gate_id)
            self._selected_kind, self._selected_id = "gate", gate_id
            self._log(
                "gate_created",
                gate_id=gate_id,
                highway_id=highway.instance_id,
                position=gate.position,
            )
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
            self.state.update_map(changed, "Delete objects")
            self._log("objects_deleted", instance_ids=sorted(selected_ids))
            self.state.select_objects(())
            self._selected_kind, self._selected_id = "map", document.id
            self._refresh_all()
        except (ValueError, KeyError, AssetLoadError, MapRepositoryError) as error:
            self._show_error(str(error))

    def _clone_selected_objects(self) -> None:
        selected_ids = tuple(self.state.selected_object_ids)
        if self.mode != "map" or self.state.selected_map_id is None or not selected_ids:
            return
        if not self._commit_inspector_before_selection():
            return
        document = self.state.get_map(self.state.selected_map_id)
        try:
            changed = duplicate_map_objects(
                document, selected_ids, self._next_instance_id
            )
            old_ids = self._all_instance_ids(document)
            new_objects = [
                item.instance_id for item in changed.objects
                if item.instance_id not in old_ids
            ]
            new_fields = [
                item.instance_id for item in changed.fields
                if item.instance_id not in old_ids
            ]
            new_highways = [
                highway.instance_id for highway in changed.highways
                if highway.instance_id not in old_ids
            ]
            cloned_route_gate_ids = {
                gate.instance_id
                for highway in changed.highways
                if highway.instance_id not in old_ids
                for gate in highway.gates
            }
            new_gates = [
                gate.instance_id
                for highway in changed.highways
                for gate in highway.gates
                if gate.instance_id not in old_ids
                and gate.instance_id not in cloned_route_gate_ids
            ]
            clone_ids = tuple((*new_fields, *new_objects, *new_highways, *new_gates))
            if not clone_ids:
                self._log(
                    "clone_skipped",
                    reason="selection_has_no_cloneable_instances",
                    selected_ids=list(selected_ids),
                )
                return
            self.state.update_map(changed, "Clone selected instances")
            self.state.select_objects(clone_ids)
            last_id = clone_ids[-1]
            if last_id in {item.instance_id for item in changed.fields}:
                self._selected_kind = "field"
            elif last_id in {item.instance_id for item in changed.objects}:
                self._selected_kind = "object"
            elif last_id in {item.instance_id for item in changed.highways}:
                self._selected_kind = "highway"
            else:
                self._selected_kind = "gate"
            self._selected_id = last_id
            self._log(
                "instances_cloned",
                source_ids=list(selected_ids),
                clone_ids=list(clone_ids),
            )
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
            self._replace_highway(document, replace(highway, gates=tuple(gates)), "Change gate order")
            self._log(
                "gate_order_changed",
                highway_id=highway.instance_id,
                gate_id=self._selected_id,
                from_index=index,
                to_index=target,
            )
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
            {item.instance_id for item in document.fields}
            | {item.instance_id for item in document.objects}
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
            label = self.state.undo()
            self._log("undo", label=label)
            self._refresh_all()

    def _redo(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        if self.state.can_redo:
            label = self.state.redo()
            self._log("redo", label=label)
            self._refresh_all()

    def _save_all(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        try:
            dirty_ids = self.state.dirty_map_ids
            if not dirty_ids:
                self._log("save_skipped", reason="no_unsaved_changes")
                self.status_var.set("No unsaved changes")
                return
            self._log("save_started", map_ids=sorted(dirty_ids))
            save_map_catalog_atomic(self.project_root, self.state.maps)
            current_ids = {document.id for document in self.state.maps}
            for map_id in dirty_ids:
                if map_id in current_ids:
                    self.state.mark_saved(map_id)
                else:
                    self.state.mark_deleted_saved(map_id)
            self._refresh_all()
            self._log("save_completed", map_ids=sorted(dirty_ids))
            self.status_var.set("All changes saved")
        except (MapRepositoryError, AssetLoadError, OSError) as error:
            self._show_error(str(error))

    def _reload_all(self) -> None:
        if not self._commit_inspector_before_selection():
            return
        self._log("reload_requested", dirty=self.state.is_dirty)
        if self.state.is_dirty and not messagebox.askyesno(
            "Unsaved changes",
            "Discard all unsaved changes and reload maps?",
            parent=self.root,
        ):
            return
        try:
            catalog = load_map_catalog(self.project_root)
            self._skybox_choices = self._discover_skyboxes()
            selected_map_id = self.state.selected_map_id
            self._clear_preview()
            self._clear_field_preview_scene()
            self.state = EditorState(self.project_root, catalog)
            if self._last_opened_map_id not in {document.id for document in catalog}:
                self._last_opened_map_id = None
            if selected_map_id in {document.id for document in catalog}:
                self.state.select_map(selected_map_id)
            self._selected_kind = "map"
            self._selected_id = self.state.selected_map_id
            self._refresh_all()
            self._log("reload_completed", map_ids=[document.id for document in catalog])
            self.status_var.set("Maps reloaded from project files")
        except (MapRepositoryError, AssetLoadError) as error:
            self._show_error(str(error))

    def _update_status(self) -> None:
        camera = self._camera_mode.title() if self.mode == "map" else "Galaxy"
        transform = "Rotate" if self._rotation_mode else "Move"
        snap = "on" if self.snap_enabled.get() else "off"
        if hasattr(self, "editor_mode_var"):
            self.editor_mode_var.set(
                f"{camera} | {transform} | Snap {snap} ({self.snap_step.get()} m)"
            )
        if self.state.is_dirty:
            self.root.title("Space Map Editor *")
            dirty = ", ".join(sorted(self.state.dirty_map_ids))
            self.status_var.set(f"Unsaved: {dirty}")
        else:
            self.root.title("Space Map Editor")

    def _focus_camera(self) -> None:
        if self.state.selected_map_id is None:
            self._camera_target = Vec3(0, 0, 0)
            return
        document = self.state.get_map(self.state.selected_map_id)
        points = [Vec3(*item.position) for item in document.objects]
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
        elif (
            instance_id in self._visual_nodes
            and not self._visual_nodes[instance_id].isEmpty()
            and self._scene_root is not None
        ):
            self._camera_target = self._visual_nodes[instance_id].getPos(self._scene_root)
        else:
            field = next(
                (item for item in document.fields if item.instance_id == instance_id),
                None,
            )
            world_object = next(
                (item for item in document.objects if item.instance_id == instance_id),
                None,
            )
            highway = next(
                (item for item in document.highways if item.instance_id == instance_id),
                None,
            )
            gate = next(
                (
                    gate
                    for route in document.highways
                    for gate in route.gates
                    if gate.instance_id == instance_id
                ),
                None,
            )
            if field is not None:
                self._camera_target = Vec3(*field.position)
            elif world_object is not None:
                self._camera_target = Vec3(*world_object.position)
            elif highway is not None and highway.gates:
                self._camera_target = Vec3(
                    *highway_rotation_pivot(gate.position for gate in highway.gates)
                )
            elif gate is not None:
                self._camera_target = Vec3(*gate.position)
            else:
                self._log(
                    "camera_focus_target_missing",
                    instance_id=instance_id,
                    selected_kind=self._selected_kind,
                )
                self.status_var.set(
                    f"Cannot focus missing map instance: {instance_id}"
                )
                return
        if self._camera_mode == "free":
            self._position_free_camera()
        else:
            self._set_camera_mode(self._camera_mode)
        self._log(
            "camera_focused",
            instance_id=instance_id,
            camera_target=tuple(float(value) for value in self._camera_target),
        )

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
        self._log(
            "instance_visibility_changed",
            instance_id=instance_id,
            visible=self.selected_visible.get(),
        )

    def _show_error(self, text: str) -> None:
        self._log("user_error", message=text)
        self.status_var.set(text)
        messagebox.showerror("Map Editor", text, parent=self.root)

    def _close(self) -> None:
        asset_editor = self._field_asset_editor
        if (
            asset_editor is not None and asset_editor.window.winfo_exists()
            and not asset_editor.confirm_navigation()
        ):
            return
        vfx_asset_editor = self._vfx_asset_editor
        if vfx_asset_editor is not None:
            try:
                if (
                    vfx_asset_editor.window.winfo_exists()
                    and not vfx_asset_editor.confirm_navigation()
                ):
                    return
            except tk.TclError:
                self._vfx_asset_editor = None
        if not self._commit_inspector_before_selection():
            self._log("close_blocked", reason="inspector_validation_failed")
            return
        if self.state.is_dirty:
            choice = messagebox.askyesnocancel(
                "Unsaved changes",
                "Save changes before closing?",
                parent=self.root,
            )
            if choice is None:
                self._log("close_cancelled", reason="user_cancelled")
                return
            if choice:
                self._save_all()
                if self.state.is_dirty:
                    self._log("close_blocked", reason="save_failed")
                    return
            else:
                self._log("close_discarded_unsaved_changes")
        if self._vfx_asset_editor is not None:
            self._vfx_asset_editor._close(confirm=False)
        self._log("teardown_begin", dirty=self.state.is_dirty)
        self.destroy()
        self._log("session_end", dirty=self.state.is_dirty)
        self.root.destroy()
        if self._fault_stream is not None:
            faulthandler.disable()
            self._fault_stream.close()
        for handler in tuple(self._logger.handlers):
            handler.flush()
            handler.close()
            self._logger.removeHandler(handler)


def main() -> None:
    try:
        editor = MapEditor()
    except (MapRepositoryError, AssetLoadError, ModelLoadError, RuntimeError) as error:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Map Editor failed to start", str(error), parent=root)
        root.destroy()
        raise
    editor.root.mainloop()


if __name__ == "__main__":
    main()
