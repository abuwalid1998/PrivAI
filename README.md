# PrivAI Guard

PrivAI Guard lets an institution use AI on sensitive data without showing the AI who the data is about. It finds names, account numbers and other identifiers, replaces them with tokens, scores the remaining risk, and only then lets a model write. An authorised person can put the real values back into the finished report.

```
Ahmad Khalil, 123456789, 4500      →   PERSON_7K2M9QXA, ACCOUNT_4F8TRW2N, 4500   →   AI writes the report
Report with real names, on request ←   permission, reason and audit entry        ←   report with tokens
```

There are two editions of the same code:

| | Local | Enterprise |
|---|---|---|
| For | One person or a trial, on one computer | An institution, on its own servers |
| Start | `python3 privai.py` | Docker Compose, see [docs/deployment.md](docs/deployment.md) |
| Database | SQLite | PostgreSQL with row-level security |
| Vault and AI gateway | Inside the app | Separate services on separate networks |
| Sign-in | Password | Single sign-on (OpenID Connect) and password |
| Keys | A file on this computer | A file, or HashiCorp Vault / OpenBao |
| Approvals | One person may hold every role | Nobody can approve their own request |

## Run it on your computer

You need Python 3.11 to 3.13, and Node.js 20 or newer for the first start.

```bash
python3 privai.py
```

The first start downloads packages and builds the interface. After that it needs no internet. It opens http://localhost:8080 and listens only on this computer. Choose **Use sample customers** to try it.

The built-in analyst works at once and does exact calculations without a language model. For written reports, install [Ollama](https://ollama.com), pull a model, and PrivAI finds it:

```bash
ollama pull qwen2.5:7b
```

To read scanned images, install Tesseract with its Arabic language data.

## Connect an AI agent (MCP)

Create a key under Administration, then add this to your agent's MCP settings:

```json
{ "command": "/path/to/PrivAI/.venv/bin/python", "args": ["-m", "app.mcp_server"], "cwd": "/path/to/PrivAI/backend",
  "env": { "PRIVAI_URL": "http://localhost:8080", "PRIVAI_API_KEY": "pvg_..." } }
```

The agent can protect data, run approved tasks and ask for values to be restored. It has no tool that returns an original value.

## Test it

```bash
python3 privai.py --check
```

## Know the limits

- **Detection is not perfect.** The benchmark numbers come from synthetic text written for this project. Uncommon Arabic names in free text can be missed. Measure on your own documents (`ml/evaluation/evaluate.py`) and add your own terms before relying on it.
- **Tokens are not anonymity.** Balances, dates and places can still point to a person. That is why the remaining risk is scored.
- **Small language models make mistakes.** Check the figures in AI-written reports.
- The code has not had an independent security review. Get one before using it with real customer data.

More: [architecture](docs/architecture.md), [security](docs/security.md), [deployment](docs/deployment.md), [API](docs/api.md)
