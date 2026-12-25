# Arbeitsbericht

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn main:app --no-access-log   # keine IP-Adressen im Log
.venv\Scripts\pytest
```

Umgebungsvariablen: `APP_NAME` (Text in "Erstellt mit …"), `STRIPE_LINK`, `DATA_DIR`.

Zähler ansehen:

```powershell
.venv\Scripts\python -c "import sqlite3; print(sqlite3.connect('data/counts.db').execute('select * from counts').fetchall())"
```
