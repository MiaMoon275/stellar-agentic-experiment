"""Compact, read-only player and target status HUD."""

from __future__ import annotations

from pathlib import Path

from direct.gui.DirectGui import DirectFrame, DirectLabel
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
from game.target_system import TargetObject


class StatusHud:
    """Present player and selected-target damage state with DirectGUI."""

    MAX_NAME_LENGTH = 26
    PANEL_WIDTH = 0.94
    TARGET_PANEL_WIDTH = 0.82
    TARGET_PANEL_HEIGHT = 0.31
    PLAYER_PANEL_WIDTH = 0.54
    PANEL_HEIGHT = 0.10
    BAR_WIDTH = 0.49
    BAR_HEIGHT = 0.02
    BAR_CAP_WIDTH = 0.024
    PANEL_SOURCE_SIZE = 64
    PANEL_BORDER_PX = 16
    PANEL_BORDER_UNITS = 0.04
    TILE_WIDTH_PX = 12
    TILE_HEIGHT_PX = 8
    TILE_GAP_PX = 2
    PLAYER_INSET_PX = 2
    PLAYER_ROW_GAP_PX = 2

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
        self._segment_overlap = 2.0 / (self._viewport_height * self._layout_scale)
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
        self._panel_slice_geometry: list[GeomNode] = []
        self._panel_image_nodes: dict[str, NodePath] = {}
        self._panel_accents: dict[str, tuple[float, ...]] = {}
        self._root = parent.attachNewNode("status-hud")
        self._root.setTransparency(TransparencyAttrib.M_alpha)
        self._player_panel = self._create_panel(
            "player-status", "", (0.16, 0.73, 0.83, 1),
            self.PLAYER_PANEL_WIDTH, self.PANEL_HEIGHT,
        )
        self._speed_panel = self._create_panel(
            "player-speed", "", (0.16, 0.73, 0.83, 1), 0.24, self.PANEL_HEIGHT
        )
        self._target_panel = self._create_panel(
            "target-status", "TARGET STATUS", (0.95, 0.30, 0.36, 1),
            self.TARGET_PANEL_WIDTH, self.TARGET_PANEL_HEIGHT,
        )
        self._target_name = self._create_label(
            self._target_panel, "No target", (0.035, 0, -0.105), 0.024,
            self.TARGET_PANEL_WIDTH - 0.07,
        )
        self._player_energy = self._create_status_row(
            self._player_panel, "", -0.025, "Yellow", player=True
        )
        self._player_energy["unavailable"] = True
        self._player_shield = self._create_status_row(self._player_panel, "", -0.025, "Blue", player=True)
        self._player_hull = self._create_status_row(self._player_panel, "", -0.055, "Red", player=True)
        self._target_shield = self._create_status_row(self._target_panel, "SHIELD", -0.16, "Blue")
        self._target_hull = self._create_status_row(self._target_panel, "HULL", -0.245, "Red")
        self._player_speed = self._create_label(self._speed_panel, "0", (0.025, 0, -0.025), 0.045, 0.19)
        self._target_panel.hide()
        self.layout(1.6)

    @staticmethod
    def _load_texture(loader, path: Path):
        if not path.is_file():
            raise FileNotFoundError(f"HUD-Textur fehlt: {path}")
        texture = loader.loadTexture(Filename.fromOsSpecific(str(path)))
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
                panel, title_text, (0.035, 0, -0.048), 0.027, panel_width - 0.07
            )
            title["text_fg"] = accent
            accent_rule = DirectFrame(
                parent=panel,
                frameColor=accent,
                frameSize=(0, 0.17, -0.004, 0),
                pos=(0.035, 0, -0.077),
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
        self._panel_slice_regions.append(regions)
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
        self._panel_slice_regions = self._panel_slice_regions[-2:]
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
            text_fg=(0.84, 0.94, 0.96, 1),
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
            self._create_label(panel, title, (0.035, 0, z + 0.002), 0.016, 0.11)
        track = DirectFrame(
            parent=panel,
            frameColor=(0.22, 0.25, 0.29, 1),
            frameSize=(0, self.PLAYER_PANEL_WIDTH - 0.08 if player else self.BAR_WIDTH, -self.BAR_HEIGHT, 0),
            pos=(0 if player else 0.16, 0, 0 if player else z + 0.012),
            relief=0,
        )
        fill = DirectFrame(
            parent=track,
            frameColor=(0, 0, 0, 0),
            frameSize=(0, self.BAR_WIDTH, -self.BAR_HEIGHT, 0),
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
            panel, "--", (0.675, 0, z + 0.004), 0.016, max(0.03, panel_width - 0.715)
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
        row_index = {"Yellow": 0, "Blue": 1, "Red": 2}[row["color"]]
        row_gap = self.PLAYER_ROW_GAP_PX * unit_per_px
        rows_height_px = 3 * self.TILE_HEIGHT_PX + 2 * self.PLAYER_ROW_GAP_PX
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
        row_count = 3
        rows_height_px = row_count * self.TILE_HEIGHT_PX
        rows_height_px += (row_count - 1) * self.PLAYER_ROW_GAP_PX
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

    def _fit_speed_content(self, player_scale: float, allow_shrink: bool = False) -> None:
        required_height = self._player_panel_height(player_scale)
        current_height = -float(self._player_panel["frameSize"][2])
        speed_height = -float(self._speed_panel["frameSize"][2])
        panel_height = (
            required_height
            if allow_shrink
            else max(current_height, speed_height, required_height)
        )
        if (
            abs(panel_height - current_height) > 1e-9
            or abs(panel_height - speed_height) > 1e-9
        ):
            panel_bottom = (
                self._player_panel.getZ()
                + self._player_panel.getSz() * float(self._player_panel["frameSize"][2])
            )
            self._resize_panel(self._player_panel, self.PLAYER_PANEL_WIDTH, panel_height)
            self._resize_panel(self._speed_panel, 0.24, panel_height)
            top_z = panel_bottom + panel_height * self._player_panel.getSz()
            self._player_panel.setZ(top_z)
            self._speed_panel.setZ(top_z)
            for row in (self._player_energy, self._player_shield, self._player_hull):
                if row.get("unavailable"):
                    self._layout_player_tiles(row, None)
                elif "ratio" in row:
                    self._layout_player_tiles(row, float(row["ratio"]))

        glyph_bounds = self._speed_glyph_bounds()
        glyph_center = (
            (glyph_bounds[0] + glyph_bounds[1]) / 2
            if glyph_bounds is not None
            else 0.0
        )
        self._player_speed.setZ(
            self._speed_panel,
            self._player_speed.getZ(self._speed_panel)
            - glyph_center
            - panel_height / 2,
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
        if viewport_height is not None and viewport_height > 0:
            self._viewport_height = viewport_height
        edge = 0.045
        available_width = max(0.1, 2 * aspect - 2 * edge)
        self._layout_scale = min(self.ui_scale, available_width / self.PANEL_WIDTH)
        panel_width = self.PANEL_WIDTH * self._layout_scale
        panel_height = self.PANEL_HEIGHT * self._layout_scale
        gap = 0.035 * self._layout_scale
        top = 1.0 - edge
        left = -aspect + edge
        player_scale = aspect / (3 * self.PLAYER_PANEL_WIDTH)
        player_width = self.PLAYER_PANEL_WIDTH * player_scale
        self._player_speed["text"] = getattr(self, "_speed_value", "0")
        self._player_panel.setScale(player_scale)
        self._speed_panel.setScale(player_scale)
        self._target_panel.setScale(self._layout_scale)
        self._segment_overlap = 2.0 / (self._viewport_height * self._layout_scale)
        self._fit_label_widths(player_scale)
        self._fit_speed_content(player_scale, allow_shrink=True)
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

    def _fit_label_widths(self, player_scale: float) -> None:
        for label, base_scale, max_width in self._text_labels:
            width = label.component("text0").node().getWidth()
            label_scale = player_scale if label.getParent() in (self._player_panel, self._speed_panel) else self._layout_scale
            preferred_scale = 2 * base_scale / label_scale
            if width > 0:
                preferred_scale = min(
                    preferred_scale,
                    max_width / width,
                )
            label["text_scale"] = preferred_scale

    def _update_row(
        self, row: dict[str, object], state: DamageableState | None, field: str
    ) -> None:
        value_label = row["value"]
        if state is None:
            if isinstance(value_label, DirectLabel):
                value_label["text"] = "--"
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
            value_label["text"] = f"{current:.1f} / {maximum:.1f}"
        if row["player"]:
            self._layout_player_tiles(row, ratio)
        else:
            self._layout_bar_segments(
                row,
                float(track["frameSize"][1]) * ratio,
                self._segment_overlap,
            )

    def _update_player_energy(self, state: DamageableState | None) -> None:
        row = self._player_energy
        current = state.energy if state is not None else None
        maximum = state.maximum_energy if state is not None else None
        unavailable = current is None or maximum is None
        row["unavailable"] = unavailable
        track = row["track"]
        assert isinstance(track, DirectFrame)
        track.show()
        if unavailable:
            self._layout_player_tiles(row, None)
            return
        ratio = min(1.0, max(0.0, current / maximum)) if maximum > 0 else 0.0
        self._layout_player_tiles(row, ratio)

    def update(
        self,
        ship_name: str | None,
        player_status: DamageableState | None,
        target: TargetObject | None,
        speed: float = 0.0,
    ) -> None:
        self._speed_value = str(int(speed))
        self._player_speed["text"] = self._speed_value
        self._update_player_energy(player_status)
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
        player_scale = self._player_panel.getSx()
        self._fit_label_widths(player_scale)
        self._fit_speed_content(player_scale)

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
