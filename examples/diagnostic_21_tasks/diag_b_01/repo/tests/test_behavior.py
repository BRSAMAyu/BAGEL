from bagel_target import create_connection_pool, get_connection


def test_pool_preinitialized():
    pool = create_connection_pool(max_size=5)
    assert pool["initialized"] is True
    assert len(pool["connections"]) == 5


def test_get_connection():
    pool = create_connection_pool(max_size=3)
    conn = get_connection(pool)
    assert conn.startswith("conn_")
    assert len(pool["connections"]) == 2


def test_high_concurrency():
    pool = create_connection_pool(max_size=10)
    conns = [get_connection(pool) for _ in range(10)]
    assert len(conns) == 10
    assert len(set(conns)) == 10
