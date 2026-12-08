# Security / secrets

This repository must **never** contain:

- `config.json` with a real API key (use [`config.example.json`](config.example.json))
- `permissions.json` from your local X4 Python Pipe Server (machine-specific)
- `token_usage.csv`, `last_prompt.txt`, or `memory/` from `Documents\X4_AI_Comms`
- Steam or LLM credentials in commits

Online mode reads the key only from `%USERPROFILE%\Documents\X4_AI_Comms\config.json` on your PC.

Before publishing or opening a PR, run:

```bash
python -m pytest -q tests/test_release.py
```

The release tests assert the zip built by `tools/make_release.py` has no dev hooks, no `/aimoney`, and a placeholder key only.