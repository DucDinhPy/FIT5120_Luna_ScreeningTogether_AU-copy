## 1. Clone the repository

Install Git, Python 3.12, and Node.js 22.18 or a later 22.x release with npm. To use Statistics, Heatmap, or RAG, set up a PostgreSQL development database or get the team's development database URL.

```powershell
git clone https://github.com/DucDinhPy/FIT5120_Luna_ScreeningTogether_AU-copy.git
cd FIT5120_Luna_ScreeningTogether_AU-copy/FIT5120_Luna_ScreeningTogether_AU-main
```

## 2. Run the backend

In the first terminal, create a Python virtual environment and install the dependencies.

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Copy `.env.example` to `.env` on the first setup only. If `py -3.12` cannot find Python and `python --version` reports `3.12.x`, use `python -m venv .venv`. The commands above run Python directly from `.venv`, so activation is optional.

Open `backend/.env` and set `DATABASE_URL` to your development database. 

```dotenv
DATABASE_URL=postgresql://screening_dev:YOUR_PASSWORD@127.0.0.1:5432/screening_dev
```

| Feature | Configuration in `backend/.env` |
| --- | --- |
| Statistics and Heatmap | Set `DATABASE_URL` to a database with the statistics schema and AIHW/ABS data. |
| Text chatbot | Set `GROQ_API_KEY`. You can start with the `GROQ_CHAT_MODEL` value in `.env.example`. |
| Chatbot document retrieval (RAG) | Add `GEMINI_API_KEY` for embeddings and use a database with `pgvector` and indexed documents. |
| Call Practice | Set `GEMINI_API_KEY` and select a `GEMINI_LIVE_MODEL` your key can access. Grant microphone access when prompted by the browser. |
| RAG PDF uploads via Postman | Set `RAG_ADMIN_SECRET` to a long random value and use it in the `X-RAG-Admin-Key` header. |

Start the backend from the `backend` directory so it can read that file.

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Open the [`/health` endpoint](http://127.0.0.1:8000/health). A response of `{"status":"ok"}` confirms that the API is running. Open Statistics or Heatmap in the app to check the database connection and data.

## 3. Run the frontend

In the second terminal, go to `FIT5120_Luna_ScreeningTogether_AU-main` and run the following commands. If `frontend/.env.local` already exists, edit `VITE_API_BASE_URL` in that file to preserve the other settings.

```powershell
cd frontend
npm.cmd ci
Set-Content -Path .env.local -Value 'VITE_API_BASE_URL=http://127.0.0.1:8000'
npm.cmd run dev -- --port 5173 --strictPort
```

Open the [local app](http://localhost:5173). `VITE_API_BASE_URL` points Statistics, Heatmap, the chatbot, and Call Practice to the local backend. GP Finder currently calls the production API, as configured in [gpFinder.ts](FIT5120_Luna_ScreeningTogether_AU-main/frontend/src/api/gpFinder.ts). The backend allows `localhost` or `127.0.0.1` on port `5173` or `5174`. Restart Vite after editing `.env.local`.

The web game exports in `frontend/public/godot` run directly in the app. Installing Godot is optional for local app setup.


## Run on macOS or Linux

After cloning, open the app directory and run the backend commands below. Fill in `backend/.env` as described in step 2 before starting Uvicorn.

```bash
cd backend
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
cp -n .env.example .env
./.venv/bin/python -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

In a separate terminal, open the app directory and run the frontend commands. Add `VITE_API_BASE_URL=http://127.0.0.1:8000` to `frontend/.env.local` before starting Vite.

```bash
cd frontend
npm ci
npm run dev -- --port 5173 --strictPort
```
