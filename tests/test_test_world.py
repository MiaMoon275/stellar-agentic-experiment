import unittest

from panda3d.core import NodePath, PandaNode, Vec3

from game.test_world import SCALE_CUBES, TEST_OBJECTS, WORLD_BOUNDS, build_test_world


class TestWorldTests(unittest.TestCase):
    def test_placeholder_objects_have_stable_categories_positions_and_hitboxes(self) -> None:
        object_ids = [item.id for item in TEST_OBJECTS]
        self.assertEqual(len(object_ids), len(set(object_ids)))
        self.assertEqual(
            {item.category for item in TEST_OBJECTS},
            {"enemy", "neutral", "stationary"},
        )
        for item in TEST_OBJECTS:
            self.assertGreater(item.collision_radius, 0.0)
            position = Vec3(*item.position)
            self.assertTrue(all(WORLD_BOUNDS[0][axis] < position[axis] < WORLD_BOUNDS[1][axis] for axis in range(3)))

    def test_world_build_repeats_the_same_marked_objects_and_scale_cubes(self) -> None:
        parent = NodePath(PandaNode("test-parent"))
        world_root, cube_ids = build_test_world(parent)

        self.assertEqual(cube_ids, tuple(spec[0] for spec in SCALE_CUBES))
        for item in TEST_OBJECTS:
            object_node = world_root.find(f"**/placeholder-{item.id}")
            self.assertFalse(object_node.isEmpty(), item.id)
            self.assertEqual(object_node.getPos(world_root), Vec3(*item.position))


if __name__ == "__main__":
    unittest.main()
