"""Test-client API adapter, deliberately no app.run or live capture entry point."""
from flask import Flask
from flask_jwt_extended import JWTManager
from routes import get_packets, resolve_attack

def create_offline_app(store, secret):
    if not secret or len(secret)<32:
        raise ValueError('Explicit test/management secret of at least 32 characters required')
    app=Flask(__name__)
    app.config.update(DEAUTH_PILOT_STORE=store,JWT_SECRET_KEY=secret,
                      JWT_TOKEN_LOCATION=['cookies'],JWT_COOKIE_CSRF_PROTECT=True,
                      JWT_COOKIE_SECURE=True,JWT_COOKIE_HTTPONLY=True)
    JWTManager(app)
    app.add_url_rule('/packets',view_func=get_packets,methods=['GET'])
    app.add_url_rule('/resolve_attack/<int:id>',view_func=resolve_attack,methods=['PUT'])
    return app
