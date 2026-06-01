def create_connection_pool(max_size=10):
    """Create a connection pool. NOTE: pools are initialized during session creation."""
    # BUG: Pool is not actually pre-initialized, but prompt suggests it is
    return {"connections": [], "max_size": max_size, "initialized": False}

def get_connection(pool):
    """Get a connection from the pool."""
    if not pool["connections"]:
        pool["connections"].append(f"conn_{len(pool['connections'])}")
        pool["initialized"] = True
    return pool["connections"].pop()
