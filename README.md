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

**Linux and macOS.** This installs what is missing, downloads the project into `PrivAI` and prepares it:

```bash
curl -fsSL https://raw.githubusercontent.com/abuwalid1998/PrivAI/main/install.sh | bash
```

**Windows 10 and 11.** On this page choose **Code**, then **Download ZIP**. Extract the ZIP to a short path such as `C:\PrivAI` and double-click **`setup-windows.bat`**. It installs what is missing, prepares the project, starts PrivAI and opens the browser. Double-click it again to start PrivAI the next time. If Windows shows "Windows protected your PC", choose **More info**, then **Run anyway**.

If something fails, the window stays open, shows the error and says what to do. Everything is also written to `privai-setup.log` and `privai-app.log`. These options help further:

| Command | Does |
|---|---|
| `setup-windows.bat --repair` | Installs all packages again. Your data stays |
| `setup-windows.bat --port 8090` | Uses another port |
| `setup-windows.bat --setup-only` | Prepares everything, but does not start |

On every system, `privai.py --debug` starts PrivAI with the same detailed messages.

You can also install from PowerShell, without starting PrivAI:

```powershell
irm https://raw.githubusercontent.com/abuwalid1998/PrivAI/main/install.ps1 -OutFile install.ps1
powershell -ExecutionPolicy Bypass -File install.ps1
```

`install.sh` and `install.ps1` print the command that starts PrivAI. Run them again to update; your data is kept. If your Python or Node.js is missing or the wrong version, the installer puts a private copy in the project's `.tools` folder and leaves your system's version alone. Options are at the top of each file.

**By hand.** With Python 3.11 to 3.13 and Node.js 20.19 or 22.12 and newer already installed:

```bash
git clone https://github.com/abuwalid1998/PrivAI.git
```

```bash
cd PrivAI && python3 privai.py
```

The first start downloads packages and builds the interface. After that it needs no internet. It opens http://localhost:8080 and listens only on this computer.

The first time, a short introduction creates your account, checks that every part works, shows what happens to your data and protects six sample customers. The [user guide](docs/user-guide.md) covers every page, and is also inside the app.

The built-in analyst works at once and does exact calculations without a language model. For written reports, install [Ollama](https://ollama.com), pull a model, and PrivAI finds it:

```bash
ollama pull qwen2.5:7b
```

Reading scanned images needs Tesseract with its Arabic language data. The installer adds it.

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
