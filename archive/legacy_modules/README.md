# Archived interface modules

This directory keeps the legacy interface implementation out of the active
collection:

- `jetstream_interfaces.py` — original, non-idempotent interface module.
- `jetstream_interfaces_dev.py` — developer scratch parser, previously excluded
  from the Galaxy build.
- `test_jetstream_interfaces.py` — unit tests for the original module.
- `interfaces.py` — live test script for the original module.

`jetstream_interfaces_v2.py` was promoted to `plugins/modules/jetstream_interfaces.py`
and the `_v2` name was removed. The archived code is kept for reference and git
history only: it is excluded from the Galaxy tarball by `galaxy.yml`
(`build_ignore: archive`) and is not collected by `pytest tests/unit`.

Do not import these files from active code or tests. Their imports target the
current `plugins.modules.jetstream_interfaces`, so they would not exercise the
legacy behaviour even if run directly.
