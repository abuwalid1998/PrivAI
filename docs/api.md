# API

Base path `/api/v1`. The full description is served at `/api/openapi.json`. Send an agent key as `Authorization: Bearer pvg_...`. Browser sessions must also send `X-PrivAI-CSRF: 1` on every change.

| Call | Does |
|---|---|
| `POST /discovery/scan` | Finds sensitive data; examples are masked |
| `POST /risk/assess` | Scores data without storing it |
| `POST /tokenization/transform` | Protects data and returns the safe version, the decision and a `job_id` |
| `POST /tasks` | The same for a file, a text or a database source (form data) |
| `POST /ai/execute` | Runs an approved task by its id. It does not accept data |
| `GET /ai/jobs/{id}`, `POST /ai/jobs/{id}/cancel` | Follows or stops the job |
| `GET /artifacts/{id}`, `POST /artifacts/{id}/finalize`, `GET /artifacts/{id}/download` | Reads a report, makes a file, downloads it |
| `POST /artifacts/inspect` | Checks a text against a task |
| `POST /tokenization/detokenize`, `.../detokenize/request` | Restores values, or asks a reviewer |
| `/start`, `/start/check` | First-use steps for the signed-in person, and whether each part of the system is ready |
| `/policies`, `/approvals`, `/audit/events`, `/audit/verify`, `/dashboards`, `/admin/*`, `/sources`, `/dictionary` | Management |

## Example

```bash
curl -s https://privai.bank.local/api/v1/tokenization/transform -H "Authorization: Bearer $PRIVAI_API_KEY" -H 'content-type: application/json' -d '{"source":[{"customer_name":"Ahmad Khalil","account_number":"123456789","balance":4500}],"purpose":"MONTHLY_REPORT","provider":"builtin"}'
```

Errors look like `{"detail": {"message": "..."}}`. `403` with `"needs_approval": true` means a reviewer can allow it. `409` means the task is not approved or is out of date. `503` means a safety component is down and nothing was released.
