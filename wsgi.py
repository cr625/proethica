"""Gunicorn entry point for ProEthica."""

from app import create_app

application = app = create_app(default_config_name="production")


if __name__ == "__main__":
    app.run(debug=False)
