"""Interactive in-memory Wavefront OBJ viewer built with Panda3D."""

from __future__ import annotations

import json
import math
import tkinter as tk
from collections.abc import Sequence
from pathlib import Path
from tkinter import ttk

from direct.showbase.ShowBase import ShowBase
from panda3d.core import (
    AmbientLight,
    ClockObject,
    DirectionalLight,
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    MouseButton,
    PNMImage,
    Texture,
    Vec3,
    Vec4,
    WindowProperties,
)


def parse_obj(source: str) -> tuple[list[Vec3], list[tuple[int, int, int]]]:
    """Read OBJ vertices and triangulated faces, ignoring texture coordinates."""
    vertices, triangles, _ = parse_obj_data(source)
    return vertices, triangles


def parse_obj_data(
    source: str,
) -> tuple[
    list[Vec3],
    list[tuple[int, int, int]],
    list[tuple[tuple[float, float] | None, ...]],
]:
    """Read OBJ vertices, texture coordinates, and triangulated face data."""
    vertices: list[Vec3] = []
    texture_coordinates: list[tuple[float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    triangle_uvs: list[tuple[tuple[float, float] | None, ...]] = []

    for line_number, raw_line in enumerate(source.splitlines(), start=1):
        fields = raw_line.partition("#")[0].split()
        if not fields:
            continue

        if fields[0] == "v":
            if len(fields) < 4:
                raise ValueError(f"Line {line_number}: vertex needs x, y, and z values.")
            try:
                vertex = Vec3(float(fields[1]), float(fields[2]), float(fields[3]))
            except ValueError as error:
                raise ValueError(f"Line {line_number}: invalid vertex coordinates.") from error
            if not all(math.isfinite(value) for value in vertex):
                raise ValueError(f"Line {line_number}: vertex coordinates must be finite.")
            vertices.append(vertex)
        elif fields[0] == "vt":
            if len(fields) < 3:
                raise ValueError(f"Line {line_number}: texture coordinate needs u and v values.")
            try:
                coordinate = (float(fields[1]), float(fields[2]))
            except ValueError as error:
                raise ValueError(f"Line {line_number}: invalid texture coordinates.") from error
            if not all(math.isfinite(value) for value in coordinate):
                raise ValueError(f"Line {line_number}: texture coordinates must be finite.")
            texture_coordinates.append(coordinate)
        elif fields[0] == "f":
            if len(fields) < 4:
                raise ValueError(f"Line {line_number}: face needs at least three vertices.")
            face_indices: list[int] = []
            face_uvs: list[tuple[float, float] | None] = []
            for field in fields[1:]:
                indices = field.split("/")
                try:
                    obj_index = int(indices[0])
                except ValueError as error:
                    raise ValueError(f"Line {line_number}: invalid face index '{field}'.") from error
                if obj_index == 0:
                    raise ValueError(f"Line {line_number}: OBJ indices cannot be zero.")
                vertex_index = obj_index - 1 if obj_index > 0 else len(vertices) + obj_index
                if vertex_index < 0 or vertex_index >= len(vertices):
                    raise ValueError(f"Line {line_number}: face index {obj_index} is out of range.")
                face_indices.append(vertex_index)

                if len(indices) > 1 and indices[1]:
                    try:
                        uv_index = int(indices[1])
                    except ValueError as error:
                        raise ValueError(
                            f"Line {line_number}: invalid texture index '{indices[1]}'."
                        ) from error
                    if uv_index == 0:
                        raise ValueError(f"Line {line_number}: OBJ texture indices cannot be zero.")
                    uv_index = uv_index - 1 if uv_index > 0 else len(texture_coordinates) + uv_index
                    if uv_index < 0 or uv_index >= len(texture_coordinates):
                        raise ValueError(
                            f"Line {line_number}: texture index {indices[1]} is out of range."
                        )
                    face_uvs.append(texture_coordinates[uv_index])
                else:
                    face_uvs.append(None)

            for index in range(1, len(face_indices) - 1):
                triangles.append((face_indices[0], face_indices[index], face_indices[index + 1]))
                triangle_uvs.append((face_uvs[0], face_uvs[index], face_uvs[index + 1]))

    if not vertices:
        raise ValueError("No OBJ vertices were found.")
    if not triangles:
        raise ValueError("No OBJ faces were found.")
    return vertices, triangles, triangle_uvs


class ModelViewer(ShowBase):
    def __init__(self) -> None:
        self.model_node = None
        self.target = Vec3(0, 0, 0)
        self.distance = 5.0
        self.azimuth = 0.7
        self.elevation = 0.35
        self.previous_mouse = None
        self.models_root = Path(__file__).resolve().parent / "content" / "models"
        self.model_paths: list[Path] = []
        self.model_center = Vec3(0, 0, 0)
        self.anchors: list[dict] = []
        self.compatible_modules: list[dict] = []
        self.module_nodes: dict[str, object] = {}
        self.active_anchor: dict | None = None
        self.camera_keys: set[str] = set()

        self.root = tk.Tk()
        self.root.title("Wavefront OBJ Viewer")
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        self.root.geometry(
            f"{min(1440, screen_width - 80)}x{min(900, screen_height - 100)}+40+40"
        )
        self._build_ui()
        self.root.update()

        super().__init__(windowType="none")
        self._open_render_window()
        self.hull_texture = self._create_hull_texture()
        self.disableMouse()
        self._bind_controls()
        self.refresh_model_list()
        self.taskMgr.add(self._update_camera, "update-camera")
        self.root.bind_all("<KeyPress>", self._on_key_press)
        self.root.bind_all("<KeyRelease>", self._on_key_release)
        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self.preview_frame.bind("<Configure>", self._resize_viewport)
        self.root.after_idle(self.model_list.focus_force)
        self.root.after(16, self._step_panda)

    def _build_ui(self) -> None:
        self.root.configure(background="#11171a")
        panes = tk.PanedWindow(
            self.root,
            orient=tk.HORIZONTAL,
            sashwidth=6,
            background="#283236",
            bd=0,
            relief="flat",
        )
        panes.pack(fill="both", expand=True)

        editor = tk.Frame(panes, width=320, background="#172024")
        editor.pack_propagate(False)
        self.preview_frame = tk.Frame(panes, background="#13191d")
        slots = tk.Frame(panes, width=280, background="#172024")
        slots.pack_propagate(False)
        panes.add(editor, minsize=300, width=320)
        panes.add(self.preview_frame, minsize=480, stretch="always")
        panes.add(slots, minsize=250, width=280)

        tk.Label(
            editor,
            text="MODEL BROWSER",
            anchor="w",
            background="#172024",
            foreground="#e4efed",
            font=("Segoe UI", 16, "bold"),
            padx=16,
            pady=14,
        ).pack(fill="x")

        tk.Label(
            slots,
            text="MONTAGE-SLOTS",
            anchor="w",
            background="#172024",
            foreground="#e4efed",
            font=("Segoe UI", 14, "bold"),
            padx=14,
            pady=14,
        ).pack(fill="x")
        tk.Label(
            slots,
            text="Ankerpunkte",
            anchor="w",
            background="#172024",
            foreground="#aab9b8",
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=5,
        ).pack(fill="x")
        anchor_frame = tk.Frame(slots, background="#263236")
        anchor_frame.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.anchor_list = tk.Listbox(
            anchor_frame,
            exportselection=False,
            activestyle="none",
            font=("Segoe UI", 10),
            background="#0d1417",
            foreground="#d7e4e1",
            selectbackground="#287c70",
            selectforeground="#ffffff",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
        )
        self.anchor_list.pack(side="left", fill="both", expand=True)
        anchor_scrollbar = ttk.Scrollbar(
            anchor_frame, orient="vertical", command=self.anchor_list.yview
        )
        anchor_scrollbar.pack(side="right", fill="y")
        self.anchor_list.configure(yscrollcommand=anchor_scrollbar.set)
        self.anchor_list.bind("<<ListboxSelect>>", self._on_anchor_selected)
        tk.Label(
            slots,
            text="Kompatible Module",
            anchor="w",
            background="#172024",
            foreground="#aab9b8",
            font=("Segoe UI", 10, "bold"),
            padx=14,
            pady=5,
        ).pack(fill="x")
        module_frame = tk.Frame(slots, background="#263236")
        module_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.module_list = tk.Listbox(
            module_frame,
            exportselection=False,
            activestyle="none",
            font=("Segoe UI", 10),
            background="#0d1417",
            foreground="#d7e4e1",
            selectbackground="#287c70",
            selectforeground="#ffffff",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
        )
        self.module_list.pack(side="left", fill="both", expand=True)
        module_scrollbar = ttk.Scrollbar(
            module_frame, orient="vertical", command=self.module_list.yview
        )
        module_scrollbar.pack(side="right", fill="y")
        self.module_list.configure(yscrollcommand=module_scrollbar.set)
        self.module_list.bind("<<ListboxSelect>>", self._on_module_selected)
        tk.Label(
            editor,
            text="Objekte aus content/models/",
            anchor="w",
            background="#172024",
            foreground="#aab9b8",
            font=("Segoe UI", 10),
            padx=16,
            pady=8,
        ).pack(fill="x")
        list_frame = tk.Frame(editor, background="#263236")
        list_frame.pack(fill="both", expand=True, padx=12, pady=(0, 10))
        self.model_list = tk.Listbox(
            list_frame,
            exportselection=False,
            activestyle="none",
            font=("Segoe UI", 11),
            background="#0d1417",
            foreground="#d7e4e1",
            selectbackground="#287c70",
            selectforeground="#ffffff",
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
        )
        self.model_list.pack(side="left", fill="both", expand=True)
        list_scrollbar = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.model_list.yview
        )
        list_scrollbar.pack(side="right", fill="y")
        self.model_list.configure(yscrollcommand=list_scrollbar.set)
        self.model_list.bind("<<ListboxSelect>>", self._on_model_selected)

        tk.Button(
            editor,
            text="Modelle aktualisieren",
            command=self.refresh_model_list,
            background="#65cfba",
            foreground="#10201e",
            activebackground="#87e1d0",
            activeforeground="#10201e",
            relief="flat",
            font=("Segoe UI", 11, "bold"),
            padx=14,
            pady=9,
            cursor="hand2",
        ).pack(fill="x", padx=12, pady=(0, 8))
        self.status = tk.Label(
            editor,
            text="Ready",
            anchor="w",
            background="#172024",
            foreground="#aab9b8",
            font=("Segoe UI", 9),
            padx=14,
            pady=5,
        )
        self.status.pack(fill="x")
        tk.Label(
            editor,
            text="Klick auf ein Modell zum Laden. Linksklick-Ziehen: Orbit | Mausrad: Zoom",
            anchor="w",
            background="#172024",
            foreground="#81908f",
            font=("Segoe UI", 8),
            padx=14,
            pady=8,
            wraplength=280,
            justify="left",
        ).pack(fill="x")

    def _open_render_window(self) -> None:
        self.root.update_idletasks()
        properties = WindowProperties()
        properties.setParentWindow(self.preview_frame.winfo_id())
        properties.setOrigin(0, 0)
        properties.setSize(
            max(self.preview_frame.winfo_width(), 1),
            max(self.preview_frame.winfo_height(), 1),
        )
        properties.setUndecorated(True)
        self.win = self.openWindow(props=properties, makeCamera=True)
        if self.win is None:
            raise RuntimeError("Could not create the Panda3D preview window.")
        self.setupMouse(self.win)
        self.setBackgroundColor(0.075, 0.09, 0.11, 1)
        self._setup_lighting()

    def _setup_lighting(self) -> None:
        ambient = AmbientLight("ambient-light")
        ambient.setColor(Vec4(0.32, 0.34, 0.36, 1))
        ambient_node = self.render.attachNewNode(ambient)
        self.render.setLight(ambient_node)

        key_light = DirectionalLight("key-light")
        key_light.setColor(Vec4(0.9, 0.88, 0.82, 1))
        key_light.setDirection(Vec3(0.35, 1, -0.6))
        self.key_light_node = self.camera.attachNewNode(key_light)
        self.render.setLight(self.key_light_node)

    def _resize_viewport(self, event) -> None:
        if self.win is None or event.width < 2 or event.height < 2:
            return
        properties = WindowProperties()
        properties.setSize(event.width, event.height)
        self.win.requestProperties(properties)

    def _step_panda(self) -> None:
        if not self.root.winfo_exists():
            return
        self.taskMgr.step()
        self.root.after(16, self._step_panda)

    def _close(self) -> None:
        self.destroy()
        self.root.destroy()

    def _bind_controls(self) -> None:
        self.accept("wheel_up", self._zoom, [-1])
        self.accept("wheel_down", self._zoom, [1])
        for key in "wasdqe":
            self.accept(key, self._set_camera_key, [key, True])
            self.accept(f"{key}-up", self._set_camera_key, [key, False])

    def _set_camera_key(self, key: str, pressed: bool) -> None:
        if pressed:
            self.camera_keys.add(key)
        else:
            self.camera_keys.discard(key)

    def _on_key_press(self, event) -> str | None:
        key = event.keysym.lower()
        if key in {"w", "a", "s", "d", "q", "e"}:
            self._set_camera_key(key, True)
            return "break"
        return None

    def _on_key_release(self, event) -> str | None:
        key = event.keysym.lower()
        if key in {"w", "a", "s", "d", "q", "e"}:
            self._set_camera_key(key, False)
            return "break"
        return None

    def refresh_model_list(self) -> None:
        self.model_list.delete(0, tk.END)
        self.model_paths.clear()
        try:
            self.models_root.mkdir(parents=True, exist_ok=True)
            self.model_paths = sorted(
                (
                    path
                    for path in self.models_root.rglob("*")
                    if path.is_file()
                    and path.suffix.lower() == ".obj"
                    and path.relative_to(self.models_root).parts[0].casefold() != "modules"
                ),
                key=lambda path: str(path.relative_to(self.models_root)).casefold(),
            )
        except OSError as error:
            self.status.configure(text=f"Modelordner nicht lesbar: {error}", foreground="#ff806e")
            return

        for model_path in self.model_paths:
            label = model_path.relative_to(self.models_root).with_suffix("")
            self.model_list.insert(tk.END, str(label).replace("\\", "/"))

        if self.model_paths:
            self.status.configure(
                text=f"{len(self.model_paths)} Modell(e) gefunden",
                foreground="#aab9b8",
            )
        else:
            self.status.configure(
                text="Keine OBJ-Modelle in content/models/ gefunden",
                foreground="#aab9b8",
            )

    def _on_model_selected(self, _event=None) -> None:
        selection = self.model_list.curselection()
        if selection:
            self.render_model(self.model_paths[selection[0]])

    @staticmethod
    def _find_model_texture(model_path: Path, obj_source: str) -> Path | None:
        for raw_line in obj_source.splitlines():
            fields = raw_line.partition("#")[0].split()
            if fields and fields[0] == "mtllib" and len(fields) > 1:
                material_path = model_path.parent / " ".join(fields[1:])
                if not material_path.is_file():
                    continue
                try:
                    material_lines = material_path.read_text(encoding="utf-8-sig").splitlines()
                except (OSError, UnicodeError):
                    continue
                for material_line in material_lines:
                    material_fields = material_line.partition("#")[0].split()
                    if material_fields and material_fields[0] == "map_Kd" and len(material_fields) > 1:
                        texture_path = material_path.parent / material_fields[-1]
                        if texture_path.is_file():
                            return texture_path

        image_extensions = {".png", ".jpg", ".jpeg", ".bmp", ".tga", ".tif", ".tiff"}
        matching_stem = sorted(
            (
                path for path in model_path.parent.iterdir()
                if path.is_file()
                and path.suffix.lower() in image_extensions
                and path.stem.casefold() == model_path.stem.casefold()
            ),
            key=lambda path: path.name.casefold(),
        )
        if matching_stem:
            return matching_stem[0]

        images = sorted(
            (path for path in model_path.parent.iterdir() if path.is_file() and path.suffix.lower() in image_extensions),
            key=lambda path: path.name.casefold(),
        )
        return images[0] if len(images) == 1 else None

    def render_model(self, model_path: Path) -> None:
        try:
            obj_source = model_path.read_text(encoding="utf-8-sig")
            vertices, triangles, triangle_uvs = parse_obj_data(obj_source)
            node = self._make_mesh(vertices, triangles, triangle_uvs)
            texture_path = self._find_model_texture(model_path, obj_source)
            texture = (
                self.loader.loadTexture(Filename.fromOsSpecific(str(texture_path)))
                if texture_path is not None
                else None
            )
            if texture is None:
                texture = self.hull_texture
                texture_label = "Paneltextur"
            else:
                texture.setWrapU(Texture.WMRepeat)
                texture.setWrapV(Texture.WMRepeat)
                texture.setMinfilter(Texture.FTLinearMipmapLinear)
                texture.setMagfilter(Texture.FTLinear)
                texture.setAnisotropicDegree(8)
                texture_label = texture_path.name
        except (OSError, UnicodeError, ValueError, RuntimeError) as error:
            self.status.configure(text=str(error), foreground="#ff806e")
            return

        if self.model_node is not None:
            self.model_node.removeNode()

        self.model_node = self.render.attachNewNode(node)
        self.model_node.setColor(0.92, 0.96, 0.9, 1)
        self.model_node.setTexture(texture, 1)
        self.model_node.setTwoSided(True)
        bounds_min = Vec3(
            min(vertex.x for vertex in vertices),
            min(vertex.y for vertex in vertices),
            min(vertex.z for vertex in vertices),
        )
        bounds_max = Vec3(
            max(vertex.x for vertex in vertices),
            max(vertex.y for vertex in vertices),
            max(vertex.z for vertex in vertices),
        )
        center = (bounds_min + bounds_max) * 0.5
        self.model_center = center
        self.model_node.setPos(-center)
        self._clear_mounted_modules()
        self._load_anchors(model_path)

        radius = max((vertex - center).length() for vertex in vertices)
        self.target = Vec3(0, 0, 0)
        self.distance = max(radius * 2.8, 2.0)
        self._place_camera()
        self.status.configure(
            text=f"{model_path.stem}: {len(vertices)} Vertices, {len(triangles)} Dreiecke | {texture_label}",
            foreground="#8edbb7",
        )

    def _clear_mounted_modules(self) -> None:
        for module_node in self.module_nodes.values():
            module_node.removeNode()
        self.module_nodes.clear()

    def _load_anchors(self, model_path: Path) -> None:
        anchors_path = model_path.with_suffix(".anchors.json")
        self.anchors = []
        self.active_anchor = None
        self.anchor_list.delete(0, tk.END)
        self.module_list.delete(0, tk.END)
        self.compatible_modules.clear()
        try:
            if anchors_path.is_file():
                data = json.loads(anchors_path.read_text(encoding="utf-8-sig"))
                self.anchors = data.get("anchors", [])
        except (OSError, UnicodeError, json.JSONDecodeError, AttributeError) as error:
            self.status.configure(
                text=f"Ankerdaten nicht lesbar: {error}", foreground="#ff806e"
            )
            return

        for anchor in self.anchors:
            self.anchor_list.insert(
                tk.END,
                f"{anchor.get('name', 'Unbenannter Slot')}  [{anchor.get('type', '?')} / {anchor.get('class', '?')}]",
            )

    def _compatible_modules_for(self, anchor: dict) -> list[dict]:
        module_paths = sorted(
            (self.models_root / "modules").rglob("*.module.json"),
            key=lambda path: str(path).casefold(),
        )
        compatible = []
        for metadata_path in module_paths:
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
                module_name = metadata["name"]
                model_path = metadata_path.parent / f"{module_name}.obj"
                if not model_path.is_file() or not self._module_fits_anchor(metadata, anchor):
                    continue
                compatible.append({"metadata": metadata, "model_path": model_path})
            except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
                continue
        return compatible

    @staticmethod
    def _module_fits_anchor(module: dict, anchor: dict) -> bool:
        if module.get("type") != anchor.get("type") or module.get("class") != anchor.get("class"):
            return False
        class_size = {"S": 0.5, "M": 0.8, "L": 1.2}.get(module.get("class"))
        expected_mount = {
            "weapon_forward": ("XZ", (0, -1, 0)),
            "weapon_launcher": ("XZ", (0, -1, 0)),
            "engine": ("XZ", (0, 1, 0)),
            "weapon_turret": ("XY", (0, 0, -1)),
        }.get(module.get("type"))
        try:
            if class_size is None or expected_mount is None:
                return False
            mount_face = module["mount_face"]
            if mount_face["plane"] != expected_mount[0]:
                return False
            if any(abs(value - class_size) > 1e-4 for value in mount_face["size"]):
                return False
            if any(
                abs(value - expected) > 1e-4
                for value, expected in zip(mount_face["normal"], expected_mount[1])
            ):
                return False

            clearance = anchor["clearance"]
            envelope = module["envelope"]
            minimum, maximum = envelope["min"], envelope["max"]
            clear_min, clear_max = clearance["min"], clearance["max"]
            if any(value < bound - 1e-4 for value, bound in zip(minimum, clear_min)):
                return False
            if any(value > bound + 1e-4 for value, bound in zip(maximum, clear_max)):
                return False

            module_type = module["type"]
            if module_type in {"weapon_forward", "weapon_launcher"} and minimum[1] < 0:
                return False
            if module_type == "engine" and maximum[1] > 0:
                return False
            if module_type == "weapon_turret" and minimum[2] < 0:
                return False
            if module_type == "weapon_turret" and "sweep" not in anchor:
                half_clearance = min(
                    clear_max[0], -clear_min[0], clear_max[1], -clear_min[1]
                )
                if module.get("swept_radius", 0) > half_clearance + 1e-4:
                    return False
        except (KeyError, TypeError, ValueError):
            return False
        return True

    def _on_anchor_selected(self, _event=None) -> None:
        selection = self.anchor_list.curselection()
        self.module_list.delete(0, tk.END)
        self.compatible_modules.clear()
        if not selection:
            self.active_anchor = None
            return
        self.active_anchor = self.anchors[selection[0]]
        self.compatible_modules = self._compatible_modules_for(self.active_anchor)
        for module in self.compatible_modules:
            metadata = module["metadata"]
            self.module_list.insert(tk.END, f"{metadata['name']}  [{metadata['class']}]")

    def _on_module_selected(self, _event=None) -> None:
        selection = self.module_list.curselection()
        if not selection or self.active_anchor is None:
            return
        module = self.compatible_modules[selection[0]]
        anchor = self.active_anchor
        anchor_name = anchor["name"]
        if anchor_name in self.module_nodes:
            self.module_nodes[anchor_name].removeNode()

        model_path = module["model_path"]
        try:
            obj_source = model_path.read_text(encoding="utf-8-sig")
            vertices, triangles, triangle_uvs = parse_obj_data(obj_source)
            node = self._make_mesh(vertices, triangles, triangle_uvs)
            texture_path = self._find_model_texture(model_path, obj_source)
            texture = (
                self.loader.loadTexture(Filename.fromOsSpecific(str(texture_path)))
                if texture_path is not None
                else self.hull_texture
            )
            if texture is not None and texture_path is not None:
                texture.setWrapU(Texture.WMRepeat)
                texture.setWrapV(Texture.WMRepeat)
                texture.setMinfilter(Texture.FTLinearMipmapLinear)
                texture.setMagfilter(Texture.FTLinear)
                texture.setAnisotropicDegree(8)
        except (OSError, UnicodeError, ValueError, RuntimeError) as error:
            self.status.configure(text=str(error), foreground="#ff806e")
            return

        module_node = self.render.attachNewNode(node)
        module_node.setColor(0.92, 0.96, 0.9, 1)
        module_node.setTexture(texture, 1)
        module_node.setTwoSided(True)
        anchor_position = Vec3(*anchor["position"]) - self.model_center
        anchor_forward = Vec3(*anchor["forward"])
        anchor_up = Vec3(*anchor["up"])
        module_node.setPos(anchor_position)
        module_node.lookAt(anchor_position + anchor_forward, anchor_up)
        self.module_nodes[anchor_name] = module_node

    @staticmethod
    def _create_hull_texture() -> Texture:
        size = 128
        panel_size = 32
        image = PNMImage(size, size, 3)
        palette = (
            (0.34, 0.41, 0.41),
            (0.39, 0.44, 0.42),
            (0.3, 0.37, 0.39),
            (0.36, 0.42, 0.43),
        )

        for y in range(size):
            panel_y, local_y = divmod(y, panel_size)
            for x in range(size):
                panel_x, local_x = divmod(x, panel_size)
                color = palette[(panel_x + panel_y * 2) % len(palette)]
                grain = ((x * 17 + y * 31) % 7 - 3) * 0.004
                pixel = tuple(max(0, min(1, channel + grain)) for channel in color)

                if local_x == 0 or local_y == 0:
                    pixel = (0.12, 0.18, 0.19)
                elif 5 <= local_x <= 6 and 8 <= local_y <= 23:
                    pixel = (0.54, 0.3, 0.13)
                elif (local_x, local_y) in ((3, 3), (28, 3), (3, 28), (28, 28)):
                    pixel = (0.12, 0.19, 0.2)
                elif (local_x, local_y) in ((4, 3), (29, 3), (4, 28), (29, 28)):
                    pixel = (0.68, 0.72, 0.67)

                image.setXel(x, y, *pixel)

        texture = Texture("procedural-hull-panels")
        texture.load(image)
        texture.setWrapU(Texture.WMRepeat)
        texture.setWrapV(Texture.WMRepeat)
        texture.setMinfilter(Texture.FTLinear)
        texture.setMagfilter(Texture.FTLinear)
        return texture

    @staticmethod
    def _make_mesh(
        vertices: Sequence[Vec3],
        triangles: Sequence[tuple[int, int, int]],
        triangle_uvs: Sequence[tuple[tuple[float, float] | None, ...]] | None = None,
    ) -> GeomNode:
        vertex_data = GeomVertexData(
            "obj-vertices", GeomVertexFormat.getV3n3t2(), Geom.UHStatic
        )
        vertex_writer = GeomVertexWriter(vertex_data, "vertex")
        normal_writer = GeomVertexWriter(vertex_data, "normal")
        texcoord_writer = GeomVertexWriter(vertex_data, "texcoord")
        primitive = GeomTriangles(Geom.UHStatic)
        row = 0

        # Area-weighted vertex normals, blended only across faces below the crease angle.
        raw_normals: list[Vec3 | None] = []
        unit_normals: list[Vec3 | None] = []
        adjacent: dict[int, list[int]] = {}
        for face_id, (first, second, third) in enumerate(triangles):
            raw = (vertices[second] - vertices[first]).cross(vertices[third] - vertices[first])
            if raw.lengthSquared() < 1e-12:
                raw_normals.append(None)
                unit_normals.append(None)
                continue
            unit = Vec3(raw)
            unit.normalize()
            raw_normals.append(raw)
            unit_normals.append(unit)
            for vertex_index in (first, second, third):
                adjacent.setdefault(vertex_index, []).append(face_id)
        crease_cos = math.cos(math.radians(50))

        for triangle_index, (first, second, third) in enumerate(triangles):
            points = (vertices[first], vertices[second], vertices[third])
            normal = unit_normals[triangle_index]
            if normal is None:
                continue
            corner_normals = []
            for vertex_index in (first, second, third):
                blended = Vec3(0, 0, 0)
                for other in adjacent[vertex_index]:
                    if unit_normals[other].dot(normal) > crease_cos:
                        blended += raw_normals[other]
                blended.normalize()
                corner_normals.append(blended)
            abs_normal = (abs(normal.x), abs(normal.y), abs(normal.z))
            if abs_normal[2] >= abs_normal[0] and abs_normal[2] >= abs_normal[1]:
                uv_axes = (0, 1)
            elif abs_normal[0] >= abs_normal[1]:
                uv_axes = (1, 2)
            else:
                uv_axes = (0, 2)

            face_uvs = triangle_uvs[triangle_index] if triangle_uvs is not None else None
            for point_index, point in enumerate(points):
                vertex_writer.addData3(point)
                normal_writer.addData3(corner_normals[point_index])
                uv = face_uvs[point_index] if face_uvs is not None else None
                if uv is None:
                    uv = (point[uv_axes[0]] * 0.6, point[uv_axes[1]] * 0.6)
                texcoord_writer.addData2f(*uv)
            primitive.addVertices(row, row + 1, row + 2)
            primitive.closePrimitive()
            row += 3

        if row == 0:
            raise ValueError("The OBJ faces do not form any non-degenerate triangles.")

        geometry = Geom(vertex_data)
        geometry.addPrimitive(primitive)
        node = GeomNode("obj-model")
        node.addGeom(geometry)
        return node

    def _zoom(self, direction: int) -> None:
        self.distance = min(max(self.distance * (1.12**direction), 0.15), 100000)
        self._place_camera()

    def _place_camera(self) -> None:
        horizontal = self.distance * math.cos(self.elevation)
        self.camera.setPos(
            self.target.x + horizontal * math.sin(self.azimuth),
            self.target.y - horizontal * math.cos(self.azimuth),
            self.target.z + self.distance * math.sin(self.elevation),
        )
        self.camera.lookAt(self.target, Vec3(0, 0, 1))

    def _update_camera(self, task):
        if self.mouseWatcherNode.hasMouse():
            mouse = self.mouseWatcherNode.getMouse()
            if self.previous_mouse is not None:
                delta_x = mouse.x - self.previous_mouse.x
                delta_y = mouse.y - self.previous_mouse.y
                if self.mouseWatcherNode.isButtonDown(MouseButton.one()):
                    self.azimuth -= delta_x * 3.5
                    self.elevation = min(max(self.elevation + delta_y * 3.0, -1.48), 1.48)
                    self._place_camera()
                elif (
                    self.mouseWatcherNode.isButtonDown(MouseButton.three())
                    or self.mouseWatcherNode.isButtonDown(MouseButton.two())
                ):
                    camera_quat = self.camera.getQuat(self.render)
                    right = camera_quat.getRight()
                    up = camera_quat.getUp()
                    pan_scale = self.distance * 1.2
                    self.target += right * (-delta_x * pan_scale) + up * (-delta_y * pan_scale)
                    self._place_camera()
            self.previous_mouse = Vec3(mouse.x, mouse.y, 0)
        else:
            self.previous_mouse = None

        if self.camera_keys:
            camera_quat = self.camera.getQuat(self.render)
            right = camera_quat.getRight()
            right.z = 0
            if right.lengthSquared() > 0:
                right.normalize()
            forward = camera_quat.getForward()
            forward.z = 0
            if forward.lengthSquared() > 0:
                forward.normalize()
            movement = Vec3(0, 0, 0)
            movement += forward * (int("w" in self.camera_keys) - int("s" in self.camera_keys))
            movement += right * (int("d" in self.camera_keys) - int("a" in self.camera_keys))
            movement.z += int("e" in self.camera_keys) - int("q" in self.camera_keys)
            if movement.lengthSquared() > 0:
                movement.normalize()
                delta_time = min(ClockObject.getGlobalClock().getDt(), 0.1)
                self.target += movement * max(self.distance, 2.0) * delta_time
                self._place_camera()
        return task.cont


if __name__ == "__main__":
    viewer = ModelViewer()
    viewer.root.mainloop()
