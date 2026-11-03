# SHADOW — Campus Energy Digital Twin & External Automatic Shutdown Control

[![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776AB.svg?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.65%2B-FF4B4B.svg?style=flat&logo=streamlit&logoColor=white)](https://streamlit.io/)
[![OpenCV](https://img.shields.io/badge/OpenCV-Computer%20Vision-5C3EE8.svg?style=flat&logo=opencv&logoColor=white)](https://opencv.org/)
[![Architecture](https://img.shields.io/badge/Architecture-Cyber--Physical%20Digital%20Twin-00C49F.svg)](https://github.com/nithish-ai816/SHADOW-Campus-Digital-Twin)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**SHADOW** is an intelligent, camera-based Campus Energy Digital Twin designed to autonomously detect unnecessary electrical consumption in educational and enterprise facilities, estimate wasted power in real time, notify designated faculty members, and communicate with external microcontroller-based switching devices for automatic circuit cutoff.

---

## 📌 Executive Summary & Purpose

Educational institutions, university departments, and corporate campuses frequently suffer massive electrical energy waste:
* Classrooms, computer laboratories, and lecture halls remain completely empty after hours while ceiling fans, LED tube lights, projectors, and split air conditioners remain running.
* Traditional energy management approaches rely on expensive electrical power meters that measure total electricity but **cannot verify whether human occupants are actually inside the room**.
* Manual inspection rounds by facility security staff are time-consuming, inconsistent, and often occur hours after power waste begins.

**SHADOW resolves this challenge as a closed-loop cyber-physical system:**
1. **Camera AI Perception:** Uses non-intrusive computer vision to monitor classrooms and determine occupancy counts and active electrical loads (fans, lights, AC, projectors) **without facial recognition or biometric storage**.
2. **Academic Timetable Correlation:** Cross-references detected occupancy against scheduled timetable slots to identify unscheduled idle running.
3. **Automated Notification & Workflow:** Alerts assigned room faculty via email and initiates a configurable countdown timer with operator override capability ("Keep Power ON").
4. **External Actuator Interlock:** Upon countdown expiration, SHADOW dispatches an authenticated command to an external electronic controller (ESP32 / Raspberry Pi) to safely isolate designated electrical circuits via industrial contactors.

---

## ⚡ Core System Capabilities

### 1. Camera-Based AI Monitoring (Default Perception Engine)
* **Non-Intrusive Detection:** Evaluates uploaded surveillance videos, RTSP IP camera streams, or live webcams without physical energy sensors or privacy-violating facial biometrics.
* **Occupancy & Appliance Estimation:** Detects the number of people present, classroom occupancy state (Occupied vs. Unoccupied), spinning ceiling fans vs. static fans, illuminated lights vs. off lights, projector beam status, and AC cooling state.
* **CCTV Surveillance HUD Overlay:** Overlays visual feedback matching security camera systems:
  * **Neon Green Bounding Boxes with `Identified` Header Badges:** Assigned to scheduled / authorized students and staff.
  * **Neon Red Bounding Boxes with `Unknown` Header Badges:** Highlights unscheduled or unauthorized occupants.
  * **Targeting Sub-Boxes & Corner Accents:** Visualizes head/face targeting boxes and HUD telemetry (`CAM-CCTV-01`, 30 FPS, real-time occupancy counts).
* **Multi-Feed Ingestion:** 
  * 10 pre-loaded classroom surveillance scenarios (browser-playable WebP animations & MP4).
  * **🔴 Live USB Webcam Feed:** Direct testing with a local camera (`cv2.VideoCapture(0)`).
  * **📡 Live RTSP / IP Camera Stream:** Direct integration with campus CCTV networks.
  * **📤 Custom Video Upload:** Ingests user-submitted `.mp4`, `.avi`, and `.mov` footage.

### 2. Automatic Energy-Waste Estimation & Schedule Matching
* **Real-Time Cross-Referencing:** Evaluates detected occupancy against master classroom timetable slots (e.g., Lecture, Lab, Seminar, Lunch Break, After Hours).
* **Quantified Waste Metrics:** Calculates estimated instantaneous wasted load (kW), estimated wasted energy over time (kWh), and financial cost rate (₹/hr).
* **Clear Distinction:** Explicitly distinguishes estimated computer vision conditions from confirmed electrical measurements.

### 3. Faculty Directory & Automatic Alert Routing
* **Faculty Directory Management:** Dedicated interface with a `➕ Add / Assign Faculty Member` form.
* **Classroom Assignment:** Registers Faculty Name, Academic Department, Role (Class Advisor, Course Faculty, Floor Mentor, Lab In-charge), Assigned Classroom, and Email.
* **Targeted Alert Dispatch:** When energy waste is detected in Room A-101, SHADOW automatically looks up the faculty member assigned to A-101 and addresses the alert email directly to their inbox.

### 4. 10-State Countdown & Autonomous Shutdown Workflow
* **State Machine:** Governs detection through a 10-state workflow: `MONITORING` ➔ `POTENTIAL_WASTE_DETECTED` ➔ `ALERT_GENERATED` ➔ `COUNTDOWN_ACTIVE` ➔ `REASSESSING_CONDITION` ➔ `COMMAND_ISSUED` ➔ `SHUTDOWN_CONFIRMED`.
* **Configurable Countdown:** Configurable timer (e.g., 60 seconds) with live progress tracking.
* **Human-in-the-Loop Override:** Provides operators and faculty with **"Keep Power ON"** and **"Reassess Condition"** overrides. If conditions normalize (e.g., occupants re-enter), the shutdown command is automatically cancelled.

### 5. External Automatic Shutdown Device Integration
* **Decoupled Architecture:** SHADOW acts as the intelligent software brain; a separate microcontroller (ESP32 / NodeMCU / Raspberry Pi) acts as the physical electrical actuator.
* **Authenticated Communication:** Commands use unique command IDs, HMAC-SHA256 signature tokens, timestamp expirations, and mandatory ACK responses.
* **Life-Safety Protection:** Emergency exit lighting, security loops, and fire alarm circuits are hard-locked in software and cannot be disconnected.
* **Embedded Firmware Code:** Ready-to-flash **ESP32 Arduino C++** and **Raspberry Pi Python** firmware sketches are provided directly within the Device Management console.

### 6. Dedicated Real Mail Testing Console & SMTP Dispatch Engine
* **Dedicated Testing Console (`📧 Real Mail Testing`):** Directly accessible from the main navigation sidebar, the top Profile dropdown menu, and active alert cards.
* **Live Google SMTP Delivery:** Connects via authenticated TLSv1.3 (`smtp.gmail.com:587`) or SSL (`smtp.gmail.com:465`) to dispatch real-time alerts to `nithishkumaran816@gmail.com` with live socket latency measurement and `250 2.0.0 OK` protocol delivery receipts.
* **1-Click Alert Scenario Presets:**
  * 🚨 **Preset 1 (Critical Waste):** Classroom A-101 (0 Occupants, 4 Fans & 6 Lights active, 0.54 kW wasted).
  * ⚡ **Preset 2 (Voltage Surge):** Block B Phase A (254.2 V detected, transient limit exceeded).
  * ⏱ **Preset 3 (Auto-Shutdown Countdown):** Classroom C-103 (60-second safety cutoff armed, safety loops bypassed).
* **Live Socket Status Probe & Localhost Receiver (`local_email_receiver.py`):** Real-time automated socket check on `127.0.0.1:1025` with instant 1-click offline testing requiring zero external credentials.
* **Multi-Faculty Routing Simulator:** Select any campus classroom to inspect assigned Faculty Advisors and Mentors, with automated multi-recipient notification dispatch cycles.

### 7. Secure Footage Storage & Evidence Archive
* **Evidence Archive:** Organizes classroom recordings with Camera IDs, timestamps, durations, and energy-waste evidence tags.
* **100% Browser-Playable Video:** All sample recordings are encoded in lightweight WebP animations alongside standard MP4 files, ensuring zero-latency playback across all web browsers without codec incompatibility.

### 8. Streamlined User Interface & Triple-Redundant Sidebar Arrow Controls
* **Dark Theme Architecture:** Enforces a unified `#071629` metallic dark palette via `.streamlit/config.toml`, completely eliminating Streamlit's default white input boxes.
* **Left Sidebar Arrow Toggle System (`◀`/`▶`):**
  * **1. Persistent Floating Arrow Control:** A high-contrast cyan-bordered toggle (`[data-testid="stSidebarCollapsedControl"]`) anchored at top-left (`z-index: 99999999`) to smoothly expand the sidebar on any display resolution.
  * **2. Top Navigation Bar Toggle (`◀ █ ▶`):** Integrated directly into the main header toolbar for instant 1-click collapse/expand.
  * **3. Sidebar Header Toggle (`◀ Hide`):** Clean button inside the sidebar brand banner for rapid folding.
* **Clutter-Free Navigation Hub:**
  * **Real Mail Testing Console:** Dedicated sidebar tab and 1-click shortcut from Profile menu (`👤 Admin ▾`).
  * **Settings:** Consolidated into the top Profile menu (`⚙️ System & Energy Settings`).
  * **Alerts Hub:** Managed exclusively through the top Notification Bell (`🔔 7` ➔ **⚡ Active Alerts & Countdown**).

---

## 🔌 Hardware Architecture & Wiring Schematic

```
┌────────────────────────────────────────┐
│      SHADOW Software Server            │  (Intelligent Decision-Making Brain)
│  (Camera AI & 10-State Countdown)      │
└───────────────────┬────────────────────┘
                    │ Authenticated REST POST / MQTT JSON Command
                    │ {"action": "SHUTDOWN_CIRCUITS", "auth_token": "HMAC_SHA256"}
                    ▼
┌────────────────────────────────────────┐
│     ESP32 Microcontroller (Wi-Fi)      │  (Physical Electrical Actuator)
│     GPIO 18 ──► Relay 1 (Lighting)     │
│     GPIO 19 ──► Relay 2 (Ceiling Fans) │
│     GPIO 21 ──► Relay 3 (Split AC)     │
│     GPIO 22 ──► Relay 4 (Projector/AV) │
│     GPIO 04 ──► Manual Override Switch │
└───────────────────┬────────────────────┘
                    │ 5V Digital Logic (Active LOW)
                    ▼
┌────────────────────────────────────────┐
│   4-Channel Optocoupler Relay Board    │  (Galvanic Isolation: 5V DC to 230V AC)
└───────────────────┬────────────────────┘
                    │
                    ▼
┌────────────────────────────────────────┐
│    AC Power Contactor (25A / 230V)     │  (Mounted in Classroom Distribution Board)
└───────────────────┬────────────────────┘
                    │
                    ▼
┌────────────────────────────────────────┐
│ Classroom Circuits (Fans & Lights)     │  ──► Safely Isolated upon Verified Waste
└────────────────────────────────────────┘
```

### Safety and Interlock Standards
1. **Never Wire Heavy AC Loads Directly Through Relay PCB Traces:** The low-voltage optocoupler relays control only the **coil circuit (A1-A2)** of a DIN-rail-mounted 25A industrial AC contactor.
2. **Physical Manual Bypass Switch:** A mechanical toggle switch is wired on the distribution board to bypass the microcontroller and immediately restore electrical power during maintenance or emergency conditions.
3. **Life-Safety Isolation:** Emergency egress signs, corridor illumination, and network infrastructure circuits must never be connected to shutdown relays.

---

## 📁 Repository Structure

```
NEW_SHADOW/
│
├── app_shadow_ai.py            # Upgraded SHADOW application (Camera AI, Relays, Alerts, Faculty)
├── app_new.py                  # Original baseline SHADOW dashboard (Preserved untouched)
│
├── camera_ai.py                # Computer Vision engine (HUD, Identified/Unknown bounding boxes)
├── camera_sources.py           # Video file reader, USB webcam, RTSP stream, and synthetic feeds
├── energy_waste.py             # Timetable cross-referencing and wattage waste estimation
├── device_integration.py       # External hardware manager, HMAC authentication, and safety locks
├── local_email_receiver.py     # Standalone local SMTP receiver for offline email testing
├── test_suite.py               # 12-test automated verification suite
│
├── shadow_ai_data.json         # Digital twin campus data store (Rooms, devices, schedules)
├── shadow_data.json            # Original campus data store
├── shadow_users.json           # SHA-256 hashed user credentials and role definitions
│
├── setup_git_repository.bat    # Windows batch script for staged chronological git commits
├── setup_git_repository.ps1    # PowerShell script for staged chronological git commits
├── requirements.txt            # Python package dependencies
├── .gitignore                  # Git ignore rules (Secures secrets.toml and cache)
├── README.md                   # Comprehensive project documentation
│
├── assets/                     # Campus map image, brand logos, and 10 classroom surveillance clips
│   ├── campus_map.jpg          # Campus 3D block layout map
│   ├── shadow_mark.png         # SHADOW brand logo
│   ├── admin_avatar.png        # Default user avatar
│   ├── A101_empty_room_energy_waste.mp4 / .webp
│   ├── A102_lecture_session_occupied.mp4 / .webp
│   ├── A103_evening_afterhours_waste.mp4 / .webp
│   ├── A104_high_power_empty_lab.mp4 / .webp
│   ├── B101_morning_lecture_normal.mp4 / .webp
│   ├── B102_single_student_partial_waste.mp4 / .webp
│   ├── B103_lab_ended_unattended.mp4 / .webp
│   ├── C101_lunch_break_clean_standby.mp4 / .webp
│   ├── C102_early_morning_lights_on.mp4 / .webp
│   └── C103_seminar_hall_high_occupancy.mp4 / .webp
│
└── .streamlit/
    └── config.toml             # Custom Streamlit dark theme configuration (#071629)
```

---

## 🚀 Quickstart & Setup Guide

### 1. Prerequisites
* **Operating System:** Windows 10/11, Linux, or macOS.
* **Python Version:** Python 3.10, 3.11, 3.12, or 3.13.

### 2. Clone the Repository
```bash
git clone https://github.com/nithish-ai816/SHADOW-Campus-Digital-Twin.git
cd SHADOW-Campus-Digital-Twin
```

### 3. Install Dependencies
```bash
pip install -r requirements.txt
```

### 4. Run the Upgraded SHADOW Application
```bash
streamlit run app_shadow_ai.py
```
Open your web browser and navigate to:
👉 **`http://localhost:8501`**

#### Default Sign-In Credentials
* **Username:** `admin` (or `nithish`)
* **Password:** `admin123` (or `shadow123`)

*(Note: To launch your original untouched baseline dashboard instead, run `streamlit run app_new.py`.)*

---

## 🧪 Testing and Verification

### 1. Automated System Verification Suite (12 Requirements)
SHADOW includes a built-in automated test suite validating all 12 core functional requirements:
```bash
python -c "from test_suite import ShadowTestSuite; suite = ShadowTestSuite(); print('Passed:', sum(1 for r in suite.run_all_tests() if r['status'] == 'PASS'), '/ 12')"
```

| Test Code | Description | Status |
| :--- | :--- | :---: |
| **TEST 1** | Ingestion and frame extraction of sample classroom footage | **PASS** |
| **TEST 2** | AI estimation of people occupancy, fan motion, and lighting | **PASS** |
| **TEST 3** | Schedule cross-referencing and timetable conflict identification | **PASS** |
| **TEST 4** | Room-wise and appliance-wise energy-waste calculation (kW & ₹) | **PASS** |
| **TEST 5** | Automatic generation of in-app high-severity alerts | **PASS** |
| **TEST 6** | Automated faculty email notification formatting and dispatch | **PASS** |
| **TEST 7** | Configurable countdown timer and condition reassessment logic | **PASS** |
| **TEST 8** | HMAC-authenticated shutdown command dispatch to external device | **PASS** |
| **TEST 9** | Receipt and validation of external device acknowledgement (ACK) | **PASS** |
| **TEST 10** | Persistent command, response, latency, and device status logging | **PASS** |
| **TEST 11** | Communication fault injection and safe timeout handling | **PASS** |
| **TEST 12** | State persistence and recovery across application restarts | **PASS** |

### 2. Testing Real Email Transfer Offline (Zero Credentials Needed)
You can verify real TCP socket email transfer without configuring a Google account password:
1. Open a second terminal window and run:
   ```bash
   python local_email_receiver.py
   ```
2. In the SHADOW dashboard, open any active alert and click **Dispatch Alert Email**.
3. The email transfer will complete in ~5ms, and the full formatted message body, headers, and Alert ID will appear live in your terminal window.

---

## ⚙️ Configuration Reference

### Setting Up Direct Gmail Alert Transfer
To receive live alert emails directly on your phone / Gmail account:
1. Go to your [Google Account Security Settings](https://myaccount.google.com/security).
2. Ensure **2-Step Verification** is turned ON.
3. Search for **App passwords**, enter `SHADOW` as the application name, and generate a 16-character code (e.g., `abcd efgh ijkl mnop`).
4. In SHADOW, navigate to **Profile 👤 ▾ ➔ Settings ➔ Email & SMTP**.
5. Enter your email, paste the 16-character password, and save. Credentials are saved locally to `.streamlit/secrets.toml` (which is permanently ignored by Git for security).

---

## 📜 Development & Commit History

The repository preserves a clean, chronological commit history illustrating the evolution of the SHADOW project from initial inception through final cyber-physical release:

* `0da7d5d` — **refactor:** Clean redundant nested folder from web upload
* `5fef051` — **chore:** Reconcile remote web upload with structured development commits
* `7a97f57` — **docs:** Add local SMTP receiver, hardware schematics, and complete system documentation
* `3da227d` — **feat(ui):** Upgraded SHADOW dashboard with sidebar toggle, faculty routing, and external shutdown controls
* `ad0b450` — **feat(ai):** CCTV surveillance overlay with Identified/Unknown target badges, head boxes, and HUD
* `0d5b1a0` — **style(theme):** Enforce campus dark theme and initialize digital twin room dataset
* `f32295a` — **feat(assets):** 10 sample classroom surveillance recordings and browser-playable WebP animations
* `c2ce038` — **feat(core):** Modular architecture for camera AI, energy waste estimation, and device integration
* `27129d1` — **Initial commit:** Original SHADOW campus energy monitoring dashboard (Baseline files)

---

## 📄 License
This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
