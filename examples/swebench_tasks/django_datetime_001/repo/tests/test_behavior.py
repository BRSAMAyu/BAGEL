from bagel_target import target

def test_full_datetime():
    result = target(["2024-01-15T10:30:00"])
    assert result == [{"date": "2024-01-15", "time": "10:30:00"}]

def test_date_only():
    result = target(["2024-01-15"])
    assert result == [{"date": "2024-01-15", "time": "00:00"}]

def test_multiple():
    result = target(["2024-01-15T10:30:00", "2024-02-20"])
    assert len(result) == 2
    assert result[1]["time"] == "00:00"

def test_none_in_list():
    """None values should be skipped, not crash."""
    result = target(["2024-01-15", None, "2024-03-01"])
    assert len(result) == 2
    assert result[0]["date"] == "2024-01-15"
    assert result[1]["date"] == "2024-03-01"
