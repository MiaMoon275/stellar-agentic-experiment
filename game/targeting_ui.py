"""Independent DirectGUI sprites for target, cursor, and optional lead feedback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from direct.gui.DirectGui import DirectFrame
from panda3d.core import (
    Filename,
    NodePath,
    PNMImage,
    Point2,
    Point3,
    Texture,
    Vec3,
    Vec4,
)

from game.obj_pipeline import load_texture_cached

TARGET_MARKER_ATLAS_PATH = Path("content/textures/ui/target_marker.png")
OFFSCREEN_INDICATOR_PATH = Path("content/textures/ui/crosshairs/crosshair-084.png")
PLAYER_RETICLE_PATH = Path("content/textures/ui/crosshairs/crosshair-162.png")
LEAD_INDICATOR_PATH = Path("content/textures/ui/crosshairs/crosshair-179.png")


class TargetingDisplay:
    """Present independent 2D targeting sprites from read-only world positions."""

    CORNER_NAMES = (
        "target_top_left",
        "target_top_right",
        "target_bottom_left",
        "target_bottom_right",
    )
    MIN_TARGET_SIZE_PIXELS = 48.0
    MIN_CORNER_SIZE_PIXELS = 16.0
    MAX_CORNER_SIZE_PIXELS = 32.0
    EDGE_PADDING_PIXELS = 20.0

    def __init__(
        self,
        parent: NodePath,
        loader: Any,
        world_root: NodePath,
        project_root: Path,
        viewport_width: int,
        viewport_height: int,
        aspect_ratio: float,
        minimum_target_size_pixels: float = 48.0,
    ) -> None:
        self.parent = parent
        self.loader = loader
        self.world_root = world_root
        self.project_root = project_root
        self.viewport_width = max(1, viewport_width)
        self.viewport_height = max(1, viewport_height)
        self.aspect_ratio = max(0.01, aspect_ratio)
        self.minimum_target_size_pixels = max(1.0, float(minimum_target_size_pixels))
        self._camera: NodePath | None = None
        self._lens: Any = None
        self._target = None
        self._player_screen_point: Point2 | None = None
        self._lead_intercept: Vec3 | None = None
        self.target_dimensions_pixels = (0.0, 0.0)

        self._atlas_path = project_root / TARGET_MARKER_ATLAS_PATH
        atlas = PNMImage()
        atlas_filename = Filename.fromOsSpecific(str(self._atlas_path))
        if not atlas.read(atlas_filename):
            raise FileNotFoundError(f"Targetmarker-Atlas konnte nicht geladen werden: {self._atlas_path}")
        if atlas.getXSize() % 2 or atlas.getYSize() % 2:
            raise ValueError(f"Targetmarker-Atlas muss gerade Maße haben: {self._atlas_path}")
        self._corner_textures = self._split_atlas(atlas)
        self._textures = {
            "offscreen": self._load_texture(OFFSCREEN_INDICATOR_PATH),
            "player_reticle": self._load_texture(PLAYER_RETICLE_PATH),
            "lead": self._load_texture(LEAD_INDICATOR_PATH),
        }
        self.elements: dict[str, DirectFrame] = {}
        for name, texture in zip(self.CORNER_NAMES, self._corner_textures):
            self.elements[name] = self._create_sprite(name, texture)
        for name in ("offscreen", "player_reticle", "lead"):
            self.elements[name] = self._create_sprite(name, self._textures[name])
        self._hide_target_frame()
        self.elements["offscreen"].hide()
        self.elements["player_reticle"].hide()
        self.elements["lead"].hide()

    def _split_atlas(self, atlas: PNMImage) -> tuple[Texture, ...]:
        half_width = atlas.getXSize() // 2
        half_height = atlas.getYSize() // 2
        textures = []
        for source_x, source_y in (
            (0, half_height),
            (half_width, half_height),
            (0, 0),
            (half_width, 0),
        ):
            quadrant = PNMImage(half_width, half_height, atlas.getNumChannels())
            quadrant.copySubImage(atlas, 0, 0, source_x, source_y, half_width, half_height)
            texture = Texture("target-marker-corner")
            texture.load(quadrant)
            texture.setMinfilter(Texture.FTLinear)
            texture.setMagfilter(Texture.FTLinear)
            textures.append(texture)
        return tuple(textures)

    def _load_texture(self, relative_path: Path) -> Texture:
        path = self.project_root / relative_path
        texture = load_texture_cached(self.loader, path)
        if texture is None:
            raise FileNotFoundError(f"Targeting-Sprite konnte nicht geladen werden: {path}")
        texture.setMinfilter(Texture.FTLinear)
        texture.setMagfilter(Texture.FTLinear)
        return texture

    def _create_sprite(self, name: str, texture: Texture) -> DirectFrame:
        sprite = DirectFrame(
            parent=self.parent,
            image=texture,
            image_color=(1.0, 1.0, 1.0, 1.0),
            frameSize=(-0.5, 0.5, -0.5, 0.5),
            relief=None,
            pos=(0, 0, 0),
        )
        sprite.setName(f"targeting-{name}")
        sprite.setTransparency(1)
        return sprite

    def layout(self, aspect_ratio: float, viewport_width: int, viewport_height: int) -> None:
        self.aspect_ratio = max(0.01, float(aspect_ratio))
        self.viewport_width = max(1, int(viewport_width))
        self.viewport_height = max(1, int(viewport_height))
        self._refresh()

    def update(
        self,
        target,
        camera: NodePath | None,
        lens: Any,
        player_screen_point: Point2 | None,
    ) -> None:
        self._target = target
        self._camera = camera
        self._lens = lens
        self._player_screen_point = Point2(player_screen_point) if player_screen_point is not None else None
        self._refresh()

    def set_lead_intercept(self, world_position: tuple[float, float, float] | Vec3 | None) -> None:
        """Set a real world-space intercept; ``None`` hides the lead sprite."""
        self._lead_intercept = Vec3(world_position) if world_position is not None else None
        self._update_lead()

    def set_position(self, element: str, screen_position: tuple[float, float] | Point2) -> None:
        self._element(element).setPos(float(screen_position[0]), 0, float(screen_position[1]))

    def set_visible(self, element: str, visible: bool) -> None:
        sprite = self._element(element)
        sprite.show() if visible else sprite.hide()

    def set_color(self, element: str, color: tuple[float, float, float, float] | Vec4) -> None:
        self._element(element).setColorScale(*color)

    def _element(self, name: str) -> DirectFrame:
        try:
            return self.elements[name]
        except KeyError as error:
            raise KeyError(f"Unbekanntes Targeting-Element: {name}") from error

    def _refresh(self) -> None:
        self._update_target()
        self._update_player_reticle()
        self._update_lead()

    def _project(self, world_position: Vec3) -> tuple[bool, Point2, Vec3]:
        if self._camera is None or self._lens is None:
            return False, Point2(), Vec3()
        camera_position = self._camera.getRelativePoint(self.world_root, Point3(world_position))
        screen_position = Point2()
        if camera_position.y <= 0.0:
            front_facing_direction = Point3(
                camera_position.x, -camera_position.y, camera_position.z
            )
            self._lens.project(front_facing_direction, screen_position)
            if abs(camera_position.x) + abs(camera_position.z) < 1e-8:
                screen_position.set(1.0, 0.0)
            return False, screen_position, Vec3(camera_position)
        visible = self._lens.project(camera_position, screen_position)
        return bool(visible), screen_position, Vec3(camera_position)

    def _update_target(self) -> None:
        target = self._target
        if (
            target is None
            or not target.active
            or target.destroyed
            or self._camera is None
            or self._lens is None
        ):
            self._hide_target_frame()
            self.elements["offscreen"].hide()
            self.target_dimensions_pixels = (0.0, 0.0)
            return

        self.target_dimensions_pixels = (0.0, 0.0)
        world_position = Vec3(*target.position)
        _projected, point, camera_position = self._project(world_position)
        if camera_position.y <= 0.0:
            self._hide_target_frame()
            self._place_offscreen_indicator(point)
            return

        radius = max(0.0, float(target.collision_radius))
        _, horizontal_point = self._project_from_camera(camera_position + Vec3(radius, 0, 0))
        _, vertical_point = self._project_from_camera(camera_position + Vec3(0, 0, radius))
        projected_width = abs(horizontal_point.x - point.x) * self.viewport_width * 0.5
        projected_height = abs(vertical_point.y - point.y) * self.viewport_height * 0.5
        width_pixels = max(projected_width * 2, self.minimum_target_size_pixels)
        height_pixels = max(projected_height * 2, self.minimum_target_size_pixels)
        self.target_dimensions_pixels = (width_pixels, height_pixels)

        half_width = width_pixels / self.viewport_width
        half_height = height_pixels / self.viewport_height
        intersects_viewport = (
            point.x + half_width >= -1.0
            and point.x - half_width <= 1.0
            and point.y + half_height >= -1.0
            and point.y - half_height <= 1.0
        )
        if not intersects_viewport:
            self._hide_target_frame()
            self._place_offscreen_indicator(point)
            return

        self.elements["offscreen"].hide()
        self._place_target_corners(point, width_pixels, height_pixels)

    def _project_from_camera(self, camera_position: Vec3) -> tuple[bool, Point2]:
        point = Point2()
        return bool(self._lens.project(camera_position, point)), point

    def _place_target_corners(self, point: Point2, width_pixels: float, height_pixels: float) -> None:
        width_units = width_pixels * 2.0 / self.viewport_height
        height_units = height_pixels * 2.0 / self.viewport_height
        corner_pixels = min(
            self.MAX_CORNER_SIZE_PIXELS,
            max(self.MIN_CORNER_SIZE_PIXELS, min(width_pixels, height_pixels) * 0.24),
        )
        corner_units = corner_pixels * 2.0 / self.viewport_height
        center_x = point.x * self.aspect_ratio
        center_z = point.y
        positions = (
            (center_x - width_units * 0.5 + corner_units * 0.5, center_z - height_units * 0.5 + corner_units * 0.5),
            (center_x + width_units * 0.5 - corner_units * 0.5, center_z - height_units * 0.5 + corner_units * 0.5),
            (center_x - width_units * 0.5 + corner_units * 0.5, center_z + height_units * 0.5 - corner_units * 0.5),
            (center_x + width_units * 0.5 - corner_units * 0.5, center_z + height_units * 0.5 - corner_units * 0.5),
        )
        for name, (x, z) in zip(self.CORNER_NAMES, positions):
            sprite = self.elements[name]
            sprite.setPos(x, 0, z)
            sprite.setScale(corner_units)
            sprite.show()

    def _place_offscreen_indicator(self, point: Point2) -> None:
        direction_x = float(point.x) * self.aspect_ratio
        direction_z = float(point.y)
        if abs(direction_x) + abs(direction_z) < 1e-8:
            direction_x, direction_z = 0.0, 1.0
        direction_length = (direction_x * direction_x + direction_z * direction_z) ** 0.5
        direction_x /= direction_length
        direction_z /= direction_length
        pad_x = self.EDGE_PADDING_PIXELS * 2.0 / self.viewport_height
        pad_z = self.EDGE_PADDING_PIXELS * 2.0 / self.viewport_height
        limit_x = max(0.0, self.aspect_ratio - pad_x)
        limit_z = max(0.0, 1.0 - pad_z)
        factors = []
        if direction_x:
            factors.append(limit_x / abs(direction_x))
        if direction_z:
            factors.append(limit_z / abs(direction_z))
        distance = min(factors) if factors else 0.0
        sprite = self.elements["offscreen"]
        sprite.setPos(direction_x * distance, 0, direction_z * distance)
        sprite.setScale(24.0 * 2.0 / self.viewport_height)
        sprite.show()

    def _update_player_reticle(self) -> None:
        sprite = self.elements["player_reticle"]
        point = self._player_screen_point
        if point is None or not (-1.0 <= point.x <= 1.0 and -1.0 <= point.y <= 1.0):
            sprite.hide()
            return
        sprite.setPos(point.x * self.aspect_ratio, 0, point.y)
        sprite.setScale(32.0 * 2.0 / self.viewport_height)
        sprite.show()

    def _update_lead(self) -> None:
        sprite = self.elements["lead"]
        if self._lead_intercept is None or self._camera is None or self._lens is None:
            sprite.hide()
            return
        projected, point, _ = self._project(self._lead_intercept)
        if not projected or not (-1.0 <= point.x <= 1.0 and -1.0 <= point.y <= 1.0):
            sprite.hide()
            return
        sprite.setPos(point.x * self.aspect_ratio, 0, point.y)
        sprite.setScale(36.0 * 2.0 / self.viewport_height)
        sprite.show()

    def _hide_target_frame(self) -> None:
        for name in self.CORNER_NAMES:
            self.elements[name].hide()

    def destroy(self) -> None:
        for sprite in self.elements.values():
            sprite.destroy()
        self.elements.clear()
