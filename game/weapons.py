"""Independent weapon cooldown, firing-cone, and projectile simulation."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from panda3d.core import Vec3

from game.geometry import ray_sphere_distance


_ENERGY_RESERVE_UNSET = object()


@dataclass(frozen=True)
class SpriteLayerConfig:
    color: tuple[float, float, float, float]
    size_scale: float
    opacity: float


@dataclass(frozen=True)
class TimedFlashConfig:
    enabled: bool
    core_color: tuple[float, float, float, float]
    shell_color: tuple[float, float, float, float]
    size_scale: float
    core_scale: float
    shell_scale: float
    lifetime_seconds: float
    fade_power: float


@dataclass(frozen=True)
class ImpactVisualConfig:
    shape: str
    core_color: tuple[float, float, float, float]
    shell_color: tuple[float, float, float, float]
    size_scale: float
    core_scale: float
    shell_scale: float
    lifetime_seconds: float
    fade_power: float
    growth_scale: float = 1.0


@dataclass(frozen=True)
class ProjectileVisualConfig:
    shape: str
    color: tuple[float, float, float, float]
    size: float
    glow_intensity: float
    trail_enabled: bool
    trail_duration_seconds: float
    trail_width_pixels: float
    trail_color: tuple[float, float, float, float]
    trail_fade_power: float = 1.8
    trail_segments: int = 8
    core_layer: SpriteLayerConfig = SpriteLayerConfig((1.0, 1.0, 1.0, 1.0), 0.5, 1.0)
    shell_layer: SpriteLayerConfig = SpriteLayerConfig((0.2, 0.8, 1.0, 0.45), 1.8, 0.45)
    muzzle_flash: TimedFlashConfig = TimedFlashConfig(
         True, (1.0, 1.0, 1.0, 1.0), (1.0, 1.0, 1.0, 0.45), 1.5, 0.45, 1.8, 0.06, 1.0
    )
    hull_impact: ImpactVisualConfig = ImpactVisualConfig(
         "orb", (1.0, 0.5, 0.2, 1.0), (1.0, 0.5, 0.2, 0.5), 1.0, 0.45, 1.8, 0.16, 1.0
    )
    shield_impact: ImpactVisualConfig = ImpactVisualConfig(
         "ring", (0.2, 0.8, 1.0, 1.0), (0.2, 0.8, 1.0, 0.5), 1.3, 0.3, 2.0, 0.2, 1.0
    )
    destruction: ImpactVisualConfig | None = None


@dataclass(frozen=True)
class WeaponConfig:
    effect_id: str
    effect_type: str
    visual: ProjectileVisualConfig
    level: int
    fire_rate: float
    shield_damage: float
    hull_damage: float
    energy_per_shot: float
    projectile_speed: float
    range: float
    projectile_lifetime: float
    firing_cone_angle: float
    muzzle_offset: tuple[float, float, float]

    @classmethod
    def from_asset_config(cls, config: Mapping[str, Any]) -> WeaponConfig:
        effect = config["effect"]
        visual = effect["visual"]
        trail = visual["trail"]
        layers = visual.get("layers", {})
        muzzle = visual.get("muzzle_flash", {})
        impacts = visual.get("impacts", {})

        def layer_config(name: str, fallback: tuple[float, float, float, float], size: float, opacity: float) -> SpriteLayerConfig:
            layer = layers.get(name, {})
            return SpriteLayerConfig(
                color=tuple(float(value) for value in layer.get("color", fallback)),
                size_scale=float(layer.get("size_scale", size)),
                opacity=float(layer.get("opacity", opacity)),
            )

        def impact_config(name: str, fallback: tuple[float, float, float, float], size: float, lifetime: float) -> ImpactVisualConfig:
            impact = impacts.get(name, {})
            color = tuple(float(value) for value in impact.get("color", fallback))
            return ImpactVisualConfig(
                shape=impact.get("shape", "orb" if name == "hull" else "ring"),
                core_color=tuple(float(value) for value in impact.get("core_color", color)),
                shell_color=tuple(float(value) for value in impact.get("shell_color", color)),
                size_scale=float(impact.get("size_scale", size)),
                core_scale=float(impact.get("core_scale", 0.45)),
                shell_scale=float(impact.get("shell_scale", 1.8)),
                lifetime_seconds=float(impact.get("lifetime_seconds", lifetime)),
                fade_power=float(impact.get("fade_power", 1.0)),
                growth_scale=float(impact.get("growth_scale", 1.0)),
            )

        offset = config.get("muzzle_offset", (0.0, 0.0, 0.0))
        return cls(
            effect_id=effect["id"],
            effect_type=effect["type"],
            visual=ProjectileVisualConfig(
                shape=visual["shape"],
                color=tuple(float(value) for value in visual["color"]),
                size=float(visual["size"]),
                glow_intensity=float(visual["glow_intensity"]),
                trail_enabled=trail["enabled"],
                trail_duration_seconds=float(trail["duration_seconds"]),
                trail_width_pixels=float(trail["width_pixels"]),
                trail_color=tuple(float(value) for value in trail["color"]),
                trail_fade_power=float(trail.get("fade_power", 1.8)),
                trail_segments=int(trail.get("segments", 8)),
                core_layer=layer_config("core", tuple(float(value) for value in visual["color"]), 0.48, 1.0),
                shell_layer=layer_config("shell", tuple(float(value) for value in visual["color"]), 1.8, 0.42),
                muzzle_flash=TimedFlashConfig(
                    enabled=bool(muzzle.get("enabled", True)),
                    core_color=tuple(float(value) for value in muzzle.get("core_color", visual["color"])),
                    shell_color=tuple(float(value) for value in muzzle.get("shell_color", muzzle.get("color", visual["color"]))),
                    size_scale=float(muzzle.get("size_scale", 1.5)),
                    core_scale=float(muzzle.get("core_scale", 0.45)),
                    shell_scale=float(muzzle.get("shell_scale", 1.8)),
                    lifetime_seconds=float(muzzle.get("lifetime_seconds", 0.06)),
                    fade_power=float(muzzle.get("fade_power", 1.0)),
                ),
                hull_impact=impact_config("hull", (1.0, 0.5, 0.2, 1.0), 1.0, 0.16),
                shield_impact=impact_config("shield", tuple(float(value) for value in visual["color"]), 1.3, 0.2),
                destruction=(
                    impact_config("destruction", (1.0, 0.6, 0.25, 1.0), 2.0, 0.4)
                    if "destruction" in impacts
                    else None
                ),
            ),
            level=int(config["level"]),
            fire_rate=float(config["fire_rate"]),
            shield_damage=float(config["shield_damage"]),
            hull_damage=float(config["hull_damage"]),
            energy_per_shot=float(config["energy_per_shot"]),
            projectile_speed=float(config["projectile_speed"]),
            range=float(config["range"]),
            projectile_lifetime=float(config["projectile_lifetime"]),
            firing_cone_angle=float(config["firing_cone_angle"]),
            muzzle_offset=tuple(float(value) for value in offset),
        )


@dataclass(frozen=True)
class WeaponMount:
    id: str
    position: Vec3
    forward: Vec3
    config: WeaponConfig
    active: bool = True
    owner_id: str | None = None


@dataclass
class Projectile:
    id: int
    position: Vec3
    direction: Vec3
    speed: float
    shield_damage: float
    hull_damage: float
    effect_id: str
    effect_type: str
    visual: ProjectileVisualConfig
    energy_cost: float
    maximum_range: float
    remaining_lifetime: float
    owner_id: str | None = None
    mount_id: str | None = None
    travelled: float = 0.0

    @property
    def trail_progress(self) -> float:
        """Fraction of the configured trail lifetime elapsed since firing."""
        duration = self.visual.trail_duration_seconds
        if not self.visual.trail_enabled or duration <= 0.0 or self.speed <= 0.0:
            return 0.0
        elapsed = self.travelled / self.speed
        return max(0.0, min(1.0, elapsed / duration))


@dataclass(frozen=True)
class ProjectileHit:
    projectile_id: int
    target_id: str
    position: Vec3
    shield_damage: float
    hull_damage: float
    effect_id: str
    effect_type: str
    visual: ProjectileVisualConfig


@dataclass(frozen=True)
class ProjectileTarget:
    id: str
    position: Vec3
    collision_radius: float


class WeaponSystem:
    """Own fire authorization and projectiles without reading target selection."""

    def __init__(self) -> None:
        self._cooldowns: dict[str, float] = {}
        self._next_projectile_id = 1
        self.projectiles: list[Projectile] = []

    def mount_available(
        self,
        mount: WeaponMount,
        available_energy: float | None | object = _ENERGY_RESERVE_UNSET,
    ) -> bool:
        """Check active state, cooldown, and the same energy reserve used by firing."""
        if not mount.active or self._cooldowns.get(mount.id, 0.0) > 1e-9:
            return False
        if available_energy is not _ENERGY_RESERVE_UNSET and mount.config.energy_per_shot > 0.0:
            if available_energy is None or mount.config.energy_per_shot > available_energy:
                return False
        return True

    def can_mount_fire(
        self,
        mount: WeaponMount,
        direction: Vec3,
        path_blocked: Callable[[Vec3, Vec3, float], bool],
        available_energy: float | None | object = _ENERGY_RESERVE_UNSET,
        *,
        check_readiness: bool = True,
    ) -> bool:
        """Check firing geometry, optionally including cooldown and energy readiness."""
        if not mount.active:
            return False
        if check_readiness and not self.mount_available(mount, available_energy):
            return False
        aim_direction = Vec3(direction)
        if aim_direction.lengthSquared() < 1e-12:
            return False
        aim_direction.normalize()
        axis = Vec3(mount.forward)
        if axis.lengthSquared() < 1e-12:
            return False
        axis.normalize()
        minimum_dot = math.cos(math.radians(mount.config.firing_cone_angle))
        if max(-1.0, min(1.0, axis.dot(aim_direction))) < minimum_dot:
            return False
        return not path_blocked(mount.position, aim_direction, mount.config.range)

    def request_fire(
        self,
        fire_requested: bool,
        aim_direction: Vec3,
        mounts: Iterable[WeaponMount],
        dt: float,
        path_blocked: Callable[[Vec3, Vec3, float], bool],
        aim_target: Vec3 | None = None,
        available_energy: float | None | object = _ENERGY_RESERVE_UNSET,
    ) -> tuple[Projectile, ...]:
        """Attempt each mount independently toward a shared point or cursor direction."""
        dt = max(0.0, dt)
        energy_limited = available_energy is not _ENERGY_RESERVE_UNSET
        energy_remaining = (
            _nonnegative_finite(available_energy, "Verfügbare Energie")
            if energy_limited and available_energy is not None
            else None
        )
        mount_list = tuple(mounts)
        for mount in mount_list:
            self._cooldowns[mount.id] = max(0.0, self._cooldowns.get(mount.id, 0.0) - dt)
        if not fire_requested or aim_direction.lengthSquared() < 1e-12:
            return ()

        spawned: list[Projectile] = []
        for mount in mount_list:
            direction = (
                Vec3(aim_target) - mount.position
                if aim_target is not None
                else Vec3(aim_direction)
            )
            energy_cost = mount.config.energy_per_shot
            reserve = energy_remaining if energy_limited else _ENERGY_RESERVE_UNSET
            if not self.can_mount_fire(mount, direction, path_blocked, reserve):
                continue
            direction.normalize()
            projectile = Projectile(
                id=self._next_projectile_id,
                position=Vec3(mount.position),
                direction=direction,
                speed=mount.config.projectile_speed,
                shield_damage=mount.config.shield_damage,
                hull_damage=mount.config.hull_damage,
                effect_id=mount.config.effect_id,
                effect_type=mount.config.effect_type,
                visual=mount.config.visual,
                energy_cost=energy_cost,
                maximum_range=mount.config.range,
                remaining_lifetime=mount.config.projectile_lifetime,
                owner_id=mount.owner_id,
                mount_id=mount.id,
            )
            self._next_projectile_id += 1
            self._cooldowns[mount.id] = 1.0 / mount.config.fire_rate
            self.projectiles.append(projectile)
            spawned.append(projectile)
            if energy_remaining is not None:
                energy_remaining -= energy_cost
        return tuple(spawned)

    def advance_projectiles(
        self,
        dt: float,
        targets: Iterable[ProjectileTarget],
    ) -> tuple[ProjectileHit, ...]:
        """Move projectiles by dt, stop on the nearest object hit, range, or timeout."""
        dt = max(0.0, dt)
        target_list = tuple(targets)
        remaining: list[Projectile] = []
        hits: list[ProjectileHit] = []
        for projectile in self.projectiles:
            remaining_range = projectile.maximum_range - projectile.travelled
            if projectile.remaining_lifetime <= 0.0 or remaining_range <= 0.0:
                continue
            allowed_distance = min(
                projectile.speed * dt,
                projectile.speed * projectile.remaining_lifetime,
                remaining_range,
            )
            if allowed_distance <= 0.0:
                remaining.append(projectile)
                continue
            nearest_target: ProjectileTarget | None = None
            nearest_distance = allowed_distance
            for target in target_list:
                if target.id == projectile.owner_id:
                    continue
                hit_distance = ray_sphere_distance(
                    projectile.position,
                    projectile.direction,
                    target.position,
                    target.collision_radius,
                    nearest_distance,
                )
                if hit_distance is not None:
                    nearest_target = target
                    nearest_distance = hit_distance
            if nearest_target is not None:
                projectile.position += projectile.direction * nearest_distance
                hits.append(
                    ProjectileHit(
                        projectile_id=projectile.id,
                        target_id=nearest_target.id,
                        position=Vec3(projectile.position),
                        shield_damage=projectile.shield_damage,
                        hull_damage=projectile.hull_damage,
                        effect_id=projectile.effect_id,
                        effect_type=projectile.effect_type,
                        visual=projectile.visual,
                    )
                )
                continue

            projectile.position += projectile.direction * allowed_distance
            projectile.travelled += allowed_distance
            projectile.remaining_lifetime = max(0.0, projectile.remaining_lifetime - dt)
            if (
                projectile.travelled + 1e-6 < projectile.maximum_range
                and projectile.remaining_lifetime > 0.0
            ):
                remaining.append(projectile)
        self.projectiles = remaining
        return tuple(hits)


def _nonnegative_finite(value: float, label: str) -> float:
    try:
        numeric_value = float(value)
    except (OverflowError, TypeError, ValueError) as error:
        raise ValueError(f"{label} muss nichtnegativ und endlich sein") from error
    if isinstance(value, bool) or not math.isfinite(numeric_value) or numeric_value < 0.0:
        raise ValueError(f"{label} muss nichtnegativ und endlich sein")
    return numeric_value
