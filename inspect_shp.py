import geopandas as gpd
import sys

input_path = "c:/Users/postp/Downloads/jalan only/utm.shp"
print(f"Reading {input_path}...")
gdf = gpd.read_file(input_path)
print(f"Rows: {len(gdf)}")
geom = gdf.geometry.iloc[0]
print(f"Type: {geom.geom_type}")
if hasattr(geom, 'exterior'):
    print(f"Exterior points: {len(geom.exterior.coords)}")
    print(f"Holes: {len(geom.interiors)}")
elif geom.geom_type == 'MultiPolygon':
    print(f"Number of parts: {len(geom.geoms)}")
    total_points = sum(len(p.exterior.coords) for p in geom.geoms)
    total_holes = sum(len(p.interiors) for p in geom.geoms)
    print(f"Total exterior points: {total_points}")
    print(f"Total holes: {total_holes}")
