from app import create_app

app = create_app()

if __name__ == '__main__':
    # Threaded=True is important for processing multiple requests (video frames)
    # Host='0.0.0.0' allows access from other devices on the network (like the Pi)
    app.run(host='0.0.0.0', port=5000, debug=True, threaded=True)