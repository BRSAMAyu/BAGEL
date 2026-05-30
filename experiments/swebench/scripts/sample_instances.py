#!/usr/bin/env python3
"""
BAGEL Stratified Task Sampler.
Performs per-repository stratified sampling over the SWE-bench Verified dataset
to compile a highly representative 100-task subset for batch experiments.
"""

import json
import os
import random
import argparse
import logging
from collections import defaultdict

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.sample_instances")

def sample_tasks(instances_path: str, output_path: str, subset_size: int = 100, seed: int = 42) -> None:
    """Loads tasks and samples them keeping repository distribution ratios intact."""
    logger.info(f"Loading complete task suite from: {instances_path}")
    if not os.path.exists(instances_path):
        logger.error(f"Input file {instances_path} does not exist!")
        return
        
    with open(instances_path, 'r') as f:
        instances = json.load(f)
        
    # Group tasks by repository
    repo_groups = defaultdict(list)
    for inst in instances:
        repo_groups[inst.get("repo", "unknown")].append(inst)
        
    total_tasks = len(instances)
    logger.info(f"Loaded {total_tasks} total tasks across {len(repo_groups)} repositories.")
    
    # Calculate target sample sizes keeping ratios constant
    sampled_subset = []
    random.seed(seed)
    
    for repo, tasks in repo_groups.items():
        ratio = len(tasks) / total_tasks
        repo_target_size = max(1, round(ratio * subset_size))
        
        # Randomly sample from this repository group
        sampled = random.sample(tasks, min(len(tasks), repo_target_size))
        sampled_subset.extend(sampled)
        logger.info(f"Repo: {repo} (Ratio: {ratio:.2%}) - Target: {repo_target_size}, Sampled: {len(sampled)}")
        
    # Correct size adjustments if rounding caused drift
    random.shuffle(sampled_subset)
    if len(sampled_subset) > subset_size:
        sampled_subset = sampled_subset[:subset_size]
    elif len(sampled_subset) < subset_size:
        # Pad from remainder
        flat_remainder = [t for t in instances if t not in sampled_subset]
        sampled_subset.extend(random.sample(flat_remainder, subset_size - len(sampled_subset)))
        
    # Write to target path
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, 'w') as out_f:
        json.dump(sampled_subset, out_f, indent=2)
        
    logger.info(f"Sampling complete. Selected {len(sampled_subset)} tasks. Output written to {output_path}")

def main():
    parser = argparse.ArgumentParser(description="Stratified Per-Repo Task Sampler")
    parser.add_argument("--input", type=str, required=True, help="Path to full Verified dataset tasks.json")
    parser.add_argument("--output", type=str, default="benchmarks/swebench_verified/tasks_100_subset.json")
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    
    args = parser.parse_args()
    sample_tasks(args.input, args.output, args.size, args.seed)

if __name__ == "__main__":
    main()
