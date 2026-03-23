"""
abcd Forms UI - Authentication

JWT token authentication and session management.
"""

import os
import time
import logging
from typing import Dict, Any, Optional

import streamlit as st
import jwt

logger = logging.getLogger(__name__)

# JWT Configuration
JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-key")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")


def validate_jwt_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Validate a JWT token and return its payload.

    Args:
        token: The JWT token string to validate

    Returns:
        The decoded payload dict if valid, None otherwise
    """
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        st.error("Token has expired. Please request a new token.")
        return None
    except jwt.InvalidTokenError as e:
        st.error(f"Invalid token: {e}")
        return None


def get_current_user() -> Optional[Dict[str, Any]]:
    """Get the current authenticated user from session state."""
    return st.session_state.get("user")


def get_current_customer() -> Optional[str]:
    """Get the current customer from session state."""
    return st.session_state.get("customer")


def get_session_context() -> Dict[str, str]:
    """
    Get the current session context for S3 path construction.

    Returns:
        Dict with username, customer, and email
    """
    user = get_current_user() or {}
    customer = get_current_customer() or "default"

    return {
        "username": user.get("username", "anonymous"),
        "customer": customer,
        "email": user.get("email", ""),
    }


def is_authenticated() -> bool:
    """Check if the user is authenticated."""
    return get_current_user() is not None


def has_customer_selected() -> bool:
    """Check if a customer has been selected."""
    customer = get_current_customer()
    return customer is not None and customer.strip() != ""


def logout() -> None:
    """Clear all session state and logout the user."""
    keys_to_clear = [
        "user",
        "customer",
        "messages",
        "generated_form",
        "extracted_images",
        "current_job_id",
        "uploaded_files_data",
        "is_generating",
    ]
    for key in keys_to_clear:
        st.session_state.pop(key, None)


def render_login_page() -> None:
    """Render the JWT token login page."""
    st.set_page_config(
        page_title="abcd Form Generator - Login",
        page_icon="🔐",
        layout="centered",
    )

    st.markdown(
        """
        <style>
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.markdown(
        """
        <div style="text-align: center; padding: 2rem 0;">
            <h1 style="font-size: 2.5rem; margin-bottom: 0.5rem;">🔐 abcd Forms</h1>
            <p style="color: #888; font-size: 1.1rem;">Enter your access token to continue</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("login_form"):
        token = st.text_input(
            "Access Token",
            type="password",
            placeholder="Paste your JWT token here",
            help="Contact your administrator to get an access token",
        )

        submitted = st.form_submit_button(
            "Login", type="primary", use_container_width=True
        )

        if submitted:
            if not token or not token.strip():
                st.error("Please enter a token")
            else:
                payload = validate_jwt_token(token.strip())
                if payload:
                    username = (
                        payload.get("username") or payload.get("sub") or "unknown"
                    )
                    email = payload.get("email", "")

                    st.session_state.user = {
                        "username": username,
                        "email": email,
                        "token": token.strip(),
                    }

                    logger.info(f"User logged in: {username}")
                    st.success("Login successful!")
                    time.sleep(0.5)
                    st.rerun()

    st.divider()
    st.caption("Contact your administrator for an access token.")


def render_customer_selector_page() -> None:
    """Render the customer selection page (shown after login, before app)."""
    st.set_page_config(
        page_title="abcd Form Generator - Select Customer",
        page_icon="🏢",
        layout="centered",
    )

    st.markdown(
        """
        <style>
        #MainMenu {visibility: hidden;}
        footer {visibility: hidden;}
        </style>
        """,
        unsafe_allow_html=True,
    )

    user = get_current_user()
    username = user.get("username", "User") if user else "User"

    st.markdown(
        f"""
        <div style="text-align: center; padding: 2rem 0;">
            <h1 style="font-size: 2.5rem; margin-bottom: 0.5rem;">🏢 Select Customer</h1>
            <p style="color: #888; font-size: 1.1rem;">Welcome, <strong>{username}</strong></p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.form("customer_form"):
        customer = st.text_input(
            "Customer Name",
            placeholder="Enter customer name (e.g., acme-corp)",
            help="Enter the customer you're working for this session. "
            "This determines where files are stored.",
        )

        submitted = st.form_submit_button(
            "Continue", type="primary", use_container_width=True
        )

        if submitted:
            if not customer or not customer.strip():
                st.error("Please enter a customer name")
            else:
                st.session_state.customer = customer.strip()
                logger.info(f"Customer selected: {customer.strip()}")
                st.rerun()

    st.divider()

    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        if st.button("🚪 Logout", use_container_width=True):
            logout()
            st.rerun()


def render_sidebar_auth() -> None:
    """Render authentication info and customer selector in the sidebar."""
    user = get_current_user()
    customer = get_current_customer()

    if not user:
        return

    with st.sidebar:
        st.markdown("### 👤 Session")

        username = user.get("username", "Unknown")
        email = user.get("email", "")

        st.markdown(f"**User:** {username}")
        if email:
            st.caption(f"📧 {email}")

        st.divider()

        st.markdown("**Customer**")
        new_customer = st.text_input(
            "Customer",
            value=customer or "",
            placeholder="Enter customer name",
            label_visibility="collapsed",
            key="sidebar_customer_input",
        )

        if new_customer and new_customer.strip() != customer:
            st.session_state.customer = new_customer.strip()
            st.session_state.pop("generated_form", None)
            st.session_state.pop("extracted_images", None)
            st.session_state.pop("current_job_id", None)
            st.session_state.pop("messages", None)
            logger.info(f"Customer changed to: {new_customer.strip()}")
            st.rerun()

        if customer:
            context = get_session_context()
            st.caption(f"📁 Path: `{context['customer']}/{context['username']}/`")

        st.divider()

        if st.button("🚪 Logout", use_container_width=True, key="sidebar_logout"):
            logout()
            st.rerun()
