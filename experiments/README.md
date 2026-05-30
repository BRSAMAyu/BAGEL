# BAGEL Academic Experiments Hub

This directory hosts all academic evaluation benchmarks, pipelines, prediction files, and statistical analysis scripts.

## Directory Structure

* **`swebench/`**: Main evaluation pipeline on SWE-bench Verified and Lite datasets.
  * `configs/`: YAML/JSON configuration specs for model runs.
  * `scripts/`: Batch execution runners.
  * `analysis/`: Notebooks and Python tools performing Bootstrap CI, McNemar tests, etc.
  * `predictions/`: Outputs stored as standard JSONL predictions ready for the official harness.
* **`diagnostic/`**: Task setups and parameters for the Attribution Capacity (Diagnostic) validation.
* **`ablation/`**: Configs and scripts for auditing the 13 different model configurations.
