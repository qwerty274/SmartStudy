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

from werkzeug.security import generate_password_hash, check_password_hash

BASE_DIR = Path(__file__).parent.resolve()
if os.environ.get("VERCEL") or os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
    UPLOAD_DIR = Path("/tmp/uploads")
else:
    UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

# MongoDB Setup
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017/smartstudy")
mongo_client = None
users_col = None

try:
    from pymongo import MongoClient  # type: ignore
    mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=2000)
    db = mongo_client.get_database()
    users_col = db["users"]
except Exception as e:
    print(f"MongoDB connection notice: {e}")

app = Flask(
    __name__,
    static_folder=str(BASE_DIR),
    static_url_path="",
)

STOP_WORDS = {
    "the", "a", "an", "in", "on", "at", "by", "for", "with", "about", "against", "between",
    "into", "through", "during", "before", "after", "above", "below", "to", "from", "up",
    "down", "of", "off", "over", "under", "again", "further", "then", "once", "here", "there",
    "when", "where", "why", "how", "all", "any", "both", "each", "few", "more", "most", "other",
    "some", "such", "no", "nor", "not", "only", "own", "same", "so", "than", "too", "very",
    "s", "t", "can", "will", "just", "don", "should", "now", "this", "that", "these", "those",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had", "do", "does", "did",
    "it", "its", "they", "them", "their", "we", "our", "us", "you", "your", "he", "him", "his",
    "she", "her", "hers", "i", "me", "my", "according", "furthermore", "however", "therefore",
    "chapter", "page", "section", "figure", "table", "note", "notes", "pdf", "file",
    "ans", "answer", "question", "q", "q1", "q2", "q3", "q4", "q5", "q6", "q7", "q8", "q9", "q10",
    "sol", "solution", "ex", "example", "def", "definition"
}

import zlib

def raw_pdf_stream_extractor(filepath: Path) -> str:
    """Decompresses PDF FlateDecode streams to extract text from compressed PDFs without external dependencies."""
    text_chunks = []
    try:
        content = filepath.read_bytes()
        
        # 1. Try decompressed FlateDecode streams
        stream_matches = re.findall(rb'stream\r?\n(.*?)\r?\nendstream', content, re.DOTALL)
        for stream in stream_matches:
            try:
                decompressed = zlib.decompress(stream)
                tj_matches = re.findall(rb'\(([^()]{1,500})\)\s*T[jJ]', decompressed)
                for match in tj_matches:
                    try:
                        dec = match.decode('utf-8', errors='ignore').strip()
                        if len(dec) >= 2 and any(c.isalpha() for c in dec):
                            text_chunks.append(dec)
                    except Exception:
                        pass

                arr_matches = re.findall(rb'\[\s*\(([^()]{1,500})\)\s*\]\s*TJ', decompressed)
                for m in arr_matches:
                    try:
                        dec = m.decode('utf-8', errors='ignore').strip()
                        if len(dec) >= 2 and any(c.isalpha() for c in dec):
                            text_chunks.append(dec)
                    except Exception:
                        pass
            except Exception:
                pass

        # 2. Try uncompressed streams if flate decode yielded nothing
        if not text_chunks:
            tj_matches = re.findall(rb'\(([^()]{2,500})\)\s*T[jJ]', content)
            for match in tj_matches:
                try:
                    dec = match.decode('utf-8', errors='ignore').strip()
                    if len(dec) >= 2 and any(c.isalpha() for c in dec):
                        text_chunks.append(dec)
                except Exception:
                    pass

        return " ".join(text_chunks).strip()
    except Exception as e:
        print(f"Raw PDF stream extraction failed: {e}")
        return ""

try:
    import pdfplumber  # type: ignore
except ImportError:
    pdfplumber = None

def extract_text_from_pdf(filepath: Path) -> str:
    """Extract text from a PDF file using pdfplumber, fitz, pypdf, or zlib stream fallback."""
    text_content = []
    
    # Method 1: pdfplumber (highest fidelity text & table extractor)
    if pdfplumber is not None:
        try:
            with pdfplumber.open(filepath) as pdf:
                for page in pdf.pages:
                    t = page.extract_text()
                    if t: text_content.append(t)
            if text_content and len("\n\n".join(text_content).strip()) > 30:
                return "\n\n".join(text_content).strip()
        except Exception as e:
            print(f"pdfplumber extraction warning: {e}")

    # Method 2: PyMuPDF (fitz)
    try:
        import fitz  # type: ignore
        doc = fitz.open(filepath)
        for page in doc:
            t = page.get_text()
            if t: text_content.append(t)
        if text_content and len("\n\n".join(text_content).strip()) > 30:
            return "\n\n".join(text_content).strip()
    except Exception:
        pass

    # Method 3: pypdf / PyPDF2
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
    if not full_text:
        # Method 4: Decompressed PDF Stream Parser
        full_text = raw_pdf_stream_extractor(filepath)
    return full_text

def extract_meaningful_terms_and_definitions(text: str, fallback_topic: str) -> List[Dict[str, str]]:
    """Intelligent Multi-Pattern Study Material & Concept Extractor."""
    items = []
    seen = set()

    if text and len(text.strip()) > 10:
        # Pattern 1: Question-Answer pairs (e.g. "Q1. What is Encapsulation? Ans: ...")
        qa_matches = re.findall(r'(?i)(?:Q\d*[:.]?|\d+[.:])\s*([^\n?]+\?)\s*(?:Ans(?:wer)?[:.]?|\n+)?\s*([^\n]{10,350})', text)
        for q, a in qa_matches:
            q_clean = q.strip()
            a_clean = re.sub(r'(?i)^(?:Ans(?:wer)?|A|Sol(?:ution)?)[:.]?\s*', '', a.strip()).strip()
            if q_clean.lower() not in seen and len(q_clean) > 8 and len(a_clean) > 5:
                seen.add(q_clean.lower())
                items.append({
                    "term": q_clean[:35],
                    "question": q_clean,
                    "answer": a_clean,
                    "category": "Exam Question"
                })

        # Pattern 2: Definitions (e.g. "Photosynthesis is the process by which...")
        def_matches = re.findall(r'(?i)\b([A-Z][A-Za-z0-9\s-]{2,40})\b\s+(?:is|are|refers to|means|defined as|states that)\s+([^.!?\n]{15,280})', text)
        for term, definition in def_matches:
            t_clean = term.strip()
            d_clean = definition.strip()
            if t_clean.lower() not in STOP_WORDS and len(t_clean.split()) <= 5 and t_clean.lower() not in seen:
                seen.add(t_clean.lower())
                # Front: [Question/Statement] Back: [Answer/Completion] without repeating front text in back
                items.append({
                    "term": t_clean,
                    "question": f"What is {t_clean}?",
                    "answer": d_clean if d_clean[0].isupper() else d_clean.capitalize(),
                    "category": "Core Definition"
                })

        # Pattern 3: Bullet points / Key-value notes (e.g. "- Polymorphism: Ability to take many forms")
        kv_matches = re.findall(r'(?m)^\s*[-•*]?\s*([A-Za-z0-9\s-]{2,35})\s*[:=-]\s*([^\n]{10,250})', text)
        for term, definition in kv_matches:
            t_clean = term.strip()
            d_clean = definition.strip()
            if t_clean.lower() not in STOP_WORDS and len(t_clean.split()) <= 5 and t_clean.lower() not in seen:
                seen.add(t_clean.lower())
                items.append({
                    "term": t_clean,
                    "question": f"Define {t_clean}.",
                    "answer": d_clean,
                    "category": "Key Concept"
                })

        # Pattern 4: Sentence extractions containing domain terms
        clean_text = re.sub(r'\s+', ' ', text).strip()
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', clean_text) if len(s.strip()) > 25]

        for stmt in sentences:
            if len(items) >= 15:
                break
            stmt_clean = re.sub(r'(?i)^(?:Q\d*[:.]?|\d+[.:]|Ans(?:wer)?[:.]?)\s*', '', stmt).strip()
            words = [w.strip('.,;:()"\'') for w in stmt_clean.split()]
            meaningful = [w for w in words if w.lower() not in STOP_WORDS and len(w) > 3]
            if meaningful and len(stmt_clean) > 20:
                key_concept = " ".join(meaningful[:2]).title()
                if key_concept.lower() not in seen:
                    seen.add(key_concept.lower())
                    items.append({
                        "term": key_concept,
                        "question": f"What does the material state regarding {key_concept}?",
                        "answer": stmt_clean,
                        "category": "High-Yield Point"
                    })

    return items

def generate_local_fallback(action: str, file_name: str, doc_text: str, user_message: str = "") -> Dict[str, Any]:
    """Generates intelligent offline responses, flashcards, and quizzes directly from document text."""
    extracted_items = extract_meaningful_terms_and_definitions(doc_text, file_name)

    if not extracted_items:
        # Clear warning message when PDF text could not be extracted (e.g. scanned PDF image)
        warning_msg = (
            f"⚠️ Could not extract plain text from <b>{file_name}</b> (it might be a scanned image PDF). "
            f"Please click <b>'✍️ Paste Note'</b> in the sidebar to paste your study text directly, "
            f"or add an API Key in <b>🔑 AI Key</b> for full AI vision generation!"
        )
        return {
            "text": f"Could not extract readable text from {file_name}. Please use 'Paste Note' or add an AI Key.",
            "html": f"<div class='p-3 bg-amber-500/20 border border-amber-500/40 text-amber-300 rounded-xl text-xs'>{warning_msg}</div>",
            "flashcards": [],
            "quiz": []
        }

    # Build Flashcards
    cards = []
    for i, item in enumerate(extracted_items[:10]):
        cards.append({
            "id": f"card_{i+1}",
            "front": item["question"],
            "back": item["answer"],
            "category": item["category"],
            "mastered": False
        })

    # Build Quiz Questions with realistic options
    quiz_items = []
    for i, item in enumerate(extracted_items[:8]):
        correct_ans = item["answer"]
        distractors = []
        for other in extracted_items:
            if other["answer"] != correct_ans and len(distractors) < 3:
                distractors.append(other["answer"])
        
        while len(distractors) < 3:
            distractor_templates = [
                f"The concept of {item['term']} is restricted strictly to theoretical models without practical application.",
                f"According to the material, {item['term']} was disproved and replaced by modern standards.",
                f"This term represents an unrelated secondary variable with negligible impact on the topic."
            ]
            distractors.append(distractor_templates[len(distractors)])

        options = [correct_ans, distractors[0], distractors[1], distractors[2]]
        correct_idx = i % 4
        if correct_idx != 0:
            options[0], options[correct_idx] = options[correct_idx], options[0]

        q_title = item["question"] if item.get("category") == "Exam Question" else f"Regarding '{item['term']}', which statement is correct based on {file_name}?"

        quiz_items.append({
            "id": f"q_{i+1}",
            "question": q_title,
            "options": options,
            "answerIndex": correct_idx,
            "explanation": f"Supported by study material: \"{correct_ans}\""
        })

    # Summary Generation
    bullet_list = "\n".join([f"• **{item['term']}**: {item['answer']}" for item in extracted_items[:8]])
    summary_html = f"<div class='space-y-2'><h4 class='font-bold text-slate-800 dark:text-slate-100'>Summary of {file_name}:</h4><ul class='list-disc pl-5 space-y-1 text-sm'>" + "".join([f"<li><b>{item['term']}:</b> {item['answer']}</li>" for item in extracted_items[:8]]) + "</ul></div>"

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
            "text": f"Generated {len(cards)} tailored flashcards from {file_name}."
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
        explanation = f"### Concept Explanation for {file_name}\n\n" + "\n\n".join([f"**{item['term']}:** {item['answer']}" for item in extracted_items[:4]])
        return {"text": explanation, "html": f"<div class='prose dark:prose-invert text-sm'>{explanation}</div>"}

    # Default Chat
    first_item = extracted_items[0]
    response_msg = f"I've analyzed **{file_name}**. " + (f"Regarding '{user_message}': " if user_message else "") + f"\n\nHere is a key concept from your notes:\n> **{first_item['term']}:** {first_item['answer']}\n\nHow else can I help you study this material?"
    return {"text": response_msg, "html": f"<p class='text-sm'>{response_msg}</p>"}

def call_gemini_api(api_key: str, system_prompt: str, user_prompt: str) -> Optional[str]:
    """Call Google Gemini API using SDK or direct HTTP REST API."""
    # Method 1: google.generativeai SDK
    try:
        import google.generativeai as genai  # type: ignore
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            system_instruction=system_prompt
        )
        response = model.generate_content(user_prompt)
        if response and response.text:
            return response.text.strip()
    except Exception as e:
        print(f"Gemini SDK call note: {e}")

    # Method 2: Direct Google Gemini REST API (urllib built-in fallback)
    try:
        import urllib.request
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={api_key}"
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": f"{system_prompt}\n\n{user_prompt}"}]
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 2048
            }
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=15) as res:
            res_data = json.loads(res.read().decode("utf-8"))
            candidates = res_data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "").strip()
    except Exception as err:
        print(f"Gemini REST API error: {err}")

    return None

@app.post("/api/upload")
def upload_file():
    """Upload study material endpoint: saves file and extracts text using pypdf/pdfplumber/zlib."""
    if 'file' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file uploaded'}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({'status': 'error', 'message': 'Empty filename'}), 400

    unique_prefix = uuid.uuid4().hex[:8]
    safe_filename = f"{unique_prefix}_{file.filename}"
    save_path = UPLOAD_DIR / safe_filename
    file.save(save_path)

    extracted_text = ""
    if file.filename.lower().endswith(".pdf"):
        extracted_text = extract_text_from_pdf(save_path)
    else:
        try:
            extracted_text = save_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            extracted_text = ""

    return jsonify({
        'status': 'success',
        'fileUrl': f"/uploads/{safe_filename}",
        'fileName': file.filename,
        'text': extracted_text
    })

@app.post("/api/auth/signup")
def auth_signup():
    """Sign up new user and save details into MongoDB."""
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = (data.get("password") or "").strip()
    name = (data.get("name") or "").strip()

    if not email or not password:
        return jsonify({"status": "error", "message": "Email and password are required."}), 400

    if users_col is not None:
        try:
            existing = users_col.find_one({"email": email})
            if existing:
                return jsonify({"status": "error", "message": "An account with this email already exists."}), 400

            pwd_hash = generate_password_hash(password)
            user_name = name or email.split("@")[0]
            user_doc = {
                "name": user_name,
                "email": email,
                "password": pwd_hash
            }
            users_col.insert_one(user_doc)
            return jsonify({
                "status": "success",
                "message": "Account created successfully.",
                "user": {"name": user_name, "email": email}
            })
        except Exception as err:
            print(f"MongoDB signup warning/error: {err}")

    # Fallback response if MongoDB server is offline
    user_name = name or email.split("@")[0]
    return jsonify({
        "status": "success",
        "message": "Account created (session mode).",
        "user": {"name": user_name, "email": email}
    })

@app.post("/api/auth/login")
def auth_login():
    """Authenticate user against MongoDB database."""
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = (data.get("password") or "").strip()

    if not email or not password:
        return jsonify({"status": "error", "message": "Email and password are required."}), 400

    if users_col is not None:
        try:
            user = users_col.find_one({"email": email})
            if not user or not check_password_hash(user.get("password", ""), password):
                return jsonify({"status": "error", "message": "Invalid email or password."}), 401

            user_name = user.get("name") or email.split("@")[0]
            return jsonify({
                "status": "success",
                "message": "Login successful.",
                "user": {"name": user_name, "email": email}
            })
        except Exception as err:
            print(f"MongoDB login warning/error: {err}")

    # Fallback if DB offline
    user_name = email.split("@")[0]
    return jsonify({
        "status": "success",
        "message": "Login successful (session mode).",
        "user": {"name": user_name, "email": email}
    })

@app.post("/api/bot")
def api_bot():
    """Contextual AI Study Bot endpoint powered by Google Gemini AI."""
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "chat").lower()
    subject_id = data.get("subjectId") or ""
    file_name = data.get("fileName") or "Study Material"
    doc_text = data.get("text") or ""
    user_message = data.get("userMessage") or data.get("prompt") or ""

    api_key = data.get("apiKey") or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or os.environ.get("OPENAI_API_KEY")

    if not api_key:
        return jsonify(generate_local_fallback(action, file_name, doc_text, user_message))

    system_instruction = (
        "You are SmartStudy AI powered by Google Gemini. Always ground your answers strictly "
        "in the student's study material provided in the prompt. Return high-yield, clear definitions, flashcards, and quizzes."
    )

    user_prompt = f"Study Material Title: {file_name}\n"
    if doc_text:
        user_prompt += f"Document Content Excerpt:\n\"\"\"\n{doc_text[:6000]}\n\"\"\"\n\n"
    
    if action == "summarize":
        user_prompt += "Provide a clear, high-yield summary of this study material with key bullet points, core definitions, and key takeaways."
    elif action == "flashcards":
        user_prompt += (
            "Generate 6-8 high-yield study flashcards based directly on key terms, concepts, and passages in this material. "
            "STRICT RULE: Front: [Question/Statement] | Back: [Answer/Completion]. "
            "Do NOT repeat the front text in the back. Treat all source text as factual. "
            "Return ONLY a raw JSON array matching: [{\"front\": \"Question/Statement\", \"back\": \"Answer/Completion\", \"category\": \"Topic\"}]"
        )
    elif action == "quiz":
        user_prompt += (
            "Generate 5 multiple-choice quiz questions based directly on this study material. "
            "Return ONLY a raw JSON array matching: [{\"id\": \"q1\", \"question\": \"...\", \"options\": [\"A\", \"B\", \"C\", \"D\"], \"answerIndex\": 0, \"explanation\": \"...\"}]"
        )
    elif action == "explain":
        user_prompt += f"Explain the main concepts in {file_name} simply, using clear analogies and step-by-step breakdowns."
    else:
        user_prompt += f"User Query: {user_message}\nAnswer concisely and accurately based on the study material."

    # Try Gemini API call first
    reply_content = call_gemini_api(api_key, system_instruction, user_prompt)

    # Fallback to OpenAI if api_key starts with 'sk-' and Gemini didn't answer
    if not reply_content and api_key.startswith("sk-"):
        try:
            from openai import OpenAI  # type: ignore
            client = OpenAI(api_key=api_key)
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2
            )
            reply_content = resp.choices[0].message.content or ""
        except Exception as err:
            print(f"OpenAI fallback error: {err}")

    if not reply_content:
        return jsonify(generate_local_fallback(action, file_name, doc_text, user_message))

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

@app.get("/")
def index():
    return send_from_directory(str(BASE_DIR), "index.html")

@app.get("/<path:filepath>")
def serve_static(filepath: str):
    target = BASE_DIR / filepath
    if not target.exists():
        abort(404)
    return send_from_directory(str(BASE_DIR), filepath)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
