from bagel.benchmarks.loaders.realbench import load_realbench
from bagel.benchmarks.loaders.swebench_multi import load_swebench_multimodal
from bagel.benchmarks.loaders.swebench_live import load_swebench_live
from bagel.benchmarks.loaders.devbench import load_devbench
from bagel.benchmarks.loaders.webarena import load_webarena

__all__ = [
    "load_realbench",
    "load_swebench_multimodal",
    "load_swebench_live",
    "load_devbench",
    "load_webarena",
]
