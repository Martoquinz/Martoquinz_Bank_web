import os

from app import create_app

# =========================================================
# APPLICATION INITIALIZATION
# =========================================================

app = create_app()


# =========================================================
# DEVELOPMENT SERVER
# =========================================================

if __name__ == "__main__":

    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", 5000)),
        debug=app.config.get("DEBUG", False)
    )