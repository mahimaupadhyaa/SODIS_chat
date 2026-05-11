import streamlit as st
import requests
import json
from datetime import datetime
import uuid
import time
import base64
import os




st.markdown("""
<style>
/* Hide anchor link icons next to headers */
a.st-emotion-cache-eczf16,
a[href^="#"] {
    display: none !important;
}

/* Position the collapsed sidebar control button to match close button */
[data-testid="collapsedControl"] {
    position: fixed !important;
    top: 95px !important;  /* Aligns with sidebar content area */
    left: 10px !important;
    z-index: 999999 !important;
    background: #28314f !important;
    border-radius: 8px !important;
    padding: 8px 12px !important;
    box-shadow: 0 2px 8px rgba(0,0,0,0.3) !important;
}

[data-testid="collapsedControl"]:hover {
    background: #3b4a7c !important;
    box-shadow: 0 0 8px rgba(77, 94, 166, 0.6) !important;
}

/* Style the button inside collapsed control */
[data-testid="collapsedControl"] button {
    color: #fff !important;
    background: transparent !important;
    border: none !important;
    padding: 0 !important;
}

</style>
""", unsafe_allow_html=True)


# -------------------------------
# Helper to convert image to base64
# -------------------------------
def image_to_base64(image_path):
    with open(image_path, "rb") as img_file:
        return base64.b64encode(img_file.read()).decode()






# ==================== SESSION PERSISTENCE ====================

def get_user_id():
    """Get or create a unique user ID for this browser"""
    # Use query params to persist user_id across reloads
    query_params = st.query_params
    
    if "user_id" in query_params:
        return query_params["user_id"]
    else:
        new_user_id = str(uuid.uuid4())
        st.query_params["user_id"] = new_user_id
        return new_user_id

def save_session_to_backend():
    """Save current session state to backend"""
    try:
        user_id = st.session_state.get("user_id")
        if not user_id:
            return
        
        # Prepare session state (exclude internal Streamlit vars)
        session_data = {
            "conversations": st.session_state.get("conversations", {}),
            "current_conversation_id": st.session_state.get("current_conversation_id"),
            "show_file_upload": st.session_state.get("show_file_upload", False),
            "show_doc_manager": st.session_state.get("show_doc_manager", False),
        }
        
        payload = {
            "user_id": user_id,
            "session_state": session_data
        }
        
        response = requests.post(
            f"{API_BASE_URL}/api/session/save",
            json=payload,
            timeout=5
        )
        
        if response.status_code == 200:
            st.session_state.last_save_time = datetime.now()
            
    except Exception as e:
        # Silent fail - don't interrupt user experience
        pass

def load_session_from_backend():
    """Load session state from backend on page load"""
    try:
        user_id = st.session_state.get("user_id")
        if not user_id:
            return False
        
        response = requests.get(
            f"{API_BASE_URL}/api/session/{user_id}",
            timeout=5
        )
        
        if response.status_code == 200:
            data = response.json()
            session_state = data.get("session_state")
            
            if session_state:
                # Restore conversations
                if "conversations" in session_state:
                    st.session_state.conversations = session_state["conversations"]
                
                # Restore current conversation
                if "current_conversation_id" in session_state:
                    st.session_state.current_conversation_id = session_state["current_conversation_id"]
                
                # Restore UI state
                if "show_file_upload" in session_state:
                    st.session_state.show_file_upload = session_state["show_file_upload"]
                
                if "show_doc_manager" in session_state:
                    st.session_state.show_doc_manager = session_state["show_doc_manager"]
                
                return True
        
        return False
        
    except Exception as e:
        return False





# -------------------------------
# Configuration
# -------------------------------
API_BASE_URL = os.environ.get("API_BASE_URL", "http://localhost:8000")



# -------------------------------
# Document API functions  (single canonical set)
# -------------------------------
def get_documents():
    try:
        res = requests.get(f"{API_BASE_URL}/api/documents")
        # DEBUG lines kept in case you want to inspect calls
        st.debug = getattr(st, "debug", None)
        # Avoid writing debug to UI in production; use st.write only if needed
        # st.write("DEBUG: response code:", res.status_code)
        # st.write("DEBUG: response content:", res.text)
        if res.status_code == 200:
            data = res.json()
            # If backend returns {"documents": [...] } normalize it
            if isinstance(data, dict) and "documents" in data:
                return data["documents"]
            return data
        else:
            return []
    except Exception as e:
        # don't crash UI; return empty list and show brief error
        st.error(f"Error fetching documents: {e}")
        return []




def upload_document(file):
    # attempt to handle both UploadedFile objects (have getvalue) and raw file objects
    try:
        if hasattr(file, "getvalue"):
            files = {"file": (file.name, file.getvalue())}
        else:
            files = {"file": (file.name, file, getattr(file, "type", "application/octet-stream"))}
        res = requests.post(f"{API_BASE_URL}/api/documents/upload", files=files, timeout=300)
        try:
            return res.json()
        except Exception:
            return {"success": res.status_code == 200}
    except Exception as e:
        return {"success": False, "error": str(e)}



# def query_system(question, session_id):
#     try:
#         payload = {"question": question, "session_id": session_id, "top_k": 8}
#         response = requests.post(f"{API_BASE_URL}/api/query", json=payload, timeout=180)
#         return response.json()
#     except Exception as e:
#         return {"answer": f"Error: {str(e)}", "sources": [], "chunks_used": 0, "session_id": session_id}



def query_system(question, session_id):
    try:
        payload = {"question": question, "session_id": session_id, "top_k": 8}
        response = requests.post(
            f"{API_BASE_URL}/api/query",
            json=payload,
            timeout=180
        )

        # Handle backend errors properly
        if response.status_code != 200:
            error_msg = response.json().get("detail", "Unknown error")
            return {
                "answer": f"❌ {error_msg}",
                "sources": [],
                "chunks_used": 0,
                "session_id": session_id,
                "error": True
            }

        return response.json()

    except Exception as e:
        return {
            "answer": f"❌ Backend connection error: {str(e)}",
            "sources": [],
            "chunks_used": 0,
            "session_id": session_id,
            "error": True
        }



def delete_document(doc_id):
    """
    Sends a DELETE request to backend to delete a document by ID.
    Returns True if deletion succeeded, False otherwise.
    """
    try:
        response = requests.delete(f"{API_BASE_URL}/api/documents/{doc_id}")
        if response.status_code == 200:
            data = response.json()
            return data.get("success", False)
        else:
            st.error(f"Failed to delete document. Status code: {response.status_code}")
            return False
    except Exception as e:
        st.error(f"Error deleting document: {e}")
        return False


# # -------------------------------
# # Session initialization
# # -------------------------------
# if 'conversations' not in st.session_state:
#     st.session_state.conversations = {}

# if 'current_conversation_id' not in st.session_state:
#     st.session_state.current_conversation_id = str(uuid.uuid4())
#     st.session_state.conversations[st.session_state.current_conversation_id] = {
#         'id': st.session_state.current_conversation_id,
#         'title': 'New Chat',
#         'messages': [],
#         'created_at': datetime.now().isoformat(),
#         'updated_at': datetime.now().isoformat()
#     }

# if 'documents' not in st.session_state:
#     st.session_state.documents = []

# if 'show_file_upload' not in st.session_state:
#     st.session_state.show_file_upload = False

# if 'show_doc_manager' not in st.session_state:
#     st.session_state.show_doc_manager = False











# ==================== SESSION INITIALIZATION ====================

# Initialize user_id FIRST
if 'user_id' not in st.session_state:
    st.session_state.user_id = get_user_id()

# Try to load existing session
if 'session_loaded' not in st.session_state:
    st.session_state.session_loaded = False
    
    # Attempt to restore from backend
    restored = load_session_from_backend()
    
    if not restored:
        # Initialize fresh session
        if 'conversations' not in st.session_state:
            st.session_state.conversations = {}
        
        if 'current_conversation_id' not in st.session_state:
            st.session_state.current_conversation_id = str(uuid.uuid4())
            st.session_state.conversations[st.session_state.current_conversation_id] = {
                'id': st.session_state.current_conversation_id,
                'title': 'New Chat',
                'messages': [],
                'created_at': datetime.now().isoformat(),
                'updated_at': datetime.now().isoformat()
            }
    
    st.session_state.session_loaded = True

# Initialize other state variables
if 'documents' not in st.session_state:
    st.session_state.documents = []

if 'show_file_upload' not in st.session_state:
    st.session_state.show_file_upload = False

if 'show_doc_manager' not in st.session_state:
    st.session_state.show_doc_manager = False

if 'show_about' not in st.session_state:
    st.session_state.show_about = False

# Auto-save session every 30 seconds
if 'last_save_time' not in st.session_state:
    st.session_state.last_save_time = datetime.now()

current_time = datetime.now()
time_since_save = (current_time - st.session_state.last_save_time).total_seconds()

if time_since_save > 30:  # Auto-save every 30 seconds
    save_session_to_backend()




# -------------------------------
# Top bar logos and professional colors
# -------------------------------
left_logo = image_to_base64("assets/drdo.png")
right_logo = image_to_base64("assets/Indian_Navy_Insignia.png")


st.markdown("""
<style>
/* Hide Streamlit deploy bar / notification bar */
#MainMenu, footer, header, .css-1k0ckh2 {visibility: hidden;}
</style>
""", unsafe_allow_html=True)


st.markdown(f"""
<style>

/* --- General Font --- */
html, body, [data-testid="stAppViewContainer"] {{
    font-family: 'Inter', 'Segoe UI', Roboto, sans-serif !important;
}}

/* --- Top Bar --- */
.top-bar {{
    position: fixed;
    top: 0; left: 0;
    width: 100%;
    height: 80px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0 30px;
    background: linear-gradient(90deg, #0b1b35 0%, #10294f 100%);
    color: white;
    border-bottom: 1px solid rgba(255,255,255,0.1);
    box-shadow: 0 4px 10px rgba(0,0,0,0.4);
    z-index: 1000;
}}
.top-bar img {{
    height: 65px;
    filter: drop-shadow(0 0 3px rgba(255,255,255,0.2));
}}
.top-bar h1 {{
    font-size: 1.8rem;
    font-weight: 700;
    color: #f8fafc;
    letter-spacing: 0.5px;
    text-shadow: 0 1px 3px rgba(0,0,0,0.4);
    margin: 0;

    /* Ensures text is centered inside the h1 box */
    text-align: center;

    /* OPTIONAL: prevents text from forcing layout shift */
    line-height: 1.2;
}}

/* Subtitle style */
.top-bar h1 .subtitle {{
    display: block;
    font-size: 0.9rem;
    font-weight: 400;
    margin-top: 4px;
    opacity: 0.9;
}}

/* --- Sidebar --- */
[data-testid="stSidebar"] {{
    margin-top: 80px !important;
    height: calc(100% - 80px) !important;
    background: #1e1e2f !important;
    color: #f5f5f5 !important;
    border-right: 1px solid rgba(255,255,255,0.05);
    box-shadow: 2px 0 6px rgba(0,0,0,0.3);
}}
[data-testid="stSidebar"] * {{
    color: #f5f5f5 !important;
    font-size: 15px;
}}
[data-testid="stSidebar"] .stButton > button {{
    background: linear-gradient(90deg, #28314f 0%, #323c63 100%);
    border: none;
    color: #fff !important;
    border-radius: 8px;
    font-weight: 500;
    padding: 6px 0;
    transition: all 0.2s ease;
}}
[data-testid="stSidebar"] .stButton > button:hover {{
    background: linear-gradient(90deg, #3b4a7c 0%, #4d5ea6 100%);
    box-shadow: 0 0 8px rgba(77, 94, 166, 0.6);
    transform: translateY(-1px);
}}
[data-testid="stSidebar"] .stButton > button:active {{
    transform: translateY(0);
    box-shadow: none;
}}

/* --- Scroll + Container Padding --- */
.block-container {{
    padding-top: 100px !important;
}}
::-webkit-scrollbar {{
    width: 8px;
}}
::-webkit-scrollbar-thumb {{
    background: rgba(255,255,255,0.2);
    border-radius: 8px;
}}
::-webkit-scrollbar-thumb:hover {{
    background: rgba(255,255,255,0.35);
}}

/* --- Document Popup Consistency --- */
.document-popup {{
    border: 1px solid rgba(0,0,0,0.1);
}}
</style>

<div class="top-bar">
    <img src="data:image/png;base64,{left_logo}" alt="Left Logo">
    <h1>
    SODIS
    <span class="subtitle">(Secure offline Document Intelligent System)</span>
    </h1>
    <img src="data:image/png;base64,{right_logo}" alt="Right Logo">
</div>
""", unsafe_allow_html=True)



# -------------------------------
# About Section - Popup Version
# -------------------------------

APP_VERSION = "v1.1.1"
LAST_UPDATED = "17 November 2025"
APP_DESCRIPTION = (
    "SODIS Chat (Machine-Assisted Natural Text Reasoning and Analysis) is an intelligent document interaction system "
    "that allows users to upload, manage, and chat with documents using natural language queries. "
    "It combines RAG-based retrieval with neural text generation for accurate and explainable responses."
)

if "show_about" not in st.session_state:
    st.session_state.show_about = False

# --- Top bar button ---
col1, col2, col3 = st.columns([8, 1, 1])
with col3:
    # DO NOT render info button when About popup is open
    if (not st.session_state.show_doc_manager) and (not st.session_state.show_about):
        if st.button("ℹ️", use_container_width=True):
            st.session_state.show_about = True
            st.rerun()



# --- About Popup ---
if st.session_state.show_about:
    st.markdown("""
    <style>
    /* Hide info icon inside About popup only */
    .about-popup [data-testid="stAlert"] svg {
        display: none !important;
    }

    /* Optional: remove left padding reserved for icon */
    .about-popup [data-testid="stAlert"] {
        padding-left: 1rem !important;
    }
    </style>
    """, unsafe_allow_html=True)
    

if st.session_state.show_about:
    # Inject overlay CSS
    st.markdown("""
    <style>
    /* Overlay backdrop */
    .stApp::before {
        content: '';
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.75);
        backdrop-filter: blur(4px);
        z-index: 999998;
    }
    
    /* Center the popup content */
    .main .block-container {
        position: fixed !important;
        top: 50% !important;
        left: 50% !important;
        transform: translate(-50%, -50%) !important;
        background: #ffffff !important;
        padding: 35px !important;
        border-radius: 16px !important;
        width: 90% !important;
        max-width: 700px !important;
        max-height: 80vh !important;
        overflow-y: auto !important;
        box-shadow: 0 10px 40px rgba(0, 0, 0, 0.4) !important;
        z-index: 999999 !important;
        animation: aboutPopupSlideIn 0.3s ease-out !important;
    }
    
    @keyframes aboutPopupSlideIn {
        from {
            opacity: 0;
            transform: translate(-50%, -60%);
        }
        to {
            opacity: 1;
            transform: translate(-50%, -50%);
        }
    }
    
    /* Hide sidebar when popup is open */
    [data-testid="stSidebar"] {
        display: none !important;
    }
    
    /* Hide top bar when popup is open */
    .top-bar {
        display: none !important;
    }
    
    /* Hide the info button in top right corner */
    header {
        display: none !important;
    }
    
    /* Style the popup header */
    .main .block-container h3 {
        margin-top: 0 !important;
        color: #1e3a8a !important;
        font-size: 1.6rem !important;
        border-bottom: 2px solid #e5e7eb !important;
        padding-bottom: 10px !important;
        margin-bottom: 20px !important;
    }
    
    /* Info section styling */
    .about-info {
        line-height: 1.8;
        color: #374151;
    }
    
    .about-info strong {
        color: #1e3a8a;
        font-weight: 600;
    }
    
    /* Custom scrollbar */
    .main .block-container::-webkit-scrollbar {
        width: 10px;
    }
    
    .main .block-container::-webkit-scrollbar-track {
        background: #f1f1f1;
        border-radius: 10px;
    }
    
    .main .block-container::-webkit-scrollbar-thumb {
        background: #888;
        border-radius: 10px;
    }
    
    .main .block-container::-webkit-scrollbar-thumb:hover {
        background: #555;
    }
    </style>
    """, unsafe_allow_html=True)
    
    # Header with close button
    col_header, col_close = st.columns([5, 1])
    with col_header:
        st.markdown("### About SODIS Chat")
    with col_close:
        if st.button("✖️", key="close_about_popup", help="Close", use_container_width=True):
            st.session_state.show_about = False
            st.rerun()
        
    # About content
    st.markdown(f"""
    <div class="about-info">
        <p><strong>Version:</strong> {APP_VERSION}</p>
        <p><strong>Last Updated:</strong> {LAST_UPDATED}</p>
        <br>
        <p><strong>Description:</strong></p>
        <p>{APP_DESCRIPTION}</p>

    </div>
    """, unsafe_allow_html=True)
    
    st.markdown("---")
    
    # Footer info
    st.markdown("""
    <div style="text-align: center; color: #6b7280; font-size: 0.9rem;">
        <p>Developed for DRDO & Indian Navy</p>
        <p>© 2025 SODIS Chat. All rights reserved.</p>
    </div>
    """, unsafe_allow_html=True)
    
    # Stop rendering the rest of the page
    st.stop()
    


# --------------------------
# helper functions 
# --------------------------
def get_current_conversation():
    return st.session_state.conversations.get(st.session_state.current_conversation_id, {})

def update_conversation_title(conv_id, first_message):
    title = first_message[:50] + "..." if len(first_message) > 50 else first_message
    st.session_state.conversations[conv_id]['title'] = title
    st.session_state.conversations[conv_id]['updated_at'] = datetime.now().isoformat()
    save_session_to_backend()

def create_new_conversation():
    old_id = st.session_state.get("current_conversation_id")

    # ✅ 1) Reset backend conversation
    try:
        requests.post(
            f"{API_BASE_URL}/api/ollama/clear-conversation",
            json={"session_id": old_id},   
            timeout=10
        )
    except Exception as e:
        print("Failed to reset backend conversation:", e)

    # ✅ 2) Create new frontend record
    new_id = str(uuid.uuid4())
    st.session_state.conversations[new_id] = {
        'id': new_id,
        'title': 'New Chat',
        'messages': [],
        'created_at': datetime.now().isoformat(),
        'updated_at': datetime.now().isoformat()
    }

    # ✅ 3) Switch to new chat
    st.session_state.current_conversation_id = new_id

def switch_conversation(conv_id):
    st.session_state.current_conversation_id = conv_id

def delete_conversation(conv_id):
    if conv_id in st.session_state.conversations:
        del st.session_state.conversations[conv_id]
        if st.session_state.current_conversation_id == conv_id:
            if st.session_state.conversations:
                st.session_state.current_conversation_id = list(st.session_state.conversations.keys())[0]
            else:
                create_new_conversation()

def add_message_to_current_conversation(
    role,
    content,
    sources=None,
    chunks_used=None
):
    conv = get_current_conversation()

    message = {
        "role": role,
        "content": content,
        "sources": sources or [],
        "chunks_used": chunks_used,
        "timestamp": datetime.now().isoformat(),
    }

    # Assign UUID to assistant responses
    if role == "assistant":
        message["answer_id"] = str(uuid.uuid4())

    # Append to conversation
    conv["messages"].append(message)
    conv["updated_at"] = datetime.now().isoformat()

    # Set conversation title based on first user message
    if role == "user" and len(conv["messages"]) == 1:
        update_conversation_title(st.session_state.current_conversation_id, content)

    save_session_to_backend()  # Save after adding message

# # Continue with rest of your UI code...
# st.write("✅ Session Persistence Active")
# st.write(f"User ID: {st.session_state.user_id[:8]}...")
# st.write(f"Conversations: {len(st.session_state.conversations)}")

        
def get_file_icon(filename):
    ext = filename.lower().split('.')[-1]
    icons = {'pdf': '📕', 'docx': '📘', 'doc': '📘', 'txt': '📄', 'default': '📎'}
    return icons.get(ext, icons['default'])



def generate_document_list_html():
    """Render a dynamic list of uploaded documents with delete buttons."""
    docs = st.session_state.get("documents", [])
    if not docs:
        return "<p style='color:#666;'>No documents uploaded yet.</p>"

    html = "<div style='margin-top:10px;'>"
    for doc in docs:
        doc_id = doc.get("id", "")
        name = doc.get("filename", "Unnamed file")
        # uploaded = doc.get("uploaded_at") or doc.get("created_at") or doc.get("timestamp") or "Unknown"
        uploaded = doc.get("uploaded_at", "Unknown")

        icon = get_file_icon(name)

        html += f"""
        <div style="
            display:flex;
            justify-content:space-between;
            align-items:center;
            border:1px solid #e5e7eb;
            border-radius:8px;
            padding:10px 14px;
            margin-bottom:8px;
            background-color:#fafafa;">
            <div style="flex:1;">
                {icon} <strong>{name}</strong><br>
                <small style='color:#666;'>Uploaded: {uploaded}</small>
            </div>
            <form action="" method="post">
                <button type="button" class="delete-btn" onclick="fetch('/_stcore/delete_doc/{doc_id}', {{method:'POST'}})">
                    🗑️ Delete
                </button>
            </form>
        </div>
        """
    html += "</div>"
    return html




def render_sources(sources):
    for i, source in enumerate(sources, 1):
        filename = source.get("filename", "Unknown")
        score = float(source.get("score", 0))  # ensure it's a number
        preview = source.get("text_preview", "")
        st.markdown(f"""
        <div class="source-box">
            <strong>Source {i}: {filename}</strong> (Relevance: {score:.2f})<br/>
            <em>{preview}</em>
        </div>
        """, unsafe_allow_html=True)

# -------------------------------
# Feedback helper 
# -------------------------------
def send_feedback(session_id, message_timestamp, rating, comment=None, answer_id=None):
    try:
        rating_value = 5 if rating == "up" else 1
        payload = {
            "session_id": session_id,
            "message_timestamp": message_timestamp,
            "answer_id": answer_id or str(uuid.uuid4()),
            "rating": rating_value,
            "comment": comment,
        }
        response = requests.post(f"{API_BASE_URL}/api/feedback", json=payload, timeout=10)
        if response.status_code == 200:
            return response.json()
        else:
            try:
                error_detail = response.json().get("detail", "Unknown backend error")
            except Exception:
                error_detail = response.text
            return {"success": False, "error": error_detail}
    except Exception as e:
        return {"success": False, "error": str(e)}

# -----------------------
# Hybrid Query Function
# -----------------------
def query_system_hybrid(question, session_id):
    """Query using hybrid RAG (vector + graph)"""
    try:
        payload = {
            "question": question,
            "session_id": session_id,
            "top_k": 5,
            "graph_depth": 2
        }
        response = requests.post(
            f"{API_BASE_URL}/api/query/hybrid",
            json=payload,
            timeout=180
        )

        if response.status_code != 200:
            error_msg = response.json().get("detail", "Unknown error")
            return {
                "answer": f"❌ {error_msg}",
                "sources": [],
                "chunks_used": 0,
                "session_id": session_id,
                "mode": "hybrid",
                "error": True
            }

        return response.json()

    except Exception as e:
        return {
            "answer": f"❌ Backend connection error: {str(e)}",
            "sources": [],
            "chunks_used": 0,
            "session_id": session_id,
            "mode": "hybrid",
            "error": True
        }


def get_graph_stats():
    """Get knowledge graph statistics"""
    try:
        response = requests.get(f"{API_BASE_URL}/api/graph/stats", timeout=10)
        if response.status_code == 200:
            return response.json()
        return None
    except:
        return None

# -------------------------------
# Sidebar: Conversations & Document Manager Trigger
# -------------------------------

with st.sidebar:
    # New Chat
    if st.button("➕ New Chat", use_container_width=True, type="primary"):
        create_new_conversation()
        st.rerun()

    # When user clicks the button
    if st.button("Manage Documents", use_container_width=True):
        st.session_state.show_doc_manager = True
        st.rerun()
    
    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)
    
    # Conversations list
    st.markdown("### 💬 Conversations")
    sorted_convs = sorted(st.session_state.conversations.values(), key=lambda x: x['updated_at'], reverse=True)
    for conv in sorted_convs:
        is_active = conv['id'] == st.session_state.current_conversation_id
        col1, col2 = st.columns([5, 1])
        with col1:
            if st.button(conv['title'][:35], key=f"conv_{conv['id']}", use_container_width=True, type="secondary" if not is_active else "primary"):
                switch_conversation(conv['id'])
                st.rerun()                                               
        with col2:
            if st.button("🗑️", key=f"del_{conv['id']}", help="Delete conversation"):
                delete_conversation(conv['id'])
                st.rerun()
        if is_active and conv['messages']:
            st.caption(f"💬 {len(conv['messages'])} messages")
    
    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)

with st.sidebar:
    
    st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)
    
    # Query Mode Selection
    st.markdown("### ⚙️ Query Settings")
    
    if 'query_mode' not in st.session_state:
        st.session_state.query_mode = "standard"
    
    query_mode = st.radio(
        "Query Mode",
        ["Standard RAG", "Hybrid (RAG + Graph)"],
        index=0 if st.session_state.query_mode == "standard" else 1,
        help="Standard uses vector search only. Hybrid combines vector search with knowledge graph.",
        key="query_mode_selector"
    )
    
    if query_mode == "Standard RAG":
        st.session_state.query_mode = "standard"
    else:
        st.session_state.query_mode = "hybrid"
    
    # Show graph stats if hybrid mode
    if st.session_state.query_mode == "hybrid":
        stats = get_graph_stats()
        if stats:
            st.markdown("**Graph Statistics:**")
            col1, col2 = st.columns(2)
            with col1:
                st.metric("Entities", stats.get("entities", 0))
            with col2:
                st.metric("Relations", stats.get("relations", 0))
        else:
            st.caption("⚠️ No graph data available")


        if st.session_state.query_mode == "hybrid":
            st.markdown('<div class="section-divider"></div>', unsafe_allow_html=True)
            st.markdown("### 🕸️ Graph Explorer")
            
            if st.button("View Graph Stats", use_container_width=True):
                stats = get_graph_stats()
                if stats:
                    st.success(f"""
                    **Knowledge Graph:**
                    - {stats['entities']} entities
                    - {stats['relations']} relationships
                    - {stats['documents']} documents
                    """)
                else:
                    st.info("No graph data available yet")

# # -------------------------------
# #  Document Manager Popup (Working Version)
# # -------------------------------

# if st.session_state.show_doc_manager:
#     st.markdown("""
#     <style>
#     /* Completely remove Streamlit header */
#     header {
#         display: none !important;
#     }
#     </style>
#     """, unsafe_allow_html=True)



    
# if st.session_state.show_doc_manager:
#     st.session_state.documents = get_documents()

#     # Inject overlay CSS with dropdown that scrolls with content
#     st.markdown("""
#     <style>
#     /* Overlay backdrop */
#     .stApp::before {
#         content: '';
#         position: fixed;
#         top: 0;
#         left: 0;
#         width: 100vw;
#         height: 100vh;
#         background: rgba(0, 0, 0, 0.75);
#         backdrop-filter: blur(4px);
#         z-index: 999998;
#     }
    
#     /* Center the popup content */
#     .main .block-container {
#         position: fixed !important;
#         top: 50% !important;
#         left: 50% !important;
#         transform: translate(-50%, -50%) !important;
#         background: #ffffff !important;
#         padding: 30px !important;
#         border-radius: 16px !important;
#         width: 85% !important;
#         max-width: 1000px !important;
#         max-height: 85vh !important;
#         overflow-y: auto !important;
#         box-shadow: 0 10px 40px rgba(0, 0, 0, 0.4) !important;
#         z-index: 999999 !important;
#         animation: popupSlideIn 0.3s ease-out !important;
#     }
    
#     @keyframes popupSlideIn {
#         from {
#             opacity: 0;
#             transform: translate(-50%, -60%);
#         }
#         to {
#             opacity: 1;
#             transform: translate(-50%, -50%);
#         }
#     }
    
#     /* Hide sidebar when popup is open */
#     [data-testid="stSidebar"] {
#         display: none !important;
#     }
    
#     /* Hide top bar when popup is open */
#     .top-bar {
#         display: none !important;
#     }

  
#     /* Style the popup header */
#     .main .block-container h2 {
#         margin-top: 0 !important;
#         color: #1e3a8a !important;
#         font-size: 1.8rem !important;
#         border-bottom: 2px solid #e5e7eb !important;
#         padding-bottom: 10px !important;
#         margin-bottom: 20px !important;
#     }
    
#     /* Document cards */
#     .doc-card {
#         border: 1px solid #e0e0e0;
#         border-radius: 12px;
#         padding: 12px 16px;
#         margin-bottom: 12px;
#         background: linear-gradient(135deg, #fafafa 0%, #f5f5f5 100%);
#         transition: all 0.2s ease;
#     }
    
#     .doc-card:hover {
#         box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
#         transform: translateY(-2px);
#     }
    
#     /* Custom scrollbar */
#     .main .block-container::-webkit-scrollbar {
#         width: 10px;
#     }
    
#     .main .block-container::-webkit-scrollbar-track {
#         background: #f1f1f1;
#         border-radius: 10px;
#     }
    
#     .main .block-container::-webkit-scrollbar-thumb {
#         background: #888;
#         border-radius: 10px;
#     }
    
#     .main .block-container::-webkit-scrollbar-thumb:hover {
#         background: #555;
#     }


#     /* Ensure dropdown menu stays stable and scrollable */
#     div[data-baseweb="menu"] {
#         max-height: 300px !important;
#         overflow-y: auto !important;
#         background: white !important;
#         border-radius: 8px !important;
#         box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15) !important;
#         border: 1px solid #e5e7eb !important;
#     }
#     /* Style select box container */
#     div[data-baseweb="select"] {
#         position: relative !important;
#     }


#     /* Prevent scroll events from closing dropdown */
#     div[data-baseweb="select"] {
#         position: relative !important;
#     }

  
#     /* Stop scroll propagation on dropdown menu */
#     div[data-baseweb="menu"] {
#         max-height: 300px !important;
#         overflow-y: auto !important;
#         background: white !important;
#         border-radius: 8px !important;
#         box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15) !important;
#         border: 1px solid #e5e7eb !important;
#         pointer-events: auto !important;
#     }

#     /* Prevent parent scroll from affecting dropdown */
#     .main .block-container {
#         overflow-y: auto !important;
#         scroll-behavior: smooth !important;
#     }

#     </style>
#     """, unsafe_allow_html=True)


    
#     # Header with close button
#     col_header, col_close = st.columns([6, 1])
#     with col_header:
#         st.markdown("## 📂 Document Manager")
#     with col_close:
#         if st.button("✖️", key="close_doc_manager_top", help="Close", use_container_width=True):
#             st.session_state.show_doc_manager = False
#             st.rerun()

#     docs = st.session_state.documents

#     # ---------------- Pagination/Search/Sort State ----------------
#     if "doc_page" not in st.session_state:
#         st.session_state.doc_page = 1
#     if "search_query" not in st.session_state:
#         st.session_state.search_query = ""
#     if "sort_option" not in st.session_state:
#         st.session_state.sort_option = "Newest First"


#     # ---------------- Search & Sort ----------------
#     search_col, sort_col = st.columns([3, 2])
#     with search_col:
#         # Use a separate widget key and update session state based on widget value
#         search_input = st.text_input(
#             "🔍 Search documents by filename",
#             value="",
#             placeholder="Type to filter...",
#             key="doc_search_input"
#         )
#         # Update session state with current input (empty string if cleared)
#         st.session_state.search_query = search_input


#     with sort_col:
#         st.session_state.sort_option = st.selectbox(
#             "Sort by",
#             ["Newest First", "Oldest First", "Filename (A–Z)", "Filename (Z–A)"],
#             index=["Newest First", "Oldest First", "Filename (A–Z)", "Filename (Z–A)"].index(st.session_state.sort_option),
#             key="doc_sort"
#         )

#     # Filter + sort logic
#     filtered_docs = [d for d in docs if st.session_state.search_query.lower() in d.get("filename", "").lower()]
#     if st.session_state.sort_option == "Newest First":
#         filtered_docs.sort(key=lambda x: x.get("uploaded_at", ""), reverse=True)
#     elif st.session_state.sort_option == "Oldest First":
#         filtered_docs.sort(key=lambda x: x.get("uploaded_at", ""))
#     elif st.session_state.sort_option == "Filename (A–Z)":
#         filtered_docs.sort(key=lambda x: x.get("filename", "").lower())
#     elif st.session_state.sort_option == "Filename (Z–A)":
#         filtered_docs.sort(key=lambda x: x.get("filename", "").lower(), reverse=True)

#     # ---------------- Pagination ----------------
#     items_per_page = 10
#     total_pages = max(1, (len(filtered_docs) + items_per_page - 1) // items_per_page)
#     st.session_state.doc_page = min(st.session_state.doc_page, total_pages)
#     start_idx = (st.session_state.doc_page - 1) * items_per_page
#     end_idx = start_idx + items_per_page
#     visible_docs = filtered_docs[start_idx:end_idx]

#     st.markdown("---")

#     if not docs:
#         st.info("📭 No documents uploaded yet. Upload some files to get started!")
#     else:
#         # Delete All button
#         col_delete, col_info = st.columns([2, 6])
#         with col_delete:
#             if st.button("🧹 Delete All Documents", type="secondary", use_container_width=True, key="delete_all_btn"):
#                 st.session_state.delete_all_confirm = True

#         # Confirmation Dialog
#         if st.session_state.get("delete_all_confirm", False):
#             st.warning("⚠️ **This will permanently delete ALL documents.** This action cannot be undone!")
#             col_cancel, col_confirm = st.columns([1, 1])
#             with col_cancel:
#                 if st.button("❌ Cancel", type="secondary", use_container_width=True, key="cancel_delete_all"):
#                     st.session_state.delete_all_confirm = False
#                     st.rerun()
#             with col_confirm:
#                 if st.button("✅ Confirm Delete All", type="primary", use_container_width=True, key="confirm_delete_all"):
#                     response = requests.delete(f"{API_BASE_URL}/api/documents")
#                     if response.status_code == 200 and response.json().get("success"):
#                         st.success("✅ All documents deleted successfully!")
#                         st.session_state.documents = get_documents()
#                         st.session_state.doc_page = 1
#                         st.session_state.delete_all_confirm = False
#                         time.sleep(1)
#                         st.rerun()
#                     else:
#                         st.error(f"Failed to delete all: {response.text}")
#                         st.session_state.delete_all_confirm = False
#             st.markdown("---")

#         # Document list
#         st.markdown(f"### 📄 Documents ({len(filtered_docs)} total)")
        
#         for idx, doc in enumerate(visible_docs):
#             doc_id = doc.get("document_id")
#             filename = doc.get("filename", "Unknown")
#             uploaded = (
#                 doc.get("uploaded_at")
#                 or doc.get("created_at")
#                 or doc.get("timestamp")
#                 or "Unknown"
#             )
#             icon = get_file_icon(filename)

#             col1, col2 = st.columns([5, 1])
#             with col1:
#                 st.markdown(
#                     f"<div class='doc-card'>{icon} <strong>{filename}</strong><br><small style='color:#666;'>Uploaded: {uploaded}</small></div>",
#                     unsafe_allow_html=True
#                 )
#             with col2:
#                 if st.button("🗑️", key=f"del_{doc_id}_{idx}", help=f"Delete {filename}"):
#                     if delete_document(doc_id):
#                         st.success(f"✅ {filename} deleted.")
#                         st.session_state.documents = get_documents()
#                         st.session_state.doc_page = 1
#                         time.sleep(1)
#                         st.rerun()
#                     else:
#                         st.error(f"❌ Failed to delete {filename}")

#     # Pagination controls
#     st.markdown("---")
#     col_prev, col_mid, col_next = st.columns([1, 2, 1])
#     with col_prev:
#         if st.session_state.doc_page > 1:
#             if st.button("⬅️ Previous", use_container_width=True, key="prev_page"):
#                 st.session_state.doc_page -= 1
#                 st.rerun()
#     with col_mid:
#         st.markdown(
#             f"<p style='text-align:center; font-weight:600;'>Page {st.session_state.doc_page} of {total_pages}</p>",
#             unsafe_allow_html=True
#         )
#     with col_next:
#         if st.session_state.doc_page < total_pages:
#             if st.button("Next ➡️", use_container_width=True, key="next_page"):
#                 st.session_state.doc_page += 1
#                 st.rerun()


#  # -------------------------------
#     # 📤 Upload New Documents (ONLY)
#     # -------------------------------
#     st.markdown("---")
#     st.markdown("### 📤 Upload New Documents")

#     if "upload_counter" not in st.session_state:
#         st.session_state.upload_counter = 0

#     uploaded_files = st.file_uploader(
#         "Select files to upload",
#         type=["pdf", "docx", "txt"],
#         accept_multiple_files=True,
#         key=f"doc_manager_uploader_{st.session_state.upload_counter}"
#     )

#     if uploaded_files:
#         if st.button("📤 Upload Files", type="primary", use_container_width=True):

#             progress_bar = st.progress(0)
#             status_text = st.empty()

#             success_count = 0
#             total_files = len(uploaded_files)

#             for idx, file in enumerate(uploaded_files, start=1):
#                 status_text.text(f"Uploading {idx}/{total_files}: {file.name}")

#                 result = upload_document(file)

#                 if result.get("success"):
#                     success_count += 1
#                 else:
#                     st.error(f"❌ Failed to upload {file.name}")

#                 progress_bar.progress(idx / total_files)

#             status_text.empty()
#             progress_bar.empty()

#             # Refresh documents list
#             st.session_state.documents = get_documents()

#             # Reset uploader (important)
#             st.session_state.upload_counter += 1

#             st.success(f"✅ {success_count}/{total_files} files uploaded successfully")
#             st.rerun()



#     # 🔴 CRITICAL LINE — STOPS CHAT UI FROM RENDERING
#     st.stop()




# -------------------------------
#  Document Manager Popup (Working Version)
# -------------------------------

if st.session_state.show_doc_manager:
    st.markdown("""
    <style>
    /* Completely remove Streamlit header */
    header {
        display: none !important;
    }
    </style>
    """, unsafe_allow_html=True)



    
if st.session_state.show_doc_manager:
    st.session_state.documents = get_documents()

    # Inject overlay CSS with dropdown that scrolls with content
    st.markdown("""
    <style>
    /* Overlay backdrop */
    .stApp::before {
        content: '';
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.75);
        backdrop-filter: blur(4px);
        z-index: 999998;
    }
    
    /* Center the popup content */
    .main .block-container {
        position: fixed !important;
        top: 50% !important;
        left: 50% !important;
        transform: translate(-50%, -50%) !important;
        background: #ffffff !important;
        padding: 30px !important;
        border-radius: 16px !important;
        width: 85% !important;
        max-width: 1000px !important;
        max-height: 85vh !important;
        overflow-y: auto !important;
        box-shadow: 0 10px 40px rgba(0, 0, 0, 0.4) !important;
        z-index: 999999 !important;
        animation: popupSlideIn 0.3s ease-out !important;
    }
    
    @keyframes popupSlideIn {
        from {
            opacity: 0;
            transform: translate(-50%, -60%);
        }
        to {
            opacity: 1;
            transform: translate(-50%, -50%);
        }
    }
    
    /* Hide sidebar when popup is open */
    [data-testid="stSidebar"] {
        display: none !important;
    }
    
    /* Hide top bar when popup is open */
    .top-bar {
        display: none !important;
    }

  
    /* Style the popup header */
    .main .block-container h2 {
        margin-top: 0 !important;
        color: #1e3a8a !important;
        font-size: 1.8rem !important;
        border-bottom: 2px solid #e5e7eb !important;
        padding-bottom: 10px !important;
        margin-bottom: 20px !important;
    }
    
    /* Document cards */
    .doc-card {
        border: 1px solid #e0e0e0;
        border-radius: 12px;
        padding: 12px 16px;
        margin-bottom: 12px;
        background: linear-gradient(135deg, #fafafa 0%, #f5f5f5 100%);
        transition: all 0.2s ease;
    }
    
    .doc-card:hover {
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
        transform: translateY(-2px);
    }
    
    /* Custom scrollbar */
    .main .block-container::-webkit-scrollbar {
        width: 10px;
    }
    
    .main .block-container::-webkit-scrollbar-track {
        background: #f1f1f1;
        border-radius: 10px;
    }
    
    .main .block-container::-webkit-scrollbar-thumb {
        background: #888;
        border-radius: 10px;
    }
    
    .main .block-container::-webkit-scrollbar-thumb:hover {
        background: #555;
    }




    /* Prevent scroll events from closing dropdown */
    div[data-baseweb="select"] {
        position: relative !important;
    }


    /* Stop scroll propagation on dropdown menu */
    div[data-baseweb="menu"] {
        max-height: 300px !important;
        overflow-y: auto !important;
        background: white !important;
        border-radius: 8px !important;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15) !important;
        border: 1px solid #e5e7eb !important;
        pointer-events: auto !important;
    }


    </style> 
    """, unsafe_allow_html=True)


    st.markdown("""
    <script>
    (function () {

        function closeBaseWebDropdown() {
            document
            .querySelectorAll('[data-baseweb="popover"]')
            .forEach(el => el.remove());
        }

        function attachScrollListener() {
            const container = document.querySelector('.main .block-container');
            if (!container) return;

            // Close on container scroll
            container.addEventListener(
                'scroll',
                closeBaseWebDropdown,
                { passive: true }
            );

            // Close on wheel inside container
            container.addEventListener(
                'wheel',
                closeBaseWebDropdown,
                { passive: true }
            );
        }

        // Wait for Streamlit DOM to exist
        setTimeout(attachScrollListener, 300);

    })();
    </script>
    """, unsafe_allow_html=True)



    
    # Header with close button
    col_header, col_close = st.columns([6, 1])
    with col_header:
        st.markdown("## 📂 Document Manager")
    with col_close:
        if st.button("✖️", key="close_doc_manager_top", help="Close", use_container_width=True):
            st.session_state.show_doc_manager = False
            st.rerun()

    docs = st.session_state.documents

    # ---------------- Pagination/Search/Sort State ----------------
    if "doc_page" not in st.session_state:
        st.session_state.doc_page = 1
    if "search_query" not in st.session_state:
        st.session_state.search_query = ""
    if "sort_option" not in st.session_state:
        st.session_state.sort_option = "Newest First"


    # ---------------- Search & Sort ----------------
    search_col, sort_col = st.columns([3, 2])
    with search_col:
        # Use a separate widget key and update session state based on widget value
        search_input = st.text_input(
            "🔍 Search documents by filename",
            value="",
            placeholder="Type to filter...",
            key="doc_search_input"
        )
        # Update session state with current input (empty string if cleared)
        st.session_state.search_query = search_input


    with sort_col:
        # st.session_state.sort_option = st.selectbox(
        #     "Sort by",
        #     ["Newest First", "Oldest First", "Filename (A–Z)", "Filename (Z–A)"],
        #     index=["Newest First", "Oldest First", "Filename (A–Z)", "Filename (Z–A)"].index(st.session_state.sort_option),
        #     key="doc_sort"
        # )

        st.session_state.sort_option = st.radio(
            "Sort by",
            ["Newest First", "Oldest First", "Filename (A–Z)", "Filename (Z–A)"],
            horizontal=True,
            key="doc_sort"
        )

    # Filter + sort logic
    filtered_docs = [d for d in docs if st.session_state.search_query.lower() in d.get("filename", "").lower()]
    if st.session_state.sort_option == "Newest First":
        filtered_docs.sort(key=lambda x: x.get("uploaded_at", ""), reverse=True)
    elif st.session_state.sort_option == "Oldest First":
        filtered_docs.sort(key=lambda x: x.get("uploaded_at", ""))
    elif st.session_state.sort_option == "Filename (A–Z)":
        filtered_docs.sort(key=lambda x: x.get("filename", "").lower())
    elif st.session_state.sort_option == "Filename (Z–A)":
        filtered_docs.sort(key=lambda x: x.get("filename", "").lower(), reverse=True)

    # ---------------- Pagination ----------------
    items_per_page = 10
    total_pages = max(1, (len(filtered_docs) + items_per_page - 1) // items_per_page)
    st.session_state.doc_page = min(st.session_state.doc_page, total_pages)
    start_idx = (st.session_state.doc_page - 1) * items_per_page
    end_idx = start_idx + items_per_page
    visible_docs = filtered_docs[start_idx:end_idx]

    st.markdown("---")

    if not docs:
        st.info("📭 No documents uploaded yet. Upload some files to get started!")
    else:
        # Delete All button
        col_delete, col_info = st.columns([2, 6])
        with col_delete:
            if st.button("🧹 Delete All Documents", type="secondary", use_container_width=True, key="delete_all_btn"):
                st.session_state.delete_all_confirm = True

        # Confirmation Dialog
        if st.session_state.get("delete_all_confirm", False):
            st.warning("⚠️ **This will permanently delete ALL documents.** This action cannot be undone!")
            col_cancel, col_confirm = st.columns([1, 1])
            with col_cancel:
                if st.button("❌ Cancel", type="secondary", use_container_width=True, key="cancel_delete_all"):
                    st.session_state.delete_all_confirm = False
                    st.rerun()
            with col_confirm:
                if st.button("✅ Confirm Delete All", type="primary", use_container_width=True, key="confirm_delete_all"):
                    response = requests.delete(f"{API_BASE_URL}/api/documents")
                    if response.status_code == 200 and response.json().get("success"):
                        st.success("✅ All documents deleted successfully!")
                        st.session_state.documents = get_documents()
                        st.session_state.doc_page = 1
                        st.session_state.delete_all_confirm = False
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error(f"Failed to delete all: {response.text}")
                        st.session_state.delete_all_confirm = False
            st.markdown("---")

        # Document list
        st.markdown(f"### 📄 Documents ({len(filtered_docs)} total)")
        
        for idx, doc in enumerate(visible_docs):
            doc_id = doc.get("document_id")
            filename = doc.get("filename", "Unknown")
            uploaded = (
                doc.get("uploaded_at")
                or doc.get("created_at")
                or doc.get("timestamp")
                or "Unknown"
            )
            icon = get_file_icon(filename)

            col1, col2 = st.columns([5, 1])
            with col1:
                st.markdown(
                    f"<div class='doc-card'>{icon} <strong>{filename}</strong><br><small style='color:#666;'>Uploaded: {uploaded}</small></div>",
                    unsafe_allow_html=True
                )
            with col2:
                if st.button("🗑️", key=f"del_{doc_id}_{idx}", help=f"Delete {filename}"):
                    if delete_document(doc_id):
                        st.success(f"✅ {filename} deleted.")
                        st.session_state.documents = get_documents()
                        st.session_state.doc_page = 1
                        time.sleep(1)
                        st.rerun()
                    else:
                        st.error(f"❌ Failed to delete {filename}")

    # Pagination controls
    st.markdown("---")
    col_prev, col_mid, col_next = st.columns([1, 2, 1])
    with col_prev:
        if st.session_state.doc_page > 1:
            if st.button("⬅️ Previous", use_container_width=True, key="prev_page"):
                st.session_state.doc_page -= 1
                st.rerun()
    with col_mid:
        st.markdown(
            f"<p style='text-align:center; font-weight:600;'>Page {st.session_state.doc_page} of {total_pages}</p>",
            unsafe_allow_html=True
        )
    with col_next:
        if st.session_state.doc_page < total_pages:
            if st.button("Next ➡️", use_container_width=True, key="next_page"):
                st.session_state.doc_page += 1
                st.rerun()


 # -------------------------------
    # 📤 Upload New Documents (ONLY)
    # -------------------------------
    st.markdown("---")
    st.markdown("### 📤 Upload New Documents")

    if "upload_counter" not in st.session_state:
        st.session_state.upload_counter = 0

    uploaded_files = st.file_uploader(
        "Select files to upload",
        type=["pdf", "docx", "txt"],
        accept_multiple_files=True,
        key=f"doc_manager_uploader_{st.session_state.upload_counter}"
    )

    if uploaded_files:
        if st.button("📤 Upload Files", type="primary", use_container_width=True):

            progress_bar = st.progress(0)
            status_text = st.empty()

            success_count = 0
            total_files = len(uploaded_files)

            for idx, file in enumerate(uploaded_files, start=1):
                status_text.text(f"Uploading {idx}/{total_files}: {file.name}")

                result = upload_document(file)

                if result.get("success"):
                    success_count += 1
                else:
                    st.error(f"❌ Failed to upload {file.name}")

                progress_bar.progress(idx / total_files)

            status_text.empty()
            progress_bar.empty()

            # Refresh documents list
            st.session_state.documents = get_documents()

            # Reset uploader (important)
            st.session_state.upload_counter += 1

            st.success(f"✅ {success_count}/{total_files} files uploaded successfully")
            st.rerun()



    # 🔴 CRITICAL LINE — STOPS CHAT UI FROM RENDERING
    st.stop()
    


# Main Chat Interface
current_conv = get_current_conversation()

# Welcome screen
if not current_conv['messages']:
    st.markdown("""
    <div class="welcome-container">
        <div class="welcome-subtitle">Upload documents and chat with them - all in one place!</div>
    </div>
    """, unsafe_allow_html=True)
    
    st.markdown("### 💡 Get Started")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("📎 Upload Files & Chat", use_container_width=True, type="primary"):
            st.session_state.show_file_upload = True
            st.rerun()
    
    with col2:
        if st.button("💬 Ask About Uploaded Docs", use_container_width=True):
            if st.session_state.documents:
                prompt = "What documents do I have? Give me a brief overview of each."
                add_message_to_current_conversation("user", prompt)
                st.rerun()
            else:
                st.info("No documents uploaded yet. Click 📎 to upload!")

# Display conversation
for message in current_conv['messages']:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        
        if message["role"] == "assistant" and message.get("sources"):
            with st.expander(f"📚 View {len(message['sources'])} source(s)"):
                render_sources(message["sources"])

        if message["role"] == "assistant":
            # Skip feedback for system/update messages
            skip_keywords = ["is ready", "created", "uploading", "failed"]
            if any(kw in message["content"].lower() for kw in skip_keywords):
                continue  # skip rendering feedback for this message

            # Place thumbs up and down together
            col_up, col_down = st.columns([1, 1], gap="small")
            
            with col_up:
                if st.button("👍", key=f"up_{message['timestamp']}", help="Good response", use_container_width=True):
                    res = send_feedback(
                        st.session_state.current_conversation_id,
                        message["timestamp"],
                        "up",
                        answer_id=message.get("answer_id")
                    )
                    if res.get("success"):
                        st.toast("✅ Feedback recorded: 👍")
                    else:
                        st.toast(f"⚠️ Failed: {res.get('error', 'Unknown error')}")
            
            with col_down:
                if st.button("👎", key=f"down_{message['timestamp']}", help="Needs improvement", use_container_width=True):
                    res = send_feedback(
                        st.session_state.current_conversation_id,
                        message["timestamp"],
                        "down",
                        answer_id=message.get("answer_id")
                    )
                    if res.get("success"):
                        st.toast("✅ Feedback recorded: 👎")
                    else:
                        st.toast(f"⚠️ Failed: {res.get('error', 'Unknown error')}")


# Inline file upload
if st.session_state.show_file_upload:
    st.markdown("---")
    
    with st.container():
        st.markdown("### 📎 Upload Documents")
        
        uploaded_files = st.file_uploader(
            "Choose files to upload and chat with",
            type=['pdf', 'docx', 'txt'],
            accept_multiple_files=True,
            key="inline_uploader",
            help="Upload PDF, DOCX, or TXT files"
        )
        
        col1, col2 = st.columns([3, 1])
        
        with col1:
            if uploaded_files and st.button("📤 Upload & Start Chatting", type="primary", use_container_width=True):
                progress = st.progress(0)
                status = st.empty()
                
                for i, file in enumerate(uploaded_files):
                    status.text(f"Processing {i+1}/{len(uploaded_files)}: {file.name}")
                    
                    # Show upload in chat
                    file_icon = get_file_icon(file.name)
                    add_message_to_current_conversation(
                        "user",
                        f"{file_icon} **Uploading:** {file.name} ({file.size / 1024:.1f} KB)"
                    )
                    
                    # Upload
                    result = upload_document(file)
                    
                    if result.get('success'):
                        add_message_to_current_conversation(
                            "assistant",
                            f"✅ **{file.name}** is ready!\n\n📊 Created {result['chunks_indexed']} searchable chunks.\n\n💬 Ask me anything about this document!"
                        )
                    else:
                        add_message_to_current_conversation(
                            "assistant",
                            f"❌ Failed to process **{file.name}**: {result.get('error')}"
                        )
                    
                    progress.progress((i + 1) / len(uploaded_files))
                
                status.empty()
                progress.empty()
                
                st.session_state.documents = get_documents()
                st.session_state.show_file_upload = False
                st.balloons()
                st.rerun()
        
        with col2:
            if st.button("❌ Cancel", use_container_width=True):
                st.session_state.show_file_upload = False
                st.rerun()
        
        # Preview selected files
        if uploaded_files:
            st.markdown("**Selected Files:**")
            for file in uploaded_files:
                icon = get_file_icon(file.name)
                st.markdown(f"""
                <div class="file-card">
                    <div class="file-icon">{icon}</div>
                    <div class="file-info">
                        <div class="file-name">{file.name}</div>
                        <div class="file-meta">{file.size / 1024:.1f} KB • {file.type}</div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
    
    st.markdown("---")





# -------------------------------
# Chat input with paperclip button

# -------------------------------

col1, col2 = st.columns([10, 1])

with col2:
    if st.button("📎", help="Upload files", use_container_width=True):
        st.session_state.show_file_upload = not st.session_state.show_file_upload
        st.rerun()

with col1:
    if prompt := st.chat_input("Message SODIS... (Click 📎 to upload files)"):

        conv_id = st.session_state.current_conversation_id
        # Add user message
        add_message_to_current_conversation("user", prompt)
        
        with st.chat_message("user"):
            st.markdown(prompt)
        
        # Get response
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                response = query_system(
                    prompt,
                    st.session_state.current_conversation_id
                )
                
                st.markdown(response['answer'])
                
                if response.get('sources'):
                    with st.expander(f"📚 View {len(response['sources'])} source(s)"):
                        for i, source in enumerate(response['sources'], 1):

                            # VECTOR SOURCE
                            if "filename" in source:
                                st.markdown(f"""
                                <div class="source-box">
                                    <strong>Source {i}: {source['filename']}</strong>
                                    (Score: {source.get('score', 0):.2f})<br/>
                                    <em>{source.get('text_preview', '')}</em>
                                </div>
                                """, unsafe_allow_html=True)

                            # TABLE SOURCE
                            elif source.get("type") == "table":
                                st.markdown(f"""
                                <div class="source-box">
                                    <strong>Source {i}: Table data</strong><br/>
                                    <em>Answer derived from structured table content.</em>
                                </div>
                                """, unsafe_allow_html=True)

                            # GRAPH SOURCE (future-proof)
                            elif source.get("type") == "graph":
                                st.markdown(f"""
                                <div class="source-box">
                                    <strong>Source {i}: Knowledge Graph</strong><br/>
                                    <em>Answer derived from entity relationships.</em>
                                </div>
                                """, unsafe_allow_html=True)
        
        # Add response
        add_message_to_current_conversation(
        role="assistant",
        content=response.get("answer", ""),
        sources=response.get("sources", []),
        chunks_used=response.get("chunks_used")
        )
        
        st.rerun()

