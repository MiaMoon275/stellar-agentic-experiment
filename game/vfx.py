"""Small pooled billboard effects shared by weapon presentation paths."""

from __future__ import annotations

from dataclasses import dataclass

from panda3d.core import (
    CardMaker,
    NodePath,
    PNMImage,
    Texture,
    TransparencyAttrib,
    Vec3,
)


MAX_TRANSIENT_VFX = 96


@dataclass
class _Flash:
    root: NodePath
    shell: NodePath
    core: NodePath
    age: float = 0.0
    lifetime: float = 0.1
    fade_power: float = 1.0
    base_size: float = 1.0
    shell_scale: float = 1.0
    core_scale: float = 1.0
    growth_scale: float = 1.0
    shell_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 0.5)
    core_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)


class VisualEffectManager:
    """Pool short-lived sprite pairs under one replaceable scene root."""

    def __init__(self, parent: NodePath) -> None:
        self.parent = parent
        self._textures: dict[str, Texture] = {}
        self._active: list[_Flash] = []
        self._pool: list[_Flash] = []

    def texture(self, shape: str = "orb") -> Texture:
        texture = self._textures.get(shape)
        if texture is not None:
            return texture
        image = PNMImage(32, 32, 4)
        for y in range(32):
            for x in range(32):
                normalized_x = abs((x - 15.5) / 15.5)
                normalized_y = abs((y - 15.5) / 15.5)
                radius = (normalized_x * normalized_x + normalized_y * normalized_y) ** 0.5
                if shape == "ring":
                    alpha = max(0.0, 1.0 - abs(radius - 0.68) / 0.22) ** 2
                else:
                    distance = radius if shape == "orb" else normalized_x + normalized_y
                    alpha = max(0.0, 1.0 - distance) ** 2
                image.setXelA(x, y, 1.0, 1.0, 1.0, alpha)
        texture = Texture(f"vfx-{shape}")
        texture.load(image)
        self._textures[shape] = texture
        return texture

    def spawn_flash(
        self,
        position: Vec3,
        core_color: tuple[float, float, float, float],
        shell_color: tuple[float, float, float, float],
        size: float,
        shell_scale: float,
        core_scale: float,
        lifetime: float,
        fade_power: float,
        shape: str = "orb",
        growth_scale: float = 1.0,
    ) -> bool:
        if lifetime <= 0.0 or size <= 0.0 or len(self._active) >= MAX_TRANSIENT_VFX:
            return False
        flash = self._pool.pop() if self._pool else self._create_flash()
        flash.age = 0.0
        flash.lifetime = lifetime
        flash.fade_power = fade_power
        flash.base_size = size
        flash.shell_scale = shell_scale
        flash.core_scale = core_scale
        flash.growth_scale = growth_scale
        flash.core_color = core_color
        flash.shell_color = shell_color
        flash.root.setPos(position)
        flash.shell.setColorScale(*shell_color)
        flash.core.setColorScale(*core_color)
        texture = self.texture(shape)
        flash.shell.setTexture(texture, 1)
        flash.core.setTexture(texture, 1)
        flash.shell.setScale(size * shell_scale)
        flash.core.setScale(size * core_scale)
        flash.root.show()
        self._active.append(flash)
        return True

    def update(self, dt: float) -> None:
        index = 0
        while index < len(self._active):
            flash = self._active[index]
            flash.age += max(0.0, dt)
            if flash.age >= flash.lifetime:
                flash.root.hide()
                self._pool.append(flash)
                self._active.pop(index)
                continue
            alpha = (1.0 - flash.age / flash.lifetime) ** flash.fade_power
            shell = flash.shell_color
            core = flash.core_color
            growth = 1.0 + (flash.growth_scale - 1.0) * (1.0 - alpha)
            flash.shell.setScale(flash.base_size * flash.shell_scale * growth)
            flash.core.setScale(flash.base_size * flash.core_scale * growth)
            flash.shell.setColorScale(shell[0], shell[1], shell[2], shell[3] * alpha)
            flash.core.setColorScale(core[0], core[1], core[2], core[3] * alpha)
            index += 1

    @property
    def active_count(self) -> int:
        return len(self._active)

    @property
    def pooled_count(self) -> int:
        return len(self._pool)

    def cleanup(self) -> None:
        self.clear_transient()
        self._textures.clear()

    def clear_transient(self) -> None:
        for flash in (*self._active, *self._pool):
            flash.root.removeNode()
        self._active.clear()
        self._pool.clear()

    def _create_flash(self) -> _Flash:
        root = self.parent.attachNewNode("transient-vfx")
        root.setLightOff(1)
        root.setDepthWrite(False)
        root.setTransparency(TransparencyAttrib.M_alpha)
        texture = self.texture()
        shell = self._create_sprite(root, "vfx-shell", texture)
        core = self._create_sprite(root, "vfx-core", texture)
        root.hide()
        return _Flash(root, shell, core)

    @staticmethod
    def _create_sprite(parent: NodePath, name: str, texture: Texture) -> NodePath:
        card = CardMaker(name)
        card.setFrame(-0.5, 0.5, -0.5, 0.5)
        sprite = parent.attachNewNode(card.generate())
        sprite.setName(name)
        sprite.setTexture(texture, 1)
        sprite.setTransparency(TransparencyAttrib.M_alpha)
        sprite.setDepthWrite(False)
        sprite.setBillboardPointEye()
        sprite.setLightOff(1)
        return sprite
