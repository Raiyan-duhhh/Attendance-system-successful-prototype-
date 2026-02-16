from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from config import Config

db = SQLAlchemy()
login = LoginManager()
login.login_view = 'admin.login'
csrf = CSRFProtect()

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    login.init_app(app)
    csrf.init_app(app)

    # Exempt the kiosk frame-processing endpoint from CSRF
    # (it receives base64 frames from JS, not a form submission)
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

        # Seed default settings if they don't exist
        from app.models.user import Settings
        defaults = {
            'college_start': '09:30',
            'grace_end': '09:45',
            'lunch_start': '13:00',
            'lunch_end': '13:40',
            'college_end': '16:10',
            'extended_end': '17:00',
            'min_checkout_gap': '30',
        }
        for key, value in defaults.items():
            if not Settings.query.filter_by(key=key).first():
                db.session.add(Settings(key=key, value=value))
        db.session.commit()

        # Migrate: add pin_hash column to user table if missing
        from sqlalchemy import inspect, text
        inspector = inspect(db.engine)
        user_columns = [c['name'] for c in inspector.get_columns('user')]
        if 'pin_hash' not in user_columns:
            with db.engine.connect() as conn:
                conn.execute(text('ALTER TABLE user ADD COLUMN pin_hash VARCHAR(128)'))
                conn.commit()

    return app
