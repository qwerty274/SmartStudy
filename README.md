# SmartStudy (Flask + Frontend)

This repo serves a static frontend (HTML/CSS) with a minimal Flask backend that exposes `/api/bot` for study helpers (summarize, flashcards, quiz).

## Quick start

1. Create and activate a virtual environment (Windows PowerShell):

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

3. Optionally set your OpenAI key for richer responses:

   ```powershell
   $env:OPENAI_API_KEY = 'sk-...'
   ```

4. Run the app:

   ```powershell
   python app.py
   ```

Then open http://127.0.0.1:5000 in your browser.

## API

- POST `/api/bot`
  - Body (JSON): `{ "action": "summarize" | "flashcards" | "quiz", "subjectId": string, "fileName": string, "fileUrl": string }`
  - Response: `{ text: string }` (for summarize) or `{ html: string }` for others.
  - If no `OPENAI_API_KEY` configured, returns a safe placeholder.

## Notes

- The existing frontend files are served directly from the project root (`index.html`, `dashboard.html`, etc.).
- `.gitignore` excludes virtual env, editor, and env files.