from bagel_target import target

def test_all_keys_present():
    assert target([{'a': 1, 'b': 2}], ['a']) == [{'a': 1}]

def test_missing_key_uses_default():
    assert target([{'a': 1}], ['a', 'b']) == [{'a': 1, 'b': None}]
