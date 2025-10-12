from flask import Flask, request, jsonify, send_from_directory, abort
from pathlib import Path
import os
from typing import Optional

try:
    # Optional: if python-dotenv is installed, load .env automatically
    from dotenv import load_dotenv  # type: ignore

    load_dotenv()
except Exception:
    pass


BASE_DIR = Path(__file__).parent.resolve()

# Serve the existing static HTML/CSS directly from the project root
app = Flask(
    __name__,
    static_folder=str(BASE_DIR),  # Allow direct serving of existing files
    static_url_path="",
)


@app.get("/")
def serve_root():
    # Default to index.html
    return send_from_directory(str(BASE_DIR), "index.html")


@app.get("/<path:filepath>")
def serve_static(filepath: str):
    # Serve any file in the project (html, css, images, etc.)
    target = BASE_DIR / filepath
    if not target.exists():
        abort(404)
    return send_from_directory(str(BASE_DIR), filepath)


@app.post("/api/bot")
def api_bot():
    """Simple API to integrate with the dashboard bot UI.

    Expected JSON body:
      { action: 'summarize'|'flashcards'|'quiz', subjectId, fileName, fileUrl }

    Returns a JSON with either {html: string} or {text: string}.
    """
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").lower()
    subject_id = data.get("subjectId") or ""
    file_name = data.get("fileName") or "your file"

    # Try OpenAI when key is provided; otherwise fallback to mock content
    api_key = os.environ.get("OPENAI_API_KEY")

    def make_prompt(a: str) -> str:
        header = (
            f"You are Study-Buddy's assistant. Task: {a} based on a PDF titled '{file_name}'.\n"
            f"Subject ID (for additional context): {subject_id or 'N/A'}.\n"
            "The raw PDF content is not available; respond using general domain knowledge and typical structure.\n"
        )
        if a == "summarize":
            return header + (
                "Produce a short, clear summary in bullet points (5-8 bullets)."
            )
        if a == "flashcards":
            return header + (
                "Create 6 concise Q&A flashcards. Output HTML: <ul><li><b>Q:</b> ... <br/><b>A:</b> ...</li>...</ul>."
            )
        if a == "quiz":
            return header + (
                "Create a short 5-question quiz (multiple-choice). Output HTML: <ol><li>Question...<br/>A) ...<br/>B) ...<br/>C) ...<br/>D) ...<br/><i>Answer: X</i></li>...</ol>."
            )
        return header + "Provide a helpful, structured response."

    def fallback(a: str) -> dict:
        if a == "summarize":
            text = (
                f"Summary for {file_name}:\n"
                "- Key concept 1\n- Key concept 2\n- Key concept 3\n"
                "(OpenAI key not configured or request failed; showing placeholder.)"
            )
            return {"text": text}
        if a == "flashcards":
            html = (
                "<ul class=\"list-disc pl-4\">"
                "<li><b>Q:</b> What is a main idea?<br/><b>A:</b> Explanation.</li>"
                "<li><b>Q:</b> Define term 2.<br/><b>A:</b> Explanation.</li>"
                "<li><b>Q:</b> Define term 3.<br/><b>A:</b> Explanation.</li>"
                "</ul>"
            )
            return {"html": html}
        if a == "quiz":
            html = (
                "<ol class=\"list-decimal pl-4\">"
                f"<li>What is the main idea in {file_name}?<br/>A) ...<br/>B) ...<br/>C) ...<br/>D) ...<br/><i>Answer: A</i></li>"
                "<li>Which of the following is true?<br/>A) ...<br/>B) ...<br/>C) ...<br/>D) ...<br/><i>Answer: B</i></li>"
                "</ol>"
            )
            return {"html": html}
        return {"text": "Unsupported action."}

    if action not in {"summarize", "flashcards", "quiz"}:
        return jsonify({"error": "Unknown action"}), 400

    if not api_key:
        return jsonify(fallback(action))

    # Attempt to call OpenAI; gracefully degrade on any error
    try:
        from openai import OpenAI  # type: ignore

        client = OpenAI()  # uses OPENAI_API_KEY from environment
        prompt = make_prompt(action)

        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are buddyAI, a friendly study assistant. Always address the user as 'buddy'. "
                        "Be concise, clear, and structured. When requested for flashcards or quiz, return clean HTML blocks as instructed."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
        )
        content: Optional[str] = None
        if resp and resp.choices and resp.choices[0].message:
            content = resp.choices[0].message.content
        if not content:
            return jsonify(fallback(action))

        if action == "summarize":
            return jsonify({"text": content})
        # For flashcards and quiz we ask model to return HTML directly
        return jsonify({"html": content})
    except Exception:
        # Any failure falls back to local placeholders
        return jsonify(fallback(action))


if __name__ == "__main__":
    # Use the default Flask port 5000
    app.run(host="127.0.0.1", port=5000, debug=True)
