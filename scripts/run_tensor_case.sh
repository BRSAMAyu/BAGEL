#!/usr/bin/env bash
set -euo pipefail
python -m bagel.cli run-task examples/tensor_broadcasting_mismatch/task.json
