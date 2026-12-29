"""Flask Application Factory for Workshop Machine Failure Forecaster (ML-10)."""
from __future__ import annotations

from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager

from app.config import Config
from app.db import check_db_health
from app.routes.admin_reports import admin_bp
from app.routes.auth import auth_bp
from app.routes.machines import machines_bp
from app.routes.maintenance import maint_bp
from app.routes.predictions import pred_bp


def create_app(config_class: type[Config] = Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        supports_credentials=True,
        expose_headers=["Content-Disposition"],
    )

    jwt = JWTManager(app)

    @jwt.unauthorized_loader
    def _unauthorized(err):
        return jsonify({"error": "Authentication required", "detail": str(err)}), 401

    @jwt.expired_token_loader
    def _expired(hdr, payload):
        return jsonify({"error": "Session expired. Please sign in again."}), 401

    @jwt.invalid_token_loader
    def _invalid(err):
        return jsonify({"error": "Invalid authentication token", "detail": str(err)}), 401

    app.register_blueprint(auth_bp)
    app.register_blueprint(machines_bp)
    app.register_blueprint(pred_bp)
    app.register_blueprint(maint_bp)
    app.register_blueprint(admin_bp)

    @app.get("/api/health")
    def health():
        ok, msg = check_db_health()
        return jsonify({"status": "ok" if ok else "degraded", "database": ok, "detail": msg}), (200 if ok else 503)

    @app.get("/api/docs")
    def api_docs():
        routes = []
        for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
            if rule.rule.startswith("/api"):
                methods = sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS"))
                routes.append({"path": rule.rule, "methods": methods, "endpoint": rule.endpoint})
        return jsonify(
            {
                "title": "Workshop Machine Failure Forecaster REST API (ML-10)",
                "version": "1.0.0",
                "data_source": "Real NASA IMS Bearing Dataset (no synthetic sensor data)",
                "endpoints": routes,
            }
        )

    @app.errorhandler(404)
    def not_found(_err):
        return jsonify({"error": "API endpoint not found"}), 404

    @app.errorhandler(500)
    def server_error(err):
        return jsonify({"error": "Internal server error", "detail": str(err) if app.debug else None}), 500

    return app
