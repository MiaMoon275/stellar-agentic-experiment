"""Tkinter window for authoring reusable field assets."""

from __future__ import annotations

import json
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, messagebox, ttk
from typing import Any

from field_asset_state import (
    delete_field_asset,
    discover_field_assets,
    save_field_asset_atomic,
)

from game.asset_loader import AssetLoadError
from game.field_functions import FIELD_FUNCTION_TYPES


class FieldAssetEditor:
    def __init__(
        self, parent: tk.Misc, project_root: str | Path, on_saved,
        documents_provider=None,
    ) -> None:
        self.parent = parent
        self.project_root = Path(project_root).expanduser().resolve()
        self.on_saved = on_saved
        self.documents_provider = documents_provider or (lambda: ())
        self.window = tk.Toplevel(parent)
        self.window.title("Field Asset Editor")
        self.window.geometry("760x610")
        self.window.minsize(680, 520)
        self.window.transient(parent)
        self.asset_ids: tuple[str, ...] = ()
        self.object_rows: dict[tuple[str, str], list[tuple[tk.StringVar, ...]]] = {}
        self.function_controls: dict[tuple[str, str], Any] = {}
        self.function_frames: dict[str, ttk.LabelFrame] = {}
        self._baseline = None
        self._loaded_id = None
        self._build()
        self.window.protocol("WM_DELETE_WINDOW", self._close)
        self.window.bind("<Escape>", lambda _event: self._close())
        self.refresh()

    def _build(self) -> None:
        self.window.columnconfigure(1, weight=1)
        self.window.rowconfigure(0, weight=1)
        sidebar = ttk.Frame(self.window, padding=8)
        sidebar.grid(row=0, column=0, sticky="ns")
        ttk.Label(sidebar, text="Field assets").pack(anchor="w")
        self.asset_list = tk.Listbox(sidebar, exportselection=False, width=25, height=24)
        self.asset_list.pack(fill="y", expand=True, pady=6)
        self.asset_list.bind("<<ListboxSelect>>", self._select_asset)
        ttk.Button(sidebar, text="New", command=self._new).pack(fill="x", pady=2)
        ttk.Button(sidebar, text="Delete", command=self._delete).pack(fill="x", pady=2)

        body = ttk.Frame(self.window, padding=10)
        body.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(1, weight=1)
        self.id_var = tk.StringVar()
        self.name_var = tk.StringVar()
        self._entry(body, 0, "ID", self.id_var)
        self._entry(body, 1, "Name", self.name_var)
        self.function_vars = {
            identifier: tk.BooleanVar(value=False)
            for identifier in FIELD_FUNCTION_TYPES
        }
        function_row = ttk.Frame(body)
        function_row.grid(row=2, column=0, columnspan=2, sticky="w", pady=6)
        for identifier, function_type in FIELD_FUNCTION_TYPES.items():
            ttk.Checkbutton(
                function_row,
                text=function_type.label,
                variable=self.function_vars[identifier],
                command=self._update_function_sections,
            ).pack(side="left", padx=(0, 12))

        self.object_assets, self.object_asset_errors = self._object_asset_catalog()
        next_row = 3
        for identifier, function_type in FIELD_FUNCTION_TYPES.items():
            frame = ttk.LabelFrame(body, text=function_type.label, padding=8)
            frame.grid(
                row=next_row, column=0, columnspan=2, sticky="ew", pady=5
            )
            next_row += 1
            self.function_frames[identifier] = frame
            for control in function_type.editor_controls:
                control_frame = ttk.Frame(frame)
                control_frame.pack(fill="x")
                self._build_registered_control(identifier, control, control_frame)

        self.error_var = tk.StringVar()
        ttk.Label(
            body, textvariable=self.error_var, foreground="#a32620",
            wraplength=460, justify="left",
        ).grid(row=next_row, column=0, columnspan=2, sticky="ew", pady=5)
        controls = ttk.Frame(body)
        controls.grid(row=next_row + 1, column=0, columnspan=2, sticky="e", pady=5)
        ttk.Button(controls, text="Cancel", command=self._close).pack(side="right", padx=3)
        ttk.Button(controls, text="Save", command=self._save).pack(side="right", padx=3)
        self._update_function_sections()

    def _build_registered_control(self, identifier: str, control: dict, parent) -> None:
        kind, key = control["kind"], control["key"]
        if kind == "weighted_object_choices":
            self.object_rows[(identifier, key)] = []
            header = ttk.Frame(parent)
            header.pack(fill="x")
            for label, width in (("Asset", 28), ("Weight", 8), ("Min scale", 10), ("Max scale", 10)):
                ttk.Label(header, text=label, width=width).pack(side="left")
            rows = ttk.Frame(parent)
            rows.pack(fill="x")
            self.function_controls[(identifier, key)] = rows
            ttk.Button(
                parent, text="Add object choice",
                command=lambda: self._add_object_row(identifier, key),
            ).pack(anchor="w", pady=(5, 0))
        elif kind == "number":
            variable = tk.StringVar(value=str(control.get("default", 0)))
            self._entry(parent, 0, key.replace("_", " ").title(), variable)
            self.function_controls[(identifier, key)] = variable
        elif kind == "color":
            row = ttk.Frame(parent)
            row.pack(fill="x", pady=3)
            ttk.Label(row, text=key.title()).pack(side="left")
            variables = {}
            for channel in control["channels"]:
                variable = tk.StringVar(value="0.5")
                ttk.Entry(row, textvariable=variable, width=8).pack(side="left", padx=3)
                variables[channel] = variable
            ttk.Button(
                row, text="Choose…",
                command=lambda channels=variables: self._choose_color(channels),
            ).pack(side="left", padx=4)
            self.function_controls[(identifier, key)] = variables
        else:
            raise ValueError(f"Unsupported field editor control: {kind}")

    @staticmethod
    def _entry(parent, row: int, label: str, variable: tk.StringVar) -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8), pady=3)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=3)

    def _object_asset_catalog(self) -> tuple[tuple[str, ...], tuple[str, ...]]:
        from editor_state import discover_object_assets

        return discover_object_assets(self.project_root)

    def refresh(self, selected_id: str | None = None) -> None:
        if not self.confirm_navigation():
            return
        self._baseline = None
        self.asset_ids, errors = discover_field_assets(self.project_root)
        self.asset_list.delete(0, tk.END)
        for identifier in self.asset_ids:
            self.asset_list.insert(tk.END, identifier)
        if selected_id in self.asset_ids:
            index = self.asset_ids.index(selected_id)
            self.asset_list.selection_set(index)
            self.asset_list.activate(index)
            self._load_asset(selected_id)
        elif self.asset_ids and self.asset_list.curselection():
            self._load_asset(self.asset_ids[self.asset_list.curselection()[0]])
        else:
            self._reset_new()
        if errors:
            previous = self.error_var.get().strip()
            self.error_var.set("\n".join(filter(None, (previous, *errors))))

    def _select_asset(self, _event=None) -> None:
        selection = self.asset_list.curselection()
        if selection:
            target = self.asset_ids[selection[0]]
            if target == self._loaded_id:
                return
            if self.confirm_navigation():
                self._load_asset(target)
            else:
                self.asset_list.selection_clear(0, tk.END)
                if self._loaded_id in self.asset_ids:
                    self.asset_list.selection_set(self.asset_ids.index(self._loaded_id))

    def _snapshot(self):
        # Capture raw inputs, including invalid numbers and disabled controls.
        def value(control):
            if isinstance(control, dict):
                return tuple((key, value(item)) for key, item in control.items())
            return control.get()
        controls = tuple(
            (key, value(control)) for key, control in self.function_controls.items()
            if key not in self.object_rows
        )
        rows = tuple((key, tuple(tuple(var.get() for var in row) for row in rows))
                     for key, rows in self.object_rows.items())
        return (self.id_var.get(), self.name_var.get(),
                tuple((key, var.get()) for key, var in self.function_vars.items()),
                controls, rows)

    def confirm_navigation(self) -> bool:
        if self._baseline is None or self._snapshot() == self._baseline:
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved field asset", "Save field asset changes before continuing?",
            parent=self.window,
        )
        if choice is None:
            return False
        return self._save() if choice else True

    def _close(self) -> bool:
        if not self.confirm_navigation():
            return False
        self.window.destroy()
        return True

    def _load_asset(self, asset_id: str) -> None:
        path = self.project_root / "assets" / "fields" / asset_id / "field.json"
        try:
            with path.open("r", encoding="utf-8") as source:
                value = json.load(source)
            self.id_var.set(value["id"])
            self.name_var.set(value["name"])
            functions = value["functions"]
            for identifier, variable in self.function_vars.items():
                variable.set(identifier in functions)
            for function_id, function_type in FIELD_FUNCTION_TYPES.items():
                function_value = functions.get(function_id, {})
                for control in function_type.editor_controls:
                    key = control["key"]
                    registered = self.function_controls[(function_id, key)]
                    if control["kind"] == "weighted_object_choices":
                        self._clear_object_rows(function_id, key)
                        for choice in function_value.get(key, ()):
                            self._add_object_row(function_id, key, (
                                str(choice["asset_id"]), str(choice["weight"]),
                                str(choice["minimum_scale"]), str(choice["maximum_scale"]),
                            ))
                    elif control["kind"] == "number":
                        registered.set(str(function_value.get(key, control.get("default", 0))))
                    elif control["kind"] == "color":
                        color = function_value.get(key, {})
                        for channel, variable in registered.items():
                            variable.set(str(color.get(channel, 0.5)))
            self.error_var.set("")
            self._update_function_sections()
            self._loaded_id = asset_id
            self._baseline = self._snapshot()
            self.asset_list.selection_clear(0, tk.END)
            if asset_id in self.asset_ids:
                self.asset_list.selection_set(self.asset_ids.index(asset_id))
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.error_var.set(f"Could not load '{asset_id}': {error}")

    def _new(self) -> None:
        if not self.confirm_navigation():
            return
        self._reset_new()

    def _reset_new(self) -> None:
        self.asset_list.selection_clear(0, tk.END)
        used = set(self.asset_ids)
        base, suffix = "new_field", 2
        identifier = base
        while identifier in used:
            identifier = f"{base}_{suffix}"
            suffix += 1
        self.id_var.set(identifier)
        self.name_var.set("New Field")
        for index, (key, variable) in enumerate(self.function_vars.items()):
            variable.set(index == 0)
        for identifier, function_type in FIELD_FUNCTION_TYPES.items():
            for control in function_type.editor_controls:
                registered = self.function_controls[(identifier, control["key"])]
                if control["kind"] == "weighted_object_choices":
                    self._clear_object_rows(identifier, control["key"])
                    self._add_object_row(identifier, control["key"])
                elif control["kind"] == "number":
                    registered.set(str(control.get("default", 0)))
                elif control["kind"] == "color":
                    for variable in registered.values():
                        variable.set("0.5")
        self.error_var.set("")
        self._update_function_sections()
        self._loaded_id = None
        self._baseline = self._snapshot()

    def _clear_object_rows(self, identifier: str, key: str) -> None:
        rows = self.function_controls[(identifier, key)]
        for child in rows.winfo_children():
            child.destroy()
        self.object_rows[(identifier, key)].clear()

    def _add_object_row(
        self, identifier: str, key: str, values: tuple[str, ...] | None = None
    ) -> None:
        if not self.object_assets:
            self.error_var.set("No valid object assets are available.")
            if self.object_asset_errors:
                self.error_var.set(self.error_var.get() + "\n" + "\n".join(self.object_asset_errors))
            return
        defaults = values or (self.object_assets[0], "1", "1", "1")
        row = ttk.Frame(self.function_controls[(identifier, key)])
        row.pack(fill="x", pady=2)
        asset = tk.StringVar(value=defaults[0])
        ttk.Combobox(row, textvariable=asset, values=self.object_assets, state="readonly", width=25).pack(side="left")
        variables = [asset]
        for value, width in zip(defaults[1:], (6, 8, 8)):
            variable = tk.StringVar(value=value)
            ttk.Entry(row, textvariable=variable, width=width).pack(side="left", padx=2)
            variables.append(variable)
        ttk.Button(
            row, text="Remove",
            command=lambda current=row, vars_=tuple(variables), owner=identifier, field=key: self._remove_object_row(owner, field, current, vars_)
        ).pack(side="left", padx=3)
        self.object_rows[(identifier, key)].append(tuple(variables))

    def _remove_object_row(
        self, identifier: str, key: str, row: ttk.Frame,
        variables: tuple[tk.StringVar, ...],
    ) -> None:
        row.destroy()
        self.object_rows[(identifier, key)] = [
            item for item in self.object_rows[(identifier, key)] if item != variables
        ]

    def _update_function_sections(self) -> None:
        for identifier, frame in self.function_frames.items():
            if self.function_vars[identifier].get():
                frame.grid()
            else:
                frame.grid_remove()

    def _choose_color(self, channels: dict[str, tk.StringVar]) -> None:
        try:
            rgb = tuple(float(variable.get()) for variable in channels.values())
        except ValueError:
            rgb = (0.5, 0.5, 0.5)
        initial = "#" + "".join(f"{round(max(0.0, min(1.0, value)) * 255):02x}" for value in rgb)
        _rgb, hex_value = colorchooser.askcolor(color=initial, parent=self.window)
        if hex_value is not None:
            for variable, value in zip(channels.values(), _hex_to_rgb(hex_value)):
                variable.set(f"{value:.6f}")

    def _functions(self) -> dict:
        functions = {}
        for identifier, function_type in FIELD_FUNCTION_TYPES.items():
            if not self.function_vars[identifier].get():
                continue
            payload = {}
            for control in function_type.editor_controls:
                key, kind = control["key"], control["kind"]
                registered = self.function_controls[(identifier, key)]
                if kind == "weighted_object_choices":
                    payload[key] = [
                        {
                            "asset_id": asset.get(),
                            "weight": int(weight.get()),
                            "minimum_scale": float(minimum.get()),
                            "maximum_scale": float(maximum.get()),
                        }
                        for asset, weight, minimum, maximum in self.object_rows[(identifier, key)]
                    ]
                elif kind == "number":
                    payload[key] = float(registered.get())
                elif kind == "color":
                    payload[key] = {
                        channel: float(variable.get())
                        for channel, variable in registered.items()
                    }
            functions[identifier] = payload
        return functions

    def _save(self) -> bool:
        previous_id = self._loaded_id
        try:
            save_field_asset_atomic(
                self.project_root, self.id_var.get(), self.name_var.get(),
                self._functions(), previous_id=previous_id,
                additional_documents=self.documents_provider(),
            )
        except (AssetLoadError, OSError, ValueError, TypeError) as error:
            self.error_var.set(str(error))
            return False
        self._baseline = self._snapshot()
        self.on_saved()
        self.refresh(self.id_var.get())
        return True

    def _delete(self) -> None:
        if not self.confirm_navigation():
            return
        selected = self.asset_list.curselection()
        if not selected:
            return
        asset_id = self.asset_ids[selected[0]]
        if not messagebox.askyesno(
            "Delete field asset", f"Delete field asset '{asset_id}'?",
            parent=self.window,
        ):
            return
        try:
            delete_field_asset(
                self.project_root, asset_id,
                additional_documents=self.documents_provider(),
            )
        except (OSError, ValueError) as error:
            self.error_var.set(str(error))
            return
        self.on_saved()
        self._baseline = None
        self.refresh()


def _hex_to_rgb(value: str) -> tuple[float, float, float]:
    return tuple(int(value[index:index + 2], 16) / 255 for index in (1, 3, 5))
