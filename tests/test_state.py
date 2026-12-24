from datetime import datetime,timezone,timedelta
from tanktrack import config
from tanktrack.state import process_position, mark_stale

def test_enter_exit_and_anchor(monkeypatch,tmp_path):
    monkeypatch.setattr(config,"DB_PATH",tmp_path/"test.db")
    import tanktrack.db as db
    monkeypatch.setattr(db,"DB_PATH",tmp_path/"test.db")
    now=datetime(2026,1,1,tzinfo=timezone.utc)
    assert "entered" in process_position(123456789,26.5,56.4,5,timestamp=now)
    # Anchor timer starts on the first low-speed observation, not before it.
    assert "anchored" not in process_position(123456789,26.5,56.4,0,timestamp=now+timedelta(minutes=1))
    assert "anchored" in process_position(123456789,26.5,56.4,0,timestamp=now+timedelta(minutes=17))
    assert "exited" in process_position(123456789,25.0,58.5,8,timestamp=now+timedelta(minutes=18))
    assert mark_stale(now=now+timedelta(hours=2))==1
