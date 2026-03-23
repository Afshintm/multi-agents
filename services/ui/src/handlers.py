"""
abcd Forms UI - Event Handlers

Handlers for form generation, refinement, and other events.
"""

import time
import logging
from typing import List, Any, Dict

import streamlit as st

from auth import get_session_context

logger = logging.getLogger(__name__)

# Check if API client is available
try:
    from api_client import FormsAPIClient

    API_CLIENT_AVAILABLE = True
except ImportError:
    API_CLIENT_AVAILABLE = False


def handle_generate_form(uploaded_files: List[Any]) -> None:
    """Handle form generation from uploaded files via API."""
    if not uploaded_files:
        st.warning("Please upload files first.")
        return

    st.session_state.is_generating = True

    progress_placeholder = st.empty()
    status_placeholder = st.empty()

    try:
        progress_placeholder.progress(10, text="📁 Reading uploaded files...")
        status_placeholder.info("Step 1/3: Preparing documents for analysis...")

        # Prepare files as (filename, bytes) tuples
        files = []
        for f in uploaded_files:
            files.append((f.name, f.getvalue()))

        st.session_state.uploaded_files_data = files

        progress_placeholder.progress(30, text="🚀 Sending to API...")
        status_placeholder.info("Step 2/3: Analyzing documents with Claude...")

        st.session_state.messages.append(
            {
                "role": "system",
                "content": f"📤 Processing {len(uploaded_files)} file(s)...",
            }
        )

        # Check if API client is available
        if not API_CLIENT_AVAILABLE or st.session_state.api_client is None:
            raise Exception(
                "API client not available. Please check API_BASE_URL configuration."
            )

        # Get session context for S3 path
        context = get_session_context()

        # Call the API to generate form
        result = st.session_state.api_client.generate_form(
            files,
            username=context["username"],
            customer=context["customer"],
        )

        progress_placeholder.progress(90, text="✨ Processing response...")
        status_placeholder.info("Step 3/3: Parsing generated form structure...")

        if not result.success:
            raise Exception(result.error or result.message or "Unknown error")

        form_json = result.form

        if not form_json:
            raise Exception("API returned empty form")

        # LLM may return [{...}] instead of {...} — unwrap if needed
        if (
            isinstance(form_json, list)
            and len(form_json) == 1
            and isinstance(form_json[0], dict)
        ):
            form_json = form_json[0]

        st.session_state.generated_form = form_json

        # Store extracted images if available
        if result.extracted_images:
            st.session_state.extracted_images = result.extracted_images
            logger.info(f"Stored {len(result.extracted_images)} extracted images")
        else:
            st.session_state.extracted_images = []

        form_title = (
            form_json.get("title", "Untitled Form")
            if isinstance(form_json, dict)
            else "Untitled Form"
        )
        template = (
            form_json.get("form_template", {}) if isinstance(form_json, dict) else {}
        )
        sections = template.get("sections", []) if isinstance(template, dict) else []

        progress_placeholder.progress(100, text="✅ Complete!")
        status_placeholder.success(f"Successfully generated: **{form_title}**")

        sections_count = len(sections)
        fields_count = sum(len(s.get("fields", [])) for s in sections)

        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": f"✅ I've generated a form from your document(s)!\n\n"
                f"**{form_title}**\n\n"
                f"📊 **Summary:**\n"
                f"- {sections_count} section(s)\n"
                f"- {fields_count} field(s)\n\n"
                f"You can see the JSON and preview on the right. "
                f"Feel free to ask me to make any changes!",
            }
        )

        logger.info(f"Form generated successfully: {form_title}")

        time.sleep(1)
        progress_placeholder.empty()
        status_placeholder.empty()

    except Exception as e:
        logger.error(f"Error generating form: {e}")
        progress_placeholder.progress(0, text="❌ Error")
        status_placeholder.error(f"Failed to generate form: {str(e)}")

        st.session_state.messages.append(
            {
                "role": "system",
                "content": f"❌ Error generating form: {str(e)}",
            }
        )
    finally:
        st.session_state.is_generating = False


def handle_send_message(message: str) -> None:
    """Handle sending a chat message for form editing via API."""
    if not message.strip():
        return

    st.session_state.messages.append(
        {
            "role": "user",
            "content": message,
        }
    )

    if st.session_state.generated_form is None:
        st.session_state.messages.append(
            {
                "role": "assistant",
                "content": "I don't have a form to edit yet. Please upload a document and generate a form first!",
            }
        )
        return

    # Check if API client is available
    if not API_CLIENT_AVAILABLE or st.session_state.api_client is None:
        st.session_state.messages.append(
            {
                "role": "system",
                "content": "❌ API client not available. Please check configuration.",
            }
        )
        return

    # Get session context for S3 path
    context = get_session_context()

    # Show thinking message
    with st.spinner("🤔 Updating form..."):
        try:
            result = st.session_state.api_client.refine_form(
                current_form=st.session_state.generated_form,
                user_prompt=message,
                username=context["username"],
                customer=context["customer"],
            )

            if result.success and result.form:
                # Update the form
                st.session_state.generated_form = result.form

                st.session_state.messages.append(
                    {
                        "role": "assistant",
                        "content": f"✅ Done! I've updated the form based on your request.\n\n"
                        f"**Change:** {message}\n\n"
                        f"The JSON and preview have been refreshed. Let me know if you need any other changes!",
                    }
                )

                logger.info(f"Form refined successfully based on: {message[:50]}...")

                # Force UI refresh to show updated form
                st.rerun()
            else:
                error_msg = result.error or result.message or "Unknown error"
                st.session_state.messages.append(
                    {
                        "role": "system",
                        "content": f"❌ Failed to update form: {error_msg}",
                    }
                )

        except Exception as e:
            logger.error(f"Error refining form: {e}")
            st.session_state.messages.append(
                {
                    "role": "system",
                    "content": f"❌ Error updating form: {str(e)}",
                }
            )


def handle_json_update(updated_json: Dict[str, Any]) -> None:
    """Handle manual JSON updates from the editor."""
    st.session_state.generated_form = updated_json
    st.toast("JSON updated!", icon="✅")
    st.rerun()
