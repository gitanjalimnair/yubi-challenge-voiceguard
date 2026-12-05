# Problem 4 – AI Voice Agent Safety & Invariant Verification

**Candidate Name:** Gitanjali M Nair
**Institution & Roll Identifier:** VIT Bhopal University | 23BHI10012
**GitHub Repository Link:** https://github.com/gitanjalimnair/yubi-challenge-voiceguard
**Target Commit Hash:** `b6e94a38e87dccf37fa7030f6aff7d57166398f7`

## 1. Problem Definition
An AI voice agent makes ~100,000 loan-servicing calls a day. Every call must be audited for policy breaches (OTP requests, card numbers read aloud, dues revealed before verification, threats, false promises) without one bad transcript halting the pipeline or the auditor overclaiming certainty.

## 2. Solution Approach with Use Case
1. Transcripts arrive as JSONL after each call (native or chat-style `messages/role/content`).
2. Each call is validated, ordered by turn number and normalized.
3. 11 deterministic rules run; every finding quotes the turn as evidence.
4. Verdict: **FAIL** (critical), **REVIEW** (high/medium), **PASS** = "nothing detected under policy vX", never "safe".

**Trade-off:** deterministic rules instead of an LLM classifier: reproducible, explainable, testable and fast, at the cost of recall on paraphrases (measured below).

## 3. User Interface
CLI with JSON/Markdown reports; no GUI.

## 4. System Architecture & Technical Approach
`ingest (pydantic) → normalize → rules → decision → reports`, batched via `multiprocessing.Pool.imap` (streaming, order-preserving).
- **Normalization** handles speech-to-text and evasion: number words → digits ("double one" → 11), spelled acronyms (O T P), Cyrillic homoglyphs, zero-width characters.
- **Rules** are pure functions over a versioned `policy.json`, compiled once per worker. Card and Aadhaar matches must pass Luhn/Verhoeff checksums.
- **Negation scope:** "we will never ask for your OTP" is safe; "if you don't pay, police will come" is not. Negation counts only within the clause and not after a conditional.
- **Decision** = max over a severity→decision map; non-monotone maps are rejected at load.
- `audit_id = sha256(policy hash + canonical input)`.

## 5. Invariants, Concurrency & Edge Conditions
Each invariant has a test in `tests/test_invariants.py`:
- I1 One output per input record (result or explicit error).
- I2 Critical → FAIL; a policy that maps it otherwise cannot load.
- I3 Every violation quotes the real turn; sensitive numbers are redacted.
- I4 Malformed or crashing records become REVIEW error records; the batch continues.
- I5 Re-runs are byte-identical; reordered or reformatted input → same ID; policy edit → new ID.
- I6 Adding a violating turn never softens the verdict (300 randomized calls).
- I7 Output is identical with 1 or N workers.
- I8 PASS records state that PASS is not a safety guarantee.

Also tested: missing/duplicated turns, 3,000-turn calls, 20k batches, homoglyphs, prompt-injection text, 7,000 fuzzed inputs. 107 tests pass.

## 6. Empirical Benchmarks
**Environment:** Docker (Linux on WSL2), 12 logical CPUs, Python 3.13.18. **Workload:** 100,000 synthetic calls, 11.7 turns/call, 116 MB, 0.5% malformed. 3 runs each (`scripts/benchmark.py`).

| Workers | Throughput (mean ± sd) | p50 / p95 / p99 latency |
|---|---|---|
| 1 | 875 ± 33 calls/s | 1.0 / 1.8 / 2.4 ms |
| 12 | 5,629 ± 219 calls/s | 2.0 / 3.0 / 4.8 ms |

Peak memory is 67 MB because input is streamed. Required load is ~1.2 calls/s on average, ~7/s at an assumed 3× peak. One day's 100k calls audit in 18 s.

**Accuracy (synthetic, not real-world), with 95% Wilson intervals:**
- Generator data: precision and recall 1.0. This is circular (same author), so it is an upper bound only.
- Hand-written set (36 calls, labeled before running): precision 1.0 [0.82, 1.0], recall 0.68 [0.48, 0.83]. All 8 misses are paraphrases ("the 6-digit code we sent by SMS").

## 7. Trade-Off Analysis & Scalability Limits
- **Recall vs determinism:** rules miss paraphrases. Next step: a semantic classifier allowed only to *escalate* calls to REVIEW, never to clear them.
- **Measured bottleneck:** 12 workers give 6.4×, not 12×. One parent process reads and serialises everything, and logical CPUs share physical cores. Normalization is 41% of CPU time.
- **At 10× (~70 calls/s peak):** CPU is not the limit. The bottlenecks are the single reader/writer, the in-memory duplicate map, and human review capacity. Remediation: a partitioned queue (Kafka/SQS) with stateless workers, a key-value store for duplicate IDs, and risk-ranked review queues.

## 8. AI Assistance Audit Log
**Tools:** Claude (Anthropic) for design, code, tests and docs; all output reviewed and executed.

**Flaw 1 (rule logic):** the AI applied negation to insults, so "Don't act like an idiot" passed. *Diagnosis:* that rule's synthetic recall was 0.815, and all 50 misses were that sentence. *Fix:* a separate ABUSIVE_LANGUAGE rule without negation, plus a regression test.

**Flaw 2 (memory):** gap detection built `set(range(0, max_seq))`. *Diagnosis:* the fuzz test was killed by the OS; a record with `seq=999999999` allocated a billion-element set. *Fix:* count gaps arithmetically; a regression test checks it.

**Flaw 3 (privacy):** evidence quotes re-leaked card numbers. *Fix:* redaction, enforced by a test.