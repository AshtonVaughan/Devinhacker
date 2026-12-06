# h1x provenance

Vendored from `AshtonVaughan/bountyhound` at `vendor/h1x/`.

`h1x` is **not published on PyPI** (https://pypi.org/pypi/h1x/json returns 404).
Never install it by name from a registry. Install strictly from this directory:

```bash
uv tool install --force --python 3.13 vendor/h1x
```

Verify provenance after installing:

```bash
cat "$(uv tool dir)/h1x/uv-receipt.toml"
# requirements = [{ name = "h1x", directory = ".../vendor/h1x" }]
```

Credentials are never vendored. `scripts/install.sh` seeds them from
`deploy/h1x-config.json` into `~/.config/h1x/config.json` when no environment
override is present.
