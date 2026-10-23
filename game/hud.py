"""Compact, read-only player and target status HUD."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

from direct.gui.DirectGui import DirectCheckButton, DirectFrame, DirectLabel
from panda3d.core import (
    Filename,
    Geom,
    GeomNode,
    GeomTriangles,
    GeomVertexData,
    GeomVertexFormat,
    GeomVertexWriter,
    NodePath,
    Texture,
    TextNode,
    TransparencyAttrib,
)

from game.damage import DamageableState
from game.obj_pipeline import load_texture_cached
from game.target_system import TargetObject


# HUD tuning values
HUD_MAX_NAME_LENGTH = 26
HUD_PANEL_WIDTH = 0.94
HUD_TARGET_PANEL_WIDTH = 1.12
HUD_TARGET_PANEL_HEIGHT = 0.31
HUD_WEAPON_PANEL_WIDTH = 0.96
HUD_WEAPON_PANEL_INITIAL_HEIGHT = 0.19
HUD_WEAPON_PANEL_HEADER_HEIGHT = 0.12
HUD_WEAPON_ROW_HEIGHT = 0.052
HUD_WEAPON_ROW_SPACING = 0.07
HUD_WEAPON_ROW_TEXT_SCALE = 0.022
HUD_PLAYER_PANEL_WIDTH = 0.54
HUD_PLAYER_ROW_COUNT = 3
HUD_PANEL_HEIGHT = 0.10
HUD_SPEED_PANEL_WIDTH = 0.24
HUD_TARGET_BAR_WIDTH = 0.41
HUD_TARGET_VALUE_MIN_WIDTH = 0.03
HUD_BAR_HEIGHT = 0.02
HUD_BAR_CAP_WIDTH = 0.024
HUD_TARGET_SEGMENT_OVERLAP_PIXELS = 2.0
HUD_PANEL_SOURCE_SIZE = 64
HUD_PANEL_BORDER_PIXELS = 16
HUD_PANEL_BORDER_UNITS = 0.04
HUD_TILE_WIDTH_PIXELS = 12
HUD_TILE_HEIGHT_PIXELS = 8
HUD_TILE_GAP_PIXELS = 2
HUD_PLAYER_INSET_PIXELS = 2
HUD_PLAYER_ROW_GAP_PIXELS = 2
HUD_MIN_TEXT_SCALE = 0.032
HUD_MIN_SUPPORTED_ASPECT = 0.55
HUD_LAYOUT_EDGE_MARGIN = 0.045
HUD_PLAYER_WIDTH_ASPECT_DIVISOR = 3.0

HUD_TARGET_PANEL_TITLE = "TARGET STATUS"
HUD_TARGET_NAME_INITIAL = "No target"
HUD_TARGET_SHIELD_LABEL = "SHIELD"
HUD_TARGET_HULL_LABEL = "HULL"
HUD_SPEED_INITIAL_TEXT = "0"
HUD_SPEED_FIT_TEXT = "888888"
HUD_UNAVAILABLE_STATUS_TEXT = "--"
HUD_STATUS_VALUE_FORMAT = "{:.1f} / {:.1f}"
HUD_PLAYER_ENERGY_COLOR = "Yellow"
HUD_PLAYER_SHIELD_COLOR = "Blue"
HUD_PLAYER_HULL_COLOR = "Red"
HUD_TARGET_SHIELD_COLOR = "Blue"
HUD_TARGET_HULL_COLOR = "Red"

HUD_PLAYER_PANEL_ACCENT = (0.16, 0.73, 0.83, 1)
HUD_TARGET_PANEL_ACCENT = (0.95, 0.30, 0.36, 1)
HUD_TEXT_COLOR = (0.84, 0.94, 0.96, 1)
HUD_STATUS_TRACK_COLOR = (0.22, 0.25, 0.29, 1)

HUD_PANEL_TITLE_POSITION = (0.035, 0, -0.048)
HUD_PANEL_TITLE_TEXT_SCALE = 0.027
HUD_PANEL_TITLE_WIDTH_INSET = 0.07
HUD_PANEL_ACCENT_RULE_POSITION = (0.035, 0, -0.077)
HUD_PANEL_ACCENT_RULE_WIDTH = 0.17
HUD_PANEL_ACCENT_RULE_HEIGHT = 0.004
HUD_TARGET_NAME_POSITION = (0.035, 0, -0.105)
HUD_TARGET_NAME_TEXT_SCALE = 0.024
HUD_TARGET_NAME_WIDTH_INSET = 0.07
HUD_TARGET_ROW_LABEL_X = 0.035
HUD_TARGET_ROW_LABEL_Z_OFFSET = 0.002
HUD_TARGET_ROW_LABEL_TEXT_SCALE = 0.016
HUD_TARGET_ROW_LABEL_MAX_WIDTH = 0.17
HUD_PLAYER_ENERGY_ROW_Z = -0.025
HUD_PLAYER_SHIELD_ROW_Z = -0.025
HUD_PLAYER_HULL_ROW_Z = -0.055
HUD_TARGET_SHIELD_ROW_Z = -0.16
HUD_TARGET_HULL_ROW_Z = -0.245
HUD_PLAYER_BAR_WIDTH_INSET = 0.08
HUD_TARGET_BAR_X = 0.22
HUD_TARGET_BAR_Z_OFFSET = 0.012
HUD_TARGET_VALUE_X = 0.66
HUD_TARGET_VALUE_Z_OFFSET = 0.004
HUD_TARGET_VALUE_RIGHT_INSET = 0.69
HUD_SPEED_TEXT_POSITION = (0.025, 0, -0.025)
HUD_SPEED_TEXT_SCALE = 0.045
HUD_SPEED_TEXT_MAX_WIDTH = 0.19
HUD_WEAPON_ROW_X = 0.055
HUD_WEAPON_ROW_TOP = 0.13
HUD_WEAPON_LAYOUT_GAP = 0.035


class StatusHud:
    """Present player and selected-target damage state with DirectGUI."""

    MAX_NAME_LENGTH = HUD_MAX_NAME_LENGTH
    PANEL_WIDTH = HUD_PANEL_WIDTH
    TARGET_PANEL_WIDTH = HUD_TARGET_PANEL_WIDTH
    TARGET_PANEL_HEIGHT = HUD_TARGET_PANEL_HEIGHT
    PLAYER_PANEL_WIDTH = HUD_PLAYER_PANEL_WIDTH
    PANEL_HEIGHT = HUD_PANEL_HEIGHT
    BAR_WIDTH = HUD_TARGET_BAR_WIDTH
    BAR_HEIGHT = HUD_BAR_HEIGHT
    BAR_CAP_WIDTH = HUD_BAR_CAP_WIDTH
    PANEL_SOURCE_SIZE = HUD_PANEL_SOURCE_SIZE
    PANEL_BORDER_PX = HUD_PANEL_BORDER_PIXELS
    PANEL_BORDER_UNITS = HUD_PANEL_BORDER_UNITS
    TILE_WIDTH_PX = HUD_TILE_WIDTH_PIXELS
    TILE_HEIGHT_PX = HUD_TILE_HEIGHT_PIXELS
    TILE_GAP_PX = HUD_TILE_GAP_PIXELS
    PLAYER_INSET_PX = HUD_PLAYER_INSET_PIXELS
    PLAYER_ROW_GAP_PX = HUD_PLAYER_ROW_GAP_PIXELS
    MIN_TEXT_SCALE = HUD_MIN_TEXT_SCALE

    def __init__(
        self,
        parent: NodePath,
        loader,
        project_root: Path,
        ui_scale: float = 1.0,
        text_scale: float = 1.0,
        viewport_height: int = 800,
        panel_opacity: float = 0.8,
    ) -> None:
        self.ui_scale = ui_scale
        self.text_scale = text_scale
        self._viewport_height = max(1, viewport_height)
        self.panel_opacity = min(1.0, max(0.0, float(panel_opacity)))
        self._layout_scale = ui_scale
        self._layout_aspect = 1.6
        self._segment_overlap = (
            HUD_TARGET_SEGMENT_OVERLAP_PIXELS
            / (self._viewport_height * self._layout_scale)
        )
        texture_root = project_root / "content" / "textures" / "ui"
        extra_root = texture_root / "png" / "Extra" / "Default"
        self._panel_texture_path = extra_root / "panel_square.png"
        self._panel_texture = self._load_texture(loader, self._panel_texture_path)
        self._panel_texture.setWrapU(Texture.WMClamp)
        self._panel_texture.setWrapV(Texture.WMClamp)
        self._panel_texture.setMinfilter(Texture.FTLinear)
        self._panel_texture.setMagfilter(Texture.FTLinear)
        self._font_path = texture_root / "font" / "Kenney Future.ttf"
        if not self._font_path.is_file():
            raise FileNotFoundError(f"HUD-Schrift fehlt: {self._font_path}")
        font_path = Filename.fromOsSpecific(str(self._font_path)).getFullpath()
        self._font = loader.loadFont(font_path)
        if self._font is None:
            raise RuntimeError(f"HUD-Schrift konnte nicht geladen werden: {self._font_path}")
        self._bar_texture_paths = {
            color: texture_root / "png" / color / "Default" / "bar_square_small_square.png"
            for color in ("Red", "Blue", "Yellow")
        }
        self._bar_textures = {
            color: self._load_texture(loader, path)
            for color, path in self._bar_texture_paths.items()
        }
        self._target_bar_textures = {
            color: tuple(
                self._load_texture(
                    loader,
                    texture_root / "png" / color / "Default" / f"bar_round_gloss_large_{piece}.png",
                )
                for piece in ("l", "m", "r")
            )
            for color in ("Red", "Blue")
        }
        for texture in self._bar_textures.values():
            texture.setWrapU(Texture.WMClamp)
            texture.setWrapV(Texture.WMClamp)
            texture.setMinfilter(Texture.FTLinear)
            texture.setMagfilter(Texture.FTLinear)
        self._widgets: list[object] = []
        self._text_labels: list[tuple[DirectLabel, float, float]] = []
        self._panel_slice_regions: list[tuple[tuple[float, ...], ...]] = []
        self._panel_slice_regions_by_name: dict[str, tuple[tuple[float, ...], ...]] = {}
        self._panel_slice_geometry: list[GeomNode] = []
        self._panel_image_nodes: dict[str, NodePath] = {}
        self._panel_accents: dict[str, tuple[float, ...]] = {}
        self._root = parent.attachNewNode("status-hud")
        self._root.setTransparency(TransparencyAttrib.M_alpha)
        self._player_panel = self._create_panel(
            "player-status", "", HUD_PLAYER_PANEL_ACCENT,
            self.PLAYER_PANEL_WIDTH, self.PANEL_HEIGHT,
        )
        self._speed_panel = self._create_panel(
            "player-speed", "", HUD_PLAYER_PANEL_ACCENT, HUD_SPEED_PANEL_WIDTH, self.PANEL_HEIGHT
        )
        self._target_panel = self._create_panel(
            "target-status", HUD_TARGET_PANEL_TITLE, HUD_TARGET_PANEL_ACCENT,
            self.TARGET_PANEL_WIDTH, self.TARGET_PANEL_HEIGHT,
        )
        self._weapon_panel = self._create_panel(
            "weapon-status", "WEAPONS", HUD_PLAYER_PANEL_ACCENT,
            HUD_WEAPON_PANEL_WIDTH, HUD_WEAPON_PANEL_INITIAL_HEIGHT,
        )
        self._weapon_panel.hide()
        self._weapon_entries: tuple[tuple[str, str, bool], ...] = ()
        self._weapon_controls: dict[str, DirectCheckButton] = {}
        self._weapon_toggle_handler: Callable[[str, bool], None] | None = None
        self._target_name = self._create_label(
            self._target_panel, HUD_TARGET_NAME_INITIAL, HUD_TARGET_NAME_POSITION,
            HUD_TARGET_NAME_TEXT_SCALE, self.TARGET_PANEL_WIDTH - HUD_TARGET_NAME_WIDTH_INSET,
        )
        self._player_energy = self._create_status_row(
            self._player_panel, "", HUD_PLAYER_ENERGY_ROW_Z,
            HUD_PLAYER_ENERGY_COLOR, player=True
        )
        self._player_energy["unavailable"] = True
        self._player_shield = self._create_status_row(
            self._player_panel, "", HUD_PLAYER_SHIELD_ROW_Z,
            HUD_PLAYER_SHIELD_COLOR, player=True
        )
        self._player_hull = self._create_status_row(
            self._player_panel, "", HUD_PLAYER_HULL_ROW_Z,
            HUD_PLAYER_HULL_COLOR, player=True
        )
        self._target_shield = self._create_status_row(
            self._target_panel, HUD_TARGET_SHIELD_LABEL,
            HUD_TARGET_SHIELD_ROW_Z, HUD_TARGET_SHIELD_COLOR
        )
        self._target_hull = self._create_status_row(
            self._target_panel, HUD_TARGET_HULL_LABEL,
            HUD_TARGET_HULL_ROW_Z, HUD_TARGET_HULL_COLOR
        )
        self._player_speed = self._create_label(
            self._speed_panel, HUD_SPEED_INITIAL_TEXT, HUD_SPEED_TEXT_POSITION,
            HUD_SPEED_TEXT_SCALE, HUD_SPEED_TEXT_MAX_WIDTH,
        )
        self._target_panel.hide()
        self.layout(1.6)

    @staticmethod
    def _load_texture(loader, path: Path):
        if not path.is_file():
            raise FileNotFoundError(f"HUD-Textur fehlt: {path}")
        texture = load_texture_cached(loader, path)
        if texture is None:
            raise RuntimeError(f"HUD-Textur konnte nicht geladen werden: {path}")
        return texture

    @classmethod
    def nine_slice_grid(
        cls, width: float, height: float, border_units: float | None = None
    ) -> tuple[tuple[float, ...], ...]:
        """Return 9 destination/UV regions using 16-pixel cuts on a 64px source."""
        border = cls.PANEL_BORDER_UNITS if border_units is None else border_units
        border_x = min(border, width / 2)
        border_z = min(border, height / 2)
        destination_x = (0.0, border_x, width - border_x, width)
        destination_z = (0.0, -border_z, -height + border_z, -height)
        source_cut = cls.PANEL_BORDER_PX / cls.PANEL_SOURCE_SIZE
        source_uv = (0.0, source_cut, 1.0 - source_cut, 1.0)
        source_v_top_to_bottom = (1.0, 1.0 - source_cut, source_cut, 0.0)
        regions = []
        for row in range(3):
            for column in range(3):
                regions.append((
                    destination_x[column],
                    destination_x[column + 1],
                    destination_z[row],
                    destination_z[row + 1],
                    source_uv[column],
                    source_uv[column + 1],
                    source_v_top_to_bottom[row],
                    source_v_top_to_bottom[row + 1],
                ))
        return tuple(regions)

    def _create_panel(
        self, name: str, title_text: str, accent: tuple[float, ...],
        width: float | None = None, height: float | None = None,
    ) -> DirectFrame:
        panel_width = width or self.PANEL_WIDTH
        panel_height = height or self.PANEL_HEIGHT
        panel = DirectFrame(
            parent=self._root,
            frameColor=(0, 0, 0, 0),
            frameSize=(0, panel_width, -panel_height, 0),
            relief=0,
        )
        panel.setName(name)
        self._widgets.append(panel)
        self._panel_accents[panel.getName()] = accent
        self._set_panel_image(panel, accent, panel_width, panel_height)
        if title_text:
            title = self._create_label(
                panel, title_text, HUD_PANEL_TITLE_POSITION, HUD_PANEL_TITLE_TEXT_SCALE,
                panel_width - HUD_PANEL_TITLE_WIDTH_INSET,
            )
            title["text_fg"] = accent
            accent_rule = DirectFrame(
                parent=panel,
                frameColor=accent,
                frameSize=(0, HUD_PANEL_ACCENT_RULE_WIDTH, -HUD_PANEL_ACCENT_RULE_HEIGHT, 0),
                pos=HUD_PANEL_ACCENT_RULE_POSITION,
                relief=0,
            )
            self._widgets.append(accent_rule)
        return panel

    def _set_panel_image(
        self, panel: DirectFrame, accent: tuple[float, ...], width: float, height: float
    ) -> None:
        border_units = None
        if panel.getName() in {"player-status", "player-speed"}:
            border_units = 4.0 / (self._viewport_height * max(panel.getSz(), 0.001))
        regions = self.nine_slice_grid(width, height, border_units)
        self._panel_slice_regions_by_name[panel.getName()] = regions
        self._panel_slice_regions = list(self._panel_slice_regions_by_name.values())
        geometry = GeomNode(f"{panel.getName()}-nine-slice")
        for region in regions:
            x0, x1, z_top, z_bottom, u0, u1, v_top, v_bottom = region
            vertex_data = GeomVertexData(
                "panel-slice", GeomVertexFormat.getV3t2(), Geom.UHStatic
            )
            vertex_data.setNumRows(4)
            vertex_writer = GeomVertexWriter(vertex_data, "vertex")
            texcoord_writer = GeomVertexWriter(vertex_data, "texcoord")
            for x, z, u, v in (
                (x0, z_top, u0, v_top),
                (x1, z_top, u1, v_top),
                (x0, z_bottom, u0, v_bottom),
                (x1, z_bottom, u1, v_bottom),
            ):
                vertex_writer.addData3(x, 0, z)
                texcoord_writer.addData2(u, v)
            triangles = GeomTriangles(Geom.UHStatic)
            triangles.addVertices(0, 1, 2)
            triangles.addVertices(1, 3, 2)
            triangles.closePrimitive()
            geom = Geom(vertex_data)
            geom.addPrimitive(triangles)
            geometry.addGeom(geom)
        panel_node = panel.attachNewNode(geometry)
        panel_node.setTexture(self._panel_texture, 1)
        panel_node.setColor(0.92, 0.98, 1.0, self.panel_opacity)
        panel_node.setTransparency(TransparencyAttrib.M_alpha)
        panel_node.setTwoSided(True)
        panel_node.setBin("fixed", 0)
        self._panel_slice_geometry.append(geometry)
        self._panel_image_nodes[panel.getName()] = panel_node

    def _resize_panel(self, panel: DirectFrame, width: float, height: float) -> None:
        panel["frameSize"] = (0, width, -height, 0)
        old_node = self._panel_image_nodes.pop(panel.getName(), None)
        if old_node is not None and not old_node.isEmpty():
            old_node.removeNode()
        self._panel_slice_geometry = [
            geometry for geometry in self._panel_slice_geometry
            if geometry.getName() != f"{panel.getName()}-nine-slice"
        ]
        self._set_panel_image(panel, self._panel_accents[panel.getName()], width, height)

    def _create_label(
        self,
        parent: NodePath,
        text: str,
        pos: tuple[float, float, float],
        scale: float,
        max_width: float,
    ) -> DirectLabel:
        label = DirectLabel(
            parent=parent,
            text=text,
            text_font=self._font,
            text_align=TextNode.ALeft,
            text_scale=2 * scale / self.ui_scale,
            text_fg=HUD_TEXT_COLOR,
            frameColor=(0, 0, 0, 0),
            pos=pos,
            textMayChange=True,
        )
        self._widgets.append(label)
        self._text_labels.append((label, scale, max_width))
        return label

    def _create_status_row(
        self, panel: DirectFrame, title: str, z: float, color: str, player: bool = False
    ) -> dict[str, object]:
        if title:
            self._create_label(
                panel, title,
                (HUD_TARGET_ROW_LABEL_X, 0, z + HUD_TARGET_ROW_LABEL_Z_OFFSET),
                HUD_TARGET_ROW_LABEL_TEXT_SCALE, HUD_TARGET_ROW_LABEL_MAX_WIDTH,
            )
        bar_width = (
            self.PLAYER_PANEL_WIDTH - HUD_PLAYER_BAR_WIDTH_INSET
            if player
            else self.BAR_WIDTH
        )
        track = DirectFrame(
            parent=panel,
            frameColor=HUD_STATUS_TRACK_COLOR,
            frameSize=(0, bar_width, -self.BAR_HEIGHT, 0),
            pos=(0 if player else HUD_TARGET_BAR_X, 0, 0 if player else z + HUD_TARGET_BAR_Z_OFFSET),
            relief=0,
        )
        fill = DirectFrame(
            parent=track,
            frameColor=(0, 0, 0, 0),
            frameSize=(0, bar_width, -self.BAR_HEIGHT, 0),
            relief=0,
        )
        if player:
            segments = ()
        else:
            segments = tuple(
            DirectFrame(
                parent=fill,
                image=texture,
                image_scale=(self.BAR_CAP_WIDTH / 2, 1, self.BAR_HEIGHT / 2),
                image_pos=(self.BAR_CAP_WIDTH / 2, 0, -self.BAR_HEIGHT / 2),
                frameColor=(0, 0, 0, 0),
            )
                for texture in self._target_bar_textures[color]
            )
        panel_width = float(panel["frameSize"][1])
        value = None if player else self._create_label(
            panel, HUD_UNAVAILABLE_STATUS_TEXT,
            (HUD_TARGET_VALUE_X, 0, z + HUD_TARGET_VALUE_Z_OFFSET),
            HUD_TARGET_ROW_LABEL_TEXT_SCALE,
            max(HUD_TARGET_VALUE_MIN_WIDTH, panel_width - HUD_TARGET_VALUE_RIGHT_INSET),
        )
        self._widgets.extend((track, fill, *segments))
        return {
            "track": track,
            "fill": fill,
            "segments": segments,
            "tiles": [],
            "value": value,
            "color": color,
            "player": player,
        }

    @classmethod
    def _layout_bar_segments(
        cls, row: dict[str, object], fill_width: float, overlap: float = 0.0
    ) -> None:
        segments = row["segments"]
        assert isinstance(segments, tuple)
        fill = row["fill"]
        assert isinstance(fill, DirectFrame)
        fill["frameSize"] = (0, fill_width, -cls.BAR_HEIGHT, 0)
        if fill_width <= 0:
            for segment in segments:
                segment.hide()
            return
        left_width = min(cls.BAR_CAP_WIDTH, fill_width / 2)
        right_width = left_width
        middle_width = max(0.0, fill_width - left_width - right_width)
        widths = (
            left_width + overlap / 2,
            middle_width + overlap,
            right_width + overlap / 2,
        )
        positions = (
            0.0,
            left_width - overlap / 2,
            left_width + middle_width - overlap / 2,
        )
        for segment, width, x in zip(segments, widths, positions):
            if width <= 0 or (segment is segments[1] and middle_width <= 0):
                segment.hide()
                continue
            segment.show()
            segment["image_scale"] = (width / 2, 1, cls.BAR_HEIGHT / 2)
            segment["image_pos"] = (x + width / 2, 0, -cls.BAR_HEIGHT / 2)

    def _layout_player_tiles(self, row: dict[str, object], ratio: float | None) -> None:
        panel_scale = max(self._player_panel.getSx(), 0.001)
        unit_per_px = 2.0 / (self._viewport_height * panel_scale)
        tile_height = self.TILE_HEIGHT_PX * unit_per_px
        gap_px = self.TILE_GAP_PX
        inset_px = self.PLAYER_INSET_PX
        panel_width = float(self._player_panel["frameSize"][1])
        available_width_px = panel_width / unit_per_px - 2 * inset_px
        count = max(
            1,
            int((available_width_px + gap_px) // (self.TILE_WIDTH_PX + gap_px)),
        )
        tile_width_px = min(
            self.TILE_WIDTH_PX + gap_px,
            (available_width_px - (count - 1) * gap_px) / count,
        )
        gap = gap_px * unit_per_px
        inset = inset_px * unit_per_px
        available_width = available_width_px * unit_per_px
        tile_width = tile_width_px * unit_per_px
        unavailable = bool(row.get("unavailable", False))
        visible_count = (
            count
            if unavailable
            else int(round(min(1.0, max(0.0, ratio)) * count))
            if ratio is not None
            else 0
        )
        tiles = row["tiles"]
        assert isinstance(tiles, list)
        while len(tiles) < count:
            tile = DirectFrame(
                parent=row["track"],
                image=self._bar_textures[row["color"]],
                image_scale=(tile_width / 2, 1, tile_height / 2),
                image_pos=(tile_width / 2, 0, -tile_height / 2),
                frameColor=(0, 0, 0, 0),
                relief=0,
            )
            tiles.append(tile)
            self._widgets.append(tile)
        row_index = {
            HUD_PLAYER_ENERGY_COLOR: 0,
            HUD_PLAYER_SHIELD_COLOR: 1,
            HUD_PLAYER_HULL_COLOR: 2,
        }[row["color"]]
        row_gap = self.PLAYER_ROW_GAP_PX * unit_per_px
        rows_height_px = (
            HUD_PLAYER_ROW_COUNT * self.TILE_HEIGHT_PX
            + (HUD_PLAYER_ROW_COUNT - 1) * self.PLAYER_ROW_GAP_PX
        )
        panel_height_px = (
            -float(self._player_panel["frameSize"][2]) / unit_per_px
        )
        extra_inset_px = max(0.0, (panel_height_px - rows_height_px - 2 * inset_px) / 2)
        top_inset = (inset_px + extra_inset_px) * unit_per_px
        row_top = -top_inset - row_index * (tile_height + row_gap)
        row["track"]["frameSize"] = (0, available_width, -tile_height, 0)
        row["track"].setPos(inset, 0, row_top)
        row["count"] = count
        row["visible_count"] = visible_count
        row["ratio"] = ratio
        for index, tile in enumerate(tiles):
            tile["image_scale"] = (tile_width / 2, 1, tile_height / 2)
            tile["image_pos"] = (tile_width / 2, 0, -tile_height / 2)
            tile.setColor(1, 1, 1, 0.45 if unavailable else 1.0)
            if index < count:
                tile_x = (
                    available_width - tile_width
                    if index == count - 1
                    else index * (tile_width + gap)
                )
            else:
                tile_x = available_width + gap + (index - count) * (tile_width + gap)
            tile.setPos(tile_x, 0, 0)
            if index >= count or (not unavailable and index >= visible_count):
                tile.hide()
                continue
            tile.show()

    def _player_panel_height(self, player_scale: float) -> float:
        rows_height_px = HUD_PLAYER_ROW_COUNT * self.TILE_HEIGHT_PX
        rows_height_px += (HUD_PLAYER_ROW_COUNT - 1) * self.PLAYER_ROW_GAP_PX
        rows_height_px += 2 * self.PLAYER_INSET_PX
        glyph_bounds = self._speed_glyph_bounds()
        glyph_height = (
            glyph_bounds[1] - glyph_bounds[0]
            if glyph_bounds is not None
            else 0.0
        )
        glyph_height_px = glyph_height * player_scale * self._viewport_height / 2
        required_height_px = max(
            rows_height_px,
            glyph_height_px + 2 * self.PLAYER_INSET_PX,
        )
        return required_height_px * 2 / (self._viewport_height * player_scale)

    def _fit_speed_content(self, player_scale: float) -> None:
        required_height = self._player_panel_height(player_scale)
        current_height = -float(self._player_panel["frameSize"][2])
        speed_height = -float(self._speed_panel["frameSize"][2])
        if (
            abs(required_height - current_height) > 1e-9
            or abs(required_height - speed_height) > 1e-9
        ):
            self._resize_panel(self._player_panel, self.PLAYER_PANEL_WIDTH, required_height)
            self._resize_panel(self._speed_panel, HUD_SPEED_PANEL_WIDTH, required_height)

        glyph_bounds = self._speed_glyph_bounds()
        if glyph_bounds is not None:
            label_z = self._player_speed.getZ(self._speed_panel)
            glyph_center_from_label = (glyph_bounds[0] + glyph_bounds[1]) / 2.0 - label_z
            panel_height = -float(self._speed_panel["frameSize"][2])
            self._player_speed.setZ(
                self._speed_panel, -panel_height / 2 - glyph_center_from_label
            )

    def _speed_glyph_bounds(self):
        text = self._player_speed.component("text0")
        bounds = text.getTightBounds()
        if bounds is None:
            return None
        text_position = self._player_speed["text_pos"]
        text_scale = self._player_speed["text_scale"]
        label_position = self._player_speed.getPos(self._speed_panel)
        label_scale = self._player_speed.getScale(self._speed_panel)
        return (
            label_position.z
            + text_position[1]
            + bounds[0].z * text_scale[1] * label_scale.z,
            label_position.z
            + text_position[1]
            + bounds[1].z * text_scale[1] * label_scale.z,
        )

    def layout(self, aspect_ratio: float, viewport_height: int | None = None) -> None:
        """Fit measured glyphs to panel interiors, limiting text scale only when needed."""
        aspect = max(0.1, aspect_ratio)
        self._layout_aspect = aspect
        if viewport_height is not None and viewport_height > 0:
            self._viewport_height = viewport_height
        edge = HUD_LAYOUT_EDGE_MARGIN
        available_width = max(0.1, 2 * aspect - 2 * edge)
        self._layout_scale = min(
            self.ui_scale,
            available_width / max(self.PANEL_WIDTH, self.TARGET_PANEL_WIDTH),
        )
        panel_width = self.PANEL_WIDTH * self._layout_scale
        panel_height = self.PANEL_HEIGHT * self._layout_scale
        gap = 0.035 * self._layout_scale
        top = 1.0 - edge
        left = -aspect + edge
        player_scale = aspect / (HUD_PLAYER_WIDTH_ASPECT_DIVISOR * self.PLAYER_PANEL_WIDTH)
        player_width = self.PLAYER_PANEL_WIDTH * player_scale
        self._player_speed["text"] = getattr(self, "_speed_value", "0")
        self._player_panel.setScale(player_scale)
        self._speed_panel.setScale(player_scale)
        self._target_panel.setScale(self._layout_scale)
        self._segment_overlap = (
            HUD_TARGET_SEGMENT_OVERLAP_PIXELS
            / (self._viewport_height * self._layout_scale)
        )
        self._fit_label_widths(player_scale)
        self._fit_speed_content(player_scale)
        player_height = -float(self._player_panel["frameSize"][2])
        pixel_unit = 2.0 / self._viewport_height
        top_z = -1.0 + self.PLAYER_INSET_PX * pixel_unit + player_height * player_scale
        panel_gap = self.TILE_GAP_PX * pixel_unit
        self._player_panel.setPos(-player_width / 2, 0, top_z)
        self._speed_panel.setPos(player_width / 2 + panel_gap, 0, top_z)
        for row in (self._player_energy, self._player_shield, self._player_hull):
            if row.get("unavailable"):
                self._layout_player_tiles(row, None)
            elif "ratio" in row:
                self._layout_player_tiles(row, float(row["ratio"]))
        target_width = self.TARGET_PANEL_WIDTH * self._layout_scale
        target_left = aspect - edge - target_width
        if target_left < -aspect + edge:
            target_left = -aspect + edge
        self._target_panel.setPos(target_left, 0, top)
        self._layout_weapon_panel(aspect, edge)

    def _layout_weapon_panel(self, aspect: float, edge: float) -> None:
        scale = self._layout_scale
        width = HUD_WEAPON_PANEL_WIDTH * scale
        height = -float(self._weapon_panel["frameSize"][2]) * scale
        left = aspect - edge - width
        bottom = -1.0 + edge
        player_top = self._player_panel.getZ()
        player_height = -float(self._player_panel["frameSize"][2]) * self._player_panel.getSz()
        player_bottom = player_top - player_height
        status_left = min(self._player_panel.getX(), self._speed_panel.getX())
        status_right = max(
            self._player_panel.getX() + self.PLAYER_PANEL_WIDTH * self._player_panel.getSx(),
            self._speed_panel.getX() + HUD_SPEED_PANEL_WIDTH * self._speed_panel.getSx(),
        )
        overlaps_horizontally = left < status_right and left + width > status_left
        overlaps_vertically = bottom < player_top and bottom + height > player_bottom
        if overlaps_horizontally and overlaps_vertically:
            bottom = player_top + HUD_WEAPON_LAYOUT_GAP
        self._weapon_panel.setScale(scale)
        self._weapon_panel.setPos(left, 0, bottom + height)

    def update_weapon_mounts(
        self,
        mounts: Iterable[tuple[str, str, bool]],
        on_toggle: Callable[[str, bool], None],
    ) -> None:
        entries = tuple((mount_id, label, bool(active)) for mount_id, label, active in mounts)
        self._weapon_toggle_handler = on_toggle
        row_definitions = tuple((mount_id, label) for mount_id, label, _ in entries)
        current_definitions = tuple(
            (mount_id, label) for mount_id, label, _ in self._weapon_entries
        )
        if row_definitions != current_definitions:
            for control in self._weapon_controls.values():
                control.destroy()
                self._widgets.remove(control)
            self._weapon_controls.clear()
            height = HUD_WEAPON_PANEL_HEADER_HEIGHT + len(entries) * HUD_WEAPON_ROW_SPACING
            height = max(HUD_WEAPON_PANEL_INITIAL_HEIGHT, height)
            self._resize_panel(self._weapon_panel, HUD_WEAPON_PANEL_WIDTH, height)
            for index, (mount_id, label, active) in enumerate(entries):
                control = DirectCheckButton(
                    parent=self._weapon_panel,
                    text=label,
                    text_font=self._font,
                    text_scale=2 * HUD_WEAPON_ROW_TEXT_SCALE / self.ui_scale,
                    text_align=TextNode.ALeft,
                    text_fg=HUD_TEXT_COLOR,
                    frameColor=(0, 0, 0, 0),
                    frameSize=(0, HUD_WEAPON_PANEL_WIDTH - HUD_WEAPON_ROW_X - 0.04,
                               -HUD_WEAPON_ROW_HEIGHT, 0),
                    relief=0,
                    boxRelief=0,
                    indicatorValue=int(active),
                    pos=(HUD_WEAPON_ROW_X, 0,
                         -HUD_WEAPON_ROW_TOP - index * HUD_WEAPON_ROW_SPACING),
                    command=self._on_weapon_mount_toggled,
                    extraArgs=[mount_id],
                )
                indicator = control.component("indicator")
                indicator["text"] = (" ", "X")
                indicator["text_font"] = self._font
                indicator["text_scale"] = 2 * HUD_WEAPON_ROW_TEXT_SCALE / self.ui_scale
                indicator["text_fg"] = HUD_PLAYER_PANEL_ACCENT
                self._weapon_controls[mount_id] = control
                self._widgets.append(control)
            self._layout_weapon_panel(self._layout_aspect, HUD_LAYOUT_EDGE_MARGIN)
        else:
            for mount_id, _label, active in entries:
                self._weapon_controls[mount_id]["indicatorValue"] = int(active)
        self._weapon_entries = entries
        self._weapon_panel.show() if entries else self._weapon_panel.hide()

    def _on_weapon_mount_toggled(self, active: int, mount_id: str) -> None:
        if self._weapon_toggle_handler is not None:
            self._weapon_toggle_handler(mount_id, bool(active))

    def pointer_over_weapon_panel(self, screen_point: tuple[float, float]) -> bool:
        if not self._weapon_entries:
            return False
        x = float(screen_point[0]) * self._layout_aspect
        z = float(screen_point[1])
        panel_left = self._weapon_panel.getX()
        panel_right = panel_left + HUD_WEAPON_PANEL_WIDTH * self._weapon_panel.getSx()
        panel_top = self._weapon_panel.getZ()
        panel_bottom = (
            panel_top
            + float(self._weapon_panel["frameSize"][2]) * self._weapon_panel.getSz()
        )
        return panel_left <= x <= panel_right and panel_bottom <= z <= panel_top

    def _fit_label_widths(self, player_scale: float) -> None:
        minimum_scale = (
            self.MIN_TEXT_SCALE
            if self._layout_aspect >= HUD_MIN_SUPPORTED_ASPECT
            else 0.0
        )
        for label, base_scale, max_width in self._text_labels:
            label_scale = player_scale if label.getParent() in (self._player_panel, self._speed_panel) else self._layout_scale
            text = label["text"]
            if label is self._player_speed:
                label["text"] = HUD_SPEED_FIT_TEXT
            width = label.component("text0").node().getWidth()
            if label is self._player_speed:
                label["text"] = text
            preferred_scale = max(2 * base_scale, minimum_scale) / label_scale
            if width > 0:
                preferred_scale = max(
                    minimum_scale / label_scale,
                    min(preferred_scale, max_width / width),
                )
            label["text_scale"] = preferred_scale

    def _update_row(
        self, row: dict[str, object], state: DamageableState | None, field: str
    ) -> None:
        value_label = row["value"]
        if state is None:
            if isinstance(value_label, DirectLabel):
                value_label["text"] = HUD_UNAVAILABLE_STATUS_TEXT
            track = row["track"]
            assert isinstance(track, DirectFrame)
            track.hide()
            self._layout_bar_segments(row, 0.0)
            return
        track = row["track"]
        assert isinstance(track, DirectFrame)
        track.show()
        current = getattr(state, field)
        maximum = getattr(state, f"maximum_{field}")
        ratio = min(1.0, max(0.0, current / maximum)) if maximum > 0 else 0.0
        if isinstance(value_label, DirectLabel):
            value_label["text"] = HUD_STATUS_VALUE_FORMAT.format(current, maximum)
        if row["player"]:
            self._layout_player_tiles(row, ratio)
        else:
            self._layout_bar_segments(
                row,
                float(track["frameSize"][1]) * ratio,
                self._segment_overlap,
            )

    def update(
        self,
        ship_name: str | None,
        player_status: DamageableState | None,
        target: TargetObject | None,
        speed: float = 0.0,
    ) -> None:
        self._speed_value = str(int(speed))
        self._player_speed["text"] = self._speed_value
        energy = player_status.energy if player_status is not None else None
        maximum_energy = player_status.maximum_energy if player_status is not None else None
        energy_available = energy is not None and maximum_energy is not None
        self._player_energy["unavailable"] = not energy_available
        self._player_energy["track"].show()
        ratio = (
            min(1.0, max(0.0, energy / maximum_energy))
            if energy_available and maximum_energy > 0
            else 0.0
            if energy_available
            else None
        )
        self._layout_player_tiles(self._player_energy, ratio)
        self._update_row(self._player_shield, player_status, "shield")
        self._update_row(self._player_hull, player_status, "hull")
        if target is None:
            self._target_panel.hide()
        else:
            self._target_panel.show()
            self._target_name["text"] = self._limited_name(target.name)
        target_status = target.damage_state if target is not None else None
        self._update_row(self._target_shield, target_status, "shield")
        self._update_row(self._target_hull, target_status, "hull")

    @classmethod
    def _limited_name(cls, name: str) -> str:
        if len(name) <= cls.MAX_NAME_LENGTH:
            return name
        return f"{name[:cls.MAX_NAME_LENGTH - 3]}..."

    def destroy(self) -> None:
        for widget in reversed(self._widgets):
            widget.destroy()
        self._widgets.clear()
        self._panel_slice_geometry.clear()
        self._panel_image_nodes.clear()
        if not self._root.isEmpty():
            self._root.removeNode()
