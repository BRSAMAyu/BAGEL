def target(left, right):
    return list(map(lambda pair: pair[0] + pair[1], zip(left, right)))
