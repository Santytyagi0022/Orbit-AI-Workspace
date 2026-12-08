# Orbit — local multi-model AI workspace

Python 3.12 recommended. Single-user local Flask app. Open PowerShell inside this folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your valid provider credentials (never share or commit them). Revoke any previously exposed keys. Model IDs can be changed in `.env` if your provider account does not support the defaults. Restart after edits.

```powershell
.\.venv\Scripts\python.exe app.py
```

Open http://127.0.0.1:5000 in your browser. Select the provider before sending a message, or between turns. Previous user and assistant text is passed to the newly selected provider. Responses are labeled with their provider. New, rename and delete conversations from the sidebar. History persists in `chats.sqlite3` even after a restart. Deleting a chat removes its records from the app database, but does not erase provider-side records or backups.

Notes: API usage may incur charges; use eligible accounts and provider terms. Entire text conversation is transmitted to the selected provider on each send, so avoid sensitive information and very long chats. Responses are plain text, not streamed. The app saves successful exchanges; on failure the prompt is restored for retry. Local-only, no account login, not intended for public deployment. The default Gemini model matches the user's successful test; Groq and Mistral defaults require account-side verification. No keys are bundled.
