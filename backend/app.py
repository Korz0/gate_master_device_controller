from flask import Flask, jsonify
from flask_cors import CORS

from backend.routes.residents import residents_bp
from backend.routes.config import config_bp
from backend.routes.validation import validation_bp
from backend.routes.cards import cards_bp

app = Flask(__name__)
CORS(app)

app.register_blueprint(residents_bp)
app.register_blueprint(config_bp)
app.register_blueprint(validation_bp)
app.register_blueprint(cards_bp)


@app.get("/api/health")
def health():
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)