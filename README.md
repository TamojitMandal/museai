# MUSEAI

AI-powered music discovery and streaming-style web application built for the MUSEAI product requirements.

## Stack

- React + Vite frontend
- FastAPI backend
- SQLAlchemy with SQLite for local setup (PostgreSQL-compatible via `DATABASE_URL`)
- Argon2 password hashing
- Hybrid content/taste ranking with grounded explanations

## Local development

No external API key or MongoDB password is required for the local MVP.

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

API docs: `http://127.0.0.1:8000/docs`

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

### Demo music

The demo catalog streams twelve Chopin piano recordings from Wikimedia Commons. The recordings are marked CC0 on their Commons file pages; playback requires an internet connection. The app updates the original local demo catalog automatically when the backend starts.

- [Ballade No. 1, Op. 23](https://commons.wikimedia.org/wiki/File:Ballade_no._1_-_Op._23.mp3)
- [Ballade No. 3, Op. 47](https://commons.wikimedia.org/wiki/File:Ballade_no._3_-_Op._47.mp3)
- [Fantaisie-Impromptu, Op. 66](https://commons.wikimedia.org/wiki/File:Fantaisie_Impromptu_Op._66.mp3)
- [Impromptu No. 1, Op. 29](https://commons.wikimedia.org/wiki/File:Impromptu_no._1_-_Op._29.mp3)
- [Nocturne, Op. 9 No. 3](https://commons.wikimedia.org/wiki/File:NocturneOp9No3.mp3)
- [Nocturne, Op. 27 No. 2](https://commons.wikimedia.org/wiki/File:NocturneOp27No2.mp3)
- [Nocturne, Op. 9 No. 2](https://commons.wikimedia.org/wiki/File:NocturneOp9No2.mp3)
- [Polonaise, Op. 26 No. 1](https://commons.wikimedia.org/wiki/File:PolonaiseOp.26No.1.mp3)
- [Polonaise, Op. 26 No. 2](https://commons.wikimedia.org/wiki/File:PolonaiseOp.26No.2.mp3)
- [Prelude, Op. 28 No. 1](https://commons.wikimedia.org/wiki/File:Prelude_Op._28_no._1.mp3)
- [Prelude, Op. 28 No. 11](https://commons.wikimedia.org/wiki/File:Prelude_Op._28_no._11.mp3)
- [Prelude, Op. 28 No. 12](https://commons.wikimedia.org/wiki/File:Prelude_Op._28_no._12.mp3)

### Group recommendations

Sign in, open **Groups**, and create a demo group to add four sample listeners to your account. Each sample listener has a different listening history. Select any member as the recipient to recommend one song they have not heard yet, using the other members' positive listening signals. Only group members can view recommendations for that group.

### Local music library

Sign in, open **Library**, and choose MP3, WAV, FLAC, OGG, M4A, or AAC files (up to 100 MB each). The backend stores them in `backend/music_library/` and serves them from the local app. Essentia analyzes tempo, RMS energy, and spectral centroid on the same computer; those features are used to compare tracks for recommendations. Audio files are not sent to an external analysis service.

Essentia is installed in the backend virtual environment by `pip install -r requirements.txt`. The Python package is licensed under AGPL-3.0-only; review its terms before distributing this application or exposing it as a network service.

## Environment

The backend accepts these optional environment variables:

- `DATABASE_URL` - defaults to local SQLite
- `JWT_SECRET` - replace in every deployed environment
- `CORS_ORIGINS` - comma-separated frontend origins

Example PostgreSQL URL:

```text
DATABASE_URL=postgresql+psycopg://user:password@host:5432/museai
```
