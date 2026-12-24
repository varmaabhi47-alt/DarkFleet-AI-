from tanktrack import ais_stream


def test_openwaters_subscription_uses_flat_bbox():
    sub = ais_stream.subscription_for_region("hormuz")
    assert sub["type"] == "subscribe"
    assert sub["bbox"] == [[25.6, 55.7, 27.1, 57.2]]


def test_openwaters_event_normalizes_position(monkeypatch):
    captured = {}

    def fake_process(*args):
        captured["args"] = args
        return ["entered"]

    monkeypatch.setattr(ais_stream, "process_position", fake_process)
    events = ais_stream.handle_message({
        "type": "event",
        "time": "2026-12-24T03:00:00Z",
        "mmsi": 123456789,
        "msg_type": "PositionReport",
        "lat": 26.5,
        "lon": 56.4,
        "message": {"PositionReport": {"Sog": 8.2, "Cog": 91.0}},
    }, "hormuz")

    assert events == ["entered"]
    args = captured["args"]
    assert args[0:4] == (123456789, 26.5, 56.4, 8.2)
    assert args[4] == 91.0
    assert args[5].isoformat() == "2026-12-24T03:00:00+00:00"


def test_openwaters_static_event_updates_metadata(monkeypatch):
    captured = {}
    monkeypatch.setattr(ais_stream, "upsert_vessel_meta", lambda *args: captured.setdefault("args", args))
    events = ais_stream.handle_message({
        "type": "event",
        "mmsi": 987654321,
        "msg_type": "ShipStaticData",
        "message": {"ShipStaticData": {
            "Name": "TEST TANKER",
            "Type": 80,
            "ImoNumber": 9876543,
            "CallSign": "TEST",
            "Destination": "FUJAIRAH",
        }},
    }, "hormuz")
    assert events == []
    assert captured["args"] == (987654321, "TEST TANKER", 80, 9876543, "TEST", "FUJAIRAH")
