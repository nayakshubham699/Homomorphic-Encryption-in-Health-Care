from flask import Flask, request
import firebase_admin
from firebase_admin import credentials, db
from phe import paillier
import time
import os

app = Flask(__name__)

# ---------------- Firebase ----------------
cred = credentials.Certificate("firebase_key.json")

if not firebase_admin._apps:
    firebase_admin.initialize_app(cred, {
        'databaseURL': 'https://iot-health-monitor-d46a1-default-rtdb.asia-southeast1.firebasedatabase.app'
    })

# ✅ Separate Firebase references
heart_ref = db.reference("heart_data")
temp_ref  = db.reference("temp_data")

# ---------------- Load or Generate Keys ----------------
def load_or_generate_keys():
    if os.path.exists("public_key.txt") and os.path.exists("private_key.txt"):
        try:
            with open("public_key.txt", "r") as f:
                n = int(f.read().strip())
            with open("private_key.txt", "r") as f:
                p, q = f.read().strip().split(",")
            public_key  = paillier.PaillierPublicKey(n=int(n))
            private_key = paillier.PaillierPrivateKey(public_key, int(p), int(q))
            print("✅ Keys loaded from file")
        except Exception as e:
            print(f"⚠️ Failed to load keys: {e}. Generating new ones...")
            public_key, private_key = _generate_and_save_keys()
    else:
        public_key, private_key = _generate_and_save_keys()

    return public_key, private_key


def _generate_and_save_keys():
    public_key, private_key = paillier.generate_paillier_keypair()
    with open("public_key.txt", "w") as f:
        f.write(str(public_key.n))
    with open("private_key.txt", "w") as f:
        f.write(str(private_key.p) + "," + str(private_key.q))
    print("✅ New keys generated and saved")
    return public_key, private_key


public_key, private_key = load_or_generate_keys()

# ---------------- Separate Buffers ----------------
heart_buffer     = []
temp_buffer      = []
last_heart_upload = time.time()
last_temp_upload  = time.time()

# ---------------- API ----------------
@app.route('/upload', methods=['POST'])
def upload():
    global heart_buffer, temp_buffer
    global last_heart_upload, last_temp_upload

    # ---- Validate Request ----
    data = request.json
    if not data:
        return "Bad Request: no data", 400

    current_time = time.time()

    # ============================
    #       HEART RATE
    # ============================
    if 'heartRate' in data:
        try:
            heart = float(data['heartRate'])

            if 40 <= heart <= 180:
                heart_buffer.append(heart)
            else:
                print(f"⚠️ Invalid HR ignored: {heart}")

        except (ValueError, TypeError):
            print("⚠️ Invalid heartRate value")

        # Upload heart rate every 1 second independently
        if current_time - last_heart_upload >= 1:
            if len(heart_buffer) > 0:
                avg_heart = sum(heart_buffer) / len(heart_buffer)
                heart_int = int(avg_heart * 100)

                try:
                    enc_heart = public_key.encrypt(heart_int)
                    heart_ref.push({
                        "heartRate" : str(enc_heart.ciphertext()),
                        "heartExp"  : enc_heart.exponent,
                        "timestamp" : int(current_time)
                    })
                    print(f"📤 HR uploaded: {avg_heart:.2f} BPM")
                except Exception as e:
                    print(f"❌ HR Firebase upload failed: {e}")

                heart_buffer.clear()

            last_heart_upload = current_time

    # ============================
    #       TEMPERATURE
    # ============================
    if 'temperature' in data:
        try:
            temp = float(data['temperature'])

            if 20 <= temp <= 50:
                temp_buffer.append(temp)
            else:
                print(f"⚠️ Invalid temp ignored: {temp}")

        except (ValueError, TypeError):
            print("⚠️ Invalid temperature value")

        # Upload temperature every 1 second independently
        if current_time - last_temp_upload >= 1:
            if len(temp_buffer) > 0:
                avg_temp = sum(temp_buffer) / len(temp_buffer)
                temp_int = int(avg_temp * 100)

                try:
                    enc_temp = public_key.encrypt(temp_int)
                    temp_ref.push({
                        "temperature" : str(enc_temp.ciphertext()),
                        "tempExp"     : enc_temp.exponent,
                        "timestamp"   : int(current_time)
                    })
                    print(f"📤 Temp uploaded: {avg_temp:.2f} °C")
                except Exception as e:
                    print(f"❌ Temp Firebase upload failed: {e}")

                temp_buffer.clear()

            last_temp_upload = current_time

    return "OK", 200


# ---------------- Health Check ----------------
@app.route('/health', methods=['GET'])
def health():
    return "Server is running", 200


# ---------------- Run ----------------
if __name__ == "__main__":
    print("🚀 Server running on port 5000")
    app.run(host='0.0.0.0', port=5000)