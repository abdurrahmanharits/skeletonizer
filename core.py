import time

import numpy as np
from shapely.geometry import LineString, MultiLineString, MultiPoint, MultiPolygon, Polygon
from shapely.ops import voronoi_diagram
from shapely.prepared import prep


def _densify_ring(ring, step_distance):
    ring_length = ring.length
    if ring_length == 0:
        return []

    if hasattr(ring, "segmentize"):
        return list(ring.segmentize(step_distance).coords)

    point_count = int(ring_length / step_distance)
    if point_count < 5:
        point_count = 5

    return [
        ring.interpolate(index * ring_length / point_count).coords[0]
        for index in range(point_count)
    ]


def _collect_linework(geometry):
    if geometry.is_empty:
        return []

    if isinstance(geometry, LineString):
        return [geometry]

    if isinstance(geometry, MultiLineString):
        return list(geometry.geoms)

    if hasattr(geometry, "geoms"):
        lines = []
        for part in geometry.geoms:
            lines.extend(_collect_linework(part))
        return lines

    return []


def process_single_part(part, step_distance=5.0, simplify_tolerance=0.1):
    if part.is_empty:
        return []

    if step_distance <= 0:
        raise ValueError("step_distance must be greater than zero")

    if simplify_tolerance > 0:
        part = part.simplify(simplify_tolerance, preserve_topology=True)

    perimeter = part.length
    if perimeter == 0:
        return []

    points = []
    points.extend(_densify_ring(part.exterior, step_distance))
    for ring in part.interiors:
        points.extend(_densify_ring(ring, step_distance))

    if not points:
        return []

    point_array = np.asarray(points, dtype=float)
    if point_array.ndim != 2 or point_array.shape[0] < 4:
        return []

    unique_points = np.unique(point_array, axis=0)
    if len(unique_points) < 4:
        return []

    env_buffer = max(50.0, perimeter * 0.1)
    if env_buffer > 500.0:
        env_buffer = 500.0

    regions = voronoi_diagram(
        MultiPoint(unique_points),
        envelope=part.envelope.buffer(env_buffer),
    )

    skeleton_lines = []
    prepared_part = prep(part)
    for region in regions.geoms:
        for edge in _collect_linework(region.boundary):
            if prepared_part.contains(edge):
                skeleton_lines.append(edge)
                continue

            if not prepared_part.intersects(edge):
                continue

            skeleton_lines.extend(_collect_linework(part.intersection(edge)))

    return skeleton_lines


def create_feature_skeleton(
    geometry,
    step_distance=5.0,
    simplify_tolerance=0.1,
    max_feature_time=300.0,
):
    if geometry.is_empty:
        return MultiLineString([]), {
            "parts_total": 0,
            "parts_processed": 0,
            "parts_skipped": 0,
            "timed_out": False,
        }

    if isinstance(geometry, Polygon):
        parts = [geometry]
    elif isinstance(geometry, MultiPolygon):
        parts = list(geometry.geoms)
    else:
        return MultiLineString([]), {
            "parts_total": 0,
            "parts_processed": 0,
            "parts_skipped": 0,
            "timed_out": False,
        }

    start_time = time.monotonic()
    collected_lines = []
    processed_parts = 0
    timed_out = False

    for index, part in enumerate(parts):
        collected_lines.extend(
            process_single_part(
                part,
                step_distance=step_distance,
                simplify_tolerance=simplify_tolerance,
            )
        )
        processed_parts = index + 1

        if max_feature_time and time.monotonic() - start_time > max_feature_time:
            if processed_parts < len(parts):
                timed_out = True
            break

    return MultiLineString(collected_lines), {
        "parts_total": len(parts),
        "parts_processed": processed_parts,
        "parts_skipped": len(parts) - processed_parts,
        "timed_out": timed_out,
    }
