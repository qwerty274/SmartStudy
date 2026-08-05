from flask import Flask, request, jsonify, send_from_directory, abort
from pathlib import Path
import os
import re
import json
import uuid
from typing import Optional, List, Dict, Any

try:
    from dotenv import load_dotenv  # type: ignore
    load_dotenv()
except Exception:
    pass

try:
    import pypdf  # type: ignore
except ImportError:
    pypdf = None

BASE_DIR = Path(__file__).parent.resolve()
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(
    __name__,
    static_folder=str(BASE_DIR),
    static_url_path="",
)

def extract_text_from_pdf(filepath: Path) -> str:
    """Extract text from a PDF file using pypdf if available."""
    text_content = []
    if pypdf is not None:
        try:
            reader = pypdf.PdfReader(filepath)
            for page in reader.pages:
                extracted = page.extract_text()
                if extracted:
                    text_content.append(extracted)
        except Exception as e:
            print(f"Error reading PDF with pypdf: {e}")
    
    full_text = "\n\n".join(text_content).strip()
    return full_text

@app.get("/")
def serve_root():
    return send_from_directory(str(BASE_DIR), "index.html")

@app.post("/api/upload")
def api_upload():
    """Endpoint to handle study material file uploads (PDF, TXT, MD)."""
    if "file" not in request.files:
        return jsonify({"error": "No file part in request"}), 400
    
    file = request.files["file"]
    if not file or file.filename == "":
        return jsonify({"error": "No selected file"}), 400
    
    filename = file.filename
    ext = Path(filename).suffix.lower()
    unique_name = f"{uuid.uuid4().hex[:8]}_{filename}"
    save_path = UPLOAD_DIR / unique_name

    file.save(save_path)
    file_url = f"/uploads/{unique_name}"

    extracted_text = ""
    if ext == ".pdf":
        extracted_text = extract_text_from_pdf(save_path)
    elif ext in [".txt", ".md", ".json", ".csv"]:
        try:
            extracted_text = save_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            extracted_text = ""

    return jsonify({
        "status": "success",
        "fileId": unique_name,
        "fileName": filename,
        "fileUrl": file_url,
        "text": extracted_text,
        "size": save_path.stat().st_size
    })

@app.get("/uploads/<path:filename>")
def serve_upload(filename: str):
    return send_from_directory(str(UPLOAD_DIR), filename)

def generate_local_fallback(action: str, file_name: str, doc_text: str, user_message: str = "") -> Dict[str, Any]:
    """Generates intelligent offline responses, flashcards, and quizzes directly from document text."""
    clean_text = re.sub(r'\s+', ' ', doc_text).strip()
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', clean_text) if len(s.strip()) > 15]

    if not sentences:
        sample_topic = file_name.replace('.pdf', '').replace('_', ' ').replace('-', ' ').title()
        sentences = [
            f"{sample_topic} is a core subject requiring structured understanding and practice.",
            f"Key principles in {sample_topic} form the baseline for problem solving.",
            f"Mastering definitions and practical applications is essential for exam success.",
            f"Active recall using flashcards improves retention of {sample_topic} concepts.",
            f"Regular testing with practice quizzes reinforces memory and identifies weak spots."
        ]

    # Heuristic Flashcards
    cards = []
    for i, stmt in enumerate(sentences[:8]):
        words = stmt.split()
        if len(words) >= 5:
            key_term = words[0].strip('.,;:') if len(words[0]) > 3 else f"Concept {i+1}"
            cards.append({
                "id": f"card_{i+1}",
                "front": f"What is the significance of {key_term} in {file_name}?",
                "back": stmt,
                "category": "Key Terms" if i % 2 == 0 else "Core Concept",
                "mastered": False
            })

    # Heuristic Quiz Questions
    quiz_items = []
    for i in range(min(5, len(sentences))):
        stmt = sentences[i]
        words = stmt.split()
        target_word = words[len(words)//2].strip('.,;:') if len(words) > 3 else "concept"
        
        quiz_items.append({
            "id": f"q_{i+1}",
            "question": f"Based on {file_name}, which statement accurately reflects the discussion around '{target_word}'?",
            "options": [
                stmt,
                f"The material states that {target_word} is unrelated to the primary topic.",
                f"{target_word.capitalize()} is only applicable in theoretical scenarios without practical utility.",
                f"The document disproves the existence of {target_word} completely."
            ],
            "answerIndex": 0,
            "explanation": f"Directly supported by document passage: \"{stmt}\""
        })

    # Summary
    bullet_list = "\n".join([f"• {s}" for s in sentences[:6]])
    summary_html = f"<div class='space-y-2'><h4 class='font-bold text-slate-800 dark:text-slate-100'>Summary of {file_name}:</h4><ul class='list-disc pl-5 space-y-1 text-sm'>" + "".join([f"<li>{s}</li>" for s in sentences[:6]]) + "</ul></div>"

    if action == "summarize":
        return {
            "text": f"Summary for {file_name}:\n\n" + bullet_list,
            "html": summary_html
        }

    if action == "flashcards":
        html_cards = "<ul class='space-y-3'>" + "".join([
            f"<li class='p-3 bg-white dark:bg-[#1e293b] rounded-lg border border-slate-200 dark:border-slate-700 shadow-sm'><span class='font-bold text-indigo-600 dark:text-indigo-400'>Q:</span> {c['front']}<br/><span class='font-bold text-emerald-600 dark:text-emerald-400'>A:</span> {c['back']}</li>"
            for c in cards
        ]) + "</ul>"
        return {
            "flashcards": cards,
            "html": html_cards,
            "text": f"Generated {len(cards)} flashcards from {file_name}."
        }

    if action == "quiz":
        html_quiz = "<ol class='space-y-4 list-decimal pl-5'>" + "".join([
            f"<li class='mb-2'><b>{q['question']}</b><br/>" +
            "<br/>".join([f"{chr(65+j)}) {opt}" for j, opt in enumerate(q['options'])]) +
            f"<br/><i class='text-xs text-indigo-500'>Answer: {chr(65+q['answerIndex'])}</i></li>"
            for q in quiz_items
        ]) + "</ol>"
        return {
            "quiz": quiz_items,
            "html": html_quiz,
            "text": f"Generated {len(quiz_items)} quiz questions from {file_name}."
        }

    if action == "explain":
        explanation = f"### Explanation for {file_name}\n\n" + "\n\n".join([f"**Key Point {i+1}:** {s}" for i, s in enumerate(sentences[:4])])
        return {"text": explanation, "html": f"<div class='prose dark:prose-invert text-sm'>{explanation}</div>"}

    # Default Chat
    response_msg = f"I've analyzed **{file_name}**. " + (f"Regarding '{user_message}': " if user_message else "") + f"\n\nHere is a key insight from your notes:\n> \"{sentences[0]}\"\n\nHow else can I help you study this material?"
    return {"text": response_msg, "html": f"<p class='text-sm'>{response_msg}</p>"}

@app.post("/api/bot")
def api_bot():
    """Contextual AI Study Bot endpoint."""
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "chat").lower()
    subject_id = data.get("subjectId") or ""
    file_name = data.get("fileName") or "Study Material"
    doc_text = data.get("text") or ""
    user_message = data.get("userMessage") or data.get("prompt") or ""

    api_key = os.environ.get("OPENAI_API_KEY")

    if not api_key:
        return jsonify(generate_local_fallback(action, file_name, doc_text, user_message))

    # OpenAI integration when key is present
    try:
        from openai import OpenAI  # type: ignore
        client = OpenAI()

        system_instruction = (
            "You are SmartStudy AI, an intelligent, encouraging study assistant. Always tailor your response "
            "directly to the student's study material provided in the prompt. Output clean Markdown or structured JSON as requested."
        )

        user_prompt = f"Study Material Title: {file_name}\n"
        if doc_text:
            user_prompt += f"Document Content Excerpt:\n\"\"\"\n{doc_text[:4000]}\n\"\"\"\n\n"
        
        if action == "summarize":
            user_prompt += "Provide a clear, high-yield summary of this study material with key bullet points, core definitions, and key takeaways."
        elif action == "flashcards":
            user_prompt += (
                "Generate 6 high-yield study flashcards based on this material. "
                "Return JSON matching: [{\"front\": \"Question/Term\", \"back\": \"Answer/Definition\", \"category\": \"Topic\"}]"
            )
        elif action == "quiz":
            user_prompt += (
                "Generate 5 multiple-choice quiz questions based on this material. "
                "Return JSON matching: [{\"id\": \"q1\", \"question\": \"...\", \"options\": [\"A\", \"B\", \"C\", \"D\"], \"answerIndex\": 0, \"explanation\": \"...\"}]"
            )
        elif action == "explain":
            user_prompt += f"Explain the main concepts in {file_name} simply, using clear analogies and step-by-step breakdowns."
        else:
            user_prompt += f"User Query: {user_message}\nAnswer concisely and accurately based on the study material."

        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.2
        )

        reply_content = resp.choices[0].message.content or ""

        # Parse JSON for flashcards/quiz if possible
        if action in ["flashcards", "quiz"]:
            try:
                json_match = re.search(r'\[.*\]', reply_content, re.DOTALL)
                if json_match:
                    parsed_json = json.loads(json_match.group(0))
                    return jsonify({
                        action: parsed_json,
                        "text": reply_content,
                        "html": f"<pre class='text-xs overflow-auto'>{reply_content}</pre>"
                    })
            except Exception:
                pass

        return jsonify({
            "text": reply_content,
            "html": f"<div class='prose dark:prose-invert text-sm'>{reply_content}</div>"
        })

    except Exception as err:
        print(f"OpenAI call failed ({err}), using local fallback.")
        return jsonify(generate_local_fallback(action, file_name, doc_text, user_message))

@app.get("/<path:filepath>")
def serve_static(filepath: str):
    target = BASE_DIR / filepath
    if not target.exists():
        abort(404)
    return send_from_directory(str(BASE_DIR), filepath)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
