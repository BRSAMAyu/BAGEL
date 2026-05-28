def target(values):
    total = sum(values)
    return [int(v / total * 100) for v in values]
