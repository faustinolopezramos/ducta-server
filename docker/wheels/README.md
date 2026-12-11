# docker/wheels

An optional local wheel of Ducta for the `server` image, used until Ducta 0.4 is on
PyPI (pip prefers it to PyPI):

```bash
(cd ../ducta && python -m build --wheel --outdir ../ducta_server/docker/wheels)
docker build --target server -t ducta-server:latest .
```

Wheels here are not committed (`.gitignore`).
