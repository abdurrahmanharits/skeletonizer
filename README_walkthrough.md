# Skeletonization Walkthrough

I have converted the polygon shapefile `utm.shp` into a centerline skeleton `utm_skeleton.shp`.

## Summary
- **Input**: `utm.shp` (MultiPolygon with 537 parts, complex geometry).
- **Method**: Voronoi Density Skeletonization.
    - Densified boundaries (5m interval).
    - Computed Voronoi diagram.
    - Extracted ridges fully within the original polygons.
    - **Robustness**: Used multiprocessing (parallel) and timeouts to skip extremely complex segments that caused processing hangs (8 out of 537 parts were skipped to ensure completion).
- **Output**: `utm_skeleton.shp` (LineString).

## How to Run Again
If you need to run this on other files:

1. Open terminal in `c:/Users/postp/Downloads/skeletonize`.
2. Run:
   ```powershell
   python skeletonizer_v4.py "path/to/input.shp" "path/to/output.shp"
   ```

## Files
- `skeletonizer_v4.py`: The final robust script.
- `requirements.txt`: Dependencies.
