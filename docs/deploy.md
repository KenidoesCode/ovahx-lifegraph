# Hosted demo

The root `Dockerfile` builds one container that serves the API and the frontend, with the synthetic sample already imported.

```bash
docker build -t lifegraph .
```

```bash
docker run -p 8080:80 lifegraph
```

| Setting | Effect |
| --- | --- |
| `LIFEGRAPH_PUBLIC_DEMO=1` | Accept requests for any host name, same origin only. Off by default |
| `LIFEGRAPH_STATIC_DIR` | Serve the built frontend from this folder |
| `PORT` | Listening port, default 80 |

On Vercel, the project's framework is set to **Container**, so it builds this `Dockerfile`.

**Limits of a hosted copy**
- Everyone shares one dataset, with no login. Synthetic data only.
- Storage is temporary: a restart returns to the preloaded sample.
- If the platform runs more than one instance, each has its own copy.
- "Local-first" and the offline guarantee describe running on your own machine, not a hosted copy.
