# Architecture

This page maps the system to its code. For what happens to your data, in plain words and with an example, read [how it works](how-it-works.md).

```
 browser / agent ──TLS──► proxy ──► API ◄────► PostgreSQL (tasks, policies, audit; no original values)
                                     │  └────► Redis ──► workers (AI jobs), scheduler (retention)
                      signed request │
                    ┌────────────────┴───────────────┐
                    ▼                                ▼
                  vault ──► vault database         AI gateway ──► Ollama / vLLM / internal model
                    └─────► KMS                    (no route to the vault or any database)
```

In the local edition the same modules run in one process.

## What happens to a file

1. **Parse** (`discovery/parsers.py`). JSON, CSV, Excel, Word, PDF, text and images. The original is not stored.
2. **Find** (`discovery/`). Patterns with checksums, column names, English and Arabic names, Presidio with spaCy, your own dictionary, and inference for unlabelled columns. A small classifier rates sentences in context.
3. **Decide** (`policies/model.py`). Each finding gets one action. Required rules win, then the more specific rule, then the stricter one. Machine learning can raise risk but can never relax a rule.
4. **Transform** (`tokenization/engine.py`). Keep, generalise, mask, tokenise, remove or block. The result is scanned again, up to three times. Highly sensitive data that is still readable blocks the task, and anything else goes to review.
5. **Score** (`risk/engine.py`). Seven weighted measures before and after, mapped to allow, allow with controls, review or block.
6. **Generate** (`ai_gateway/`). The gateway checks the payload hash and scans again before anything goes to a model.
7. **Inspect** (`artifacts/service.py`). The answer is checked for original values and new identifiers, and held if any appear. An invented token only adds a note. It is also held if the policy changed while the job ran.
8. **Restore** (`artifacts/service.py`). Needs permission, the same department, a reason, and approval above a limit. Restored files are deleted after 24 hours.

If the detection model, the vault, storage or the queue is down, the task stops and nothing is released.

## Tokens

`PERSON_` plus eight random characters. A policy chooses the reach: one task (default, records cannot be linked between tasks), a department or the institution. Wider reach makes records easier to link, so use it only where a report needs it.

## Folders

| Folder | Holds |
|---|---|
| `backend/app` | The API and all modules above |
| `backend/tests` | Tests, including the ten critical cases of the specification |
| `frontend` | React and TypeScript. Its own components and styles, with Motion for the animations. The look is a carbon form: white is the original, pink is what the AI sees, yellow waits for a reviewer. `src/components/weave.ts` draws the pattern of each token |
| `ml` | Classifier training, evaluation and the registry of approved models |
| `deployment` | Docker images, Compose, monitoring |

## Specification coverage

Built: phases 1 to 5 of the roadmap, and from phase 6 the anomaly check, model registry, offline bundle and backup.

| Asked for | State |
|---|---|
| OIDC single sign-on | Built. Tested with Keycloak |
| SAML 2.0 | Not built. Put Keycloak or your identity provider's OIDC endpoint in front |
| External KMS | HashiCorp Vault / OpenBao Transit. Tested with OpenBao |
| HSM (PKCS#11) | Not built directly. Seal your Vault with the HSM |
| Data sources | Files and SQL databases. A REST connector is not built |
| Fine-tuned Arabic name model | Not built. Rules and name lists are used |
| Model drift and shadow testing | Not built |
| OpenTelemetry tracing | Not built. Prometheus metrics and alerts are included |
| Malware scanning of uploads | Not built. Parsers have size and expansion limits |
| Database migrations | Tables are created if missing. Changing existing tables between versions needs a migration tool first |
| Kubernetes | Not included, as the specification advises for the first deployment |
