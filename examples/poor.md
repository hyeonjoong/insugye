# Handoff

Added retries to the carrier rate client and fixed the bug with the failing tests. Everything should work now.

Changes are in `rates/client.py` and `rates/http.py`. Requests time out after 30 seconds and are retried a few times with exponential backoff.

Run the tests with `pytest`.

Next: finish the docs, then push the branch.
