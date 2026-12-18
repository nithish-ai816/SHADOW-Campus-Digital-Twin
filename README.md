# ⚡ SHADOW — Campus Energy Digital Twin for Intelligent Energy Monitoring & Waste Detection

> **"See the room. Understand the load. Detect the waste."**

SHADOW is a full-stack, AI-powered campus energy monitoring and cyber-physical digital twin platform. It detects potential electricity wastage across campus classrooms **without installing physical room energy meters or electrical sensors**, combining **live OpenCV + YOLOv8n person detection**, **local-time academic timetables**, **inventory-based estimated device loads**, **persistent SQLite storage**, **Indian mobile SMS alert notifications**, and a **dry-run authorized shutdown simulation workflow**.

---

## 🎯 Key Architecture & Capabilities

1. **Non-Intrusive AI Occupancy Detection (`camera_ai.py`, `shadow_core/camera_service.py`):**
   - Connects directly to live laptop/USB webcams, RTSP IP cameras, or explicitly labeled demonstration video files via a single-handle, non-blocking background OpenCV thread.
   - Runs **YOLOv8n (`yolov8n.pt`, COCO person-class)** inference without storing facial biometrics.
   - **Safety Rule:** Whenever a camera is unavailable or disconnected, room occupancy is set to **`UNKNOWN`** (never `EMPTY` and never eligible for shutdown).
2. **Campus Digital Twin & Relational SQLite Database (`shadow_core/database.py`):**
   - Full hierarchy persisted in `shadow_campus.db` via SQLAlchemy ORM (15 relational tables):
     `CAMPUS → BUILDINGS → FLOORS → ROOMS → ELECTRICAL DEVICES`
   - Includes full CRUD operations across Users, Buildings, Floors, Rooms, Cameras, Devices, Timetables, Occupancy Events, Waste Events, Alerts, SMS Recipients, SMS Message History, Shutdown Requests, and Activity Logs.
3. **Timetable-Aware Waste Detection Engine (`shadow_core/waste_engine_db.py`, `energy_waste.py`):**
   - Inventory load estimation: $P_{\text{est}} = \sum (n_i \times p_i)$ in Watts and kW (explicitly labeled as an **inventory-based estimate**, never a physically measured meter value).
   - Potential energy waste formula: $E_{\text{waste}} \approx P_{\text{est}} \times T_{\text{hours}}$.
   - Evaluates room occupancy against real-time local timetables, applies scheduled grace periods, prevents duplicate alert spam, and tracks waste events continuously.
4. **Dual Message Transfer Center: Mobile SMS & Real Email (`shadow_core/sms_service.py`, `shadow_core/email_service.py`):**
   - **Mobile SMS Transfer** supporting **Fast2SMS (India)**, **Twilio (India/Global)**, and **MSG91** via `.env` environment variables, plus `TEST SMS CONNECTION`, `SEND TEST SMS`, `SEND ROOM 302 DEMO ALERT`, real HTTP API response display, delivery logs, and duplicate cooldown suppression.
   - **Real Email Transfer** supporting **Gmail SMTP (TLS `:587` / SSL `:465`)** and **Offline Localhost SMTP (`127.0.0.1:1025`)** with persistent audit history inside `Notifications`.
   - Never fabricates SMS or Email delivery success when credentials are missing or gateway submission fails.
5. **Authorized Dry-Run Shutdown Control (`shadow_core/shutdown_service.py`, `device_integration.py`):**
   - Camera detection alone never triggers electrical switching.
   - Enforces safety verification, 60-second countdown, manual override cancellation, HMAC-SHA256 payload signing, and hard-locked life-safety circuits (`C0_EMERGENCY_LIGHTS`, `C9_FIRE_ALARM`) in dry-run simulation mode.
6. **Black & Dark Navy-Blue Enterprise Interface (`app_shadow_ai.py`, `shadow_ui/`):**
   - Compact **5-slot collapsible left sidebar** (`Campus Management ⌄`, `Monitoring ⌄`, `Energy Management ⌄`, `Time & Alerts ⌄`, `Settings ⌄`), **Top Header** (Breadcrumb & Overview return, Global Search, Notification Bell, User Profile menu), PBKDF2-HMAC-SHA256 Login with `Add New User` self-registration, and 17 operational views plus Campus Digital Twin.

---

## 📁 Project Structure

```text
NEW_SHADOW/
├── app_shadow_ai.py              # Main Streamlit SaaS entry point & 17-page router
├── camera_ai.py                  # YOLOv8n + OpenCV person & appliance detection engine
├── camera_sources.py             # USB, RTSP, Video File, and Synthetic camera adapters
├── energy_waste.py               # Standalone estimation rules & default ratings
├── device_integration.py         # External relay HMAC-SHA256 & 10-state dry-run actuator
├── test_suite.py                 # Core 12-point verification test suite
├── test_fullstack.py             # Full-stack DB, Auth, YOLO, Camera, SMS & Shutdown tests
├── requirements.txt              # Python package dependencies
├── .env.example                  # Template environment config (copy to .env locally)
├── .gitignore                    # Blocks .env, *.db, *.pt, secrets.toml, backups/
├── shadow_core/
│   ├── config.py                 # Env loading, paths & PBKDF2 security helpers
│   ├── database.py               # SQLAlchemy 15-table schema & demo dataset seeding
│   ├── camera_service.py         # Non-blocking background live webcam + YOLO service
│   ├── waste_engine_db.py        # Section 11 timetable & duration waste engine
│   ├── sms_service.py            # Fast2SMS / Twilio / MSG91 real SMS integration
│   ├── email_service.py          # Gmail SMTP & Offline Localhost:1025 Email transfer
│   └── shutdown_service.py       # Authorized dry-run shutdown & safety interlocks
└── shadow_ui/
    ├── theme.py                  # Black & Dark Navy-Blue SaaS CSS & Lucide SVGs
    ├── auth_pages.py             # Login, Add New User, Change Password & User RBAC
    ├── pages_campus.py           # Dashboard, Digital Twin, Building/Floor/Room CRUD
    ├── pages_vision.py           # Live Camera, AI Occupancy, Timetable, Device Inventory
    └── pages_ops.py              # Waste/Energy Views, Alerts, SMS+Email Center, Shutdown, Settings
```

---

## 🛠️ Setup & Installation

### 1. Install Dependencies
```powershell
cd C:\Users\HP\Desktop\projects\NEW_SHADOW
pip install -r requirements.txt
```

### 2. Configure Environment Variables (`.env`)
Copy `.env.example` to `.env` (never commit `.env` to Git):
```powershell
Copy-Item .env.example .env
```
Edit `.env` to set:
- Optional custom admin bootstrap password (`SHADOW_ADMIN_PASSWORD=...`; if left blank, a random password is generated on first run in `.shadow_init_admin.txt`, which is also gitignored).
- Your chosen SMS provider credentials (see cost comparison below).

### 3. Run the Application
```powershell
python -m streamlit run app_shadow_ai.py
```
Open **`http://localhost:8501`** in your browser.

---

## 📱 Indian SMS API Cost & Setup Evaluation (Max Budget: ₹250)

| Provider / Route | Minimum Recharge + Tax | Cost Per SMS | DLT Required? | Recommendation |
| :--- | :--- | :--- | :--- | :--- |
| **Fast2SMS (Quick SMS Route)** | **₹100 + 18% GST = ₹118** | ₹7.00 / SMS (~14 SMS) | No DLT needed (requires Quick API panel toggle) | Best paid Indian API under ₹250 |
| **Twilio (Free Trial Account)** | **₹0** (no card needed) | Free trial credits (~100 SMS) | No (only OTP-verify target Indian mobile in Console) | Fastest ₹0 backup for college demo |
| **Fast2SMS / MSG91 (DLT Route)** | ₹118 + **₹5,900/yr TRAI DLT** | ₹0.16–₹0.25 / SMS | Yes (3–7 business days) | Production campus rollout only |

> **Important:** SHADOW never performs any automatic payment or recharge and never simulates SMS success without a real API confirmation.

---

## 🎓 Demonstration Walkthrough (Block A · Floor 3 · Room 302)

1. **DEMO 1 — Login:** Sign in securely with your admin credentials from `.env` or `.shadow_init_admin.txt`.
2. **DEMO 2 — Dashboard:** Inspect the 8 KPI cards, building status, room load chart, live camera & SMS status.
3. **DEMO 3 — Campus Digital Twin:** Navigate `Campus Management ⌄ → Building Management → Campus Digital Twin` and inspect `Block A → Floor 3 → Room 302` (`[Demonstration Data]`: 8 configured devices, 2.4 kW est. load).
4. **DEMO 4–6 — Live Camera & YOLO:** Open **`Monitoring ⌄ → Live Monitoring`**, select Room `302`, choose **Real Laptop / USB Webcam**, and click **`▶ Start Camera`** to stream live video with real **YOLOv8n** `person` bounding boxes and occupancy updates saved to SQLite.
5. **DEMO 7–8 — Timetable & Devices:** Show `No Class` schedule in **`Time & Alerts ⌄ → Timetable Management`** and `2.4 kW` across 8 devices in **`Monitoring ⌄ → Device Inventory`**.
6. **DEMO 9–10 — Waste Detection & Alerts:** In **`Energy Management ⌄ → Energy Monitoring`**, run Room `302` (`18 min` → `0.72 kWh` estimated waste) and inspect the generated alert in **`Time & Alerts ⌄ → Alerts`**.
7. **DEMO 11–12 — Real Mobile SMS & Email:** Open **`Time & Alerts ⌄ → Notifications`**, test **Mobile SMS** (`TEST SMS CONNECTION`, `SEND ROOM 302 DEMO ALERT`) or **Email Transfer** (`Gmail SMTP :587` / `Localhost :1025`), and inspect provider response + delivery history.
8. **DEMO 13 — Dry-Run Shutdown:** Open **`Settings ⌄ → Shutdown Control`**, verify safety checks, initiate the 60s countdown, demonstrate cancellation or dry-run execution.
9. **DEMO 14 — Analytics & Reports:** View trends and CSV audit exports under **`Energy Management ⌄ → Energy Analysis / Energy Reports / Energy Score`**.

---

## ✅ Automated Testing

Run both verification suites after setup:
```powershell
python test_suite.py
python test_fullstack.py
```
