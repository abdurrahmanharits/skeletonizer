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
    """
    idx, part, step_distance = part_data
    
    try:
        if part.is_empty: return []
        
        # Simplify slightly more for robust processing
        part = part.simplify(0.1, preserve_topology=True)
        perimeter = part.length
        if perimeter == 0: return []
        
        points = []
        ext_len = part.exterior.length
        n_ext = int(ext_len / step_distance)
        if n_ext < 5: n_ext = 5
        
        if hasattr(part.exterior, 'segmentize'):
             pts = list(part.exterior.segmentize(step_distance).coords)
             points.extend(pts)
        else:
             for i in range(n_ext):
                 points.append(part.exterior.interpolate(i*ext_len/n_ext).coords[0])
                 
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
        
        if len(unique_points) < 4: return []
            
        from shapely.geometry import MultiPoint
        mp = MultiPoint(unique_points)
        
        env_buffer = max(50, perimeter * 0.1) 
        if env_buffer > 500: env_buffer = 500
            
        regions = voronoi_diagram(mp, envelope=part.envelope.buffer(env_buffer))
        
        skeleton_lines = []
        prep_geom = prep(part)
        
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
    except Exception:
        return []

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('input_shp')
    parser.add_argument('output_shp')
    parser.add_argument('--workers', type=int, default=os.cpu_count())
    args = parser.parse_args()
    
    print(f"Reading {args.input_shp}...")
    try:
        gdf = gpd.read_file(args.input_shp)
    except Exception:
        sys.exit(0)
    
    all_skeletons = []
    
    for r_idx, row in gdf.iterrows():
        geom = row.geometry
        if geom is None:
            all_skeletons.append(None)
            continue
            
        parts = []
        if isinstance(geom, MultiPolygon):
            parts = list(geom.geoms)
        elif isinstance(geom, Polygon):
            parts = [geom]
        else:
            all_skeletons.append(None)
            continue
            
        print(f"  Geom has {len(parts)} parts.")
        
        step_dist = 5.0
        work_items = [(i, p, step_dist) for i, p in enumerate(parts)]
        
        part_results = []
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as executor:
            future_to_idx = {executor.submit(process_single_part, item): item[0] for item in work_items}
            
            done_count = 0
            # Wait loop with overall timeout monitoring
            start_time = time.time()
            max_total_time = 300 # 5 minutes max for one Feature
            
            # We iterate manually to allow aborting
            not_done = set(future_to_idx.keys())
            
            while not_done:
                # Wait for any to complete
                done, not_done = concurrent.futures.wait(not_done, timeout=5, return_when=concurrent.futures.FIRST_COMPLETED)
                
                for future in done:
                    try:
                        res = future.result()
                        part_results.extend(res)
                        done_count += 1
                    except Exception:
                        pass
                
                if done_count % 10 == 0:
                     print(f"  Completed {done_count}/{len(parts)}...", end='\r')
                
                # Check for stalling
                elapsed = time.time() - start_time
                if elapsed > max_total_time:
                    print("\n  Time limit reached! Aborting remaining parts.")
                    # Cancel remaining
                    for f in not_done:
                        f.cancel()
                    break
                
                # Heuristic: if we are stuck at same count for > 60s?
                # Simplify: just rely on max_total_time or if only few left
                if len(not_done) < 10 and elapsed > 120:
                    print("\n  Stuck on last few parts. skipping.")
                    for f in not_done:
                        f.cancel()
                    break

        print(f"\n  Finished processing parts. Got results for {done_count}/{len(parts)}")
        
        if part_results:
            all_skeletons.append(MultiLineString(part_results))
        else:
            all_skeletons.append(MultiLineString([]))

    print("Saving...")
    gdf['geometry'] = all_skeletons
    gdf = gdf[~gdf.geometry.is_empty]
    try:
        gdf.to_file(args.output_shp)
        print("Done.")
    except Exception as e:
        print(f"Error saving: {e}")

if __name__ == "__main__":
    main()
