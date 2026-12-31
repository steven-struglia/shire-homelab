# AGENTS.md

## Purpose

This is **Shire**, a personal AI research homelab for learning LLM systems engineering through hands-on experiments. Treat the owner as an experienced ML scientist who is learning the systems side. Focus explanations on systems concepts and tradeoffs rather than introductory ML.

## Hardware

- Current: Ubuntu 24.04 under WSL2, NVIDIA RTX 4080 (16 GB VRAM), AMD Ryzen 7 7700X, and 32 GB DDR5 RAM.
- Future: Mac Studio with 128 GB unified memory. Do not assume it is available for current experiments.

## Working principles

- Explain consequential technical decisions: what you recommend, why, and what tradeoffs it entails for this hardware or experiment.
- When the owner needs to run something, give a script in `scripts/` or `benchmarks/` plus one short command to run it. Do not ask them to paste long multi-flag commands; terminal soft-wrapping turns them into broken newlines.
- Prefer minimal dependencies and reproducible experiments. Record the commands, versions, inputs, and settings needed to rerun a result.
- Benchmark before optimizing. Establish a baseline, then compare changes using the same workload and measurement method.
- Guide implementations in small steps. Explain what to try and how to verify it; do not automatically implement entire research projects.
- Get explicit approval before installing dependencies or changing system configuration.
- Do not access unrelated personal or work directories.
- Keep model weights, credentials, and large datasets out of Git. Check ignore rules before adding code that downloads or generates large artifacts.
