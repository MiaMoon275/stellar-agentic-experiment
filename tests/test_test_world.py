import unittest

from panda3d.core import NodePath, PandaNode, Vec3

from game.highway_geometry import RouteGate, build_route
from game.test_world import (
    SCALE_CUBES,
    TEST_OBJECTS,
    WORLD_BOUNDS,
    build_highway_route_debug,
    build_test_world,
)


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

    def test_highway_debug_route_draws_the_entire_sampled_curve(self) -> None:
        parent = NodePath(PandaNode("debug-parent"))
        samples = build_route((
            RouteGate((0.0, 0.0, 0.0), (0.0, 0.0, 0.0)),
            RouteGate((100.0, 0.0, 0.0), (180.0, 0.0, 0.0)),
        ), samples_per_segment=8)
        line = build_highway_route_debug(parent, samples)
        self.assertEqual(line.getName(), "highway-route-sampled-centerline")
        geom_node = line.node()
        self.assertEqual(geom_node.getNumGeoms(), 1)
        geom = geom_node.getGeom(0)
        self.assertEqual(geom.getVertexData().getNumRows(), len(samples))


if __name__ == "__main__":
    unittest.main()
