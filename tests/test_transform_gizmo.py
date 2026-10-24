import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "map-editor"))

from transform_gizmo import (
    GIZMO_HIT_TOLERANCE_PIXELS,
    GIZMO_LINE_HALF_WIDTH_PIXELS,
    ProjectedSegment,
    clip_segment_to_rect,
    pick_gizmo_handle,
    point_segment_distance,
    ray_axis_parameter,
    ray_plane_intersection,
    signed_angle_between,
    visible_gizmo_axes,
)


class TransformGizmoGeometryTests(unittest.TestCase):
    def test_fixed_view_axis_visibility_matches_transform_mode(self):
        expected = {
            ("top", False): ("x", "y"),
            ("top", True): ("z",),
            ("front", False): ("x", "z"),
            ("front", True): ("y",),
            ("side", False): ("y", "z"),
            ("side", True): ("x",),
            ("free", False): ("x", "y", "z"),
            ("free", True): ("x", "y", "z"),
        }
        for view_mode, rotating in expected:
            with self.subTest(view=view_mode, rotate=rotating):
                self.assertEqual(
                    visible_gizmo_axes(view_mode, rotating),
                    expected[(view_mode, rotating)],
                )

    def test_segment_hit_tolerance_includes_endpoints_and_is_symmetric(self):
        segment = ProjectedSegment(
            "translate:x", (10.0, 20.0), (100.0, 20.0), 5.0, 2
        )
        tolerance = GIZMO_HIT_TOLERANCE_PIXELS + GIZMO_LINE_HALF_WIDTH_PIXELS
        for point in ((10.0 - tolerance, 20.0), (55.0, 20.0 - tolerance),
                      (100.0 + tolerance, 20.0), (55.0, 20.0 + tolerance)):
            with self.subTest(point=point):
                self.assertEqual(pick_gizmo_handle(point, (segment,)).handle_id,
                                 "translate:x")
        outside = tolerance + 0.01
        self.assertIsNone(
            pick_gizmo_handle((55.0, 20.0 + outside), (segment,))
        )

    def test_explicit_handle_marker_wins_over_overlapping_shaft(self):
        shaft = ProjectedSegment(
            "translate:x", (0.0, 0.0), (50.0, 0.0), 5.0, 2
        )
        head = ProjectedSegment(
            "translate:y", (25.0, -5.0), (25.0, 5.0), 4.0, 0
        )
        hit = pick_gizmo_handle((25.0, 0.0), (shaft, head))
        self.assertEqual(hit.handle_id, "translate:y")

    def test_ring_segment_midpoints_are_pickable_between_sparse_samples(self):
        segments = []
        radius = 80.0
        for index in range(64):
            angle0 = math.tau * index / 64
            angle1 = math.tau * (index + 1) / 64
            segments.append(ProjectedSegment(
                "rotate:z",
                (100 + radius * math.cos(angle0), 100 + radius * math.sin(angle0)),
                (100 + radius * math.cos(angle1), 100 + radius * math.sin(angle1)),
                10.0,
                2,
                angle0,
                angle1,
            ))
        for index in (3, 11, 19, 27, 35, 43, 51, 59):
            segment = segments[index]
            midpoint = (
                (segment.start[0] + segment.end[0]) * 0.5,
                (segment.start[1] + segment.end[1]) * 0.5,
            )
            with self.subTest(segment=index):
                hit = pick_gizmo_handle(midpoint, tuple(segments))
                self.assertEqual(hit.handle_id, "rotate:z")
                self.assertAlmostEqual(hit.segment_fraction, 0.5, places=2)

    def test_center_handle_is_compact_and_hidden_when_not_supplied(self):
        self.assertEqual(
            pick_gizmo_handle((5.0, 0.0), (), center=(0.0, 0.0)).handle_id,
            "translate:view-plane",
        )
        self.assertIsNone(pick_gizmo_handle((0.0, 0.0), ()))

    def test_viewport_clipping_rejects_outside_lines_and_clips_crossing_lines(self):
        self.assertIsNone(clip_segment_to_rect((-20.0, -5.0), (-5.0, -20.0), 100, 100))
        clipped = clip_segment_to_rect((-20.0, 50.0), (120.0, 50.0), 100, 100)
        self.assertEqual(clipped, ((0.0, 50.0), (100.0, 50.0)))

    def test_ray_axis_parameter_is_stable_and_rejects_parallel_axes(self):
        self.assertAlmostEqual(
            ray_axis_parameter((0, 0, 10), (0, 0, -1), (0, 0, 0), (1, 0, 0)),
            0.0,
        )
        self.assertIsNone(
            ray_axis_parameter((0, 0, 10), (0, 0, -1), (0, 0, 0), (0, 0, 1))
        )
        shallow_ray = (math.sin(math.radians(5)), 0, -math.cos(math.radians(5)))
        self.assertIsNone(
            ray_axis_parameter(
                (0, 0, 10), shallow_ray, (0, 0, 0), (0, 0, 1)
            )
        )

    def test_ray_plane_intersection_and_signed_rotation_direction(self):
        point = ray_plane_intersection(
            (0, 0, 10), (0, 0, -1), (0, 0, 0), (0, 0, 1)
        )
        self.assertEqual(point, (0.0, 0.0, 0.0))
        self.assertIsNone(
            ray_plane_intersection(
                (0, 0, 10), (1, 0, 0), (0, 0, 0), (0, 0, 1)
            )
        )
        self.assertIsNone(
            ray_plane_intersection(
                (0, 0, 10), (1, 0, 0.001), (0, 0, 0), (0, 0, 1)
            )
        )
        self.assertAlmostEqual(
            signed_angle_between((1, 0, 0), (0, 1, 0), (0, 0, 1)),
            math.pi / 2,
        )


if __name__ == "__main__":
    unittest.main()
