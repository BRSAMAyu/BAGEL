import threading

_session_store = threading.local()

def get_session():
    """Get current session from thread-local storage."""
    # BUG: Assumes context persists between requests
    if not hasattr(_session_store, "data"):
        _session_store.data = {}
    return _session_store.data

def set_session(key, value):
    """Set session value in thread-local storage."""
    session = get_session()
    session[key] = value
