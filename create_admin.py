from app import create_app, db
from app.models.user import Admin
import sys

def create_admin(username, password):
    app = create_app()
    with app.app_context():
        # Check if admin exists
        existing = Admin.query.filter_by(username=username).first()
        if existing:
            print(f"Admin '{username}' already exists.")
            # Update password if needed
            # existing.set_password(password)
            # db.session.commit()
            return
        
        new_admin = Admin(username=username)
        new_admin.set_password(password)
        db.session.add(new_admin)
        db.session.commit()
        print(f"Admin '{username}' created successfully.")

if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Usage: python create_admin.py <username> <password>")
    else:
        create_admin(sys.argv[1], sys.argv[2])
