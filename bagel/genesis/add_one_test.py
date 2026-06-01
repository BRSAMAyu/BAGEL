import pytest
import add_one

def test_add_one_negative():
    assert add_one.add_one(-5) == -4, 'add_one should work on negative numbers'
    assert add_one.add_one(-1) == 0, 'add_one(-1) should be 0'
