from bagel_target import target

def test_no_conflict():
    assert target({'a': 1}, {'b': 2}) == {'a': 1, 'b': 2}

def test_conflict_preserves_base():
    result = target({'a': 1, 'c': 3}, {'a': 10, 'b': 2})
    assert result['c'] == 3
    assert result['a'] == 10
    assert len(result) == 3
