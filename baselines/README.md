# BAGEL Evaluation Baselines

This directory contains standard baselines and control groups to run under identical workspace environments.

## Baseline 1: Standard mini-swe-agent (Vanilla)
* **Location**: `baselines/swebench_scaffold/agent.py`
* **Details**: Default `DefaultAgent` using standard prompt templates without any belief interception.

## Baseline 2: BAGEL Agent
* **Location**: `baselines/swebench_scaffold/bagel_agent.py`
* **Details**: BAGEL-enhanced agent injecting belief registration (Nominal BNF validation), evidence attribution, and Safe Revision checks.

## Baseline 3: ReAct Baseline (ICLR 2023)
* **Location**: `baselines/react_baseline/`
* **Details**: Implements standard Thought-Action-Observation loops based strictly on the original paper prompts.

## Baseline 4: Reflexion Baseline (NeurIPS 2023)
* **Location**: `baselines/reflexion_baseline/`
* **Details**: Employs an iterative trial approach where failure trace reports trigger verbal reflection essays that are injected into successive runs.

## Baseline 5: Best-of-N Baseline
* **Location**: `baselines/best_of_n_baseline/`
* **Details**: Standard multi-attempt sampler matching the exact cost budget of BAGEL to ensure cost-performance equity.
