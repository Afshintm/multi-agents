"""
abcd Forms UI - Chat Components

File upload, chat messages, and generate button components.
"""

from typing import List, Any, Optional
import streamlit as st


def render_file_upload() -> Optional[List[Any]]:
    """Render the file upload section."""
    st.markdown("### 📁 Upload Documents")

    uploaded_file = st.file_uploader(
        "Drop a PDF, DOCX, or PNG file to generate a form",
        type=["pdf", "docx", "png"],
        accept_multiple_files=False,
        help="Upload a document containing a form to be digitized",
        key="file_uploader",
    )

    if uploaded_file:
        file_size_kb = len(uploaded_file.getvalue()) / 1024.0
        ext = uploaded_file.name.lower().rsplit(".", 1)[-1]
        icon = "📄" if ext == "pdf" else "📝" if ext == "docx" else "🖼️"
        st.caption(f"{icon} **{uploaded_file.name}** ({file_size_kb:.1f} KB)")

    return [uploaded_file] if uploaded_file else None


def render_chat_messages() -> None:
    """Render the chat message history."""
    messages = st.session_state.get("messages", [])

    chat_container = st.container()

    with chat_container:
        if not messages:
            st.markdown(
                """
                <div style="text-align: center; padding: 2rem; color: #666;">
                    <p style="font-size: 1.2rem;">👋 Welcome to Form Generator</p>
                    <p>Upload a document above, then click <strong>Generate Form</strong> to get started.</p>
                    <p style="font-size: 0.9rem; margin-top: 1rem;">
                        You can also chat to modify the generated form.
                    </p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            for message in messages:
                role = message["role"]
                content = message["content"]

                if role == "user":
                    with st.chat_message("user", avatar="👤"):
                        st.markdown(content)
                elif role == "assistant":
                    with st.chat_message("assistant", avatar="🤖"):
                        st.markdown(content)
                elif role == "system":
                    st.info(content)


def render_generate_button(
    uploaded_files: Optional[List[Any]],
    on_generate,
    is_generating: bool = False,
) -> None:
    """Render the generate form button."""
    col1, col2 = st.columns([3, 1])

    with col1:
        generate_disabled = not uploaded_files or is_generating
        button_label = "⏳ Generating..." if is_generating else "✨ Generate Form"

        if st.button(
            button_label,
            type="primary",
            use_container_width=True,
            disabled=generate_disabled,
        ):
            if uploaded_files:
                on_generate(uploaded_files)

    with col2:
        if st.button("🗑️ Clear", use_container_width=True):
            st.session_state.messages = []
            st.session_state.generated_form = None
            st.session_state.extracted_images = []
            st.session_state.current_job_id = None
            st.rerun()
