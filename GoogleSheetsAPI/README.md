# Dental Clinic Voice Agent Backend (Phase 1)

Modular FastAPI backend for a dental clinic voice agent integrating **Sarvam AI** (voice & static knowledge base) with **Google Sheets** (operational patient, availability, and appointment data).

## Architecture Split

- **Sarvam Knowledge Base**: Static clinic information (services & prices, doctor qualifications, clinic timings & address, FAQs & policies).
- **This FastAPI Backend**: Operational data only:
  - Patient records (`Patient db`)
  - Doctor 30-minute slot availability (`Doctor Available Slot`)
  - Appointment booking, retrieval, rescheduling, and cancellation (`Appointments`)

## Phase 1 Safety Mode

- `SHEETS_READ_ONLY=true` is enabled by default.
- Read operations use the Google Sheets `spreadsheets.readonly` scope.
- Write operations (`POST`/`PATCH` on `/patients` and `/bookings`) are fully implemented and validated, but blocked from mutating the live Google Sheet while `SHEETS_READ_ONLY=true`.
- Existing worksheets, headers (`Patient db`, `Appointments`, `Doctor Available Slot`), and records are never modified during setup or testing.

## Project Structure

```text
E:\DentalVoiceAgent\GoogleSheetsAPI\
├── main.py
├── requirements.txt
├── .env.example
├── .gitignore
├── README.md
├── app/
│   ├── dependencies.py
│   ├── core/
│   │   ├── config.py
│   │   ├── exceptions.py
│   │   └── security.py
│   ├── models/
│   │   ├── appointment.py
│   │   ├── availability.py
│   │   └── patient.py
│   ├── routes/
│   │   ├── appointments.py
│   │   ├── availability.py
│   │   ├── health.py
│   │   └── patients.py
│   ├── services/
│   │   ├── appointment_service.py
│   │   ├── availability_service.py
│   │   └── patient_service.py
│   └── sheets/
│       └── client.py
├── scripts/
│   └── migrate_availability.py
└── tests/
    ├── conftest.py
    ├── test_availability.py
    └── test_bookings.py
```

## Setup & Configuration

1. **Create and activate a virtual environment** (recommended):
   ```powershell
   cd E:\DentalVoiceAgent\GoogleSheetsAPI
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. **Configure environment variables**:
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` and set:
   - `AGENT_API_KEY`: Strong secret key for authenticating agent requests (`X-API-Key` or `Authorization: Bearer <key>`).
   - `GOOGLE_APPLICATION_CREDENTIALS`: Path to your Google service account JSON file (e.g., `credentials/service-account.json`). Never commit this file.
   - `SPREADSHEET_ID`: `1sH_Js6hgeC60Fe9Ts2YQyozKhe6XHNkr_-ly47p6n0M`
   - `SHEETS_READ_ONLY`: Keep `true` for Phase 1 read-only operation.

3. **Run the server locally**:
   ```powershell
   uvicorn main:app --host 127.0.0.1 --port 8000 --reload
   ```
   Open interactive API docs at `http://127.0.0.1:8000/docs`.

## API Endpoints

All endpoints except `GET /health` require `X-API-Key: <AGENT_API_KEY>` (or `Authorization: Bearer <AGENT_API_KEY>`).

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Health check and read-only mode status |
| `GET` | `/patients` | List/filter patients (`phone`, `name`, `email`) |
| `GET` | `/patients/{patient_id}` | Get a patient by `Patient_ID` |
| `POST` | `/patients` | Register a new patient (generates `PAT-...`) |
| `PATCH` | `/patients/{patient_id}` | Update patient details |
| `GET` | `/slots?date=YYYY-MM-DD` | Get 30-min available/unavailable slots for a date |
| `GET` | `/slots?date=YYYY-MM-DD&doctor=DoctorName` | Filter slots by doctor |
| `GET` | `/bookings` | List/filter appointments (`patient`, `doctor`, `status`, `date`) |
| `GET` | `/bookings/{appointment_id}` | Get an appointment by `Appointment _ID` |
| `POST` | `/bookings` | Book appointment (requires `confirmed: true`) |
| `PATCH` | `/bookings/{appointment_id}` | Reschedule (`confirmed: true`) or cancel (`status: Cancelled`) |

## Availability Migration Preview Script

To preview converting `Doctor Available Slot` (matrix) into a normalized `Availability` worksheet without modifying the spreadsheet:

```powershell
python -m scripts.migrate_availability
```

Only when explicitly approved, apply the migration (this creates `Availability` and preserves `Doctor Available Slot` untouched):

```powershell
python -m scripts.migrate_availability --apply
```

## Running Tests

Tests run completely offline against an in-memory `FakeSheetsClient` and never touch the live Google Sheet:

```powershell
pytest -v
```
