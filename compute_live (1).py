import firebase_admin
from firebase_admin import credentials, db
from phe import paillier
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime
import time

# ---------------- Firebase ----------------
cred = credentials.Certificate("firebase_key.json")

if not firebase_admin._apps:
    firebase_admin.initialize_app(cred, {
        'databaseURL': 'https://iot-health-monitor-d46a1-default-rtdb.asia-southeast1.firebasedatabase.app'
    })

# ✅ Separate references
heart_ref = db.reference("heart_data")
temp_ref  = db.reference("temp_data")

# ---------------- Load Keys ----------------
try:
    with open("public_key.txt", "r") as f:
        n = int(f.read().strip())

    public_key = paillier.PaillierPublicKey(n=int(n))

    with open("private_key.txt", "r") as f:
        p, q = map(int, f.read().strip().split(","))

    private_key = paillier.PaillierPrivateKey(public_key, p, q)
    print("✅ Keys loaded")

except Exception as e:
    print(f"❌ Failed to load keys: {e}")
    exit(1)

# ---------------- Graph Setup ----------------
plt.ion()
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6))
fig.suptitle("IoT Health Monitor — Live Data", fontsize=14, fontweight='bold')

line1, = ax1.plot([], [], color='red',    linewidth=1.5, label='Heart Rate')
line2, = ax2.plot([], [], color='orange', linewidth=1.5, label='Temperature')

# Heart Rate graph
ax1.set_title("Heart Rate")
ax1.set_ylabel("BPM")
ax1.set_ylim(40, 180)
ax1.legend(loc='upper right')
ax1.grid(True, alpha=0.3)
ax1.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M:%S'))

# Temperature graph
ax2.set_title("Temperature")
ax2.set_ylabel("°C")
ax2.set_xlabel("Time")
ax2.set_ylim(30, 45)
ax2.legend(loc='upper right')
ax2.grid(True, alpha=0.3)
ax2.xaxis.set_major_formatter(mdates.DateFormatter('%H:%M:%S'))

print("📊 Live graph started...")


# ---------------- Fetch & Decrypt Helper ----------------
def fetch_heart():
    heart_list = []
    time_list  = []

    try:
        data = heart_ref.order_by_key().limit_to_last(50).get()
        if data is None:
            return time_list, heart_list

        for i, item in enumerate(data.values()):
            try:
                if 'heartRate' not in item or 'heartExp' not in item:
                    continue

                enc_hr = paillier.EncryptedNumber(
                    public_key,
                    int(item['heartRate']),
                    int(item['heartExp'])
                )
                heart = private_key.decrypt(enc_hr) / 100

                ts = item.get('timestamp', i)
                dt = datetime.fromtimestamp(ts) if ts > 1000 else datetime.now()

                heart_list.append(heart)
                time_list.append(dt)

            except Exception as e:
                print(f"⚠️ Skipping bad HR entry {i}: {e}")
                continue

    except Exception as e:
        print(f"❌ HR fetch error: {e}")

    return time_list, heart_list


def fetch_temp():
    temp_list = []
    time_list = []

    try:
        data = temp_ref.order_by_key().limit_to_last(50).get()
        if data is None:
            return time_list, temp_list

        for i, item in enumerate(data.values()):
            try:
                if 'temperature' not in item or 'tempExp' not in item:
                    continue

                enc_temp = paillier.EncryptedNumber(
                    public_key,
                    int(item['temperature']),
                    int(item['tempExp'])
                )
                temp = private_key.decrypt(enc_temp) / 100

                ts = item.get('timestamp', i)
                dt = datetime.fromtimestamp(ts) if ts > 1000 else datetime.now()

                temp_list.append(temp)
                time_list.append(dt)

            except Exception as e:
                print(f"⚠️ Skipping bad temp entry {i}: {e}")
                continue

    except Exception as e:
        print(f"❌ Temp fetch error: {e}")

    return time_list, temp_list


# ---------------- Live Loop ----------------
while True:
    try:
        # ✅ Fetch heart rate and temperature completely independently
        heart_times, heart_vals = fetch_heart()
        temp_times,  temp_vals  = fetch_temp()

        # ---- Update Heart Rate Graph ----
        if len(heart_times) > 0:
            line1.set_data(heart_times, heart_vals)
            ax1.relim()
            ax1.autoscale_view(scaley=False)
            print(f"❤️  HR graph updated — {len(heart_vals)} points")
        else:
            print("⏳ No HR data yet...")

        # ---- Update Temperature Graph ----
        if len(temp_times) > 0:
            line2.set_data(temp_times, temp_vals)
            ax2.relim()
            ax2.autoscale_view(scaley=False)
            print(f"🌡️  Temp graph updated — {len(temp_vals)} points")
        else:
            print("⏳ No temp data yet...")

        fig.autofmt_xdate(rotation=30)
        plt.tight_layout()
        plt.pause(0.1)

    except Exception as e:
        print(f"❌ Error: {e}")

    time.sleep(5)