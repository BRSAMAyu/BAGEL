from bagel_target import target

def test_with_items():
    assert target({'items': [1, 2]}) == 1

def test_empty_items():
    assert target({'items': []}) is None

def test_no_items_key():
    assert target({'count': 0}) == []
