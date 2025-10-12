from flask import Flask, request, jsonify, send_from_directory, abort
from pathlib import Path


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
    file_name = data.get("fileName") or "your file"

    if action == "summarize":
        text = (
            f"Here is a concise summary for {file_name}:\n"
            "- Key concept 1\n"
            "- Key concept 2\n"
            "- Key concept 3\n"
            "Tip: You can extend this endpoint to parse PDFs and generate real content."
        )
        return jsonify({"text": text})

    if action == "flashcards":
        html = (
            "<ul class=\"list-disc pl-4\">"
            "<li><b>Term 1</b>: Definition or explanation.</li>"
            "<li><b>Term 2</b>: Definition or explanation.</li>"
            "<li><b>Term 3</b>: Definition or explanation.</li>"
            "</ul>"
        )
        return jsonify({"html": html})

    if action == "quiz":
        html = (
            "<ol class=\"list-decimal pl-4\">"
            f"<li>What is the main idea in {file_name}?</li>"
            "<li>List two key takeaways.</li>"
            "<li>Provide an example that illustrates a core concept.</li>"
            "</ol>"
        )
        return jsonify({"html": html})

    return jsonify({"error": "Unknown action"}), 400


if __name__ == "__main__":
    # Use the default Flask port 5000
    app.run(host="127.0.0.1", port=5000, debug=True)
