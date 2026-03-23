#!/usr/bin/env python3
"""
JWT Token Generator for abcd Forms UI

Generates JWT tokens for authenticating with the Streamlit UI.

Usage:
    python generate_token.py --username "your.name" --email "your@email.com"
    python generate_token.py -u "your.name" -e "your@email.com" --secret "custom-secret"

Examples:
    # Generate with default secret (dev-secret-key)
    python generate_token.py -u "john.doe" -e "john.doe@company.com"

    # Generate with custom secret
    python generate_token.py -u "john.doe" -e "john.doe@company.com" -s "my-production-secret"
"""

import argparse
import sys

try:
    import jwt
except ImportError:
    print("Error: PyJWT not installed. Run: pip install pyjwt")
    sys.exit(1)


def generate_token(
    username: str,
    email: str = "",
    secret: str = "dev-secret-key",
    algorithm: str = "HS256",
) -> str:
    """Generate a JWT token with the given payload."""
    payload = {
        "username": username,
        "email": email,
    }

    # Optionally add expiration (uncomment to enable)
    # import datetime
    # payload["exp"] = datetime.datetime.utcnow() + datetime.timedelta(days=30)

    return jwt.encode(payload, secret, algorithm=algorithm)


def main():
    parser = argparse.ArgumentParser(
        description="Generate JWT tokens for abcd Forms UI authentication",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s -u "john.doe" -e "john.doe@company.com"
  %(prog)s --username "admin" --email "admin@example.com" --secret "prod-secret"
        """,
    )

    parser.add_argument(
        "-u",
        "--username",
        required=True,
        help="Username for the token (required)",
    )
    parser.add_argument(
        "-e",
        "--email",
        default="",
        help="Email address (optional)",
    )
    parser.add_argument(
        "-s",
        "--secret",
        default="dev-secret-key",
        help="JWT secret key (default: dev-secret-key)",
    )
    parser.add_argument(
        "-a",
        "--algorithm",
        default="HS256",
        help="JWT algorithm (default: HS256)",
    )

    args = parser.parse_args()

    token = generate_token(
        username=args.username,
        email=args.email,
        secret=args.secret,
        algorithm=args.algorithm,
    )

    print("\n" + "=" * 60)
    print("abcd Forms UI - JWT Token Generator")
    print("=" * 60)
    print(f"\nUsername: {args.username}")
    print(f"Email:    {args.email or '(not set)'}")
    print(
        f"Secret:   {args.secret[:10]}..."
        if len(args.secret) > 10
        else f"Secret:   {args.secret}"
    )
    print("\nToken:\n")
    print(token)
    print("\n" + "=" * 60)
    print("Copy the token above and paste it in the login page.")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
