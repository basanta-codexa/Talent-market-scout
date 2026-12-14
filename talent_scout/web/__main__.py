"""Run the Talent Market Scout web UI.

Usage:
    python -m talent_scout.web
"""

import uvicorn


def main() -> None:
    uvicorn.run("talent_scout.web.app:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
