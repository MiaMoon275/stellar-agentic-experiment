"""Tkinter authoring window and live Panda3D preview for shared emitter effects."""

from __future__ import annotations

import copy
import json
import math
import tkinter as tk
from collections.abc import Callable
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk
from typing import Any

from direct.showbase.ShowBase import ShowBase
from panda3d.core import ClockObject, NodePath, OrthographicLens, Vec3, WindowProperties
from vfx_asset_state import (
    delete_emitter_effect_asset,
    discover_emitter_effect_assets,
    save_emitter_effect_asset_atomic,
)

from game.asset_loader import (
    AssetLoadError,
    validate_emitter_effect_data,
)
from game.shooting_vfx import ShootingRenderer
from game.vfx import VisualEffectManager


def _number(
    label: str,
    minimum: float,
    maximum: float,
    default: float,
    *,
    integer: bool = False,
) -> dict[str, Any]:
    return {
        "kind": "integer" if integer else "number",
        "label": label,
        "minimum": minimum,
        "maximum": maximum,
        "default": default,
    }


def _choice(label: str, values: tuple[str, ...], default: str) -> dict[str, Any]:
    return {"kind": "choice", "label": label, "values": values, "default": default}


def _object(
    label: str,
    fields: dict[str, dict[str, Any]],
    *,
    optional: tuple[str, ...] = (),
    default: Any = None,
) -> dict[str, Any]:
    return {
        "kind": "object",
        "label": label,
        "fields": fields,
        "optional": frozenset(optional),
        **({"default": default} if default is not None else {}),
    }


def _array(
    label: str,
    item: dict[str, Any],
    minimum: int,
    maximum: int,
    default_item: Any,
) -> dict[str, Any]:
    return {
        "kind": "array",
        "label": label,
        "item": item,
        "minimum": minimum,
        "maximum": maximum,
        "default_item": default_item,
    }


_COLOR = _object(
    "Color",
    {
        "rgb": {"kind": "rgb", "label": "RGB", "default": [1.0, 1.0, 1.0]},
        "opacity": _number("Opacity", 0.0, 1.0, 1.0),
    },
    default={"rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
)
_RGBA = {"kind": "rgba", "label": "RGBA", "default": [1.0, 1.0, 1.0, 1.0]}
_VECTOR3 = {"kind": "vector3", "label": "XYZ", "default": [0.0, 0.0, 0.0]}
_NUMBER_OR_RANGE = {
    "kind": "number_range",
    "label": "Value / range",
    "minimum": 0.000001,
    "maximum": 100.0,
    "default": 0.4,
}

_EMITTER_DEFAULT = {
    "id": "core",
    "shape": "sphere",
    "size": 0.4,
    "lifetime": 1.0,
    "emission": {"mode": "once", "count": 1},
    "binding": "attached",
    "bind_to_source": True,
    "orientation": "camera",
    "color": {"rgb": [0.25, 0.75, 1.0], "opacity": 1.0},
}

_EMISSION_SPEC = _object(
    "Emission",
    {
        "mode": _choice("Mode", ("once", "interval", "rate"), "once"),
        "count": _number("Count per event", 1, 64, 1, integer=True),
        "interval": _number("Interval (s)", 0.000001, 10000, 0.2),
        "rate": _number("Rate (elements/s)", 0.000001, 10000, 10.0),
        "immediate": {"kind": "boolean", "label": "Emit immediately", "default": True},
        "delay": _number("Delay (s)", 0.0, 3600, 0.0),
        "duration": _number("Emission duration (s)", 0.0, 3600, 1.0),
    },
    optional=("interval", "rate", "immediate", "delay", "duration"),
)

_PALETTE_ITEM = _object(
    "Palette color",
    {
        "rgb": {"kind": "rgb", "label": "RGB", "default": [1.0, 1.0, 1.0]},
        "opacity": _number("Opacity", 0.0, 1.0, 1.0),
        "weight": _number("Weight", 0.0, 1e6, 1.0),
    },
    default={"rgb": [1.0, 1.0, 1.0], "opacity": 1.0, "weight": 1.0},
)

_GRADIENT_STOP = _object(
    "Gradient stop",
    {
        "at": _number("Position", 0.0, 1.0, 0.0),
        "rgb": {"kind": "rgb", "label": "RGB", "default": [1.0, 1.0, 1.0]},
        "opacity": _number("Opacity", 0.0, 1.0, 1.0),
    },
    default={"at": 0.5, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
)

_SPATIAL_GRADIENT = _object(
    "Spatial gradient",
    {
        "axis": _choice(
            "Axis", ("horizontal", "vertical", "radial"), "horizontal"
        ),
        "stops": _array(
            "Stops",
            _GRADIENT_STOP,
            2,
            32,
            {"at": 0.5, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
        ),
    },
    default={
        "axis": "horizontal",
        "stops": [
            {"at": 0.0, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
            {"at": 1.0, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
        ],
    },
)

_LIFETIME_GRADIENT = _object(
    "Lifetime gradient",
    {
        "stops": _array(
            "Stops",
            _GRADIENT_STOP,
            2,
            32,
            {"at": 0.5, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
        ),
    },
    default={
        "stops": [
            {"at": 0.0, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
            {"at": 1.0, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
        ],
    },
)

_TRAIL_GRADIENT = _object(
    "Trail gradient",
    {
        "axis": _choice("Axis", ("trail_length", "trail_width"), "trail_length"),
        "stops": _array(
            "Stops",
            _GRADIENT_STOP,
            2,
            32,
            {"at": 0.5, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
        ),
    },
    default={
        "axis": "trail_length",
        "stops": [
            {"at": 0.0, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
            {"at": 1.0, "rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
        ],
    },
)

_TRAIL = _object(
    "Trail",
    {
        "lifetime": _number("Lifetime (s)", 0.000001, 60.0, 0.5),
        "width": _number("Width (m)", 0.000001, 60.0, 0.1),
        "distance": _number("Sample distance (m)", 0.000001, 60.0, 0.2),
        "interval": _number("Maximum sample interval (s)", 0.000001, 60.0, 0.05),
        "segments": _number("Maximum segments", 1, 256, 64, integer=True),
        "width_falloff": _number("Width falloff", 0.0, 8.0, 1.0),
        "opacity_falloff": _number("Opacity falloff", 0.0, 8.0, 1.0),
        "color": _COLOR,
        "spatial_gradient": _TRAIL_GRADIENT,
        "break_distance": _number("Break distance (m)", 0.000001, 1e6, 1000.0),
    },
    optional=("spatial_gradient", "break_distance"),
    default={
        "lifetime": 0.5,
        "width": 0.1,
        "distance": 0.2,
        "interval": 0.05,
        "segments": 64,
        "width_falloff": 1.0,
        "opacity_falloff": 1.0,
        "color": {"rgb": [1.0, 1.0, 1.0], "opacity": 1.0},
    },
)

_SHIMMER = _object(
    "Shimmer",
    {
        "frequency": _number("Frequency (Hz)", 0.0, 1000.0, 4.0),
        "amplitude": _number("Amplitude", 0.0, 1.0, 0.2),
        "random_phase": {"kind": "boolean", "label": "Random phase", "default": True},
    },
    default={"frequency": 4.0, "amplitude": 0.2, "random_phase": True},
)

_EMITTER = _object(
    "Emitter",
    {
        "id": {"kind": "text", "label": "Emitter ID", "default": "emitter"},
        "shape": _choice(
            "Shape",
            ("sphere", "ring", "smoke", "horizontal_line", "vertical_line"),
            "sphere",
        ),
        "size": _NUMBER_OR_RANGE,
        "lifetime": {
            **_NUMBER_OR_RANGE,
            "label": "Lifetime (s)",
            "maximum": 60.0,
            "default": 1.0,
        },
        "emission": _EMISSION_SPEC,
        "binding": _choice("Binding", ("attached", "free"), "attached"),
        "bind_to_source": {
            "kind": "boolean",
            "label": "Bind to source",
            "default": True,
        },
        "orientation": _choice(
            "Orientation", ("camera", "projectile", "velocity", "world"), "camera"
        ),
        "color": _COLOR,
        "offset": _VECTOR3,
        "brightness": _number("Brightness", 0.0, 100.0, 1.0),
        "growth": {"kind": "number", "label": "Growth (m/s)", "default": 0.0},
        "fade_in": _number("Fade in (s)", 0.0, 100.0, 0.1),
        "fade_out": _number("Fade out (s)", 0.0, 100.0, 0.2),
        "rotation": {"kind": "number", "label": "Rotation (degrees)", "default": 0.0},
        "angular_velocity": {
            "kind": "number",
            "label": "Angular velocity (degrees/s)",
            "default": 0.0,
        },
        "shimmer": _SHIMMER,
        "speed_factor": {
            **_NUMBER_OR_RANGE,
            "label": "Speed factor",
            "minimum": -10.0,
            "maximum": 10.0,
            "default": 0.1,
        },
        "cone_half_angle_degrees": _number(
            "Cone half-angle (degrees)", 0.0, 180.0, 10.0
        ),
        "palette": _array(
            "Palette",
            _PALETTE_ITEM,
            1,
            32,
            {"rgb": [1.0, 1.0, 1.0], "opacity": 1.0, "weight": 1.0},
        ),
        "spatial_gradient": _SPATIAL_GRADIENT,
        "lifetime_gradient": _LIFETIME_GRADIENT,
        "trail": _TRAIL,
        "width": _number("Width / thickness (m)", 0.000001, 100.0, 0.035),
        "constant_width": {
            "kind": "boolean",
            "label": "Keep width constant",
            "default": False,
        },
        "plane": _choice("Ring plane", ("XZ", "XY", "YZ"), "XZ"),
        "texture": {
            "kind": "asset_path",
            "label": "Texture path",
            "default": "",
        },
        "blend": _choice("Blend", ("alpha", "additive"), "alpha"),
        "end": _choice("End behavior", ("stop", "drain"), "drain"),
        "limit": _number("Live element limit", 1, 256, 64, integer=True),
        "priority": _number("Priority", 0, 10, 0, integer=True),
    },
    optional=(
        "offset",
        "brightness",
        "growth",
        "fade_in",
        "fade_out",
        "rotation",
        "angular_velocity",
        "shimmer",
        "speed_factor",
        "cone_half_angle_degrees",
        "palette",
        "spatial_gradient",
        "lifetime_gradient",
        "trail",
        "width",
        "constant_width",
        "plane",
        "texture",
        "blend",
        "end",
        "limit",
        "priority",
    ),
    default=copy.deepcopy(_EMITTER_DEFAULT),
)

_EVENT_IMPACT = _object(
    "Impact",
    {
        "shape": _choice("Shape", ("orb", "diamond", "ring"), "orb"),
        "core_color": _RGBA,
        "shell_color": _RGBA,
        "size_scale": _number("Size scale", 0.1, 8.0, 1.0),
        "core_scale": _number("Core scale", 0.05, 2.0, 0.4),
        "shell_scale": _number("Shell scale", 0.1, 5.0, 1.8),
        "lifetime_seconds": _number("Lifetime (s)", 0.02, 2.0, 0.2),
        "fade_power": _number("Fade power", 0.2, 4.0, 1.0),
        "growth_scale": _number("Growth scale", 0.5, 4.0, 1.0),
    },
    default={
        "shape": "orb",
        "core_color": [1.0, 1.0, 1.0, 1.0],
        "shell_color": [0.4, 0.8, 1.0, 0.5],
        "size_scale": 1.0,
        "core_scale": 0.4,
        "shell_scale": 1.8,
        "lifetime_seconds": 0.2,
        "fade_power": 1.0,
        "growth_scale": 1.0,
    },
)

_EVENTS = _object(
    "Events",
    {
        "size": _number("Effect size (m)", 0.01, 5.0, 0.4),
        "brightness": _number("Brightness", 0.0, 8.0, 1.0),
        "muzzle_flash": _object(
            "Muzzle flash",
            {
                "enabled": {
                    "kind": "boolean",
                    "label": "Enabled",
                    "default": True,
                },
                "core_color": _RGBA,
                "shell_color": _RGBA,
                "size_scale": _number("Size scale", 0.1, 5.0, 1.3),
                "core_scale": _number("Core scale", 0.05, 2.0, 0.42),
                "shell_scale": _number("Shell scale", 0.1, 5.0, 1.65),
                "lifetime_seconds": _number("Lifetime (s)", 0.01, 0.5, 0.055),
                "fade_power": _number("Fade power", 0.2, 4.0, 1.25),
            },
            default={
                "enabled": True,
                "core_color": [0.9, 0.98, 1.0, 1.0],
                "shell_color": [0.62, 0.88, 1.0, 0.45],
                "size_scale": 1.3,
                "core_scale": 0.42,
                "shell_scale": 1.65,
                "lifetime_seconds": 0.055,
                "fade_power": 1.25,
            },
        ),
        "impacts": _object(
            "Impacts",
            {
                "hull": _EVENT_IMPACT,
                "shield": _EVENT_IMPACT,
                "destruction": _EVENT_IMPACT,
            },
            optional=("destruction",),
            default={
                "hull": copy.deepcopy(_EVENT_IMPACT["default"]),
                "shield": copy.deepcopy(_EVENT_IMPACT["default"]),
            },
        ),
    },
    default={
        "size": 0.4,
        "brightness": 1.0,
        "muzzle_flash": {
            "enabled": True,
            "core_color": [0.9, 0.98, 1.0, 1.0],
            "shell_color": [0.62, 0.88, 1.0, 0.45],
            "size_scale": 1.3,
            "core_scale": 0.42,
            "shell_scale": 1.65,
            "lifetime_seconds": 0.055,
            "fade_power": 1.25,
        },
        "impacts": {
            "hull": copy.deepcopy(_EVENT_IMPACT["default"]),
            "shield": copy.deepcopy(_EVENT_IMPACT["default"]),
        },
    },
)

_VISUAL_SPEC = _object(
    "Visual",
    {
        "header": _object(
            "Header",
            {"duration": _number("Emission duration (s)", 0.000001, 3600.0, 2.0)},
            optional=("duration",),
            default={},
        ),
        "emitters": _array(
            "Emitters", _EMITTER, 1, 16, copy.deepcopy(_EMITTER_DEFAULT)
        ),
        "events": _EVENTS,
    },
    optional=("header", "events"),
)

_PREVIEW_CAMERA_DISTANCE = 16.0
_PREVIEW_CAMERA_ELEVATION_DEGREES = 25.0


def default_emitter_visual() -> dict[str, Any]:
    """Return a minimal valid shared emitter-effect visual definition."""
    impact = copy.deepcopy(_EVENT_IMPACT["default"])
    return {
        "header": {},
        "emitters": [copy.deepcopy(_EMITTER_DEFAULT)],
        "events": {
            "size": 0.4,
            "brightness": 1.0,
            "muzzle_flash": copy.deepcopy(
                {
                    "enabled": True,
                    "core_color": [0.9, 0.98, 1.0, 1.0],
                    "shell_color": [0.62, 0.88, 1.0, 0.45],
                    "size_scale": 1.3,
                    "core_scale": 0.42,
                    "shell_scale": 1.65,
                    "lifetime_seconds": 0.055,
                    "fade_power": 1.25,
                }
            ),
            "impacts": {
                "hull": copy.deepcopy(impact),
                "shield": copy.deepcopy(impact),
            },
        },
    }


def _default_for(spec: dict[str, Any]) -> Any:
    if "default" in spec:
        return copy.deepcopy(spec["default"])
    if spec["kind"] == "object":
        optional = spec["optional"]
        return {
            key: _default_for(child)
            for key, child in spec["fields"].items()
            if key not in optional
        }
    if spec["kind"] == "array":
        return [copy.deepcopy(spec["default_item"]) for _ in range(spec["minimum"])]
    raise ValueError(f"No default value for VFX editor field {spec['kind']!r}")


class _ScrollableFrame(ttk.Frame):
    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.content = ttk.Frame(self.canvas, padding=8)
        self.content_id = self.canvas.create_window(
            (0, 0), window=self.content, anchor="nw"
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.scrollbar.pack(side="right", fill="y")
        self.content.bind("<Configure>", self._update_scroll_region)
        self.canvas.bind("<Configure>", self._resize_content)

    def _update_scroll_region(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize_content(self, event) -> None:
        self.canvas.itemconfigure(self.content_id, width=event.width)

class VFXAssetEditor:
    def __init__(
        self,
        parent: tk.Misc,
        project_root: str | Path,
        panda_base: ShowBase,
        on_close=None,
    ) -> None:
        self.parent = parent
        self.project_root = Path(project_root).expanduser().resolve()
        self.panda_base = panda_base
        self.on_close = on_close or (lambda: None)
        self.window = tk.Toplevel(parent)
        self.window.title("VFX Asset Editor")
        self.window.geometry("1320x920")
        self.window.minsize(1020, 700)
        self.window.transient(parent)
        self.asset_ids: tuple[str, ...] = ()
        self.visual = default_emitter_visual()
        self._loaded_id: str | None = None
        self._baseline: dict[str, Any] | None = None
        self._input_errors: dict[str, str] = {}
        self._validation_error = ""
        self._status_error = ""
        self._preview_visual: dict[str, Any] | None = None
        self._preview_time = 0.0
        self._next_shot_time = 0.0
        self._preview_sequence = 0
        self._preview_speed = 20.0
        self._preview_rate = 3.0
        self._preview_angle = 0.0
        self._preview_error = ""
        self._preview_input_errors: dict[int, str] = {}
        self._preview_height = 6.0
        self._preview_shots: list[dict[str, Any]] = []
        self._preview_task_name = f"vfx-asset-preview-{id(self)}"
        self.preview_window = None
        self.preview_camera: NodePath | None = None
        self.preview_scene: NodePath | None = None
        self.flash_manager: VisualEffectManager | None = None
        self.shooting_renderer: ShootingRenderer | None = None
        self._resize_job: str | None = None
        self._layout_initialized = False
        self._closed = False
        self._expanded_sections: dict[tuple[Any, ...], bool] = {}
        self._advanced_built = False

        self._build()
        self.window.protocol("WM_DELETE_WINDOW", self._close)
        self.window.bind("<Escape>", lambda _event: self._close())
        self.window.bind("<Configure>", self._queue_preview_resize, add="+")
        self.refresh()
        try:
            self._create_preview()
        except (RuntimeError, tk.TclError):
            self._dispose_preview()
            self.window.destroy()
            raise
        self._maybe_update_preview()

    def _build(self) -> None:
        self.window.rowconfigure(0, weight=1)
        self.window.columnconfigure(0, weight=1)

        self.vertical_panes = ttk.Panedwindow(self.window, orient=tk.VERTICAL)
        self.vertical_panes.grid(row=0, column=0, sticky="nsew")
        self.vertical_panes.bind("<Configure>", self._initialize_panes)
        preview_panel = ttk.Frame(self.vertical_panes, padding=(8, 4))
        self.preview_view = tk.Frame(preview_panel, background="#080e15", height=420)
        self.preview_view.pack(fill="both", expand=True)
        self.preview_view.pack_propagate(False)
        self.preview_view.bind("<Configure>", self._queue_preview_resize)
        preview_controls = ttk.Frame(preview_panel, padding=(0, 7))
        preview_controls.pack(fill="x")
        self.projectile_speed_var = tk.StringVar(value="20")
        self.shot_rate_var = tk.StringVar(value="3")
        self._build_preview_scale(
            preview_controls, "Projectile speed (m/s)", self.projectile_speed_var,
            1.0, 1000.0, 20.0, column=0,
        )
        self._build_preview_scale(
            preview_controls, "Shot rate (shots/s)", self.shot_rate_var,
            0.1, 20.0, 3.0, column=1,
        )
        self.preview_height_var = tk.StringVar(value="6")
        self._build_preview_scale(
            preview_controls, "Visible height (m; smaller = zoom in)",
            self.preview_height_var, 1.0, 100.0, 6.0, column=2,
        )
        self.preview_angle_var = tk.StringVar(value="0")
        self._build_preview_scale(
            preview_controls,
            "View angle (°: 0 side, 90 approaching, 270 receding)",
            self.preview_angle_var,
            0.0,
            360.0,
            0.0,
            column=0,
            row=1,
            columnspan=3,
            control=3,
        )
        event_controls = ttk.Frame(preview_controls)
        event_controls.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(event_controls, text="Preview event:").pack(side="left", padx=(0, 5))
        for label, event_name in (
            ("Muzzle", "muzzle"),
            ("Shield", "shield"),
            ("Hull", "hull"),
            ("Destruction", "destruction"),
        ):
            ttk.Button(
                event_controls,
                text=label,
                command=lambda name=event_name: self._preview_event(name),
            ).pack(side="left", padx=2)
        preview_controls.columnconfigure(0, weight=1)
        preview_controls.columnconfigure(1, weight=1)
        preview_controls.columnconfigure(2, weight=1)

        self.editor_panes = ttk.Panedwindow(self.vertical_panes, orient=tk.HORIZONTAL)
        sidebar = ttk.Frame(self.editor_panes, padding=8)
        editor_panel = ttk.Frame(self.editor_panes, padding=6)
        self.vertical_panes.add(preview_panel, weight=1)
        self.vertical_panes.add(self.editor_panes, weight=2)
        self.editor_panes.add(sidebar, weight=1)
        self.editor_panes.add(editor_panel, weight=4)

        ttk.Label(sidebar, text="Emitter effects").pack(anchor="w")
        list_frame = ttk.Frame(sidebar)
        list_frame.pack(fill="both", expand=True, pady=6)
        self.asset_list = tk.Listbox(
            list_frame, exportselection=False, activestyle="dotbox", width=24
        )
        list_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.asset_list.yview
        )
        self.asset_list.configure(yscrollcommand=list_scroll.set)
        self.asset_list.pack(side="left", fill="both", expand=True)
        list_scroll.pack(side="right", fill="y")
        self.asset_list.bind("<<ListboxSelect>>", self._select_asset)
        ttk.Button(sidebar, text="New", command=self._new).pack(fill="x", pady=2)
        ttk.Button(sidebar, text="Delete", command=self._delete).pack(fill="x", pady=2)

        top_actions = ttk.Frame(editor_panel)
        top_actions.pack(fill="x")
        ttk.Label(top_actions, text="Asset ID").pack(side="left")
        self.id_var = tk.StringVar()
        self.id_entry = ttk.Entry(top_actions, textvariable=self.id_var, width=22)
        self.id_entry.pack(side="left", padx=(6, 14))
        ttk.Label(top_actions, text="Name").pack(side="left")
        self.name_var = tk.StringVar()
        self.name_entry = ttk.Entry(top_actions, textvariable=self.name_var)
        self.name_entry.pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(top_actions, text="Save", command=self._save).pack(
            side="right", padx=(8, 0)
        )
        self.id_var.trace_add("write", self._metadata_changed)
        self.name_var.trace_add("write", self._metadata_changed)

        self.error_var = tk.StringVar()
        ttk.Label(
            editor_panel,
            textvariable=self.error_var,
            foreground="#a32620",
            wraplength=720,
            justify="left",
        ).pack(fill="x", pady=(6, 2))
        self.configuration_tabs = ttk.Notebook(editor_panel)
        self.configuration_tabs.pack(fill="both", expand=True)
        self.basic_scroll = _ScrollableFrame(self.configuration_tabs)
        self.form_scroll = _ScrollableFrame(self.configuration_tabs)
        self.configuration_tabs.add(self.basic_scroll, text="Basic")
        self.configuration_tabs.add(self.form_scroll, text="Advanced")
        self.configuration_tabs.bind(
            "<<NotebookTabChanged>>", self._configuration_tab_changed
        )
        self._rebuild_form()

    def _configuration_tab_changed(self, _event=None) -> None:
        if (
            self.configuration_tabs.select() == str(self.form_scroll)
            and not self._advanced_built
        ):
            self._advanced_built = True
            self._rebuild_advanced_form()

    def _initialize_panes(self, event) -> None:
        if self._layout_initialized or event.height < 2:
            return
        self._layout_initialized = True
        self.vertical_panes.sashpos(0, round(event.height * 0.55))
        self.editor_panes.sashpos(0, 230)

    def _create_preview(self) -> None:
        self.window.update_idletasks()
        width = max(1, self.preview_view.winfo_width())
        height = max(1, self.preview_view.winfo_height())
        properties = WindowProperties()
        properties.setParentWindow(self.preview_view.winfo_id())
        properties.setOrigin(0, 0)
        properties.setSize(width, height)
        properties.setUndecorated(True)
        properties.setForeground(False)
        self.preview_window = self.panda_base.openWindow(
            props=properties, makeCamera=False, name="VFX Asset Preview"
        )
        if self.preview_window is None:
            raise RuntimeError("Panda3D could not create the VFX preview viewport")

        self.preview_scene = NodePath("vfx-editor-scene")
        lens = OrthographicLens()
        lens.setNearFar(0.01, 10000.0)
        self.preview_camera = self.panda_base.makeCamera(
            self.preview_window,
            scene=self.preview_scene,
            clearColor=(0.008, 0.014, 0.024, 1.0),
            camName="vfx-editor-camera",
            lens=lens,
        )
        self.preview_camera.reparentTo(self.preview_scene)
        self._set_preview_angle(self._preview_angle)
        srgb = bool(self.preview_window.getFbProperties().getSrgbColor())
        self.flash_manager = VisualEffectManager(self.preview_scene)
        self.shooting_renderer = ShootingRenderer(
            self.preview_scene,
            self.flash_manager.texture,
            self.project_root,
            srgb,
        )
        self.panda_base.taskMgr.add(self._step_preview, self._preview_task_name)
        self._resize_preview()

    def _queue_preview_resize(self, _event=None) -> None:
        if _event is not None and _event.widget not in (
            self.window, self.preview_view
        ):
            return
        if self._closed or self.preview_window is None or self._resize_job is not None:
            return
        try:
            self._resize_job = self.window.after_idle(self._resize_preview)
        except tk.TclError:
            self._resize_job = None

    def _resize_preview(self) -> None:
        self._resize_job = None
        if self._closed or self.preview_window is None:
            return
        width = self.preview_view.winfo_width()
        height = self.preview_view.winfo_height()
        if width < 2 or height < 2:
            return
        properties = WindowProperties()
        properties.setSize(width, height)
        self.preview_window.requestProperties(properties)
        if self.preview_camera is not None:
            self.preview_camera.node().getLens().setFilmSize(
                self._preview_height * width / height, self._preview_height
            )

    def _set_preview_angle(self, angle: float) -> None:
        self._preview_angle = angle % 360.0
        if self.preview_camera is None:
            return
        radians = math.radians(self._preview_angle)
        elevation = math.radians(_PREVIEW_CAMERA_ELEVATION_DEGREES)
        orbit_radius = _PREVIEW_CAMERA_DISTANCE * math.cos(elevation)
        self.preview_camera.setPos(
            -math.sin(radians) * orbit_radius,
            -math.cos(radians) * orbit_radius,
            1 + _PREVIEW_CAMERA_DISTANCE * math.sin(elevation),
        )
        self.preview_camera.lookAt(0, 0, 1)

    def _step_preview(self, task):
        if self._closed:
            return task.done
        dt = max(0.0, float(ClockObject.getGlobalClock().getDt()))
        self._preview_time += dt
        if self.flash_manager is not None:
            self.flash_manager.update(dt)
        interval = 1.0 / self._preview_rate
        spawned = 0
        can_spawn = not (
            self._preview_error or self._validation_error or self._input_errors
        )
        while (
            can_spawn
            and self._preview_time >= self._next_shot_time
            and spawned < 8
        ):
            self._spawn_preview_shot()
            self._next_shot_time += interval
            spawned += 1
        if spawned == 8 and self._preview_time >= self._next_shot_time or not can_spawn:
            self._next_shot_time = self._preview_time + interval

        for record in tuple(self._preview_shots):
            shot = record["shot"]
            age = self._preview_time - record["start"]
            flight_age = min(age, record["flight_seconds"])
            position = record["origin"] + record["direction"] * (
                record["speed"] * flight_age
            )
            if age >= record["flight_seconds"] and not shot.ended:
                self.shooting_renderer.end(shot)
            self.shooting_renderer.advance(
                shot, age, position, record["direction"], record["speed"]
            )
            if shot.ended and not shot.elements:
                self._preview_shots.remove(record)
        if self.shooting_renderer is not None:
            self.shooting_renderer.render(
                self.preview_camera if self.preview_camera is not None else None
            )
        return task.cont

    def _spawn_preview_shot(self) -> None:
        if (
            self.shooting_renderer is None
            or self.flash_manager is None
            or self._preview_visual is None
        ):
            return
        visual = copy.deepcopy(self._preview_visual)
        speed = self._preview_speed
        half_width = float(self.preview_camera.node().getLens().getFilmSize().x) / 2
        origin = Vec3(-half_width * 0.92, 0, 1)
        direction = Vec3(1, 0, 0)
        shot = self.shooting_renderer.start(
            visual,
            self._preview_sequence + 1,
            origin,
            direction,
            speed,
            key=("preview", self._preview_sequence),
        )
        self._preview_sequence += 1
        if shot is None:
            return
        self._preview_shots.append(
            {
                "shot": shot,
                "visual": visual,
                "origin": origin,
                "direction": direction,
                "speed": speed,
                "start": self._preview_time,
                "flight_seconds": 2 * half_width * 0.92 / speed,
            }
        )
        self._spawn_muzzle_flash(visual, origin)

    def _spawn_muzzle_flash(
        self, visual: dict[str, Any], position: Vec3
    ) -> None:
        if self.flash_manager is None:
            return
        events = visual.get("events")
        if events is None:
            return
        event = events["muzzle_flash"]
        if not event["enabled"]:
            return
        self.flash_manager.spawn_flash(
            position,
            tuple(event["core_color"]),
            tuple(event["shell_color"]),
            events["size"] * event["size_scale"],
            event["shell_scale"],
            event["core_scale"],
            event["lifetime_seconds"],
            event["fade_power"],
        )

    def _preview_event(self, event_name: str) -> None:
        visual = self._preview_visual
        if visual is None or self.flash_manager is None:
            return
        if event_name == "muzzle":
            if visual.get("events", {}).get("muzzle_flash") is None:
                self._set_status_error("This effect has no muzzle-flash profile.")
                return
            self._spawn_muzzle_flash(visual, Vec3(0, 0, 1))
            return
        events = visual.get("events")
        if events is None:
            self._set_status_error("This effect has no weapon event profiles.")
            return
        event = events["impacts"].get(event_name)
        if event is None:
            self._set_status_error(
                f"No '{event_name}' impact profile is configured for this effect."
            )
            return
        self._set_status_error("")
        self.flash_manager.spawn_flash(
            Vec3(0, 0, 1),
            tuple(event["core_color"]),
            tuple(event["shell_color"]),
            events["size"] * event["size_scale"],
            event["shell_scale"],
            event["core_scale"],
            event["lifetime_seconds"],
            event["fade_power"],
            event["shape"],
            event["growth_scale"],
        )

    def _dispose_preview(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._resize_job is not None:
            try:
                self.window.after_cancel(self._resize_job)
            except tk.TclError:
                pass
            self._resize_job = None
        self.panda_base.taskMgr.remove(self._preview_task_name)
        if self.shooting_renderer is not None:
            self.shooting_renderer.cleanup()
            self.shooting_renderer = None
        if self.flash_manager is not None:
            self.flash_manager.cleanup()
            self.flash_manager = None
        if self.preview_window is not None:
            self.panda_base.graphicsEngine.removeWindow(self.preview_window)
            self.preview_window = None
        if self.preview_camera is not None:
            try:
                self.panda_base.camList.remove(self.preview_camera)
            except ValueError:
                pass
            self.preview_camera.removeNode()
            self.preview_camera = None
        if self.preview_scene is not None:
            self.preview_scene.removeNode()
            self.preview_scene = None

    def _build_preview_scale(
        self,
        parent: ttk.Frame,
        label: str,
        variable: tk.StringVar,
        minimum: float,
        maximum: float,
        default: float,
        *,
        column: int,
        row: int = 0,
        columnspan: int = 1,
        control: int | None = None,
    ) -> None:
        control = column if control is None else control
        frame = ttk.Frame(parent)
        frame.grid(
            row=row, column=column, columnspan=columnspan,
            sticky="ew", padx=(0, 12),
        )
        ttk.Label(frame, text=label).pack(anchor="w")
        controls = ttk.Frame(frame)
        controls.pack(fill="x")
        scale_value = tk.DoubleVar(value=default)
        scale = ttk.Scale(
            controls,
            from_=minimum,
            to=maximum,
            orient=tk.HORIZONTAL,
            variable=scale_value,
        )
        scale.pack(side="left", fill="x", expand=True)
        entry = ttk.Entry(controls, textvariable=variable, width=8)
        entry.pack(side="right", padx=(6, 0))
        variable.set(str(default))

        syncing = {"active": False}

        def update_entry(value: str) -> None:
            if syncing["active"]:
                return
            try:
                number = float(value)
                if not math.isfinite(number):
                    raise ValueError("must be finite")
                if number < minimum or number > maximum:
                    raise ValueError(f"must be between {minimum} and {maximum}")
            except ValueError as error:
                self._preview_input_errors[control] = f"{label}: {error}"
                self._preview_error = "\n".join(self._preview_input_errors.values())
                self._refresh_error()
                return
            self._preview_input_errors.pop(control, None)
            self._preview_error = "\n".join(self._preview_input_errors.values())
            if control == 0:
                self._preview_speed = number
            elif control == 1:
                self._preview_rate = number
            elif control == 2:
                self._preview_height = number
                self._resize_preview()
            else:
                self._set_preview_angle(number)
            syncing["active"] = True
            scale_value.set(number)
            syncing["active"] = False
            self._refresh_error()

        def update_scale(value: str) -> None:
            if syncing["active"]:
                return
            number = float(value)
            syncing["active"] = True
            variable.set(f"{number:.3f}".rstrip("0").rstrip("."))
            syncing["active"] = False
            self._preview_input_errors.pop(control, None)
            self._preview_error = "\n".join(self._preview_input_errors.values())
            if control == 0:
                self._preview_speed = number
            elif control == 1:
                self._preview_rate = number
            elif control == 2:
                self._preview_height = number
                self._resize_preview()
            else:
                self._set_preview_angle(number)
            self._refresh_error()

        variable.trace_add("write", lambda *_args: update_entry(variable.get()))
        scale.configure(command=update_scale)

    def _rebuild_form(self) -> None:
        if hasattr(self, "basic_scroll"):
            for child in self.basic_scroll.content.winfo_children():
                child.destroy()
            self._build_basic_form()
        if getattr(self, "_advanced_built", True):
            self._rebuild_advanced_form()

    def _rebuild_advanced_form(self) -> None:
        for child in self.form_scroll.content.winfo_children():
            child.destroy()
        self._build_object_fields(
            self.form_scroll.content, self.visual, _VISUAL_SPEC, ()
        )

    def _build_basic_form(self) -> None:
        content = self.basic_scroll.content
        ttk.Label(
            content,
            text=(
                "Start with the main emitter's shape, size, lifetime and color. "
                "Additional emitters and detailed controls are in Advanced."
            ),
            wraplength=520,
            justify="left",
        ).pack(fill="x", padx=6, pady=(4, 10))
        emitter = self.visual["emitters"][0]
        emitter_spec = _VISUAL_SPEC["fields"]["emitters"]["item"]
        emission_spec = emitter_spec["fields"]["emission"]
        color_spec = emitter_spec["fields"]["color"]
        events_spec = _VISUAL_SPEC["fields"]["events"]

        primary_emitter_fields = [
            (emitter_spec, ("emitters", 0), "shape"),
            (emitter_spec, ("emitters", 0), "size"),
            (emitter_spec, ("emitters", 0), "lifetime"),
            (emitter_spec, ("emitters", 0), "orientation"),
        ]
        if "width" in emitter:
            primary_emitter_fields.append((emitter_spec, ("emitters", 0), "width"))
        self._build_basic_group(
            content, "Main emitter", primary_emitter_fields,
        )
        color_group = ttk.LabelFrame(content, text="Color", padding=6)
        color_group.pack(fill="x", padx=4, pady=4)
        self._build_fields(
            color_group, emitter["color"], color_spec,
            ("emitters", 0, "color"),
        )
        if "spatial_gradient" in emitter:
            ttk.Label(
                color_group,
                text="This emitter also uses a color gradient; edit it in Advanced.",
                wraplength=480,
                justify="left",
            ).pack(anchor="w", pady=(4, 0))
        self._build_basic_group(
            content,
            "Emission",
            [
                (emission_spec, ("emitters", 0, "emission"), "mode"),
                (emission_spec, ("emitters", 0, "emission"), "count"),
            ],
        )
        if "events" in self.visual:
            self._build_basic_group(
                content,
                "Effect",
                [
                    (events_spec, ("events",), "size"),
                    (events_spec, ("events",), "brightness"),
                ],
            )

    def _build_basic_group(
        self,
        parent: tk.Misc,
        title: str,
        fields: list[tuple[dict[str, Any], tuple[Any, ...], str]],
    ) -> None:
        group = ttk.LabelFrame(parent, text=title, padding=6)
        group.pack(fill="x", padx=4, pady=4)
        for spec, path, key in fields:
            self._build_value(group, spec["fields"][key], (*path, key), "")

    def _build_object_fields(
        self,
        parent: tk.Misc,
        data: dict[str, Any],
        spec: dict[str, Any],
        path: tuple[Any, ...],
    ) -> None:
        if len(path) == 2 and path[0] == "emitters":
            groups = {
                "Basics": tuple(
                    key for key in spec["fields"] if key not in spec["optional"]
                ),
                "Appearance": (
                    "brightness", "growth", "fade_in", "fade_out", "palette",
                    "spatial_gradient", "lifetime_gradient", "shimmer",
                    "width", "constant_width", "plane", "texture", "blend",
                ),
                "Motion": (
                    "offset", "rotation", "angular_velocity", "speed_factor",
                    "cone_half_angle_degrees",
                ),
                "Trail": ("trail",),
                "Limits and end behavior": ("end", "limit", "priority"),
            }
            for title, keys in groups.items():
                subset = {
                    **spec,
                    "fields": {
                        key: spec["fields"][key] for key in keys
                        if self._field_visible(data, key, path)
                    },
                }
                if subset["fields"]:
                    self._build_section(
                        parent, title, (*path, "group", title),
                        lambda content, s=subset: self._build_fields(
                            content, data, s, path
                        ),
                        expanded=title == "Basics",
                    )
            return
        self._build_fields(parent, data, spec, path)

    def _build_section(
        self,
        parent: tk.Misc,
        title: str,
        key: tuple[Any, ...],
        build: Callable[[ttk.Frame], None],
        *,
        expanded: bool = False,
    ) -> None:
        section = ttk.Frame(parent)
        section.pack(fill="x", pady=3)
        content = ttk.Frame(section, padding=(12, 2, 0, 2))
        built = False
        opened = self._expanded_sections.get(key, expanded)

        def show() -> None:
            nonlocal built
            button.configure(text=f"{'[-]' if opened else '[+]'} {title}")
            if opened:
                if not built:
                    build(content)
                    built = True
                content.pack(fill="x")
            else:
                content.pack_forget()

        def toggle() -> None:
            nonlocal opened
            opened = not opened
            self._expanded_sections[key] = opened
            show()

        button = ttk.Button(section, command=toggle)
        button.pack(fill="x")
        show()

    def _build_fields(
        self,
        parent: tk.Misc,
        data: dict[str, Any],
        spec: dict[str, Any],
        path: tuple[Any, ...],
    ) -> None:
        optional = spec.get("optional", ())
        available = {
            child_spec["label"]: (key, child_spec)
            for key, child_spec in spec["fields"].items()
            if key in optional and key not in data
            and self._field_visible(data, key, path)
        }
        for key, child_spec in spec["fields"].items():
            if not self._field_visible(data, key, path) or (
                key in optional and key not in data
            ):
                continue
            label = child_spec["label"]
            field_path = (*path, key)
            row = ttk.Frame(parent)
            row.pack(fill="x", padx=4, pady=2)
            if key in optional:
                ttk.Button(
                    row,
                    text="Remove",
                    command=lambda p=path, k=key, s=child_spec:
                    self._toggle_optional(p, k, s, False),
                ).pack(side="right", anchor="n", padx=(6, 0))
            content = ttk.Frame(row)
            content.pack(side="left", fill="x", expand=True)
            self._build_value(content, child_spec, field_path, label)
        if available:
            actions = ttk.Frame(parent)
            actions.pack(fill="x", padx=4, pady=4)
            selection = tk.StringVar(value=next(iter(available)))
            ttk.Combobox(
                actions, textvariable=selection, values=tuple(available),
                state="readonly", width=28,
            ).pack(side="left", fill="x", expand=True)

            def add() -> None:
                key, child_spec = available[selection.get()]
                self._expanded_sections[(*path, key)] = True
                self._toggle_optional(path, key, child_spec, True)

            ttk.Button(actions, text="Add setting", command=add).pack(
                side="left", padx=(6, 0)
            )

    @staticmethod
    def _field_visible(
        data: dict[str, Any], key: str, path: tuple[Any, ...]
    ) -> bool:
        if len(path) == 2 and path[0] == "emitters":
            shape = data.get("shape")
            if key == "plane" and shape != "ring":
                return False
            if key == "width" and shape not in {
                "ring", "horizontal_line", "vertical_line"
            }:
                return False
            if key == "constant_width" and shape not in {
                "ring", "horizontal_line", "vertical_line"
            }:
                return False
            if (
                key in {"speed_factor", "cone_half_angle_degrees"}
                and data.get("binding") == "attached"
            ):
                return False
        return True

    def _build_value(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        kind = spec["kind"]
        if kind == "object":
            self._build_section(
                parent, label or spec["label"], path,
                lambda content: self._build_object_fields(
                    content, self._get_path(path), spec, path
                ),
                expanded=len(path) == 2 and path[0] == "emitters",
            )
        elif kind == "array":
            self._build_array(parent, spec, path, label)
        elif kind in {"number", "integer"}:
            self._build_number(parent, spec, path, label)
        elif kind == "number_range":
            self._build_number_range(parent, spec, path, label)
        elif kind == "choice":
            self._build_choice(parent, spec, path, label)
        elif kind == "boolean":
            self._build_boolean(parent, spec, path, label)
        elif kind == "text":
            self._build_text(parent, spec, path, label)
        elif kind == "asset_path":
            self._build_asset_path(parent, spec, path, label)
        elif kind == "vector3":
            self._build_vector(parent, spec, path, label, 3)
        elif kind == "rgb":
            self._build_color(parent, spec, path, label, rgba=False)
        elif kind == "rgba":
            self._build_color(parent, spec, path, label, rgba=True)
        else:
            raise ValueError(f"Unsupported VFX editor field kind: {kind}")

    def _build_array(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        title = label or spec["label"]
        section = ttk.LabelFrame(parent, text=title, padding=5)
        section.pack(fill="x", expand=True, pady=3)
        values = self._get_path(path)
        for index, _value in enumerate(values):
            self._build_section(
                section, self._array_item_label(path, index), (*path, index),
                lambda content, i=index: self._build_array_item(
                    content, spec, path, i
                ),
                expanded=index == 0,
            )
        ttk.Button(
            section,
            text=f"Add {spec['item'].get('label', 'item')}",
            state="normal" if len(values) < spec["maximum"] else "disabled",
            command=lambda p=path, s=spec: self._add_array_item(p, s),
        ).pack(anchor="w", padx=3, pady=3)

    def _build_array_item(
        self,
        item_frame: ttk.Frame,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        index: int,
    ) -> None:
        values = self._get_path(path)
        actions = ttk.Frame(item_frame)
        actions.pack(fill="x", anchor="e")
        ttk.Button(
            actions,
            text="↑",
            width=3,
            state="normal" if index > 0 else "disabled",
            command=lambda i=index, p=path: self._move_array_item(p, i, -1),
        ).pack(side="right")
        ttk.Button(
            actions,
            text="↓",
            width=3,
            state="normal" if index + 1 < len(values) else "disabled",
            command=lambda i=index, p=path: self._move_array_item(p, i, 1),
        ).pack(side="right")
        ttk.Button(
            actions,
            text="Remove",
            state="normal" if len(values) > spec["minimum"] else "disabled",
            command=lambda i=index, p=path, s=spec: self._remove_array_item(p, i, s),
        ).pack(side="right", padx=3)
        if spec["item"]["kind"] == "object":
            self._build_object_fields(
                item_frame, values[index], spec["item"], (*path, index)
            )
        else:
            self._build_value(item_frame, spec["item"], (*path, index), "")

    def _array_item_label(self, path: tuple[Any, ...], index: int) -> str:
        value = self._get_path((*path, index))
        if isinstance(value, dict) and isinstance(value.get("id"), str):
            return f"Emitter: {value['id']}"
        return f"Item {index + 1}"

    def _add_array_item(self, path: tuple[Any, ...], spec: dict[str, Any]) -> None:
        values = self._get_path(path)
        if len(values) >= spec["maximum"]:
            return
        item = copy.deepcopy(spec["default_item"])
        if path == ("emitters",):
            used = {emitter["id"] for emitter in values}
            base, suffix = "emitter", 2
            identifier = base
            while identifier in used:
                identifier = f"{base}_{suffix}"
                suffix += 1
            item["id"] = identifier
            values.append(item)
        elif "at" in item:
            gaps = [
                (values[index + 1]["at"] - value["at"], index)
                for index, value in enumerate(values[:-1])
            ]
            _gap, index = max(gaps)
            left, right = values[index]["at"], values[index + 1]["at"]
            position = (left + right) / 2
            item["at"] = position
            values.insert(index + 1, item)
        else:
            values.append(item)
        self._expanded_sections[(*path, values.index(item))] = True
        self._rebuild_form()
        self._visual_changed()

    def _remove_array_item(
        self, path: tuple[Any, ...], index: int, spec: dict[str, Any]
    ) -> None:
        values = self._get_path(path)
        if len(values) <= spec["minimum"]:
            return
        del values[index]
        self._rebuild_form()
        self._visual_changed()

    def _move_array_item(
        self, path: tuple[Any, ...], index: int, offset: int
    ) -> None:
        values = self._get_path(path)
        destination = index + offset
        if not 0 <= destination < len(values):
            return
        values[index], values[destination] = values[destination], values[index]
        self._rebuild_form()
        self._visual_changed()

    def _build_number(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
        *,
        initial: float | None = None,
        on_value=None,
        error_path: tuple[Any, ...] | None = None,
    ) -> None:
        value = self._get_path(path) if initial is None else initial
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if label:
            ttk.Label(row, text=label, width=27, anchor="w").pack(side="left")
        minimum = spec.get("minimum")
        maximum = spec.get("maximum")
        integer = spec["kind"] == "integer"
        value_var = tk.StringVar(value=self._format_number(value))
        entry = ttk.Entry(row, textvariable=value_var, width=11)
        entry.pack(side="right", padx=(6, 0))
        scale_var = None
        syncing = {"active": False}

        def apply_value(number: float) -> None:
            if integer:
                number = round(number)
            if on_value is not None:
                on_value(number)
            else:
                self._set_path(path, int(number) if integer else float(number))

        if (
            minimum is not None
            and maximum is not None
            and maximum - minimum <= 10000
        ):
            scale_var = tk.DoubleVar(value=float(value))

            def scale_changed(raw: str) -> None:
                if syncing["active"]:
                    return
                number = float(raw)
                if integer:
                    number = round(number)
                syncing["active"] = True
                value_var.set(self._format_number(number))
                scale_var.set(number)
                syncing["active"] = False
                self._clear_input_error(error_path or path)
                apply_value(number)

            scale = ttk.Scale(
                row,
                from_=minimum,
                to=maximum,
                variable=scale_var,
                orient=tk.HORIZONTAL,
                command=scale_changed,
            )
            scale.pack(side="left", fill="x", expand=True)

        def entry_changed(*_args) -> None:
            if syncing["active"]:
                return
            raw = value_var.get().strip()
            try:
                number = float(raw)
                if not math.isfinite(number):
                    raise ValueError("must be finite")
                if integer and not number.is_integer():
                    raise ValueError("must be an integer")
                if minimum is not None and number < minimum:
                    raise ValueError(f"must be at least {minimum}")
                if maximum is not None and number > maximum:
                    raise ValueError(f"must be at most {maximum}")
            except ValueError as error:
                self._set_input_error(
                    error_path or path, f"{label or spec['label']}: {error}"
                )
                return
            self._clear_input_error(error_path or path)
            syncing["active"] = True
            if scale_var is not None:
                scale_var.set(number)
            syncing["active"] = False
            apply_value(number)

        value_var.trace_add("write", entry_changed)

    def _build_number_range(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        value = self._get_path(path)
        is_range = isinstance(value, list)
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=label or spec["label"], width=27, anchor="w").pack(
            side="left"
        )
        range_var = tk.BooleanVar(value=is_range)
        ttk.Checkbutton(
            row,
            text="Random range",
            variable=range_var,
            command=lambda p=path, s=spec, v=range_var:
            self._toggle_number_range(p, s, v.get()),
        ).pack(side="left", padx=(0, 6))
        if is_range:
            values = value
            for channel, number in zip(("Min", "Max"), values):
                ttk.Label(row, text=channel).pack(side="left", padx=(4, 2))
                child_spec = {
                    "kind": "number",
                    "label": channel,
                    "minimum": spec["minimum"],
                    "maximum": spec["maximum"],
                }
                self._build_number(
                    row,
                    child_spec,
                    path,
                    "",
                    initial=number,
                    error_path=(*path, channel.lower()),
                    on_value=lambda result, i=0 if channel == "Min" else 1:
                    self._set_range_value(path, i, result),
                )
        else:
            child_spec = {
                "kind": "number",
                "label": label or spec["label"],
                "minimum": spec["minimum"],
                "maximum": spec["maximum"],
            }
            self._build_number(parent, child_spec, path, "", initial=value)

    def _set_range_value(
        self, path: tuple[Any, ...], index: int, value: float
    ) -> None:
        current = self._get_path(path)
        updated = list(current)
        updated[index] = value
        self._set_path(path, updated)

    def _toggle_number_range(
        self, path: tuple[Any, ...], spec: dict[str, Any], enabled: bool
    ) -> None:
        value = self._get_path(path)
        if enabled and not isinstance(value, list):
            self._set_path(path, [value, value])
        elif not enabled and isinstance(value, list):
            self._set_path(path, value[0])
        for channel in ("min", "max"):
            self._input_errors.pop(".".join(map(str, (*path, channel))), None)
        self._rebuild_form()
        self._visual_changed()

    def _build_choice(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if label:
            ttk.Label(row, text=label, width=27, anchor="w").pack(side="left")
        variable = tk.StringVar(value=self._get_path(path))
        choice = ttk.Combobox(
            row,
            textvariable=variable,
            values=spec["values"],
            state="readonly",
            width=22,
        )
        choice.pack(side="left", fill="x", expand=True)
        def on_choice_selected(_event: tk.Event) -> None:
            value = variable.get()
            self.window.after_idle(lambda: self._choice_changed(path, value))

        choice.bind("<<ComboboxSelected>>", on_choice_selected)

    def _choice_changed(self, path: tuple[Any, ...], value: str) -> None:
        self._set_path(path, value)
        if path[-1] == "mode" and len(path) >= 2 and path[-2] == "emission":
            emission = self._get_path(path[:-1])
            emission.pop("interval", None)
            emission.pop("rate", None)
            emission.pop("immediate", None)
            if value == "interval":
                emission.update(interval=0.2, immediate=True)
            elif value == "rate":
                emission.update(rate=10.0, immediate=False)
            self._rebuild_form()
        elif path[-1] == "binding" and len(path) == 3:
            emitter = self._get_path(path[:-1])
            if value == "attached":
                emitter.pop("speed_factor", None)
                emitter.pop("cone_half_angle_degrees", None)
            self._rebuild_form()
        elif path[-1] == "shape" and len(path) == 3:
            emitter = self._get_path(path[:-1])
            if value == "ring":
                emitter.setdefault("plane", "XZ")
                emitter.setdefault("width", 0.035)
            elif value in {"horizontal_line", "vertical_line"}:
                emitter.setdefault("width", 0.035)
            self._rebuild_form()
        self._visual_changed()

    def _build_boolean(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        variable = tk.BooleanVar(value=self._get_path(path))
        ttk.Checkbutton(
            parent,
            text=label or spec["label"],
            variable=variable,
            command=lambda p=path, v=variable: self._set_path(p, bool(v.get())),
        ).pack(anchor="w", pady=2)

    def _build_text(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if label:
            ttk.Label(row, text=label, width=27, anchor="w").pack(side="left")
        variable = tk.StringVar(value=str(self._get_path(path)))
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)
        variable.trace_add(
            "write", lambda *_args: self._set_path(path, variable.get())
        )

    def _build_asset_path(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
    ) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if label:
            ttk.Label(row, text=label, width=27, anchor="w").pack(side="left")
        variable = tk.StringVar(value=str(self._get_path(path)))
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True)
        ttk.Button(
            row,
            text="Browse…",
            command=lambda v=variable: self._browse_texture(v),
        ).pack(side="left", padx=(4, 0))
        variable.trace_add(
            "write", lambda *_args: self._set_path(path, variable.get())
        )

    def _browse_texture(self, variable: tk.StringVar) -> None:
        selected = filedialog.askopenfilename(
            parent=self.window,
            title="Select VFX texture",
            initialdir=self.project_root,
            filetypes=(
                ("Image files", "*.png *.jpg *.jpeg *.bmp *.tga"),
                ("All files", "*.*"),
            ),
        )
        if not selected:
            return
        path = Path(selected).expanduser().resolve()
        try:
            relative = path.relative_to(self.project_root)
        except ValueError:
            self._set_status_error(
                "Texture must be inside the project assets/ or content/ directory."
            )
            return
        if relative.parts[0] not in {"assets", "content"}:
            self._set_status_error(
                "Texture must be inside the project assets/ or content/ directory."
            )
            return
        self._set_status_error("")
        variable.set(relative.as_posix())

    def _build_vector(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
        count: int,
    ) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if label:
            ttk.Label(row, text=label, width=27, anchor="w").pack(side="left")
        variables = [
            tk.StringVar(value=self._format_number(value))
            for value in self._get_path(path)
        ]
        for index, (axis, variable) in enumerate(zip(("X", "Y", "Z"), variables)):
            ttk.Label(row, text=axis).pack(side="left", padx=(4, 1))
            ttk.Entry(row, textvariable=variable, width=8).pack(side="left")

        def update(*_args) -> None:
            try:
                values = [float(variable.get()) for variable in variables]
                if len(values) != count or not all(math.isfinite(value) for value in values):
                    raise ValueError("all vector values must be finite")
            except ValueError as error:
                self._set_input_error(path, f"{label or spec['label']}: {error}")
                return
            self._clear_input_error(path)
            self._set_path(path, values)

        for variable in variables:
            variable.trace_add("write", update)

    def _build_color(
        self,
        parent: tk.Misc,
        spec: dict[str, Any],
        path: tuple[Any, ...],
        label: str,
        *,
        rgba: bool,
    ) -> None:
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=2)
        if label:
            ttk.Label(row, text=label, width=27, anchor="w").pack(side="left")
        current = self._get_path(path)
        channel_count = 4 if rgba else 3
        if not isinstance(current, (list, tuple)) or len(current) != channel_count:
            raise ValueError(
                f"{label or spec['label']} must contain {channel_count} color channels"
            )
        values = list(current)
        variables = [
            tk.StringVar(value=self._format_number(value)) for value in values
        ]
        swatch = tk.Label(row, text="  ", relief="sunken", borderwidth=1)
        swatch.pack(side="left", padx=(5, 0))
        swatch.configure(background=self._color_hex(values[:3]))
        channel_names = ("R", "G", "B", "A")[:channel_count]
        for channel, variable in zip(channel_names, variables):
            ttk.Label(row, text=channel).pack(side="left", padx=(3, 1))
            ttk.Entry(row, textvariable=variable, width=7).pack(side="left")
        ttk.Button(
            row,
            text="Choose…",
            command=lambda vars_=variables: self._choose_color(vars_),
        ).pack(side="left", padx=5)

        alpha_scale: tk.DoubleVar | None = None
        if rgba:
            alpha_scale = tk.DoubleVar(value=float(values[3]))
            alpha = ttk.Scale(
                row,
                from_=0.0,
                to=1.0,
                variable=alpha_scale,
                orient=tk.HORIZONTAL,
                command=lambda raw, v=variables[3]: v.set(f"{float(raw):.3f}"),
            )
            alpha.pack(side="left", fill="x", expand=True, padx=(4, 0))
        syncing = {"active": False}

        def update(*_args) -> None:
            if syncing["active"]:
                return
            try:
                channels = [float(variable.get()) for variable in variables]
                if not all(math.isfinite(value) and 0.0 <= value <= 1.0 for value in channels):
                    raise ValueError("color channels must be between 0 and 1")
            except ValueError as error:
                self._set_input_error(path, f"{label or spec['label']}: {error}")
                return
            self._clear_input_error(path)
            syncing["active"] = True
            if alpha_scale is not None:
                alpha_scale.set(channels[3])
            syncing["active"] = False
            swatch.configure(background=self._color_hex(channels[:3]))
            self._set_path(path, channels)

        for variable in variables:
            variable.trace_add("write", update)

    def _choose_color(self, variables: list[tk.StringVar]) -> None:
        try:
            channels = [float(variable.get()) for variable in variables[:3]]
        except ValueError:
            channels = [1.0, 1.0, 1.0]
        initial = "#" + "".join(
            f"{round(max(0.0, min(1.0, value)) * 255):02x}"
            for value in channels
        )
        _rgb, hex_value = colorchooser.askcolor(color=initial, parent=self.window)
        if hex_value is None:
            return
        rgb = tuple(int(hex_value[index:index + 2], 16) / 255 for index in (1, 3, 5))
        for variable, value in zip(variables, rgb):
            variable.set(self._format_number(value))

    @staticmethod
    def _color_hex(rgb: list[float]) -> str:
        return "#" + "".join(
            f"{round(max(0.0, min(1.0, value)) * 255):02x}" for value in rgb
        )

    def _toggle_optional(
        self,
        path: tuple[Any, ...],
        key: str,
        spec: dict[str, Any],
        enabled: bool,
    ) -> None:
        data = self._get_path(path)
        if enabled:
            data[key] = _default_for(spec)
        else:
            data.pop(key, None)
        self._rebuild_form()
        self._visual_changed()

    def _get_path(self, path: tuple[Any, ...]) -> Any:
        value: Any = self.visual
        for part in path:
            value = value[part]
        return value

    def _set_path(self, path: tuple[Any, ...], value: Any) -> None:
        target = self._get_path(path[:-1])
        target[path[-1]] = value
        self._clear_input_error(path)
        self._visual_changed()

    def _set_input_error(self, path: tuple[Any, ...], message: str) -> None:
        self._input_errors[".".join(map(str, path))] = message
        self._refresh_error()

    def _clear_input_error(self, path: tuple[Any, ...]) -> None:
        self._input_errors.pop(".".join(map(str, path)), None)
        self._refresh_error()

    def _set_status_error(self, message: str) -> None:
        self._status_error = message
        self._refresh_error()

    def _refresh_error(self) -> None:
        messages = [
            *self._input_errors.values(),
            self._validation_error,
            self._preview_error,
            self._status_error,
        ]
        self.error_var.set("\n".join(message for message in messages if message))

    def _visual_changed(self) -> None:
        self._validation_error = ""
        if self._input_errors:
            self._refresh_error()
            return
        try:
            preview_data = {
                "id": "vfx_editor_preview",
                "name": "VFX Editor Preview",
                "asset_type": "emitter_effect",
                "schema_version": 1,
                "visual": self.visual,
            }
            validate_emitter_effect_data(
                self.project_root,
                preview_data,
                expected_id="vfx_editor_preview",
                context="VFX editor preview",
            )
        except AssetLoadError as error:
            self._validation_error = str(error)
        else:
            self._preview_visual = copy.deepcopy(self.visual)
        self._refresh_error()

    def _maybe_update_preview(self) -> None:
        self._visual_changed()

    def _metadata_changed(self, *_args) -> None:
        self._refresh_error()

    def _snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id_var.get(),
            "name": self.name_var.get(),
            "visual": copy.deepcopy(self.visual),
            "input_errors": dict(self._input_errors),
        }

    def _is_dirty(self) -> bool:
        return self._baseline is None or self._snapshot() != self._baseline

    def confirm_navigation(self) -> bool:
        if not self._is_dirty():
            return True
        answer = messagebox.askyesnocancel(
            "Unsaved VFX changes",
            "Save changes before continuing?",
            parent=self.window,
        )
        if answer is None:
            return False
        if answer:
            return self._save()
        return True

    def refresh(self, selected_id: str | None = None) -> None:
        self.asset_ids, errors = discover_emitter_effect_assets(self.project_root)
        self.asset_list.delete(0, tk.END)
        for identifier in self.asset_ids:
            self.asset_list.insert(tk.END, identifier)
        if selected_id in self.asset_ids:
            index = self.asset_ids.index(selected_id)
            self.asset_list.selection_set(index)
            self.asset_list.activate(index)
            self._load_asset(selected_id)
        elif self.asset_ids:
            self.asset_list.selection_set(0)
            self.asset_list.activate(0)
            self._load_asset(self.asset_ids[0])
        else:
            self._reset_new()
        self._status_error = "\n".join(errors)
        self._refresh_error()

    def _select_asset(self, _event=None) -> None:
        selection = self.asset_list.curselection()
        if not selection:
            return
        target = self.asset_ids[selection[0]]
        if target == self._loaded_id:
            return
        if self.confirm_navigation():
            self._load_asset(target)
        else:
            self.asset_list.selection_clear(0, tk.END)
            if self._loaded_id in self.asset_ids:
                self.asset_list.selection_set(self.asset_ids.index(self._loaded_id))

    def _load_asset(self, asset_id: str) -> None:
        path = self.project_root / "assets" / "emitter_effects" / asset_id / "effect.json"
        try:
            with path.open("r", encoding="utf-8") as source:
                data = json.load(source)
            validate_emitter_effect_data(
                self.project_root,
                data,
                expected_id=asset_id,
                context=str(path),
            )
        except (OSError, json.JSONDecodeError, AssetLoadError) as error:
            self._set_status_error(f"Could not load '{asset_id}': {error}")
            return
        self.id_var.set(data["id"])
        self.name_var.set(data["name"])
        self.visual = copy.deepcopy(data["visual"])
        self._input_errors.clear()
        self._loaded_id = asset_id
        self.asset_list.selection_clear(0, tk.END)
        if asset_id in self.asset_ids:
            index = self.asset_ids.index(asset_id)
            self.asset_list.selection_set(index)
            self.asset_list.activate(index)
        self.asset_list.selection_clear(0, tk.END)
        if asset_id in self.asset_ids:
            self.asset_list.selection_set(self.asset_ids.index(asset_id))
            self.asset_list.activate(self.asset_ids.index(asset_id))
        self._rebuild_form()
        self._preview_visual = copy.deepcopy(self.visual)
        self._baseline = self._snapshot()
        self._visual_changed()

    def _new(self) -> None:
        if self.confirm_navigation():
            self._reset_new()

    def _reset_new(self) -> None:
        self.asset_list.selection_clear(0, tk.END)
        used = set(self.asset_ids)
        identifier = "new_emitter_effect"
        suffix = 2
        while identifier in used:
            identifier = f"new_emitter_effect_{suffix}"
            suffix += 1
        self.id_var.set(identifier)
        self.name_var.set("New Emitter Effect")
        self.visual = default_emitter_visual()
        self._loaded_id = None
        self._input_errors.clear()
        self._status_error = ""
        self._baseline = self._snapshot()
        self._rebuild_form()
        self._visual_changed()

    def _save(self) -> bool:
        if self._input_errors:
            self._refresh_error()
            return False
        previous_id = self._loaded_id
        try:
            path = save_emitter_effect_asset_atomic(
                self.project_root,
                self.id_var.get(),
                self.name_var.get(),
                self.visual,
                previous_id=previous_id,
            )
        except (AssetLoadError, OSError, ValueError, TypeError) as error:
            self._set_status_error(str(error))
            return False
        self._loaded_id = self.id_var.get()
        self._baseline = self._snapshot()
        self._set_status_error("")
        self.refresh(path.parent.name)
        return True

    def _delete(self) -> None:
        if not self.confirm_navigation():
            return
        selection = self.asset_list.curselection()
        if not selection:
            return
        asset_id = self.asset_ids[selection[0]]
        if not messagebox.askyesno(
            "Delete emitter effect",
            f"Delete emitter effect '{asset_id}'?",
            parent=self.window,
        ):
            return
        try:
            delete_emitter_effect_asset(self.project_root, asset_id)
        except (OSError, ValueError) as error:
            self._set_status_error(str(error))
            return
        self._status_error = ""
        self.refresh()

    def _close(self, *, confirm: bool = True) -> bool:
        if self._closed:
            return True
        if confirm and not self.confirm_navigation():
            return False
        self._dispose_preview()
        try:
            if self.window.winfo_exists():
                self.window.destroy()
        except tk.TclError:
            pass
        self.on_close()
        return True

    @staticmethod
    def _format_number(value: Any) -> str:
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, int):
            return str(value)
        return f"{float(value):.6g}"
