# Sabha Attendance

Frontend (HTML, CSS, JavaScript) -> Python FastAPI -> SQLite or PostgreSQL

## Run it (Windows, Mac or Linux)
1. Install Python 3.10 or newer from python.org (on Windows, tick "Add Python to PATH").
2. Open a terminal in the folder containing `main.py` (the inner `sabha-app` folder if the project is nested).
3. Create a virtual environment: Windows: `py -m venv .venv`; Mac/Linux: `python3 -m venv .venv`.
4. Install dependencies: Windows: `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`; Mac/Linux: `.venv/bin/python -m pip install -r requirements.txt`.
5. Start the app: Windows: `.\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000`; Mac/Linux: `.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8000`.
6. On this computer open http://localhost:8000

## Volunteers' phones
Connect the phones and the computer to the same Wi-Fi. Find the computer's IP address
(Windows: `ipconfig`), then open http://THAT-IP:8000 on each phone.
If it does not open, allow Python through the computer's firewall on private networks.

## Volunteer PIN (recommended)
Without a PIN, anyone on the same Wi-Fi can open and change the data.
  PowerShell:  $env:APP_PIN="1234"
  Mac/Linux:   export APP_PIN=1234
Set it, then start the app in the same window. Do not expose this app to the internet as it is;
it has no HTTPS or user accounts.

## PostgreSQL instead of SQLite (optional)
    python -m pip install "psycopg[binary]"
    set DATABASE_URL to postgresql+psycopg://USER:PASSWORD@HOST:5432/DBNAME

## Backup
With SQLite all data is in `sabha.db`. Stop the app and copy that file.

## Delete Excel imports
In **Add names / manage list**, choose **Delete Excel-imported names and attendance** and confirm.
This permanently removes imported names and their attendance records from the app; manually added
names are kept. The original workbook is not stored by the app and cannot be deleted from your computer.
