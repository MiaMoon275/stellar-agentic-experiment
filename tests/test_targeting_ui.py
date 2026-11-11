import unittest
from pathlib import Path

from direct.showbase.ShowBase import ShowBase
from panda3d.core import PerspectiveLens, Point2, Point3, Vec4

from game.target_system import TargetObject
from game.targeting_ui import TargetingDisplay

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TargetingDisplayTests(unittest.TestCase):
    def setUp(self):
        self.base = ShowBase(windowType="none")
        self.camera = self.base.render.attachNewNode("targeting-test-camera")
        self.camera.lookAt(self.base.render, Point3(0, 10, 0))
        self.lens = PerspectiveLens()
        self.display = TargetingDisplay(
            self.base.aspect2d,
            self.base.loader,
            self.base.render,
            PROJECT_ROOT,
            800,
            600,
            4 / 3,
        )

    def tearDown(self):
        self.display.destroy()
        self.base.destroy()

    @staticmethod
    def target(position=(0.0, 10.0, 0.0), radius=1.0):
        return TargetObject(
            id="target-1",
            name="Target",
            category="enemy",
            position=position,
            collision_radius=radius,
        )

    def update(self, target, point=None):
        if point is None:
            point = Point2(0, 0)
        self.display.update(target, self.camera, self.lens, point)

    def test_atlas_is_partitioned_into_four_independent_corner_textures(self):
        self.assertEqual(len(self.display._corner_textures), 4)
        sizes = {(texture.getXSize(), texture.getYSize()) for texture in self.display._corner_textures}
        self.assertEqual(len(sizes), 1)
        self.assertTrue(all(self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))

    def test_tint_position_and_visibility_are_independent_per_element(self):
        self.display.set_color("target_top_left", Vec4(1, 0, 0, 1))
        self.display.set_position("target_top_left", (0.2, 0.3))
        self.display.set_visible("target_top_left", True)

        self.assertEqual(self.display.elements["target_top_left"].getColorScale(), Vec4(1, 0, 0, 1))
        self.assertAlmostEqual(self.display.elements["target_top_left"].getX(), 0.2)
        self.assertAlmostEqual(self.display.elements["target_top_left"].getZ(), 0.3)
        self.assertFalse(self.display.elements["target_top_left"].isHidden())
        self.assertTrue(self.display.elements["target_top_right"].isHidden())

    def test_selected_target_uses_projection_sizing_and_configurable_minimum(self):
        self.display.destroy()
        self.display = TargetingDisplay(
            self.base.aspect2d,
            self.base.loader,
            self.base.render,
            PROJECT_ROOT,
            800,
            600,
            4 / 3,
            minimum_target_size_pixels=61.0,
        )
        self.update(self.target(radius=0.01))

        self.assertTrue(all(not self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))
        self.assertGreaterEqual(self.display.target_dimensions_pixels[0], 61.0)
        self.assertGreaterEqual(self.display.target_dimensions_pixels[1], 61.0)
        self.assertTrue(self.display.elements["offscreen"].isHidden())
        self.assertLess(
            self.display.elements["target_top_left"].getZ(),
            self.display.elements["target_bottom_left"].getZ(),
        )
        self.assertLess(
            self.display.elements["target_top_right"].getZ(),
            self.display.elements["target_bottom_right"].getZ(),
        )

        self.update(self.target(radius=1.0))
        distant_size = self.display.target_dimensions_pixels[0]
        self.update(self.target(position=(0.0, 5.0, 0.0), radius=1.0))
        self.assertGreater(self.display.target_dimensions_pixels[0], distant_size)

    def test_projection_uses_camera_space_after_camera_translation(self):
        self.camera.setPos(self.base.render, 5.0, 0.0, 0.0)
        self.camera.lookAt(self.base.render, Point3(5.0, 10.0, 0.0))
        self.display.update(self.target(position=(5.0, 10.0, 0.0)), self.camera, self.lens, None)

        visible, point, _ = self.display._project(Point3(5.0, 10.0, 0.0))

        self.assertTrue(visible)
        self.assertAlmostEqual(point.x, 0.0, places=5)
        self.assertAlmostEqual(point.y, 0.0, places=5)

    def test_offscreen_indicator_is_clamped_and_frame_hides_after_resize(self):
        self.update(self.target(position=(100.0, 10.0, 0.0)))
        self.display.layout(0.55, 330, 600)

        indicator = self.display.elements["offscreen"]
        self.assertFalse(indicator.isHidden())
        self.assertTrue(all(self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))
        self.assertLessEqual(abs(indicator.getX()), 0.55 - 2 * self.display.EDGE_PADDING_PIXELS / 600 + 1e-6)
        self.assertLessEqual(abs(indicator.getZ()), 1 - 2 * self.display.EDGE_PADDING_PIXELS / 600 + 1e-6)

        self.update(self.target())
        self.assertTrue(indicator.isHidden())
        self.assertTrue(all(not self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))

    def test_marker_keeps_projected_size_until_its_full_bounds_leave_view(self):
        self.lens.setFov(90)
        target = self.target(position=(9.8, 10.0, 9.8), radius=1.0)

        self.update(target)

        self.assertGreater(self.display.target_dimensions_pixels[0], self.display.minimum_target_size_pixels)
        self.assertGreater(self.display.target_dimensions_pixels[1], self.display.minimum_target_size_pixels)
        self.assertTrue(self.display.elements["offscreen"].isHidden())
        self.assertTrue(all(not self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))
        top_left = self.display.elements["target_top_left"]
        top_right = self.display.elements["target_top_right"]
        bottom_left = self.display.elements["target_bottom_left"]
        bottom_right = self.display.elements["target_bottom_right"]
        self.assertLess(top_left.getX(), top_right.getX())
        self.assertLess(bottom_left.getX(), bottom_right.getX())
        self.assertLess(top_left.getZ(), bottom_left.getZ())
        self.assertLess(top_right.getZ(), bottom_right.getZ())

        for position in (
            (9.8, 10.0, 0.0),
            (-9.8, 10.0, 0.0),
            (0.0, 10.0, 9.8),
            (0.0, 10.0, -9.8),
            (-9.8, 10.0, 9.8),
            (9.8, 10.0, -9.8),
            (-9.8, 10.0, -9.8),
        ):
            self.update(self.target(position=position, radius=1.0))
            self.assertTrue(self.display.elements["offscreen"].isHidden())
            self.assertTrue(all(not self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))

        self.update(self.target(position=(10.8, 10.0, 0.0), radius=1.0))

        self.assertTrue(self.display.elements["offscreen"].isHidden())
        self.assertTrue(all(not self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))

        self.update(self.target(position=(13.0, 10.0, 0.0), radius=1.0))

        self.assertFalse(self.display.elements["offscreen"].isHidden())
        self.assertTrue(all(self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))

        self.update(self.target())

        self.assertTrue(self.display.elements["offscreen"].isHidden())
        self.assertTrue(all(not self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))

    def test_target_behind_camera_uses_camera_relative_direction(self):
        self.lens.setFov(90)
        self.update(self.target(position=(5.0, -10.0, 0.0)))

        indicator = self.display.elements["offscreen"]
        self.assertFalse(indicator.isHidden())
        self.assertTrue(all(self.display.elements[name].isHidden() for name in self.display.CORNER_NAMES))
        self.assertGreater(indicator.getX(), 0.0)

        self.update(self.target(position=(5.0, -10.0, 4.0)))
        self.assertGreater(indicator.getX(), 0.0)
        self.assertGreater(indicator.getZ(), 0.0)

        self.update(self.target(position=(-5.0, -10.0, 0.0)))
        self.assertLess(indicator.getX(), 0.0)

        self.update(self.target(position=(0.0, -10.0, -4.0)))
        self.assertLess(indicator.getZ(), 0.0)

        self.update(self.target(position=(0.0, -10.0, 0.0)))
        self.assertGreater(indicator.getX(), 0.0)
        self.assertAlmostEqual(indicator.getZ(), 0.0, places=5)

    def test_reticle_lead_and_target_visibility_are_separate(self):
        self.update(self.target())
        self.assertFalse(self.display.elements["player_reticle"].isHidden())
        self.assertTrue(self.display.elements["lead"].isHidden())

        self.display.set_lead_intercept((1.0, 10.0, 0.0))
        self.assertFalse(self.display.elements["lead"].isHidden())
        self.display.set_visible("player_reticle", False)
        self.assertTrue(self.display.elements["player_reticle"].isHidden())
        self.assertFalse(self.display.elements["lead"].isHidden())
        self.display.set_lead_intercept(None)
        self.assertTrue(self.display.elements["lead"].isHidden())


if __name__ == "__main__":
    unittest.main()
