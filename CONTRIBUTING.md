# Contributing

## Set up

```bash
make setup
```

```bash
make demo
```

## Before you open a pull request

| Check | Command |
| --- | --- |
| Backend, frontend and browser tests | `make test` |
| Browser tests with no network (Linux) | `make test-offline` |
| Regenerate screenshots after UI changes | `make screenshots` |

## Rules this project does not bend

1. Synthetic data only. Never add real patient records, even "anonymised" ones.
2. No external API, CDN or model call at runtime.
3. Uncertain patients are never merged silently; records are never dropped silently.
4. Every biological statement carries its source, or is labelled `ILLUSTRATIVE — NOT VERIFIED`.
5. Answers come from rules over stored data. No hard-coded results.
6. Report misses and failures; do not tune the numbers to look better.

Where things live: [docs/architecture.md](docs/architecture.md).
