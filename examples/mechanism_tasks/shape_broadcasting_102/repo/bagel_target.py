def target(batch):
    return [row[0] + row[1] + row[2] for row in batch]
