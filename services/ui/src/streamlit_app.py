"""
abcd MLOps Forms - Form Generator Application

A Claude-like interface for generating and editing forms from documents.
"""

import os
import logging
from typing import Dict, Any, Optional, List

import streamlit as st

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Backend API URL
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")

# Import auth module
from auth import (
    is_authenticated,
    has_customer_selected,
    render_login_page,
    render_customer_selector_page,
    render_sidebar_auth,
)

# Import components
from components import (
    render_file_upload,
    render_chat_messages,
    render_generate_button,
    render_json_editor,
    render_json_stats,
    render_form_preview,
)

# Import handlers
from handlers import (
    handle_generate_form,
    handle_send_message,
    handle_json_update,
)

# Import API client
try:
    from api_client import FormsAPIClient

    API_CLIENT_AVAILABLE = True
except ImportError:
    API_CLIENT_AVAILABLE = False


# ═══════════════════════════════════════════════════════════════════════════════
# Session State
# ═══════════════════════════════════════════════════════════════════════════════


def initialize_session_state() -> None:
    """Initialize Streamlit session state variables."""
    if "messages" not in st.session_state:
        st.session_state.messages: List[Dict[str, Any]] = []

    if "generated_form" not in st.session_state:
        st.session_state.generated_form: Optional[Dict[str, Any]] = None

    if "extracted_images" not in st.session_state:
        st.session_state.extracted_images: List[Dict[str, Any]] = []

    if "is_generating" not in st.session_state:
        st.session_state.is_generating: bool = False

    if "uploaded_files_data" not in st.session_state:
        st.session_state.uploaded_files_data = None

    if "current_job_id" not in st.session_state:
        st.session_state.current_job_id = None

    if "api_client" not in st.session_state:
        if API_CLIENT_AVAILABLE:
            st.session_state.api_client = FormsAPIClient(
                base_url=API_BASE_URL,
            )
        else:
            st.session_state.api_client = None


# ═══════════════════════════════════════════════════════════════════════════════
# Layout Renderers
# ═══════════════════════════════════════════════════════════════════════════════


def render_api_status() -> None:
    """Render API connection status indicator."""
    if not API_CLIENT_AVAILABLE or st.session_state.api_client is None:
        st.warning("⚠️ API client not configured")
        return

    try:
        health = st.session_state.api_client.health_check()
        if health.get("status") == "ok":
            mode = health.get("mode", "unknown")
            model = (
                health.get("model", "").split(".")[-1][:20]
                if health.get("model")
                else "unknown"
            )
            st.success(f"✅ API Connected ({mode} mode)")
            st.caption(f"Model: {model}")
        else:
            st.error(f"❌ API Error: {health.get('error', 'Unknown')}")
    except Exception:
        st.error(f"❌ Cannot connect to API at {API_BASE_URL}")


def render_left_panel() -> None:
    """Render the left panel with file upload and chat."""
    st.markdown(
        """
        <h2 style="margin-bottom: 0.5rem;">
            <span style="margin-right: 0.5rem;">🤖</span>
            Form Generator
        </h2>
        """,
        unsafe_allow_html=True,
    )
    st.caption("Upload documents to generate forms, then chat to refine them.")

    # API status in expander
    with st.expander("🔌 API Status", expanded=False):
        render_api_status()

    st.divider()

    uploaded_files = render_file_upload()

    st.divider()

    render_generate_button(
        uploaded_files=uploaded_files,
        on_generate=handle_generate_form,
        is_generating=st.session_state.is_generating,
    )

    st.divider()

    st.markdown("### 💬 Chat")
    render_chat_messages()

    user_input = st.chat_input(
        placeholder="Ask to modify the form... (e.g., 'Add a phone number field')",
        key="chat_input",
    )

    if user_input:
        handle_send_message(user_input)


def render_right_panel() -> None:
    """Render the right panel with JSON editor and form preview."""
    tab_json, tab_preview = st.tabs(["📋 JSON Schema", "👁️ Form Preview"])

    with tab_json:
        render_json_stats(st.session_state.generated_form)

        if st.session_state.generated_form:
            st.divider()

        render_json_editor(
            form_json=st.session_state.generated_form,
            on_json_update=handle_json_update,
        )

    with tab_preview:

        def _on_form_update(updated: Dict[str, Any]) -> None:
            st.session_state.generated_form = updated
            st.rerun()

        render_form_preview(
            form_json=st.session_state.generated_form,
            extracted_images=st.session_state.extracted_images,
            on_form_update=_on_form_update,
        )


# ═══════════════════════════════════════════════════════════════════════════════
# Main Application
# ═══════════════════════════════════════════════════════════════════════════════


def render_main_app() -> None:
    """Render the main application (after authentication)."""
    st.set_page_config(
        page_title="abcd Form Generator",
        page_icon="📝",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    st.markdown(
        """
        <style>
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        
        ::-webkit-scrollbar {
            width: 8px;
            height: 8px;
        }
        ::-webkit-scrollbar-track {
            background: #1a1a1a;
        }
        ::-webkit-scrollbar-thumb {
            background: #4a4a4a;
            border-radius: 4px;
        }
        ::-webkit-scrollbar-thumb:hover {
            background: #5a5a5a;
        }
        
        .stChatMessage {
            padding: 0.75rem 1rem;
            border-radius: 8px;
        }
        
        .stButton > button {
            border-radius: 8px;
            font-weight: 500;
        }
        
        hr {
            margin: 1rem 0;
            border-color: #333;
        }
        
        .stTabs [data-baseweb="tab-list"] {
            gap: 8px;
        }
        .stTabs [data-baseweb="tab"] {
            border-radius: 8px 8px 0 0;
            padding: 0.5rem 1rem;
        }
        
        .stTextArea textarea {
            font-family: 'Monaco', 'Menlo', 'Consolas', monospace;
            font-size: 12px;
        }
        
        .streamlit-expanderHeader {
            font-weight: 500;
        }
        
        .stFileUploader {
            border-radius: 8px;
        }
        
        [data-testid="stMetricValue"] {
            font-size: 1.5rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    initialize_session_state()

    # Render sidebar with auth info and customer selector
    render_sidebar_auth()

    left_col, right_col = st.columns([2, 3], gap="large")

    with left_col:
        render_left_panel()

    with right_col:
        render_right_panel()


def main() -> None:
    """Main application entry point with authentication check."""
    # Check if user is authenticated
    if not is_authenticated():
        render_login_page()
        return

    # Check if customer is selected
    if not has_customer_selected():
        render_customer_selector_page()
        return

    # User is authenticated and has customer selected - show main app
    render_main_app()


if __name__ == "__main__":
    main()
