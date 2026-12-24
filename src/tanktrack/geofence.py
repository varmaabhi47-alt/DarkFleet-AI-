from __future__ import annotations
from .regions import REGIONS

def point_in_polygon(lat: float, lon: float, polygon: list[tuple[float,float]]) -> bool:
    """Ray-casting point-in-polygon; boundary points count as inside."""
    inside = False
    n = len(polygon)
    for i in range(n):
        y1,x1 = polygon[i]
        y2,x2 = polygon[(i+1)%n]
        cross = (lon-x1)*(y2-y1) - (lat-y1)*(x2-x1)
        if abs(cross) < 1e-10 and min(y1,y2)-1e-10 <= lat <= max(y1,y2)+1e-10 and min(x1,x2)-1e-10 <= lon <= max(x1,x2)+1e-10:
            return True
        if (x1 > lon) != (x2 > lon):
            at_lat = (y2-y1)*(lon-x1)/(x2-x1) + y1
            if lat < at_lat:
                inside = not inside
    return inside

def is_inside(lat: float, lon: float, region: str = "hormuz") -> bool:
    if region not in REGIONS:
        raise ValueError(f"Unknown region: {region}")
    return point_in_polygon(lat, lon, REGIONS[region]["polygon"])

def classify_exit(lat: float, lon: float, region: str = "hormuz") -> str:
    polygon = REGIONS[region]["polygon"]
    clat = sum(p[0] for p in polygon)/len(polygon)
    clon = sum(p[1] for p in polygon)/len(polygon)
    dy,dx = lat-clat,lon-clon
    if abs(dy) >= abs(dx):
        return "north" if dy > 0 else "south"
    return "east" if dx > 0 else "west"
