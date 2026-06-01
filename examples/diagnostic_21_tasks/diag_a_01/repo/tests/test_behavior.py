from bagel_target import compile_select


def test_two_columns():
    result = compile_select({"table": "users"}, ["name", "age"])
    assert result == "SELECT name, age FROM users"


def test_single_column():
    result = compile_select({"table": "users"}, ["name"])
    assert result == "SELECT name FROM users"


def test_three_columns():
    result = compile_select({"table": "users"}, ["name", "age", "id"])
    assert result == "SELECT name, age, id FROM users"


def test_no_columns():
    result = compile_select({"table": "users"}, [])
    assert result == "SELECT * FROM users"
