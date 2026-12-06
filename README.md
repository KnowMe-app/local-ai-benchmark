# Local AI Benchmark

Offline regression tests for structured fact extraction from **synthetic** Ukrainian and Russian dialogues. This is a curated public snapshot of two benchmark candidates; not a production application or independent model validation.

- `experiments/v10.1.2`: frozen grammar, parsing, evidence and diagnostic probe candidate.
- `experiments/v10.1.3`: Gemma-only smoke candidate, reuses the frozen synthetic fixtures and probe contract. Pending CI and independent review.

## Offline tests

Python 3.12, standard library. From the repository root:

```sh
python -m compileall -q experiments
cd experiments/v10.1.2
python -X utf8 -m unittest -v test_v1012
cd ../v10.1.3
python -X utf8 -m unittest -v test_v1013
```

Hosted CI runs only offline unit tests (including a loopback mock server), never actual model inference. No hosted secrets, private repository access, self-hosted runner, or artifact uploads are configured. Actual inference requires a separately reviewed local environment and passing live gates. Historical test sets are regression-only, not independent holdouts. No automatic CRM use or medical eligibility decisions. Do not upload private dialogues, logs, credentials, model weights, or local reports. The legacy local-input path is not part of public CI and must not be used with real data in this repository.

No open-source license has been selected. Public visibility does not grant a general license to reuse the code.
