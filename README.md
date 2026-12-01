# MUSEAI

AI-powered music discovery and streaming-style web application built for the MUSEAI product requirements.

## Stack

- React + Vite frontend
- FastAPI backend
- SQLAlchemy with SQLite for local setup (PostgreSQL-compatible via `DATABASE_URL`)
- Argon2 password hashing
- Content-based, user-based, item-based, and hybrid recommendations with score explanations
- Private recommendation analytics backed by persisted listening events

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

Sign in, open **Library**, and choose MP3, WAV, FLAC, OGG, M4A, or AAC files (up to 100 MB each). The backend stores them in `backend/music_library/` and serves them from the local app. Essentia analyzes tempo, RMS energy, spectral centroid, spectral bandwidth, MFCC, and HPCP/chroma locally; those measured features are used to compare tracks for recommendations. Audio files are not sent to an external analysis service.

Essentia is installed in the backend virtual environment by `pip install -r requirements.txt`. The Python package is licensed under AGPL-3.0-only; review its terms before distributing this application or exposing it as a network service.

## Recommendation Intelligence

Sign in and open **Recommendation Intelligence** to inspect actual account listening statistics, recommendation scores, anonymized similar listeners, and catalog/model counts. The page's weight controls re-rank recommendations from the backend using the requested weights; no chart invents sample values. Peer identities and peer-level histories are not returned by the personal analytics endpoint.

### Ranking model

Listening signals are read from `listening_events`. Initial signed event weights are like `+3`, save/playlist addition `+2`, completed `+2`, replay `+2`, quick skip `-2`, and dislike `-3`. Play events contribute according to their recorded completion fraction. Events use exponential decay `exp(-age_days / 90)`; repeated identical event types on one user/song are capped, and per-song affinity is clamped to `[-3, 3]`.

Available audio features are min-max normalized across the enabled catalog before cosine similarity. Unreliable Essentia-derived valence, acousticness, and danceability are omitted. Missing features are skipped; local uploads are measured for spectral bandwidth, MFCC, and chroma. Onboarding genre, artist, language, and favorite-song choices contribute to the user's profile.

For each candidate, the content score combines audio-profile similarity, genre preference, artist preference, and language compatibility. The user-based collaborative score is a cosine-similarity-weighted mean of positive neighbor affinities. The item-based route compares song interaction vectors and weights similar tracks by the target listener's positive history. The hybrid score normalizes the configured content/collaborative weights to sum to one, then adds explicit mood and novelty adjustments. A greedy reranking step applies a small genre-repetition penalty to promote catalog diversity. The API response includes the underlying components, ranking position, and human-readable reasons.

### Analytics API

- `GET /recommendations` — hybrid rankings; accepts `content_weight` and `collaborative_weight`
- `GET /recommendations/individual`, `/recommendations/collaborative`, `/recommendations/item-based`
- `GET /recommendations/{song_id}/explanation` — signed-in user's live score breakdown
- `GET /analytics/listening` — signed-in user's event and listening aggregates
- `GET /analytics/profile` — event-derived normalized audio preference vector
- `GET /analytics/collaborative` — anonymized similar-listener aggregates, current-user interaction row, and recommendation influence
- `GET /analytics/evaluation` — catalog and interaction-matrix counts; evaluation status and metrics
- `POST /experiments/simulate` — compare models with explicitly synthetic, non-persisted listener inputs
- `POST /feedback` and `POST /playback/events` — persist likes, dislikes, skips, plays, completions, and replays

New audio-feature and favorite-artist columns are added by the backend's additive startup migration; existing rows are retained. Individual analytics APIs require a valid bearer token. No administrator/researcher role or cross-user target inspection exists in this application, so the dashboard is intentionally restricted to the signed-in user's own profile.

Offline precision/recall/NDCG/MAP, coverage, diversity, novelty, and ranking latency use per-user chronological 60/20/20 train/validation/test splits. The minimum reporting threshold is five real users with at least eight meaningful events each, plus at least five users with previously unseen positive test interactions. Hybrid content/collaborative weights are selected against validation NDCG; final values are computed on the held-out test interactions. Until that threshold is met, `/analytics/evaluation` returns `insufficient_data` and null metrics. Synthetic demo-listener events are separately tagged and excluded from real-user model evaluation and collaborative signals.

### Demonstration

1. Start the backend and frontend using the local development steps above, then create an account or sign in.
2. Play several catalog tracks, like/dislike some tracks, and skip or replay others. Playback events are stored as the player is used.
3. Open **Recommendation Intelligence** and refresh to view the personal event summary, normalized taste profile, and recommendations.
4. Adjust the content and collaborative sliders to recalculate the hybrid rankings; select a table row to inspect the score components and available audio profile comparison.
5. Open **Experiment Lab** to create synthetic listeners, assign catalog-backed preferences, apply simulated events, change model weights, and compare individual, user-based, item-based, and hybrid recommendations before/after. Experiment requests are calculated in memory and never inserted into real listening history.
6. To see group recommendation demos, use **Groups → Create demo group**; the sample listeners are explicitly tagged demo accounts. Those events are excluded from real-user peer analytics and offline evaluation.

## Environment

The backend accepts these optional environment variables:

- `DATABASE_URL` - defaults to local SQLite
- `JWT_SECRET` - replace in every deployed environment
- `CORS_ORIGINS` - comma-separated frontend origins

Example PostgreSQL URL:

```text
DATABASE_URL=postgresql+psycopg://user:password@host:5432/museai
```
