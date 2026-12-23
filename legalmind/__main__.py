"""Command line: `python -m legalmind setup` or `python -m legalmind serve`."""

import argparse
import secrets
from pathlib import Path


def setup() -> None:
    """Create `.env` from the template with a fresh JWT secret. Never overwrites one."""
    target = Path(".env")
    if target.exists():
        print(".env already exists and was not changed.")
        return
    text = Path(".env.example").read_text(encoding="utf-8")
    line = f"JWT_SECRET={secrets.token_urlsafe(48)}"
    target.write_text(text.replace("JWT_SECRET=", line, 1), encoding="utf-8")
    print("Created .env. Open it and fill in GROQ_API_KEY and MONGODB_URI.")


def check() -> int:
    from legalmind.config import get_settings
    from legalmind.errors import AppError
    from legalmind.services import Services

    try:
        result = Services(get_settings()).readiness()
    except AppError as error:
        print(error)
        return 1
    print(f"Database: {'reachable' if result['database'] else 'NOT reachable'}")
    for model, available in result["models"].items():
        print(f"Model {model}: {'available' if available else 'NOT available'}")
    if not result["models"]:
        print("Models: none could be checked. Look at your API key.")
    return 0 if result["ready"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(prog="legalmind")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="create .env")
    commands.add_parser("check", help="test the database and model connections")
    serve = commands.add_parser("serve", help="start the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args()
    if arguments.command == "setup":
        setup()
    elif arguments.command == "check":
        return check()
    else:
        import uvicorn

        uvicorn.run(
            "legalmind.api.app:create_app",
            factory=True,
            host=arguments.host,
            port=arguments.port,
            access_log=False,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
