def target(records, keys):
    return [{k: r[k] for k in keys} for r in records]
