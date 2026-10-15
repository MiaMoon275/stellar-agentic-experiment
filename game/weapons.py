"""Independent weapon cooldown, firing-cone, and projectile simulation."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from panda3d.core import Vec3

from game.geometry import ray_sphere_distance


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


@dataclass(frozen=True)
class WeaponConfig:
    effect_id: str
    effect_type: str
    visual: ProjectileVisualConfig
    fire_rate: float
    damage: float
    damage_type: str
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
            ),
            fire_rate=float(config["fire_rate"]),
            damage=float(config["damage"]),
            damage_type=config["damage_type"],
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
    damage: float
    damage_type: str
    effect_id: str
    effect_type: str
    visual: ProjectileVisualConfig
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
    damage: float
    damage_type: str
    effect_id: str
    effect_type: str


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

    def request_fire(
        self,
        fire_requested: bool,
        aim_direction: Vec3,
        mounts: Iterable[WeaponMount],
        dt: float,
        path_blocked: Callable[[Vec3, Vec3, float], bool],
    ) -> tuple[Projectile, ...]:
        """Attempt each mounted weapon independently against the cursor direction."""
        dt = max(0.0, dt)
        mount_list = tuple(mounts)
        for mount in mount_list:
            self._cooldowns[mount.id] = max(0.0, self._cooldowns.get(mount.id, 0.0) - dt)
        if not fire_requested or aim_direction.lengthSquared() < 1e-12:
            return ()

        direction = Vec3(aim_direction)
        direction.normalize()
        spawned: list[Projectile] = []
        for mount in mount_list:
            if not mount.active or self._cooldowns[mount.id] > 1e-9:
                continue
            axis = Vec3(mount.forward)
            if axis.lengthSquared() < 1e-12:
                continue
            axis.normalize()
            minimum_dot = math.cos(math.radians(mount.config.firing_cone_angle))
            if max(-1.0, min(1.0, axis.dot(direction))) < minimum_dot:
                continue
            if path_blocked(mount.position, direction, mount.config.range):
                continue
            projectile = Projectile(
                id=self._next_projectile_id,
                position=Vec3(mount.position),
                direction=Vec3(direction),
                speed=mount.config.projectile_speed,
                damage=mount.config.damage,
                damage_type=mount.config.damage_type,
                effect_id=mount.config.effect_id,
                effect_type=mount.config.effect_type,
                visual=mount.config.visual,
                maximum_range=mount.config.range,
                remaining_lifetime=mount.config.projectile_lifetime,
                owner_id=mount.owner_id,
                mount_id=mount.id,
            )
            self._next_projectile_id += 1
            self._cooldowns[mount.id] = 1.0 / mount.config.fire_rate
            self.projectiles.append(projectile)
            spawned.append(projectile)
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
                        damage=projectile.damage,
                        damage_type=projectile.damage_type,
                        effect_id=projectile.effect_id,
                        effect_type=projectile.effect_type,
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
