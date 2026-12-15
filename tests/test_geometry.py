import unittest

from app.vision.geometry import (
    bounding_box_center,
    boxes_overlap,
    center_in_any_polygon,
    crosses_line,
    intersection_over_union,
    point_in_polygon,
    point_line_side,
    segments_intersect,
)


class PointInPolygonTests(unittest.TestCase):
    SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]

    def test_inside(self):
        self.assertTrue(point_in_polygon((5.0, 5.0), self.SQUARE))

    def test_outside(self):
        self.assertFalse(point_in_polygon((15.0, 5.0), self.SQUARE))

    def test_vertex_counts_as_inside(self):
        self.assertTrue(point_in_polygon((0.0, 0.0), self.SQUARE))

    def test_empty_polygon(self):
        self.assertFalse(point_in_polygon((1.0, 1.0), []))

    def test_too_few_points(self):
        self.assertFalse(point_in_polygon((1.0, 1.0), [(0.0, 0.0), (1.0, 1.0)]))

    def test_concave_polygon(self):
        # "House with a notch": bottom edge is an inverted V peaking at (5,5),
        # so points below the peak are outside and above it are inside.
        concave = [(0.0, 0.0), (5.0, 5.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        self.assertFalse(point_in_polygon((5.0, 2.0), concave))
        self.assertTrue(point_in_polygon((5.0, 8.0), concave))


class BoundingBoxTests(unittest.TestCase):
    def test_center(self):
        x, y = bounding_box_center([0.0, 0.0, 10.0, 20.0])
        self.assertEqual((x, y), (5.0, 10.0))

    def test_boxes_overlap_true(self):
        self.assertTrue(boxes_overlap([0.0, 0.0, 5.0, 5.0], [3.0, 3.0, 8.0, 8.0]))

    def test_boxes_overlap_false(self):
        self.assertFalse(boxes_overlap([0.0, 0.0, 2.0, 2.0], [5.0, 5.0, 8.0, 8.0]))

    def test_iou_full_overlap(self):
        self.assertAlmostEqual(intersection_over_union([0.0, 0.0, 5.0, 5.0], [0.0, 0.0, 5.0, 5.0]), 1.0)

    def test_iou_no_overlap(self):
        self.assertEqual(intersection_over_union([0.0, 0.0, 2.0, 2.0], [5.0, 5.0, 8.0, 8.0]), 0.0)

    def test_center_in_any_polygon(self):
        square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        self.assertTrue(center_in_any_polygon([4.0, 4.0, 6.0, 6.0], [square]))
        self.assertFalse(center_in_any_polygon([40.0, 40.0, 60.0, 60.0], [square]))


class LineCrossingTests(unittest.TestCase):
    HORIZONTAL = [(0.0, 5.0), (10.0, 5.0)]

    def test_point_line_side_sign(self):
        # Points above the horizontal line are on one side, below on the other.
        self.assertLess(point_line_side((5.0, 2.0), *self.HORIZONTAL), 0)
        self.assertGreater(point_line_side((5.0, 8.0), *self.HORIZONTAL), 0)

    def test_point_on_line_side_zero(self):
        self.assertEqual(point_line_side((7.0, 5.0), *self.HORIZONTAL), 0.0)

    def test_crosses_line_true(self):
        self.assertTrue(crosses_line((5.0, 2.0), (5.0, 8.0), *self.HORIZONTAL))

    def test_no_cross_same_side(self):
        self.assertFalse(crosses_line((2.0, 2.0), (5.0, 3.0), *self.HORIZONTAL))

    def test_no_cross_static(self):
        self.assertFalse(crosses_line((5.0, 2.0), (5.0, 2.0), *self.HORIZONTAL))

    def test_segments_intersect(self):
        self.assertTrue(segments_intersect((0, 0), (10, 10), (0, 10), (10, 0)))

    def test_segments_do_not_intersect(self):
        self.assertFalse(segments_intersect((0, 0), (10, 0), (0, 10), (10, 10)))

    def test_crossing_off_the_line_segment(self):
        # Movement crosses the infinite line but outside the drawn segment bounds.
        self.assertFalse(crosses_line((5.0, 2.0), (5.0, 8.0), (0.0, 5.0), (1.0, 5.0)))


if __name__ == "__main__":
    unittest.main()
