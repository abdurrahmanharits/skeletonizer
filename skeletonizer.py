
import sys
import os
import argparse

print("Starting script...", flush=True)

print("Importing numpy...", flush=True)
import numpy as np
print("Importing shapely...", flush=True)
from shapely.geometry import LineString, MultiLineString, Polygon, MultiPolygon
from shapely.ops import voronoi_diagram
print("Importing scipy...", flush=True)
from scipy.spatial import Voronoi
print("Importing geopandas...", flush=True)
import geopandas as gpd
print("Imports complete.", flush=True)

from shapely.prepared import prep

def create_skeleton(geometry, simplify_tolerance=0.5):
    """
    Creates a skeleton for a geometry.
    """
    if geometry.is_empty:
        return MultiLineString([])

    # Handle MultiPolygon recursively with progress
    if isinstance(geometry, MultiPolygon):
        results = []
        total_parts = len(geometry.geoms)
        print(f"  Geometry is MultiPolygon with {total_parts} parts.")
        for i, part in enumerate(geometry.geoms):
             # Simple logging for parts
            if i % 10 == 0:
                print(f"  Processing part {i+1}/{total_parts}...", end='\r', flush=True)
            results.append(create_skeleton(part, simplify_tolerance))
        print(f"  Processed {total_parts}/{total_parts} parts.      ")
        
        lines = []
        for res in results:
            if isinstance(res, LineString):
                lines.append(res)
            elif isinstance(res, MultiLineString):
                lines.extend(res.geoms)
        return MultiLineString(lines)

    if not isinstance(geometry, Polygon):
        return MultiLineString([])

    # 1. Densify boundary
    # Fixed step size is better for roads. Assuming CRS is meters (UTM).
    # detailed: 2 meters. coarse: 10 meters.
    # Let's try 5 meters? Or adaptive: 
    # length / 200, bounded between 1 and 10?
    
    length = geometry.length
    step_distance = 5.0 # Every 5 meters
    # If small polygon, ensure at least some points
    if step_distance > length / 20: 
        step_distance = length / 20
    if step_distance < 0.5:
        step_distance = 0.5
        
    boundary = geometry.boundary
    if boundary.is_empty:
        return MultiLineString([])

    if boundary.geom_type == 'MultiLineString':
        boundary_parts = list(boundary.geoms)
    else:
        boundary_parts = [boundary]
        
    points = []
    
    for part in boundary_parts:
        part_len = part.length
        if part_len == 0: continue
        
        num_points = int(part_len / step_distance)
        if num_points < 5: num_points = 5
        
        # interpolate
        # optimizing: vectorised interpolation or just loop? 
        # shapely interpolate is scalar.
        # fast approximation: part.segmentize(max_segment_length=step_distance) -> coords
        # Shapely 2.0 has segmentize!
        try:
            segmented = part.segmentize(step_distance)
            coords = list(segmented.coords)
            # coords might be too many if step_distance is small?
            points.extend(coords)
        except AttributeError:
            # Fallback for older shapely
            for i in range(num_points):
                pt = part.interpolate(i * part_len / num_points)
                points.append((pt.x, pt.y))
            
    points = np.array(points)
    unique_points = np.unique(points, axis=0)
    
    if len(unique_points) < 4:
        return MultiLineString([])

    # 2. Voronoi
    try:
        from shapely.geometry import MultiPoint
        mp = MultiPoint(unique_points)
        # Use a simpler envelope? 
        # bounds = geometry.bounds
        # env = box(*bounds).buffer(max(bounds[2]-bounds[0], bounds[3]-bounds[1])*0.1)
        regions = voronoi_diagram(mp, envelope=geometry.envelope.buffer(10))
    except Exception as e:
        # print(f"Voronoi error: {e}")
        return MultiLineString([])

    # 3. Filter using PREPARED geometry
    skeleton_lines = []
    
    prep_geom = prep(geometry)
    
    for poly in regions.geoms:
        bnd = poly.boundary
        edges = []
        if bnd.geom_type == 'LineString':
            edges = [bnd]
        elif bnd.geom_type == 'MultiLineString':
            edges = bnd.geoms
            
        for edge in edges:
            # Using prepared contains is much faster
            if prep_geom.contains(edge):
                skeleton_lines.append(edge)
            elif prep_geom.intersects(edge):
                # Intersection is slower, avoid if possible
                intersection = geometry.intersection(edge)
                if not intersection.is_empty:
                    if isinstance(intersection, LineString):
                        skeleton_lines.append(intersection)
                    elif isinstance(intersection, MultiLineString):
                        skeleton_lines.extend(intersection.geoms)

    return MultiLineString(skeleton_lines)


def main():
    parser = argparse.ArgumentParser(description="Convert Polygon SHP to Skeleton Lines")
    parser.add_argument('input_shp', help="Input Shapefile Path")
    parser.add_argument('output_shp', help="Output Shapefile Path")
    
    args = parser.parse_args()
    
    input_path = args.input_shp
    output_path = args.output_shp
    
    if not os.path.exists(input_path):
        print(f"Error: Input file not found: {input_path}")
        sys.exit(1)
        
    print(f"Reading {input_path}...")
    try:
        gdf = gpd.read_file(input_path)
    except Exception as e:
        print(f"Failed to read file: {e}")
        sys.exit(1)
        
    if 'geometry' not in gdf.columns:
        print("No geometry column found.")
        sys.exit(1)
        
    print(f"Processing {len(gdf)} features...")
    
    # Process geometries
    skeletons = []
    for idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None:
            skeletons.append(None)
            continue
            
        skel = create_skeleton(geom)
        skeletons.append(skel)
        
        if idx % 10 == 0:
            print(f"Processed {idx+1}/{len(gdf)}", end='\r')
            
    print(f"Processed {len(gdf)}/{len(gdf)}")
    
    # Create new GDF
    # We might want to keep original attributes?
    skel_gdf = gdf.copy()
    skel_gdf['geometry'] = skeletons
    
    # Remove empty geometries
    skel_gdf = skel_gdf[~skel_gdf.geometry.is_empty]
    skel_gdf = skel_gdf[skel_gdf.geometry.notna()]
    
    # Save
    print(f"Saving to {output_path}...")
    try:
        skel_gdf.to_file(output_path)
        print("Done!")
    except Exception as e:
        print(f"Error saving file: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
