from flask import Flask, request, jsonify, render_template, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv
import os
import requests
from PIL import Image
import io
import base64
import time

load_dotenv()

app = Flask(__name__, static_folder='static')
CORS(app)

# Azure Config
AZURE_KEY = os.getenv("AZURE_OPENAI_KEY")
AZURE_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
DEPLOYMENT_NAME = "dall-e-3"
API_VERSION = "2024-04-01-preview"
VISION_ENDPOINT = os.getenv("VISION_ENDPOINT")
VISION_KEY = os.getenv("VISION_KEY")
FORM_RECOGNIZER_ENDPOINT = os.getenv("DOC_INTELLIGENCE_ENDPOINT")
FORM_RECOGNIZER_KEY = os.getenv("DOC_INTELLIGENCE_KEY")
MODEL_ID = "prebuilt-document"
DOC_API_VERSION = "2023-07-31"

@app.route('/')
def index():
    return render_template("main.html")

# ---------- Pages ----------
@app.route('/generator/')
def generator_page():
    return send_from_directory("generator", "index.html")

@app.route('/analyzer/image/')
def analyzer_image_page():
    return send_from_directory("analyzer/image", "index.html")

@app.route('/analyzer/document/')
def analyzer_document_page():
    return send_from_directory("analyzer/document", "index.html")

# ---------- Static file serving ----------
@app.route('/generator/<path:filename>')
def generator_static(filename):
    return send_from_directory("generator", filename)

@app.route('/analyzer/image/<path:filename>')
def analyzer_image_static(filename):
    return send_from_directory("analyzer/image", filename)

@app.route('/analyzer/document/<path:filename>')
def analyzer_document_static(filename):
    return send_from_directory("analyzer/document", filename)

# ---------- Image Generator ----------
@app.route('/api/generate-image', methods=["POST"])
def generate_image():
    try:
        prompt = request.json.get("prompt", "").strip()
        if not prompt:
            return jsonify({"error": "Prompt is required"}), 400

        url = f"{AZURE_ENDPOINT}openai/deployments/{DEPLOYMENT_NAME}/images/generations?api-version={API_VERSION}"
        payload = {
            "prompt": prompt,
            "n": 1,
            "size": "1024x1024",
            "quality": "standard",
            "output_format": "png"
        }

        headers = {
            "Api-Key": AZURE_KEY,
            "Content-Type": "application/json"
        }

        response = requests.post(url, headers=headers, json=payload, timeout=60)
        if response.status_code != 200:
            return jsonify({"error": "Failed to generate image", "details": response.text}), 500

        result = response.json()
        image_url = result.get("data", [{}])[0].get("url")
        image_response = requests.get(image_url)

        image = Image.open(io.BytesIO(image_response.content)).convert("RGB")
        image = image.resize((256, 256))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        image_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")

        return jsonify({"b64_image": image_b64})

    except Exception as e:
        return jsonify({"error": "Internal error", "details": str(e)}), 500

# ---------- Image Analyzer ----------
@app.route('/api/analyze-image', methods=["POST"])
def analyze_image():
    try:
        data = request.get_json()
        image_url = data.get("url")
        image_base64 = data.get("base64")

        if not VISION_KEY or not VISION_ENDPOINT:
            return jsonify({"error": "Vision credentials not set"}), 500

        analyze_url = f"{VISION_ENDPOINT}/vision/v3.2/analyze?visualFeatures=Description"
        headers = {
            "Ocp-Apim-Subscription-Key": VISION_KEY,
        }

        if image_url:
            headers["Content-Type"] = "application/json"
            body = {"url": image_url}
            response = requests.post(analyze_url, headers=headers, json=body)

        elif image_base64:
            headers["Content-Type"] = "application/octet-stream"
            base64_data = image_base64.split(",", 1)[1] if "," in image_base64 else image_base64
            binary_data = base64.b64decode(base64_data)
            response = requests.post(analyze_url, headers=headers, data=binary_data)

        else:
            return jsonify({"error": "Image URL or base64 image required"}), 400

        return jsonify(response.json())

    except Exception as e:
        return jsonify({"error": "Analysis failed", "details": str(e)}), 500


# ---------- Document Analyzer ----------
@app.route('/api/analyze-document', methods=['POST'])
def analyze_document():
    try:
        file = request.files['file']
        url = f"{FORM_RECOGNIZER_ENDPOINT}/formrecognizer/documentModels/{MODEL_ID}:analyze?api-version={DOC_API_VERSION}"

        headers = {
            "Ocp-Apim-Subscription-Key": FORM_RECOGNIZER_KEY,
            "Content-Type": file.content_type
        }

        response = requests.post(url, headers=headers, data=file.read())

        if response.status_code != 202:
            return jsonify({"error": "Invalid document format", "details": response.text}), 400

        operation_url = response.headers.get("operation-location")

        for _ in range(10):
            poll_response = requests.get(operation_url, headers={"Ocp-Apim-Subscription-Key": FORM_RECOGNIZER_KEY})
            result = poll_response.json()
            if result.get("status") == "succeeded":
                return jsonify(result)
            elif result.get("status") == "failed":
                return jsonify({"error": "Analysis failed"}), 500
            time.sleep(2)

        return jsonify({"error": "Timeout waiting for result"}), 504

    except Exception as e:
        return jsonify({"error": "Exception occurred", "message": str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True)

