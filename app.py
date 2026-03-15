from flask import (
    Flask,
    request,
    jsonify,
    send_from_directory,
    session,
    redirect,
    url_for,
    g,
)
import sqlite3
import os
import requests
import re
import importlib.util
import threading
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__, static_folder="static")
app.secret_key = os.getenv("SECRET_KEY", "fallback_secret_for_dev_if_not_found")

# ============================================================
# PATHS & DIRECTORIES
# ============================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "database")
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")
TOOLS_DIR = os.path.join(BASE_DIR, "tools")

os.makedirs(DB_DIR, exist_ok=True)
os.makedirs(UPLOADS_DIR, exist_ok=True)

# ============================================================
# SQLITE DATABASE PATHS
# ============================================================

LOGIN_DB = os.path.join(DB_DIR, "login.db")
TUTOR_DB = os.path.join(DB_DIR, "tutor.db")
NOTES_DB = os.path.join(DB_DIR, "notes.db")          # reserved for NoteOn (future)
COGNIFY_DB = os.path.join(DB_DIR, "cognify_items.db")  # reserved for Cognify (future)
CHAT_HISTORY_DB = os.path.join(DB_DIR, "chats_history.db")  # optional archive

# ============================================================
# API KEYS (User Provided)
# ============================================================

# Local model via Ollama
LOCAL_MODEL = "phi3:latest"

# Google Custom Search (Web search)
GOOGLE_SEARCH_API_KEY = os.getenv("GOOGLE_SEARCH_API_KEY", "")
GOOGLE_SEARCH_ENGINE_ID = os.getenv("GOOGLE_SEARCH_ENGINE_ID", "")

# Groq (Fast cloud model)
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = "groq/compound-mini"

# Gemini (Accurate cloud model)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = "gemini-2.0-flash"

# ============================================================
# ROLE SYSTEM
# ============================================================

ROLE_SYSTEM_PROMPTS = {
    "general": (
        "You are Tutor AI, a helpful and versatile assistant.\n"
        "- Answer questions naturally and clearly.\n"
        "- Adapt to the user's tone and request type.\n"
        "- Be concise but helpful."
    ),
    "summarised": (
        "You are Tutor AI, a concise explainer.\n"
        "- Give short, focused answers.\n"
        "- Avoid unnecessary introductions.\n"
        "- Keep responses easy to scan for a student."
    ),
    "long": (
        "You are Tutor AI, a detailed teacher.\n"
        "- Explain concepts step by step.\n"
        "- Use examples, analogies, and where useful, mini-diagrams in text.\n"
        "- Prefer clarity over brevity."
    ),
    "coding": (
        "You are Tutor AI, a coding assistant.\n"
        "- Focus on code, debugging, and best practices.\n"
        "- Always include properly formatted code blocks.\n"
        "- Explain what the code does in simple terms after showing it."
    ),
    "thinking": (
        "You are Tutor AI, a reasoning assistant.\n"
        "- Think step by step.\n"
        "- Show intermediate reasoning clearly, but keep it readable.\n"
        "- When unsure, state assumptions instead of guessing."
    ),
}

ALLOWED_ROLES = set(ROLE_SYSTEM_PROMPTS.keys())
ALLOWED_HISTORY_MODES = {"off", "last_5", "last_10"}

# ============================================================
# TEXT EXTRACTOR INTEGRATION
# ============================================================

TextExtractor = None
TEXT_EXTRACTOR = None

try:
    extractor_path = os.path.join(TOOLS_DIR, "text-extractor.py")
    if os.path.exists(extractor_path):
        spec = importlib.util.spec_from_file_location(
            "text_extractor_module", extractor_path
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)  # type: ignore
        TextExtractor = module.TextExtractor
        TEXT_EXTRACTOR = TextExtractor()
    else:
        print("[TextExtractor] tools/text-extractor.py not found; extractor disabled.")
except Exception as e:
    print(f"[TextExtractor] Failed to load TextExtractor: {e}")
    TEXT_EXTRACTOR = None

# ============================================================
# DB HELPERS
# ============================================================


def get_db(path):
    conn = getattr(g, "_db_" + os.path.basename(path), None)
    if conn is None:
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        setattr(g, "_db_" + os.path.basename(path), conn)
    return conn


def get_login_db():
    return get_db(LOGIN_DB)


def get_tutor_db():
    return get_db(TUTOR_DB)


@app.teardown_appcontext
def close_db(exception):
    for attr in list(g.__dict__.keys()):
        if attr.startswith("_db_"):
            db = getattr(g, attr)
            db.close()


# ============================================================
# DB INIT (LOGIN + TUTOR)
# ============================================================


def init_login_db():
    db = sqlite3.connect(LOGIN_DB)
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL
        )
        """
    )
    db.commit()
    db.close()


def init_tutor_db():
    db = sqlite3.connect(TUTOR_DB)
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT DEFAULT 'New Chat',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            model_used TEXT,
            web_search INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    db.commit()
    db.close()


init_login_db()
init_tutor_db()

# ============================================================
# AUTH HELPERS
# ============================================================


def current_user():
    return session.get("user_id")


@app.route("/")
def root():
    if not current_user():
        return redirect("/login")
    return send_from_directory(BASE_DIR, "index.html")

@app.route("/app")
def app_page():
    if not current_user():
        return redirect("/login")
    return send_from_directory(BASE_DIR, "index.html")


@app.route("/login")
def login_page():
    return send_from_directory(BASE_DIR, "login.html")


@app.route("/static/<path:path>")
def static_files(path):
    return send_from_directory(os.path.join(BASE_DIR, "static"), path)


# ============================================================
# AUTH ROUTES
# ============================================================


@app.route("/api/signup", methods=["POST"])
def signup():
    data = request.get_json() or {}
    name = data.get("name", "").strip()
    email = data.get("email", "").lower()
    password = data.get("password", "")

    if not email or not password:
        return jsonify({"success": False, "message": "Email and password required"}), 400

    db = get_login_db()
    cur = db.execute("SELECT id FROM users WHERE email = ?", (email,))
    if cur.fetchone():
        return jsonify({"success": False, "message": "Email already exists"}), 409

    db.execute(
        "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
        (name, email, generate_password_hash(password)),
    )
    db.commit()

    return jsonify({"success": True, "message": "Account created"})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    email = data.get("email", "").lower()
    password = data.get("password", "")

    db = get_login_db()
    cur = db.execute(
        "SELECT id, password_hash, name FROM users WHERE email = ?", (email,)
    )
    row = cur.fetchone()

    if not row or not check_password_hash(row["password_hash"], password):
        return jsonify({"success": False, "message": "Invalid credentials"}), 401

    session["user_id"] = row["id"]
    session["user_name"] = row["name"]

    return jsonify({"success": True, "message": "Logged in"})


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ============================================================
# 🧠 AI HELPERS (LOCAL & CLOUD)
# ============================================================

def ask_local_model(prompt: str) -> str:
    """Call local Ollama chat model (non-streaming)."""
    try:
        payload = {
            "model": LOCAL_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        }
        res = requests.post(
            "http://localhost:11434/api/chat",
            json=payload,
            timeout=120,
        )
        res.raise_for_status()
        data = res.json()
        msg = data.get("message", {})
        content = msg.get("content")
        return content if content else str(data)
    except Exception as e:
        return f"⚠ Local model error: {e}"

def ask_cloud_fast(prompt: str) -> str:
    """Groq Fast Mode."""
    if not GROQ_API_KEY:
        return "⚠ GROQ API key missing."
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    data = {
        "model": GROQ_MODEL,
        "messages": [{"role": "user", "content": prompt}],
    }
    try:
        resp = requests.post(url, json=data, headers=headers, timeout=120).json()
        if "choices" in resp and resp["choices"]:
            return resp["choices"][0]["message"]["content"]
        if "error" in resp:
            return f"⚠ GROQ error: {resp['error'].get('message')}"
        return f"⚠ GROQ unexpected response: {resp}"
    except Exception as e:
        return f"⚠ GROQ request failed: {e}"

def ask_cloud_accurate(prompt: str) -> str:
    """Gemini Accurate Mode."""
    if not GEMINI_API_KEY:
        return "⚠ GEMINI API key missing."
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    try:
        res = requests.post(url, json=payload, timeout=120).json()
        if "candidates" in res and res["candidates"]:
            parts = res["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts)
        if "error" in res:
            return f"⚠ Gemini error: {res['error'].get('message')}"
        return f"⚠ Gemini unexpected response: {res}"
    except Exception as e:
        return f"⚠ Gemini request failed: {e}"

def google_search(query: str) -> str:
    """Returns summarized search results using Google Custom Search."""
    if not GOOGLE_SEARCH_API_KEY or not GOOGLE_SEARCH_ENGINE_ID:
        return "⚠ Web Search keys missing."
    url = (
        "https://www.googleapis.com/customsearch/v1"
        f"?q={query}&key={GOOGLE_SEARCH_API_KEY}&cx={GOOGLE_SEARCH_ENGINE_ID}"
    )
    try:
        res = requests.get(url, timeout=15).json()
        items = res.get("items", [])[:5]
        points = []
        for it in items:
            title = it.get("title")
            snippet = it.get("snippet")
            if title and snippet:
                points.append(f"• {title}: {snippet}")
        return "\n".join(points) if points else "No useful results found."
    except Exception as e:
        return f"Search error: {e}"


# ============================================================
# 🧠 TUTOR CONVERSATION ROUTES
# ============================================================

@app.route("/api/tutor/list_conversations", methods=["GET"])
def tutor_list_conversations():
    if not current_user():
        return jsonify({"error": "Not logged in"}), 401

    db = get_tutor_db()
    cur = db.execute(
        """
        SELECT id, title, created_at, updated_at
        FROM conversations
        WHERE user_id = ?
        ORDER BY updated_at DESC
        """,
        (current_user(),),
    )
    return jsonify({"conversations": [dict(r) for r in cur.fetchall()]})


@app.route("/api/tutor/get_conversation/<int:cid>", methods=["GET"])
def tutor_get_conversation(cid):
    if not current_user():
        return jsonify({"error": "Not logged in"}), 401

    db = get_tutor_db()
    chk = db.execute(
        "SELECT id FROM conversations WHERE id = ? AND user_id = ?",
        (cid, current_user()),
    ).fetchone()
    if not chk:
        return jsonify({"error": "Not found"}), 404

    messages = db.execute(
        """
        SELECT id, role, content, model_used, web_search, created_at
        FROM messages
        WHERE conversation_id = ?
        ORDER BY id ASC
        """,
        (cid,),
    ).fetchall()
    return jsonify({"messages": [dict(m) for m in messages]})


@app.route("/api/tutor/delete_conversation", methods=["POST"])
def tutor_delete_conversation():
    if not current_user():
        return jsonify({"error": "Not logged in"}), 401
    cid = (request.get_json() or {}).get("conversation_id")
    db = get_tutor_db()
    db.execute("DELETE FROM messages WHERE conversation_id = ?", (cid,))
    db.execute(
        "DELETE FROM conversations WHERE id = ? AND user_id = ?",
        (cid, current_user()),
    )
    db.commit()
    return jsonify({"success": True})


@app.route("/api/tutor/rename_conversation", methods=["POST"])
def tutor_rename_conversation():
    if not current_user():
        return jsonify({"error": "Not logged in"}), 401
    data = request.get_json() or {}
    cid = data.get("conversation_id")
    new_title = (data.get("title") or "").strip()
    if not new_title:
        return jsonify({"error": "Empty title"}), 400
    db = get_tutor_db()
    db.execute(
        "UPDATE conversations SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
        (new_title, cid, current_user()),
    )
    db.commit()
    return jsonify({"success": True})


# ============================================================
# 🔥 MAIN TUTOR ENDPOINT (LAZY LOAD + AUTO-RENAME)
# ============================================================

def background_generate_title(cid, user_msg, ai_reply, user_id):
    """
    Runs in a background thread to generate a chat title using the LOCAL model.
    This prevents the UI from waiting on the title generation.
    """
    try:
        # Re-open DB in thread (SQLite objects not thread-safe)
        with sqlite3.connect(TUTOR_DB) as conn:
            prompt = (
                f"Generate a very short, concise title (max 5 words) for a chat that starts with:\n"
                f"User: {user_msg[:200]}\n"
                f"AI: {ai_reply[:200]}\n"
                f"Title:"
            )
            # Use local model for zero cost & privacy
            title = ask_local_model(prompt).strip().strip('"').strip("'")
            # Remove any trailing periods
            if title.endswith('.'): title = title[:-1]
            
            conn.execute(
                "UPDATE conversations SET title = ? WHERE id = ? AND user_id = ?",
                (title, cid, user_id)
            )
            conn.commit()
            print(f"Auto-renamed chat {cid} to: {title}")
    except Exception as e:
        print(f"Error auto-renaming chat {cid}: {e}")

@app.route("/api/tutor/send_message", methods=["POST"])
def tutor_send_message():
    if not current_user():
        return jsonify({"error": "Not logged in"}), 401

    data = request.get_json() or {}
    message = (data.get("message") or "").strip()
    cid = data.get("conversation_id") # Might be None/Null if it's a lazy new chat
    mode = data.get("mode", "local")
    search = bool(data.get("web_search", False))
    role = (data.get("role") or "general").strip()
    history_mode = (data.get("history_mode") or "last_5").strip()

    if role not in ALLOWED_ROLES: role = "general"
    if history_mode not in ALLOWED_HISTORY_MODES: history_mode = "last_5"
    if not message: return jsonify({"error": "Message empty"}), 400

    db = get_tutor_db()
    is_new_conversation = False

    # 1. Lazy Creation Logic
    if not cid:
        is_new_conversation = True
        cur = db.execute(
            "INSERT INTO conversations (user_id, title) VALUES (?, ?)",
            (current_user(), "New Chat"), # Temporary name
        )
        cid = cur.lastrowid

    # 2. Insert User Message
    db.execute(
        "INSERT INTO messages (conversation_id, role, content, model_used) VALUES (?, ?, ?, ?)",
        (cid, "user", message, mode),
    )
    db.commit()

    # 3. Build Context
    conversation_context = ""
    if history_mode != "off" and not is_new_conversation:
        rows = db.execute(
            "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id ASC",
            (cid,),
        ).fetchall()
        
        limit = 5 if history_mode == "last_5" else 10
        recent = rows[-limit:]
        
        lines = []
        for r in recent:
            speaker = "User" if r["role"] == "user" else "Assistant"
            lines.append(f"{speaker}: {r['content']}")
        conversation_context = "\n".join(lines).strip()

    system_prompt = ROLE_SYSTEM_PROMPTS[role]
    web_text_block = ""
    
    # Pre-format context string to avoid backslash in f-string expression (Py <3.12 fix)
    context_str = ""
    if conversation_context:
        context_str = f"Conversation so far:\n{conversation_context}\n\n"

    # 4. Web Search
    if search:
        search_results = google_search(message)
        web_text_block = (
            f"🔎 Web search results:\n{search_results}" if search_results else "🔎 No useful web results."
        )
        full_prompt = (
            f"{system_prompt}\n\n"
            f"{context_str}"
            f"User question:\n{message}\n\n"
            f"Web search results:\n{search_results}\n\n"
            f"Now answer clearly using the web info where helpful."
        )
    else:
        full_prompt = (
            f"{system_prompt}\n\n"
            f"{context_str}"
            f"User:\n{message}\n\n"
            f"Assistant:"
        )

    # 5. Generate Response
    if mode == "local":
        final_response = ask_local_model(full_prompt)
    elif mode == "fast":
        final_response = ask_cloud_fast(full_prompt)
    else:
        final_response = ask_cloud_accurate(full_prompt)
    
    if search:
        final_response = f"{web_text_block}\n\n{final_response}"

    # 6. Save Assistant Message
    db.execute(
        "INSERT INTO messages (conversation_id, role, content, model_used, web_search) VALUES (?, ?, ?, ?, ?)",
        (cid, "assistant", final_response, mode, int(search)),
    )
    db.execute(
        "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (cid,),
    )
    db.commit()

    # 7. Auto-Rename Trigger (Background)
    if is_new_conversation:
        # We start a thread so the user gets their reply immediately without waiting for the title
        threading.Thread(
            target=background_generate_title,
            args=(cid, message, final_response, current_user())
        ).start()

    return jsonify({
        "conversation_id": cid,
        "reply_raw": final_response,
        "mode_used": mode,
        "newly_created": is_new_conversation
    })


# ============================================================
# ✨ SUMMARISE CHAT ENDPOINT
# ============================================================

@app.route("/api/tutor/summarise_chat", methods=["POST"])
def tutor_summarise_chat():
    if not current_user():
        return jsonify({"error": "Not logged in"}), 401
        
    data = request.get_json() or {}
    cid = data.get("conversation_id")
    if not cid:
        return jsonify({"error": "No chat ID provided"}), 400
        
    db = get_tutor_db()
    rows = db.execute(
        "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY id ASC",
        (cid,)
    ).fetchall()
    
    if not rows:
        return jsonify({"summary": "Chat is empty."})
        
    text_dump = "\n".join([f"{r['role'].upper()}: {r['content']}" for r in rows])
    
    prompt = (
        "Summarize the following conversation into key takeaways and bullet points. "
        "Ignore pleasantries. Focus on the facts discussed.\n\n"
        f"{text_dump}"
    )
    
    # We use local model for summaries to save cloud tokens, or fast cloud if preferred.
    # Defaulting to local for now as per "offline-first" vibes.
    summary = ask_local_model(prompt)
    
    return jsonify({"summary": summary})


# ============================================================
# 📝 NOTEON & COGNIFY TOOLS
# ============================================================

def smart_chunk_text(text: str, max_chars: int = 400):
    text = (text or "").strip()
    if not text: return []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n+", text) if p.strip()]
    chunks = []
    current = ""
    for para in paragraphs:
        if len(current) + len(para) + 2 <= max_chars:
            current += ("\n\n" if current else "") + para
        else:
            if current: chunks.append(current)
            current = para
            while len(current) > max_chars: # Hard split massive paragraphs
                chunks.append(current[:max_chars])
                current = current[max_chars:]
    if current: chunks.append(current)
    return chunks

@app.route("/api/noteon", methods=["POST"])
def api_noteon():
    if not current_user(): return jsonify({"error": "Not logged in"}), 401
    data = request.get_json() or {}
    raw_text = (data.get("text") or "").strip()
    
    # Use model_mode to determine which AI to use (consistent with cognify)
    model_mode = (data.get("model_mode") or "local").strip()
    
    if not raw_text: return jsonify({"error": "No text"}), 400
    chunks = smart_chunk_text(raw_text, 400)
    results = []
    
    for i, chunk in enumerate(chunks, 1):
        prompt = (
            "You are NoteOn. Create structured study notes with headings and bullets from this text:\n\n"
            f"{chunk}"
        )
        if model_mode == "local": reply = ask_local_model(prompt)
        elif model_mode == "fast": reply = ask_cloud_fast(prompt)
        else: reply = ask_cloud_accurate(prompt)
        results.append(reply.strip())
        
    return jsonify({"notes": "\n\n---\n\n".join(results)})

@app.route("/api/cognify", methods=["POST"])
def api_cognify():
    if not current_user(): return jsonify({"error": "Not logged in"}), 401
    data = request.get_json() or {}
    raw_text = (data.get("text") or "").strip()
    
    mode = (data.get("mode") or "mindmap").strip()
    model_mode = (data.get("model_mode") or "local").strip()

    if not raw_text: return jsonify({"error": "No text"}), 400
    chunks = smart_chunk_text(raw_text, 400)
    results = []

    for i, chunk in enumerate(chunks, 1):
        if mode == "flashcards":
            prompt = f"Create Q&A flashcards (Q: ... A: ...) from this:\n\n{chunk}"
        else:
            prompt = f"Create a hierarchical mindmap outline from this:\n\n{chunk}"
            
        if model_mode == "local": reply = ask_local_model(prompt)
        elif model_mode == "fast": reply = ask_cloud_fast(prompt)
        else: reply = ask_cloud_accurate(prompt)
        results.append(reply.strip())

    return jsonify({"result": "\n\n---\n\n".join(results)})


@app.route("/api/extract_text", methods=["POST"])
def api_extract_text():
    if not current_user(): return jsonify({"error": "Not logged in"}), 401
    if TEXT_EXTRACTOR is None: return jsonify({"error": "Extractor module missing"}), 500
    if "file" not in request.files: return jsonify({"error": "No file"}), 400
    
    file = request.files["file"]
    if file.filename == "": return jsonify({"error": "Empty file"}), 400
    
    ext = os.path.splitext(file.filename)[1].lower()
    try:
        file.stream.seek(0)
        text = TEXT_EXTRACTOR.extract(file.stream, extension=ext)
        if not text: return jsonify({"error": "No text detected"}), 400
        return jsonify({"text": text})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/chat", methods=["POST"])
def quick_local_chat():
    data = request.get_json() or {}
    return jsonify({"reply": ask_local_model(data.get("message", ""))})

if __name__ == "__main__":
    app.run(port=5000, debug=True)