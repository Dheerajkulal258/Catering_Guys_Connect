# Catering Guys Connect

**Catering Guys Connect** is a full-stack catering staff management and event-listing web application built with **Python, Flask, MongoDB, HTML5, CSS3, JavaScript, and Bootstrap 5**.

It connects catering service administrators with catering workers through a clean, card-based event feed inspired by Zomato's listing interface—automating event publishing, worker acceptance/rejection, atomic slot counting, QR-code attendance, salary calculation, notifications, and Excel/PDF reporting.

---

## Key Features

### Admin Portal (`/admin`)
- **Dashboard Overview:** Real-time statistics (Registered Workers, Total Events, Active Events, Completed Events, Accepted Workers, Rejected Workers), Chart.js status analytics, and live Admin Notifications.
- **Event Creation & Management:** Create and publish events with event image, description, date, start/end time, location, optional Google Maps link, required worker count, and payment per worker.
- **Response Tracking:** View **Accepted**, **Rejected**, **Withdrawn**, and **Not Responded** workers per event with live `X/Y` progress bars, plus one-click **Notify Workers / Reopen Vacancy**.
- **Worker CRUD:** Register, search, filter, edit, activate/deactivate, archive workers, and store default **Bank Account Number** and **UPI ID** payout details.
- **QR Attendance & Overrides:** Auto-generated per-event QR codes, live check-in/check-out tracking, and manual admin attendance overrides.
- **Salary & Payroll:** Automatic salary calculation upon event completion, payout recording with worker default Bank Account / UPI ID auto-fill, and pending/paid tracking.
- **Reports Export:** Download formatted **Excel (`.xlsx`)** and **PDF (`.pdf`)** reports for Workers, Events, Attendance, and Salaries.
- **System Settings & WhatsApp Integration:** Configure Meta WhatsApp Cloud API credentials, default country code, template fallback, and send test WhatsApp messages directly from `/admin/settings`.

### Worker Portal (`/worker`)
- **Zomato-Style Event Cards:** Browse published catering events with search and location filters, event banner image, venue & Google Maps link, shift timing, payment amount, and `Accepted / Required` slot progress.
- **One-Tap Accept & Reject:** Atomic MongoDB capacity checks prevent double-booking or exceeding the required worker count. When full, status automatically switches to **Fully Booked** and the Accept button is disabled.
- **Navigation Sections:**
  - **Home** — Available catering events feed
  - **My Accepted Events** — Confirmed shifts, QR scan links, withdrawal option, completed count & paid earnings
  - **My Rejected Events** — Declined events history
  - **Notifications** — Real-time in-app alerts via SocketIO
  - **My Profile** — Personal info, skills, availability, photo upload, Bank Account Number, and UPI ID

---

## Technology Stack

- **Backend:** Python, Flask, Flask Blueprints, Flask-Login, Flask-SocketIO, Flask-APScheduler
- **Database:** MongoDB (`Flask-PyMongo` / `PyMongo`)
- **Frontend:** HTML5, CSS3, JavaScript, Bootstrap 5, Font Awesome, Chart.js, `html5-qrcode`
- **Utilities & Exports:** `qrcode`, `Pillow`, `ReportLab` (PDF), `OpenPyXL` (Excel), `python-dotenv`, `requests`

---

## Project Structure

```text
catering-guys-connect1/
├── app/
│   ├── __init__.py                 # Flask app factory, extensions, filters, SocketIO
│   ├── config.py                   # App configuration (Development / Production)
│   ├── extensions.py               # PyMongo, LoginManager, SocketIO, APScheduler
│   ├── models/                     # AdminUser & WorkerUser Flask-Login models
│   ├── blueprints/                 # Modular routes: main, auth, worker_auth, admin,
│   │                               # workers, events, bookings, attendance, salary, reports
│   ├── services/                   # worker_selection, notification, qr_service,
│   │                               # salary_service, report_service, scheduler_jobs
│   ├── static/                     # CSS, JS, and upload directories
│   └── templates/                  # Jinja2 templates for Public, Admin, Worker, Auth, Errors
├── manage.py                       # CLI commands (init_db, create_admin, seed_workers)
├── requirements.txt                # Python dependencies
├── run.py                          # Application entry point
└── .env.example                    # Sample environment configuration
```

---

## MongoDB Collections

- `admins` — Administrator accounts
- `workers` — Registered worker profiles, skills, availability, Bank Account & UPI ID
- `events` — Catering events, images, Maps links, `workers_required`, `confirmed_workers`, status
- `bookings` — Worker event responses (`confirmed`, `rejected`, `withdrawn`, `completed`) with unique `(event_id, worker_id)` index
- `attendance` — QR check-in/check-out timestamps and hours worked
- `salary` — Pending and paid worker salary payouts
- `notifications` — Worker and admin in-app notifications (`target_role`)
- `settings` / `whatsapp_logs` — Platform settings and WhatsApp API logs

---

## Installation & Running Locally

1. **Clone the repository**
   ```bash
   git clone https://github.com/Dheerajkulal258/Catering_Guys_Connect.git
   cd Catering_Guys_Connect
   ```

2. **Create a virtual environment & install dependencies**
   ```bash
   python -m venv venv
   # Windows:
   venv\Scripts\activate
   # macOS / Linux:
   source venv/bin/activate

   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   Copy `.env.example` to `.env` and update values as needed:
   ```bash
   cp .env.example .env
   ```
   Ensure MongoDB is running locally on `mongodb://localhost:27017/catering_guys_connect`.

4. **Initialize MongoDB & create default admin / sample workers**
   ```bash
   python -m flask --app manage.py init_db
   python -m flask --app manage.py seed_workers
   ```

5. **Run the application**
   ```bash
   python run.py
   ```
   Visit `http://127.0.0.1:5000`.
