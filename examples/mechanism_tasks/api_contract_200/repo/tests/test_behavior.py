import json
from bagel_target import target

def test_json_string():
    assert target('{"a": 1}') == {'a': 1}

def test_dict_passthrough():
    assert target({'a': 1}) == {'a': 1}

def test_invalid_json():
    assert target('not json') is None
