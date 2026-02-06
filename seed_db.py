# seed_db.py
# Run this script to manually add a user (yourself) to the database for testing.
from app import create_app, db
from app.models.user import User, Encoding
import face_recognition
import sys
import os

def seed_user(image_path, name, position="Staff"):
    app = create_app()
    with app.app_context():
        if not os.path.exists(image_path):
            print(f"Error: File '{image_path}' not found.")
            return

        print(f"Processing image for {name}...")
        try:
            image = face_recognition.load_image_file(image_path)
            encodings = face_recognition.face_encodings(image)
        except Exception as e:
            print(f"Error processing image: {e}")
            return

        if len(encodings) == 0:
            print("No face detected in the image.")
            return

        # Check if user already exists
        existing_user = User.query.filter_by(name=name).first()
        if existing_user:
            print(f"User {name} already exists. Skipping creation.")
            user_id = existing_user.id
        else:
            new_user = User(name=name, position=position)
            db.session.add(new_user)
            db.session.commit()
            user_id = new_user.id
            print(f"User {name} created with ID {user_id}.")

        # Add encoding
        new_encoding = Encoding(user_id=user_id, encoding_data=encodings[0])
        db.session.add(new_encoding)
        db.session.commit()
        print(f"Face encoding saved for {name}.")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python seed_db.py <path_to_image> <name> [position]")
    else:
        img_path = sys.argv[1]
        user_name = sys.argv[2]
        user_pos = sys.argv[3] if len(sys.argv) > 3 else "Staff"
        seed_user(img_path, user_name, user_pos)
