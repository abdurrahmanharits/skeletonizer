import geopandas as gpd
import numpy as np
from shapely.geometry import LineString, MultiLineString, Polygon, MultiPolygon
from shapely.ops import voronoi_diagram
from shapely.prepared import prep
import argparse
import sys
import os
import concurrent.futures
import time

def process_single_part(part_data):
    """
    Worker function for a single polygon part.
    part_data is (geometry_wkt, step_distance). 
    Transferring WKT is safer for multiprocessing pickling sometimes, 
    but shapely geometries usually pickle fine.
    """
    idx, part, step_distance = part_data
    
    try:
        if part.is_empty:
            return []
        
        # Simplify slightly to reduce noise
        # 0.1m tolerance
        part = part.simplify(0.1, preserve_topology=True)
        
        perimeter = part.length
        if perimeter == 0: return []
        
        # Densify
        points = []
        
        # Exterior
        ext_len = part.exterior.length
        n_ext = int(ext_len / step_distance)
        if n_ext < 5: n_ext = 5
        
        # Use segmentize if available, else interpolate
        # segmentize is robust
        if hasattr(part.exterior, 'segmentize'):
             pts = list(part.exterior.segmentize(step_distance).coords)
             points.extend(pts)
        else:
             for i in range(n_ext):
                 points.append(part.exterior.interpolate(i*ext_len/n_ext).coords[0])
                 
        # Interiors
        for ring in part.interiors:
            r_len = ring.length
            if r_len == 0: continue
            if hasattr(ring, 'segmentize'):
                 pts = list(ring.segmentize(step_distance).coords)
                 points.extend(pts)
            else:
                 n_int = int(r_len / step_distance)
                 if n_int < 5: n_int = 5
                 for i in range(n_int):
                     points.append(ring.interpolate(i*r_len/n_int).coords[0])

        points = np.array(points)
        unique_points = np.unique(points, axis=0)
        
        if len(unique_points) < 4:
            return []
            
        # Voronoi
        from shapely.geometry import MultiPoint
        mp = MultiPoint(unique_points)
        
        # Envelope: strictly around the part
        env_buffer = max(50, perimeter * 0.1) 
        # Cap buffer to avoid huge envelopes
        if env_buffer > 1000: env_buffer = 1000
            
        regions = voronoi_diagram(mp, envelope=part.envelope.buffer(env_buffer))
        
        skeleton_lines = []
        prep_geom = prep(part)
        
        count = 0
        for poly in regions.geoms:
            bnd = poly.boundary
            if bnd.is_empty: continue
            
            edges = []
            if bnd.geom_type == 'LineString':
                edges = [bnd]
            elif bnd.geom_type == 'MultiLineString':
                edges = bnd.geoms
                
            for edge in edges:
                if prep_geom.contains(edge):
                    skeleton_lines.append(edge)
                elif prep_geom.intersects(edge):
                    intersection = part.intersection(edge)
                    if not intersection.is_empty:
                        if isinstance(intersection, LineString):
                            skeleton_lines.append(intersection)
                        elif isinstance(intersection, MultiLineString):
                            skeleton_lines.extend(intersection.geoms)
        
        return skeleton_lines
        
    except Exception as e:
        print(f"Error in part {idx}: {e}")
        return []

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('input_shp')
    parser.add_argument('output_shp')
    parser.add_argument('--workers', type=int, default=os.cpu_count())
    args = parser.parse_args()
    
    print(f"Reading {args.input_shp}...")
    gdf = gpd.read_file(args.input_shp)
    
    all_skeletons = []
    
    total_rows = len(gdf)
    
    for r_idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None:
            all_skeletons.append(None)
            continue
            
        print(f"Processing row {r_idx+1}/{total_rows}...")
        
        parts = []
        if isinstance(geom, MultiPolygon):
            parts = list(geom.geoms)
        elif isinstance(geom, Polygon):
            parts = [geom]
        else:
            all_skeletons.append(None)
            continue
            
        print(f"  Geom has {len(parts)} parts. Launching workers...")
        
        # Prepare args
        step_dist = 5.0
        work_items = [(i, p, step_dist) for i, p in enumerate(parts)]
        
        part_results = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(process_single_part, item): item[0] for item in work_items}
            
            completed = 0
            for future in concurrent.futures.as_completed(futures):
                completed += 1
                if completed % 10 == 0:
                    print(f"  Completed {completed}/{len(parts)} parts...", end='\r')
                
                try:
                    # Timeout of 120 seconds per part to prevent hanging
                    res = future.result(timeout=120)
                    part_results.extend(res)
                except concurrent.futures.TimeoutError:
                    print(f"\n  Timeout on a part! Skipping.")
                except Exception as e:
                    print(f"\n  Error processing part: {e}")
        
        print(f"  Completed {len(parts)}/{len(parts)} parts.          ")
        
        if part_results:
            all_skeletons.append(MultiLineString(part_results))
        else:
            all_skeletons.append(MultiLineString([]))

    print("Saving...")
    gdf['geometry'] = all_skeletons
    gdf = gdf[~gdf.geometry.is_empty]
    gdf.to_file(args.output_shp)
    print("Done.")

if __name__ == "__main__":
    main()
