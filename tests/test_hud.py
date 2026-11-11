import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from direct.showbase.ShowBase import ShowBase
from panda3d.core import Vec3

from game.damage import DamageableState
from game.hud import StatusHud
from game.runtime import GameRuntime
from game.target_system import TargetObject

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class StatusHudTests(unittest.TestCase):
    def test_new_assets_and_nine_slice_regions_are_used(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)

            self.assertEqual(
                hud._panel_texture_path.relative_to(PROJECT_ROOT).as_posix(),
                "content/textures/ui/png/Extra/Default/panel_square.png",
            )
            self.assertTrue(hud._font_path.is_file())
            self.assertIsNotNone(hud._font)
            self.assertEqual(len(hud._panel_slice_regions), 4)
            self.assertTrue(all(len(regions) == 9 for regions in hud._panel_slice_regions))
            self.assertTrue(all(node.getNumGeoms() == 9 for node in hud._panel_slice_geometry))
            regions = hud.nine_slice_grid(hud.PANEL_WIDTH, hud.PANEL_HEIGHT)
            self.assertEqual((regions[0][4], regions[0][6]), (0.0, 1.0))
            self.assertEqual((regions[4][4], regions[4][5]), (0.25, 0.75))
            self.assertEqual((regions[4][6], regions[4][7]), (0.75, 0.25))
            for color in ("Red", "Blue"):
                path = hud._bar_texture_paths[color]
                self.assertTrue(path.is_file())
                self.assertEqual(path.name, "bar_square_small_square.png")
            self.assertEqual(hud._player_hull["color"], "Red")
            self.assertEqual(hud._player_shield["color"], "Blue")

            hud.layout(4 / 3)
            self.assertAlmostEqual(
                (hud.PLAYER_PANEL_WIDTH * hud._player_panel.getSx()) / (2 * (4 / 3)),
                1 / 6,
                delta=0.02,
            )
            hud.layout(0.55)
            self.assertGreaterEqual(hud._target_panel.getX(), -0.55 - 1e-6)
            self.assertLessEqual(
                hud._target_panel.getX() + hud.TARGET_PANEL_WIDTH * hud._target_panel.getSx(),
                0.55 + 1e-6,
            )
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_layout_stays_inside_viewport_for_aspects_and_ui_scales(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            for ui_scale in (0.5, 1.0, 2.0):
                hud = StatusHud(
                    base.aspect2d,
                    base.loader,
                    PROJECT_ROOT,
                    ui_scale=ui_scale,
                    text_scale=1.25,
                )
                for aspect in (16 / 9, 16 / 10, 4 / 3, 0.55):
                    hud.layout(aspect, 720)
                    scale = hud._player_panel.getSx()
                    self.assertAlmostEqual(
                        hud.PLAYER_PANEL_WIDTH * scale / (2 * aspect),
                        1 / 6,
                        delta=0.01,
                    )
                    for panel, width, height in (
                        (hud._player_panel, hud.PLAYER_PANEL_WIDTH, float(hud._player_panel["frameSize"][2]) * -1),
                        (hud._speed_panel, 0.24, float(hud._speed_panel["frameSize"][2]) * -1),
                        (hud._target_panel, hud.TARGET_PANEL_WIDTH, hud.TARGET_PANEL_HEIGHT),
                    ):
                        self.assertGreaterEqual(panel.getX(), -aspect - 1e-6)
                        self.assertLessEqual(
                            panel.getX() + width * panel.getSx(),
                            aspect + 1e-6,
                        )
                        self.assertLessEqual(panel.getZ(), 1.0 + 1e-6)
                        self.assertGreaterEqual(
                            panel.getZ() - height * panel.getSz(),
                            -1.0 - 1e-6,
                        )
                self.assertAlmostEqual(
                    hud._target_name["text_scale"][0] * hud._layout_scale,
                    0.048,
                )
                hud.destroy()
                hud = None
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_label_glyph_widths_fit_panel_interiors_at_supported_aspects(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(
                base.aspect2d,
                base.loader,
                PROJECT_ROOT,
                ui_scale=2.0,
                text_scale=2.0,
            )
            hud.update(
                "Interceptor-Mk1 with an unusually long player name",
                DamageableState(99999.9, 88888.8, 99999.9, 88888.8),
                TargetObject(
                    id="target",
                    name="A target name much wider than the status panel",
                    category="enemy",
                    position=(0.0, 0.0, 0.0),
                    collision_radius=1.0,
                    damage_state=DamageableState(99999.9, 88888.8, 99999.9, 88888.8),
                ),
            )

            for aspect in (16 / 9, 4 / 3, 0.55, 640 / 4320):
                hud.layout(aspect, 4320 if aspect == 640 / 4320 else 720)
                for label, base_scale, max_width in hud._text_labels:
                    glyph_width = label.component("text0").node().getWidth()
                    rendered_local_width = glyph_width * label["text_scale"][0]
                    self.assertLessEqual(
                        rendered_local_width,
                        max_width + 1e-6,
                        msg=f"{label['text']!r} exceeds its panel interior at aspect {aspect}",
                    )
                    if aspect >= 0.55:
                        self.assertGreaterEqual(
                            label["text_scale"][0] * label.getParent().getSx(),
                            hud.MIN_TEXT_SCALE - 1e-6,
                            msg=f"{label['text']!r} falls below the shared minimum at aspect {aspect}",
                        )

            hud.layout(16 / 9)
            title = hud._text_labels[0][0]
            self.assertAlmostEqual(
                title["text_scale"][0] * hud._layout_scale,
                hud._text_labels[0][1] * 2,
            )
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_direct_gui_displays_and_updates_actual_status(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)
            player = DamageableState(75.0, 42.5, 100.0, 80.0)
            target_status = DamageableState(0.0, 17.0, 60.0, 30.0)
            target = TargetObject(
                id="enemy-01",
                name="Test Target",
                category="enemy",
                position=(0.0, 0.0, 0.0),
                collision_radius=1.0,
                damage_state=target_status,
            )

            hud.update("Interceptor-Mk1", player, target, speed=123.8)

            self.assertEqual(hud._player_speed["text"], "123")
            self.assertTrue(hud._player_speed["text"].isdigit())
            self.assertEqual(hud._player_shield["visible_count"], round(hud._player_shield["count"] * 0.75))
            self.assertIsNone(hud._player_shield["value"])
            self.assertIsNone(hud._player_hull["value"])
            self.assertFalse(any(
                label.getParent() == hud._player_panel for label, _, _ in hud._text_labels
            ))
            self.assertEqual(
                hud._player_hull["visible_count"],
                round(hud._player_hull["count"] * 42.5 / 80.0),
            )
            self.assertTrue(all(not tile.isHidden() for tile in hud._player_hull["tiles"][:hud._player_hull["visible_count"]]))
            self.assertTrue(all(tile.isHidden() for tile in hud._player_hull["tiles"][hud._player_hull["visible_count"] :]))
            self.assertEqual(hud._player_hull["tiles"][0]["image"], hud._bar_textures["Red"])
            self.assertEqual(hud._target_name["text"], "Test Target")
            self.assertFalse(hud._target_panel.isHidden())
            self.assertEqual(hud._target_shield["value"]["text"], "0.0 / 60.0")
            self.assertEqual(hud._target_shield["fill"]["frameSize"][1], 0)
            self.assertGreater(hud._target_hull["fill"]["frameSize"][1], 0)

            target.name = "A target name that is much too long for this panel"
            target.damage_state = None
            hud.update("Interceptor-Mk1", None, target)
            self.assertEqual(len(hud._target_name["text"]), StatusHud.MAX_NAME_LENGTH)
            self.assertTrue(hud._target_name["text"].endswith("..."))
            self.assertEqual(hud._target_shield["value"]["text"], "--")
            self.assertEqual(hud._target_hull["value"]["text"], "--")

            hud.update("Interceptor-Mk1", player, None)
            self.assertTrue(hud._target_panel.isHidden())
            self.assertEqual(hud._target_shield["value"]["text"], "--")
            self.assertEqual(hud._target_hull["fill"]["frameSize"][1], 0)

            target.damage_state = DamageableState(0.001, 0.001, 100.0, 100.0)
            hud.update("Interceptor-Mk1", player, target)
            self.assertGreater(hud._target_hull["fill"]["frameSize"][1], 0)
            self.assertEqual(hud._target_hull["segments"][1].isHidden(), True)

            target.damage_state = DamageableState(100.0, 100.0, 100.0, 100.0)
            hud.update("Interceptor-Mk1", player, target)
            self.assertEqual(hud._target_hull["fill"]["frameSize"][1], hud.BAR_WIDTH)
            self.assertTrue(all(not segment.isHidden() for segment in hud._target_hull["segments"]))

            target.damage_state = None
            hud.update("Interceptor-Mk1", None, target)
            self.assertTrue(hud._player_shield["track"].isHidden())
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_unavailable_status_is_not_displayed_as_zero(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)
            hud.update(None, None, None)

            self.assertTrue(hud._target_panel.isHidden())
            self.assertIsNone(hud._player_shield["value"])
            self.assertIsNone(hud._player_hull["value"])
            self.assertEqual(hud._player_shield["fill"]["frameSize"][1], 0)
            self.assertTrue(hud._player_shield["track"].isHidden())
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_player_energy_tiles_follow_live_state_and_distinguish_unavailable(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)
            player = DamageableState(
                100, 100, 100, 100, energy=100.0, maximum_energy=100.0
            )
            row = hud._player_energy

            hud.update(None, player, None)
            self.assertFalse(row["unavailable"])
            self.assertEqual(row["ratio"], 1.0)
            self.assertEqual(row["visible_count"], row["count"])
            self.assertTrue(all(not tile.isHidden() for tile in row["tiles"][:row["count"]]))

            player.energy = 25.0
            hud.update(None, player, None)
            self.assertEqual(row["ratio"], 0.25)
            self.assertEqual(row["visible_count"], round(row["count"] * 0.25))
            self.assertTrue(all(not tile.isHidden() for tile in row["tiles"][:row["visible_count"]]))
            self.assertTrue(all(tile.isHidden() for tile in row["tiles"][row["visible_count"]:row["count"]]))

            player.energy = 0.0
            hud.update(None, player, None)
            self.assertFalse(row["unavailable"])
            self.assertEqual(row["ratio"], 0.0)
            self.assertEqual(row["visible_count"], 0)
            self.assertFalse(row["track"].isHidden())
            self.assertTrue(all(tile.isHidden() for tile in row["tiles"][:row["count"]]))

            player.energy = 60.0
            hud.update(None, player, None)
            self.assertEqual(row["ratio"], 0.6)
            self.assertEqual(row["visible_count"], round(row["count"] * 0.6))

            for unavailable_state in (
                None,
                replace(player, energy=None),
                replace(player, maximum_energy=None),
            ):
                hud.update(None, unavailable_state, None)
                self.assertTrue(row["unavailable"])
                self.assertIsNone(row["ratio"])
                self.assertEqual(row["visible_count"], row["count"])
                self.assertFalse(row["track"].isHidden())
                self.assertTrue(all(not tile.isHidden() for tile in row["tiles"][:row["count"]]))
                self.assertTrue(all(tile.getColor().w < 1 for tile in row["tiles"][:row["count"]]))

            hud.update(
                None,
                DamageableState(100, 100, 100, 100, energy=0.0, maximum_energy=0.0),
                None,
            )
            self.assertFalse(row["unavailable"])
            self.assertEqual(row["ratio"], 0.0)
            self.assertEqual(row["visible_count"], 0)
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_player_tiles_pixel_spacing_speed_panel_and_opacity(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT, panel_opacity=0.35)
            hud.update(None, DamageableState(100, 100, 100, 100), None, speed=888)
            energy_tiles = hud._player_energy["tiles"]
            self.assertIsNone(hud._player_energy["ratio"])
            self.assertFalse(hud._player_energy["track"].isHidden())
            self.assertEqual(energy_tiles[0]["image"], hud._bar_textures["Yellow"])
            self.assertEqual(hud._player_energy["visible_count"], hud._player_energy["count"])
            self.assertTrue(all(not tile.isHidden() for tile in energy_tiles[:hud._player_energy["count"]]))
            self.assertTrue(all(tile.getColor().w < 1 for tile in energy_tiles[:hud._player_energy["count"]]))
            self.assertTrue(all(tile.getColor().w == 1 for tile in hud._player_shield["tiles"]))
            for panel_name in ("player-status", "player-speed", "target-status"):
                self.assertAlmostEqual(
                    hud._panel_image_nodes[panel_name].getColor().w,
                    0.35,
                    places=2,
                )

            tile_counts = []
            for aspect, height in ((16 / 9, 720), (16 / 10, 800), (4 / 3, 768), (0.55, 720)):
                width = round(aspect * height)
                hud.layout(aspect, height)
                hud.update(None, DamageableState(100, 50, 100, 100), None, speed=888)
                scale = hud._player_panel.getSx()
                pixels_per_unit = width / (2 * aspect)
                tile = hud._player_shield["tiles"][0]
                tile_width_px = 2 * tile["image_scale"][0] * scale * pixels_per_unit
                self.assertGreaterEqual(tile_width_px, hud.TILE_WIDTH_PX - 0.01)
                self.assertLessEqual(
                    tile_width_px,
                    hud.TILE_WIDTH_PX + hud.TILE_GAP_PX,
                )
                self.assertAlmostEqual(
                    2 * tile["image_scale"][2] * scale * height / 2,
                    hud.TILE_HEIGHT_PX,
                    delta=0.01,
                )
                track = hud._player_shield["track"]
                first_left = (
                    track.getX(hud._player_panel)
                    + tile.getX(track)
                    + tile["image_pos"][0]
                    - tile["image_scale"][0]
                )
                last_tile = hud._player_shield["tiles"][hud._player_shield["count"] - 1]
                last_right = (
                    track.getX(hud._player_panel)
                    + last_tile.getX(track)
                    + last_tile["image_pos"][0]
                    + last_tile["image_scale"][0]
                )
                self.assertAlmostEqual(
                    first_left * scale * pixels_per_unit,
                    hud.PLAYER_INSET_PX,
                    delta=0.01,
                )
                self.assertAlmostEqual(
                    (hud.PLAYER_PANEL_WIDTH - last_right) * scale * pixels_per_unit,
                    hud.PLAYER_INSET_PX,
                    delta=0.01,
                )
                for first, second in zip(
                    hud._player_shield["tiles"],
                    hud._player_shield["tiles"][1:],
                ):
                    gap_local = (
                        second.getX(track)
                        - first.getX(track)
                        - first["image_scale"][0]
                        - second["image_scale"][0]
                    )
                    self.assertAlmostEqual(
                        gap_local * scale * pixels_per_unit,
                        hud.TILE_GAP_PX,
                        delta=0.01,
                    )
                tile_counts.append(hud._player_shield["count"])

                panel_bottom_z = (
                    hud._player_panel.getZ()
                    + hud._player_panel.getSz() * float(hud._player_panel["frameSize"][2])
                )
                self.assertAlmostEqual(
                    (panel_bottom_z + 1.0) * height / 2,
                    hud.PLAYER_INSET_PX,
                    delta=0.01,
                )
                self.assertGreater(hud._player_hull["count"], 0)
                self.assertEqual(
                    hud._player_energy["count"],
                    hud._player_shield["count"],
                )
                self.assertEqual(
                    hud._player_energy["count"],
                    hud._player_hull["count"],
                )
                self.assertEqual(
                    hud._player_energy["track"]["frameSize"][1],
                    hud._player_shield["track"]["frameSize"][1],
                )
                self.assertEqual(
                    hud._player_energy["track"]["frameSize"][1],
                    hud._player_hull["track"]["frameSize"][1],
                )
                self.assertEqual(
                    hud._player_shield["visible_count"],
                    hud._player_shield["count"],
                )
                self.assertEqual(
                    hud._player_energy["visible_count"],
                    hud._player_energy["count"],
                )
                self.assertEqual(
                    hud._player_hull["visible_count"],
                    round(hud._player_hull["count"] / 2),
                )
                panel_gap_px = (
                    hud._speed_panel.getX()
                    - hud._player_panel.getX()
                    - hud.PLAYER_PANEL_WIDTH * scale
                ) * pixels_per_unit
                self.assertAlmostEqual(panel_gap_px, hud.TILE_GAP_PX, delta=0.01)
                self.assertAlmostEqual(
                    hud._speed_panel.getSz() * -float(hud._speed_panel["frameSize"][2]),
                    hud._player_panel.getSz() * -float(hud._player_panel["frameSize"][2]),
                    delta=0.001,
                )
                text_component = hud._player_speed.component("text0")
                text_component.node()
                hud._player_speed["text_scale"]
                hud._player_speed["text_pos"]
                glyph_bounds = hud._speed_glyph_bounds()
                glyph_min_z, glyph_max_z = glyph_bounds
                speed_glyph_height_px = (glyph_max_z - glyph_min_z) * scale * pixels_per_unit
                speed_panel_height_px = (
                    hud._speed_panel.getSz()
                    * -float(hud._speed_panel["frameSize"][2])
                    * height / 2
                )
                speed_inset = hud.PLAYER_INSET_PX / (scale * pixels_per_unit)
                self.assertGreaterEqual(
                    glyph_min_z,
                    float(hud._speed_panel["frameSize"][2]) + speed_inset - 1e-6,
                )
                self.assertLessEqual(
                    glyph_max_z,
                    -speed_inset + 1e-6,
                )
                self.assertGreaterEqual(
                    speed_panel_height_px,
                    speed_glyph_height_px + 2 * hud.PLAYER_INSET_PX - 0.01,
                )
                self.assertEqual(hud._player_speed["text"], "888")

            self.assertGreater(tile_counts[0], tile_counts[2])
            hud.update(None, DamageableState(0, 0, 100, 100), None)
            self.assertEqual(hud._player_shield["visible_count"], 0)
            self.assertEqual(hud._player_hull["visible_count"], 0)
            self.assertTrue(all(tile.isHidden() for tile in hud._player_shield["tiles"]))
            hud.update(None, DamageableState(100, 100, 100, 100), None)
            self.assertEqual(
                hud._player_shield["visible_count"],
                hud._player_shield["count"],
            )
            self.assertTrue(
                all(not tile.isHidden() for tile in hud._player_shield["tiles"][:hud._player_shield["count"]])
            )
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_player_rows_and_speed_bounds_survive_sequential_resizes(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)
            player = DamageableState(100, 100, 100, 100)
            resize_cases = (
                (1920, 1080),
                (1024, 768),
                (640, 480),
                (1920, 1080),
            )

            for width, height in resize_cases:
                aspect = width / height
                for speed in (0, 888, 888888):
                    hud.update(None, player, None, speed=speed)
                    hud.layout(aspect, height)

                    scale = hud._player_panel.getSx()
                    pixels_per_unit = height / 2
                    panel_height = -float(hud._player_panel["frameSize"][2])
                    self.assertEqual(hud._player_speed["text"], str(speed))
                    self.assertAlmostEqual(
                        hud._speed_panel.getSz() * -float(hud._speed_panel["frameSize"][2]),
                        hud._player_panel.getSz() * panel_height,
                        delta=1e-6,
                    )
                    self.assertAlmostEqual(
                        hud._player_panel.getX(),
                        -hud.PLAYER_PANEL_WIDTH * scale / 2,
                        delta=1e-6,
                    )
                    self.assertAlmostEqual(
                        hud._speed_panel.getX(),
                        hud._player_panel.getX()
                        + hud.PLAYER_PANEL_WIDTH * scale
                        + hud.TILE_GAP_PX / pixels_per_unit,
                        delta=1e-6,
                    )
                    self.assertAlmostEqual(
                        hud._target_panel.getX()
                        + hud.TARGET_PANEL_WIDTH * hud._target_panel.getSx(),
                        aspect - 0.045,
                        delta=1e-6,
                    )

                    panel_bottom_z = (
                        hud._player_panel.getZ()
                        + hud._player_panel.getSz() * float(hud._player_panel["frameSize"][2])
                    )
                    self.assertAlmostEqual(
                        (panel_bottom_z + 1.0) * pixels_per_unit,
                        hud.PLAYER_INSET_PX,
                        delta=0.01,
                    )

                    rows = (hud._player_energy, hud._player_shield, hud._player_hull)
                    self.assertEqual(
                        [row["color"] for row in rows],
                        ["Yellow", "Blue", "Red"],
                    )
                    row_bounds = []
                    for row in rows:
                        track = row["track"]
                        top_px = -track.getZ(hud._player_panel) * scale * pixels_per_unit
                        bottom_px = -(
                            track.getZ(hud._player_panel)
                            + float(track["frameSize"][2])
                        ) * scale * pixels_per_unit
                        row_bounds.append((top_px, bottom_px))
                    top_inset_px = row_bounds[0][0]
                    bottom_inset_px = panel_height * scale * pixels_per_unit - row_bounds[2][1]
                    self.assertGreaterEqual(top_inset_px, hud.PLAYER_INSET_PX - 0.01)
                    self.assertGreaterEqual(bottom_inset_px, hud.PLAYER_INSET_PX - 0.01)
                    self.assertAlmostEqual(top_inset_px, bottom_inset_px, delta=0.01)
                    self.assertAlmostEqual(
                        row_bounds[1][0] - row_bounds[0][1],
                        hud.PLAYER_ROW_GAP_PX,
                        delta=0.01,
                    )
                    self.assertAlmostEqual(
                        row_bounds[2][0] - row_bounds[1][1],
                        hud.PLAYER_ROW_GAP_PX,
                        delta=0.01,
                    )
                    text_component = hud._player_speed.component("text0")
                    text_node = text_component.node()
                    text_scale = hud._player_speed["text_scale"]
                    text_pos = hud._player_speed["text_pos"]
                    glyph_min_x = hud._player_speed.getX() + text_pos[0]
                    glyph_max_x = glyph_min_x + text_node.getWidth() * text_scale[0]
                    glyph_bounds = hud._speed_glyph_bounds()
                    glyph_min_z, glyph_max_z = glyph_bounds
                    speed_glyph_height_px = (
                        (glyph_max_z - glyph_min_z) * scale * pixels_per_unit
                    )
                    speed_width = float(hud._speed_panel["frameSize"][1])
                    speed_height = -float(hud._speed_panel["frameSize"][2])
                    self.assertAlmostEqual(
                        (glyph_min_z + glyph_max_z) / 2,
                        -speed_height / 2,
                        delta=1e-6,
                    )
                    inset = hud.PLAYER_INSET_PX / (scale * pixels_per_unit)
                    self.assertGreaterEqual(
                        glyph_min_x,
                        inset - 1e-6,
                    )
                    self.assertLessEqual(glyph_max_x, speed_width - inset + 1e-6)
                    self.assertGreaterEqual(glyph_min_z, -speed_height + inset - 1e-6)
                    self.assertLessEqual(glyph_max_z, -inset + 1e-6)
                    lower_padding_px = (glyph_min_z + speed_height) * scale * pixels_per_unit
                    upper_padding_px = -glyph_max_z * scale * pixels_per_unit
                    self.assertGreaterEqual(lower_padding_px, hud.PLAYER_INSET_PX - 0.01)
                    self.assertAlmostEqual(lower_padding_px, upper_padding_px, delta=0.01)
                    expected_panel_height_px = max(
                        3 * hud.TILE_HEIGHT_PX
                        + 2 * hud.PLAYER_ROW_GAP_PX
                        + 2 * hud.PLAYER_INSET_PX,
                        speed_glyph_height_px + 2 * hud.PLAYER_INSET_PX,
                    )
                    self.assertAlmostEqual(
                        panel_height * scale * pixels_per_unit,
                        expected_panel_height_px,
                        delta=0.01,
                    )

                    panel_gap_px = (
                        hud._speed_panel.getX()
                        - hud._player_panel.getX()
                        - hud.PLAYER_PANEL_WIDTH * scale
                    ) * pixels_per_unit
                    self.assertAlmostEqual(panel_gap_px, hud.TILE_GAP_PX, delta=0.01)
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_speed_glyph_stays_centered_when_updated_without_layout(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)
            player = DamageableState(100, 100, 100, 100)
            hud.update(None, player, None, speed=0)
            hud.layout(16 / 9, 1080)
            row_counts = tuple(
                row["count"]
                for row in (hud._player_energy, hud._player_shield, hud._player_hull)
            )
            speed_position = hud._player_speed.getPos()
            speed_scale = hud._player_speed["text_scale"]
            speed_panel_size = hud._speed_panel["frameSize"]

            for speed in (0, 888, 888888):
                hud.update(None, player, None, speed=speed)

                glyph_bounds = hud._speed_glyph_bounds()
                self.assertIsNotNone(glyph_bounds)
                glyph_min_z, glyph_max_z = glyph_bounds
                panel_height = -float(hud._speed_panel["frameSize"][2])
                inset = hud.PLAYER_INSET_PX / (
                    hud._speed_panel.getSz() * 1080 / 2
                )

                self.assertEqual(hud._player_speed["text"], str(speed))
                self.assertEqual(hud._player_speed.getPos(), speed_position)
                self.assertEqual(hud._player_speed["text_scale"], speed_scale)
                self.assertEqual(hud._speed_panel["frameSize"], speed_panel_size)
                self.assertAlmostEqual(
                    (glyph_min_z + glyph_max_z) / 2,
                    -panel_height / 2,
                    delta=1e-6,
                )
                self.assertGreaterEqual(glyph_min_z, -panel_height + inset - 1e-6)
                self.assertLessEqual(glyph_max_z, -inset + 1e-6)
                self.assertEqual(
                    tuple(
                        row["count"]
                        for row in (hud._player_energy, hud._player_shield, hud._player_hull)
                    ),
                    row_counts,
                )
                self.assertIsNone(hud._player_energy["ratio"])
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_headless_runtime_does_not_create_hud_and_closes_cleanly(self) -> None:
        with patch("game.runtime.loadPrcFileData") as load_prc:
            runtime = GameRuntime(headless=True)
        try:
            self.assertIsNone(runtime.hud)
            runtime._update_hud()
            self.assertIsNone(runtime.hud)
            startup_settings = next(
                data
                for name, data in (call.args for call in load_prc.call_args_list)
                if name == "spacegame-startup-settings"
            )
            self.assertIn(
                f"win-size {runtime.user_config.resolution_width} {runtime.user_config.resolution_height}",
                startup_settings,
            )
            self.assertIn(
                f"fullscreen {'#t' if runtime.user_config.window_mode == 'fullscreen' else '#f'}",
                startup_settings,
            )
            self.assertIn(
                f"undecorated {'#t' if runtime.user_config.window_mode == 'borderless' else '#f'}",
                startup_settings,
            )
        finally:
            runtime.close_runtime()

    def test_runtime_forwards_actual_velocity_magnitude_to_hud(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            hud = Mock()
            runtime.hud = hud
            runtime.flight_state.velocity = Vec3(3, 4, 0)

            runtime._update_hud()

            self.assertEqual(hud.update.call_args.kwargs["speed"], 5.0)
        finally:
            runtime.close_runtime()

    def test_weapon_panel_toggles_mounts_and_stays_within_viewport(self) -> None:
        base = ShowBase(windowType="none")
        hud = None
        try:
            hud = StatusHud(base.aspect2d, base.loader, PROJECT_ROOT)
            toggles = []
            hud.update_weapon_mounts(
                (("weapon_forward_01_S", "Blaster Mk1 | Forward 01 S", True),
                 ("weapon_turret_01_S", "Sentinel Mk1 | Turret 01 S", True)),
                lambda mount_id, active: toggles.append((mount_id, active)),
            )

            hud._weapon_controls["weapon_forward_01_S"].commandFunc(None)

            self.assertEqual(toggles, [("weapon_forward_01_S", False)])
            self.assertTrue(hud.pointer_over_weapon_panel((0.95, -0.7)))
            for aspect in (16 / 9, 4 / 3, 0.55):
                hud.layout(aspect, 720)
                self.assertGreaterEqual(hud._weapon_panel.getX(), -aspect - 1e-6)
                self.assertLessEqual(
                    hud._weapon_panel.getX()
                    + hud._weapon_panel.getSx() * hud._weapon_panel["frameSize"][1],
                    aspect + 1e-6,
                )
                self.assertGreaterEqual(
                    hud._weapon_panel.getZ()
                    + hud._weapon_panel.getSz() * hud._weapon_panel["frameSize"][2],
                    -1.0 - 1e-6,
                )
        finally:
            if hud is not None:
                hud.destroy()
            base.destroy()

    def test_runtime_forwards_panel_opacity_to_hud(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            runtime.user_config = replace(runtime.user_config, panel_opacity=0.42)
            with patch("game.runtime.StatusHud") as hud_factory:
                runtime._initialize_hud()
            self.assertEqual(hud_factory.call_args.kwargs["panel_opacity"], 0.42)
        finally:
            runtime.close_runtime()

    def test_hud_text_is_twice_baseline_independent_of_text_scale(self) -> None:
        base = ShowBase(windowType="none")
        huds = []
        try:
            for text_scale in (0.5, 1.0, 2.0):
                hud = StatusHud(
                    base.aspect2d,
                    base.loader,
                    PROJECT_ROOT,
                    text_scale=text_scale,
                )
                huds.append(hud)
                title, baseline_scale, _ = hud._text_labels[0]
                self.assertAlmostEqual(
                    title["text_scale"][0] * hud._layout_scale,
                    baseline_scale * 2,
                )
        finally:
            for hud in huds:
                hud.destroy()
            base.destroy()

    def test_hud_initialization_failure_closes_runtime(self) -> None:
        runtime = GameRuntime(headless=True)
        try:
            with (
                patch(
                    "game.runtime.StatusHud",
                    side_effect=RuntimeError("missing HUD asset"),
                ),
                patch.object(runtime, "close_runtime") as close_runtime,
                self.assertRaisesRegex(RuntimeError, "missing HUD asset"),
            ):
                runtime._initialize_hud()

            close_runtime.assert_called_once_with()
        finally:
            runtime.close_runtime()


if __name__ == "__main__":
    unittest.main()
