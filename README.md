# AI Tutor Web Application

A smart AI chatbot and study companion application built with Flask and plain HTML/JS/CSS. Provides interactive AI conversations, document text extraction, note generation, and mental maps (flashcards & mindmaps) powered by multiple language models.

## Features

- **🎓 AI Tutor Chat:** Real-time conversational AI equipped with multiple LLMs (Local `phi3`, cloud Fast `groq/compound-mini`, cloud Accurate `gemini-2.0-flash`). Supports web search toggles and different tutor personalities like General, Summarised, Detailed, Coding, and Thinking.
- **📝 NoteOn:** Automatically converts large texts or study materials into structured bulleted notes using smart chunking algorithms.
- **🧠 Cognify:** Transforms raw text into mental maps or Q&A flashcards for active recall study techniques.
- **📎 File Extraction:** Users can upload documents (e.g., .txt, .pdf, .docx, .png) and the app will natively extract text content to be appended into conversations or tools via the `text-extractor.py` bridge.
- **🔒 Authentication:** Has basic account signup and login system integrated using SQLite and Werkzeug hashing. Chats are saved separately by user identity.

## Local Development & Startup

This application requires an active virtual environment with necessary dependencies installed. 

### Prerequisites

- Python 3.9+
- Ollama (running locally with `phi3:latest` for the local chat interface)

### 1. Set Up Environment Variables

First, create a `.env` file in the root directory based on the following template, and fill in your keys:

```ini
SECRET_KEY="your_secure_flask_secret_key"
GOOGLE_SEARCH_API_KEY="your_google_search_key"
GOOGLE_SEARCH_ENGINE_ID="your_google_cx_id"
GROQ_API_KEY="your_groq_api_key_here"
GEMINI_API_KEY="your_gemini_api_key_here"
```

### 2. Activate Virtual Environment and Install Requirements

Make sure your isolated virtual environment (`venv`) is active.

```powershell
# Windows
.\venv\Scripts\activate
```

Next, ensure you have python packages like `Flask`, `requests`, `python-dotenv`, and `werkzeug` installed. You can install missing dependencies directly via pip:

```powershell
pip install Flask requests python-dotenv werkzeug
```

### 3. Run the Server

**The Easy Way (Windows only):**
Simply double-click the `run.bat` file in your project folder, or run it from the root of your project:
```powershell
.\run.bat
```
This script will automatically activate the virtual environment and start the Flask server for you.

**The Manual Way:**
If you prefer running it manually after activating your virtual environment (`venv`):

```powershell
python app.py
```

The terminal will confirm that the debugger is active. Open a web browser and navigate to `http://127.0.0.1:5000` assuming the default port isn't configured differently.
