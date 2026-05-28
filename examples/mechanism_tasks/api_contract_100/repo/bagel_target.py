def target(result):
    score, label = result
    return {"score": float(score), "label": label.lower()}
