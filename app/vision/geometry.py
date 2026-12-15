from typing import List, Sequence, Tuple

Point = Tuple[float, float]


def point_in_polygon(point: Point, polygon: Sequence[Point]) -> bool:
    """Ray-casting point-in-polygon test.

    Returns True if `point` is inside the (possibly concave) polygon.
    Points on the edge are treated as inside. Empty polygons are False.
    """
    if len(polygon) < 3:
        return False

    x, y = point
    inside = False
    previous = polygon[-1]
    px_prev, py_prev = previous

    for current in polygon:
        px_cur, py_cur = current

        crosses = (py_cur > y) != (py_prev > y)
        if crosses:
            intersection_x = (px_prev - px_cur) * (y - py_cur) / (py_prev - py_cur) + px_cur
            if x < intersection_x:
                inside = not inside

        px_prev, py_prev = px_cur, py_cur

    return inside


def bounding_box_center(bbox: Sequence[float]) -> Point:
    """Center of a bbox given as [x1, y1, x2, y2]."""
    x1, y1, x2, y2 = bbox
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def boxes_overlap(first: Sequence[float], second: Sequence[float]) -> bool:
    """True if two bboxes [x1,y1,x2,y2] intersect (used for weapon-in-hand)."""
    ax1, ay1, ax2, ay2 = first
    bx1, by1, bx2, by2 = second
    return ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2


def intersection_over_union(first: Sequence[float], second: Sequence[float]) -> float:
    """IoU of two bboxes [x1,y1,x2,y2]. Returns 0.0 if no overlap."""
    ax1, ay1, ax2, ay2 = first
    bx1, by1, bx2, by2 = second

    overlap_x1 = max(ax1, bx1)
    overlap_y1 = max(ay1, by1)
    overlap_x2 = min(ax2, bx2)
    overlap_y2 = min(ay2, by2)

    overlap_width = max(0.0, overlap_x2 - overlap_x1)
    overlap_height = max(0.0, overlap_y2 - overlap_y1)
    overlap_area = overlap_width * overlap_height
    if overlap_area <= 0:
        return 0.0

    area_first = (ax2 - ax1) * (ay2 - ay1)
    area_second = (bx2 - bx1) * (by2 - by1)
    union_area = area_first + area_second - overlap_area
    if union_area <= 0:
        return 0.0

    return overlap_area / union_area


def center_in_any_polygon(bbox: Sequence[float], polygons: Sequence[Sequence[Point]]) -> bool:
    center = bounding_box_center(bbox)
    return any(point_in_polygon(center, polygon) for polygon in polygons)


def point_line_side(point: Point, line_a: Point, line_b: Point) -> float:
    """Signed perpendicular-ish distance of `point` from the directed line a->b.

    The sign tells which side of the line the point is on (positive = left of
    a->b, negative = right, ~0 = on the line). Used to reason about crossing.
    """
    px, py = point
    ax, ay = line_a
    bx, by = line_b
    return (bx - ax) * (py - ay) - (by - ay) * (px - ax)


def _orientation(p: Point, q: Point, r: Point) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def segments_intersect(p1: Point, p2: Point, p3: Point, p4: Point) -> bool:
    """True if the segment p1->p2 crosses the segment p3->p4.

    Collinear/touching cases count as NOT crossing (a person walking along the
    boundary line should not set the alarm off).
    """
    o1 = _orientation(p1, p2, p3)
    o2 = _orientation(p1, p2, p4)
    o3 = _orientation(p3, p4, p1)
    o4 = _orientation(p3, p4, p2)
    return (o1 > 0) != (o2 > 0) and (o3 > 0) != (o4 > 0)


def crosses_line(prev: Point, cur: Point, line_a: Point, line_b: Point) -> bool:
    """True if a tracked point moving from `prev` to `cur` crosses the boundary
    line defined by line_a -> line_b (the territory "line" marker).
    """
    return segments_intersect(prev, cur, line_a, line_b)
