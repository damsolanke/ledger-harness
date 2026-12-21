# ledger-harness

A harness for the Physical-Engineering's Last Exam (PLE) agent competition. It wraps an ordinary tool-calling loop in an engineering workflow built around the files a task must hand back: a gradable file exists from the first minute, and nothing is submitted until every deliverable opens the way a grader would open it.

| | |
|---|---|
| Model (`submission.yaml`) | `google-cloud/gemini-4-neon` |
| Dev runs | Gemini 3.8 Flash; the model was switched after them, so no score below was measured on Neon |
| Dev result on Flash, public tasks | 0.249 on the 12 tasks graded by scripts alone; 0.246 over the 24 graded tasks, with the LLM-judged ones scored by a stand-in judge and so provisional; 0.204 over all 29 (five not run during an upstream outage count as 0) |
| Cost on Flash | $6.03 per task at list price ($144.81 for the 24 runs) |
| Time on Flash | median 41 minutes per task, longest 1.94 hours of the 6-hour limit |

## How a task runs

![Harness stations from index files to submit, with the gate's fault loop and the token budget phases](docs/harness.png)

1. **Index and skeletons.** Every reference file is indexed once for search. Each deliverable the instruction names gets a valid placeholder (a DXF, workbook, Word file or zip that opens), which never counts as finished work.
2. **Tool loop.** The model works in the task container with `bash`, `read_file`, `write_file` and `edit_file`, plus the task's own MCP tools, and records requirements in a constraint ledger with checks it writes itself.
3. **Budget phases.** A token budget weighted like the sponsored models' billing (uncached input 1, cached input 0.1, output 5) sets checkpoints. At 25% any deliverable still empty gets a draft phase in which only calls that write it run. At 80% the model is told to finalize; at 95% the run stops, with rescue requests for any file still empty.
4. **Gate.** Each deliverable is parsed with the reader a grader would use and compared with the task's template of the same name. IFC models get clash and schema checks. Faults go back to the model by name, up to three rounds.
5. **Audit, review, optimize.** After the gate passes, an auditor and a reviewer (the same model, in fresh conversations) read the deliverables against the task and question their premises (a document another one contradicts, a value no file gives, a decision that is someone else's), a second reviewer reads the corrected files, and optimization rounds try to improve a recorded objective. Every round is guarded: if it breaks a check, the files roll back to the last valid copy.

## Modules

| File | Role |
|---|---|
| `serve.py` | Entry point: serves `harness.solve` over the PLE serve protocol |
| `harness.py` | The workflow above, around the tool loop |
| `base_agent.py` | Tool loop, streaming, retries, compaction (the competition's `custom-openai` sample with the changes listed in [NOTICE](NOTICE), Apache 2.0) |
| `taskbridge.py` | Serve-protocol plumbing: WebSocket server, sessions, MCP client |
| `deliverables.py` | Finds the deliverables a task names, writes skeletons, checks their state |
| `formats.py` | Opens deliverables with a grader's reader to catch broken files |
| `completeness.py` | Guards against fixes that pass checks by leaving out required content |
| `clash.py` | IFC clash detection on tessellated solids (IfcOpenShell) |
| `ledger.py` | The constraint ledger and its checks |
| `audit.py`, `review.py`, `rounds.py` | Audit and review passes; guarded rounds with snapshot and rollback |
| `freshrun.py` | Runs a submitted script in a clean folder, as the grader does |
| `textract.py` | Text extraction inside the task container, standard library only |
| `vision.py` | Image crops and downscaling for the model |

## Settings

All switches live in `submission.yaml` under `env`. The entry runs with every feature on and these budgets:

| Variable | Value | Meaning |
|---|---|---|
| `HARNESS_TOKEN_BUDGET` | 10000000 | Budget units per task |
| `HARNESS_TOKEN_BUDGET_LONG` | 20000000 | Budget for tasks with at least 45 reference files or 6 deliverables |
| `HARNESS_TOTAL_TOKENS` | 90000000 | Tokens of any kind per task, cached input included; the evaluation stops a task at 100 million |
| `HARNESS_REVIEW_ROUNDS` | 2 | Reviews, each by a new reader, with a fix round after each |
| `HARNESS_DRAFT_AT` | 0.25 | Budget share at which the draft phase opens |
| `COMPACT_AT_TOKENS` | 150000 | Context size that triggers compaction |
| `MAX_OUTPUT_TOKENS` | 32000 | Output limit per request; an empty reply cut at the limit doubles it, up to `HARNESS_THOUGHT_CEILING` (64000) |
| `REASONING_EFFORT` | default | Sends no level, so the model runs at the endpoint's own default |

## Reproducing the dev results

From a clone of the competition repository (`google-research/ple`), with the model proxy running:

```bash
uv run python -m kit check ../ledger-harness
uv run python eval/run.py ../ledger-harness
uv run python -m kit artifacts ../ledger-harness
```

`artifacts/` holds the outputs of the 9 December runs that produced the numbers above: Gemini 3.8 Flash, budgets of 4M and 8M units, output limit 8,192, one review round. Judge-graded tasks were scored locally by Gemini 4 Argon; the organizers re-score them with the official judge, so those scores may change. Checks-graded scores do not depend on the judge.

## Tests

```bash
uv venv && uv pip install -r requirements.txt -r requirements-dev.txt
uv run pytest
```

## License

MIT, see [LICENSE](LICENSE). `base_agent.py` and `taskbridge.py` come from the competition repository under the Apache License 2.0; see [NOTICE](NOTICE) and [LICENSES](LICENSES).
