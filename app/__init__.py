from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from config import Config

db = SQLAlchemy()

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)

    # Register Blueprints
    from app.routes.attendance import attendance_bp
    from app.routes.admin import admin_bp
    from app.routes.main import main_bp

    app.register_blueprint(attendance_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(main_bp)
    # app.register_blueprint(auth_bp)

    with app.app_context():
        # Create database tables for our data models
        db.create_all()

    return app
