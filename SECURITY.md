# Security

The MVP uses a local sandbox runner, not a hardened container. It applies these
first-stage controls:

- command timeout
- blocked destructive/network-oriented shell tokens
- isolated copied workspace under `runs/{run_id}/workspace`
- git snapshots for workspace state
- stdout/stderr logging for every command
- patch path validation

For untrusted repositories, run BAGEL inside a container or VM. Docker sandboxing
is the intended next backend for stronger filesystem, network, CPU, and memory
isolation.

## API Keys

Do not put provider keys in YAML, JSON tasks, reports, or committed files. For
MiniMax token-plan usage, set `OPENAI_API_KEY` and optionally `OPENAI_BASE_URL`.
The runtime defaults to `https://api.minimaxi.com/v1` and also accepts
`MINIMAX_API_KEY` as a compatibility fallback. Trace events record model id,
provider, token usage, prompt hash, and output hash, but not the raw key.
