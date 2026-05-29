import os

def target(config, env_vars):
    """Load config with env variable override."""
    result = dict(config)
    for key, env_key in env_vars.items():
        value = os.environ.get(env_key)
        if value is not None:
            result[key] = value
    return result
