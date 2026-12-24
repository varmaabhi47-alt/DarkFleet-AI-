from tanktrack.geofence import is_inside, classify_exit

def test_hormuz_inside_and_outside():
    assert is_inside(26.5,56.4,"hormuz")
    assert not is_inside(26.5,54.0,"hormuz")
    assert not is_inside(25.0,58.5,"hormuz")

def test_exit_direction():
    assert classify_exit(27.1,56.4,"hormuz")=="north"
    assert classify_exit(25.5,56.4,"hormuz")=="south"
    assert classify_exit(26.4,57.3,"hormuz")=="east"

def test_malacca_region():
    assert is_inside(3.0,101.5,"malacca")
    assert not is_inside(3.0,106.0,"malacca")
