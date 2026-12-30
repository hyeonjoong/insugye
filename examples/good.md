# Handoff: retries for the carrier rate client

## Goal
The rate client gave up on the first error. It now retries. Work is on branch `retry-backoff`.

## Rules from the user
- Do not change the function signatures in `rates/client.py`. The billing team imports them.
- The request timeout stays at 45 seconds.
- At most 4 attempts. The carrier blocks the account after 6 failed calls.
- Never push. The user reviews and pushes.

## Changed files
- `rates/retry.py`: new helper, waits with full jitter between attempts (the user chose this)
- `rates/client.py`: calls the helper
- `tests/test_retry.py`: tests for the cap

## Tests
`RATES_OFFLINE=1 python -m pytest tests -n 2` gave 41 passed.

## Tried and dropped
- `pip install tenacity`: the internal mirror does not carry it, hence our own helper.
- A circuit breaker: it locked the nightly import job out for an hour after one bad parcel.

## Next
- Describe the retry limits in `docs/ops.md`.
- Ask Marta for a new sandbox key. The old one expired.
