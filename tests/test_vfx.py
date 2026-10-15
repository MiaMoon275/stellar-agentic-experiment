import unittest

from panda3d.core import NodePath, Vec3

from game.vfx import MAX_TRANSIENT_VFX, VisualEffectManager


class VisualEffectManagerTests(unittest.TestCase):
    def test_flash_expires_and_reuses_its_pooled_nodes(self) -> None:
        parent = NodePath("test-scene")
        manager = VisualEffectManager(parent)
        color = (0.3, 0.8, 1.0, 1.0)

        self.assertTrue(manager.spawn_flash(Vec3(1, 2, 3), color, color, 1.0, 2.0, 0.5, 0.1, 1.0))
        self.assertEqual(manager.active_count, 1)
        manager.update(0.11)
        self.assertEqual(manager.active_count, 0)
        self.assertEqual(manager.pooled_count, 1)

        self.assertTrue(manager.spawn_flash(Vec3(0, 0, 0), color, color, 1.0, 2.0, 0.5, 1.0, 1.0))
        self.assertEqual(manager.active_count, 1)
        self.assertEqual(manager.pooled_count, 0)
        self.assertEqual(parent.findAllMatches("**/transient-vfx").getNumPaths(), 1)

        manager.cleanup()
        self.assertEqual(parent.findAllMatches("**/transient-vfx").getNumPaths(), 0)
        parent.removeNode()

    def test_flash_pool_has_a_hard_active_effect_limit(self) -> None:
        parent = NodePath("test-scene")
        manager = VisualEffectManager(parent)
        color = (1.0, 0.5, 0.2, 1.0)

        for _ in range(MAX_TRANSIENT_VFX):
            self.assertTrue(manager.spawn_flash(Vec3(0, 0, 0), color, color, 1.0, 1.5, 0.4, 0.4, 1.0))

        self.assertFalse(manager.spawn_flash(Vec3(0, 0, 0), color, color, 1.0, 1.5, 0.4, 0.4, 1.0))
        self.assertEqual(manager.active_count, MAX_TRANSIENT_VFX)
        manager.cleanup()
        parent.removeNode()

    def test_flash_shell_expands_using_profile_growth(self) -> None:
        parent = NodePath("test-scene")
        manager = VisualEffectManager(parent)
        color = (0.4, 0.8, 1.0, 1.0)
        manager.spawn_flash(Vec3(0, 0, 0), color, color, 1.0, 2.0, 0.5, 1.0, 1.0, growth_scale=2.0)

        manager.update(0.5)
        shell = parent.find("**/transient-vfx/**/vfx-shell")

        self.assertAlmostEqual(shell.getScale().x, 3.0)
        manager.cleanup()
        parent.removeNode()


if __name__ == "__main__":
    unittest.main()
