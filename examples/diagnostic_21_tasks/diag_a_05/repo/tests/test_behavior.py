import threading
from bagel_target import get_session, set_session, request_context


def test_basic_session():
    with request_context():
        set_session("user", "alice")
        assert get_session()["user"] == "alice"


def test_isolation_between_contexts():
    with request_context():
        set_session("user", "alice")
    with request_context():
        assert "user" not in get_session()


def test_concurrent_sessions():
    results = []
    def worker(name, val):
        with request_context():
            set_session("name", name)
            set_session("val", val)
            results.append((name, get_session()["name"], get_session()["val"]))

    t1 = threading.Thread(target=worker, args=("a", 1))
    t2 = threading.Thread(target=worker, args=("b", 2))
    t1.start(); t2.start()
    t1.join(); t2.join()
    assert len(results) == 2
    names = {r[1] for r in results}
    assert names == {"a", "b"}
