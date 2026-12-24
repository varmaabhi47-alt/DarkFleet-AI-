from tanktrack.github_collector import normalize_event


def test_normalize_position_event():
    vessels = {}
    normalize_event({
        "type": "event", "time": "2026-12-24T06:39:29Z",
        "mmsi": 311002427, "msg_type": "PositionReport",
        "lat": 25.661745, "lon": 56.514298,
        "message": {"Sog": 8.2, "Cog": 91.0},
    }, vessels)
    vessel = vessels["311002427"]
    assert vessel["lat"] == 25.661745
    assert vessel["lon"] == 56.514298
    assert vessel["sog_kt"] == 8.2
    assert vessel["cog"] == 91.0
    assert vessel["last_seen"] == "2026-12-24T06:39:29Z"


def test_static_metadata_merges_with_position():
    vessels = {"311002427": {"mmsi": 311002427, "lat": 25.6, "lon": 56.5}}
    normalize_event({
        "type": "event", "mmsi": 311002427, "msg_type": "ShipStaticData",
        "message": {"Name": "TEST TANKER", "Type": 80, "ImoNumber": 9876543,
                    "CallSign": "TEST", "Destination": "FUJAIRAH"},
    }, vessels)
    vessel = vessels["311002427"]
    assert vessel["name"] == "TEST TANKER"
    assert vessel["ship_type"] == 80
    assert vessel["imo"] == 9876543
    assert vessel["lat"] == 25.6
