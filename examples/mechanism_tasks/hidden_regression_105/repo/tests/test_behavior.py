from bagel_target import target

def test_string_input():
    assert target('a,b,c') == ['a', 'b', 'c']

def test_list_input():
    assert target(['a', 'b', 'c']) == ['a', 'b', 'c']
