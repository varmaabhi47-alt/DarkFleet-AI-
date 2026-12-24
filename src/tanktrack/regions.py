"""Region definitions. Coordinates are (latitude, longitude)."""
REGIONS = {
    "hormuz": {
        "label": "Strait of Hormuz",
        "polygon": [(26.80,55.80),(27.00,56.50),(26.70,56.95),(26.15,57.05),(25.75,56.60),(25.85,56.10)],
        "bbox": [[25.60,55.70],[27.10,57.20]],
    },
    "malacca": {
        "label": "Strait of Malacca (initial monitoring box)",
        "polygon": [(1.00,100.00),(5.90,100.00),(5.90,103.80),(1.00,103.80)],
        "bbox": [[0.80,99.80],[6.10,104.00]],
    },
}
