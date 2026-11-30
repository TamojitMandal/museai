import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Bell,
  ChevronLeft,
  ChevronRight,
  Heart,
  Home,
  Library,
  ListMusic,
  Pause,
  Play,
  Repeat2,
  Search,
  SkipBack,
  SkipForward,
  Sparkles,
  Upload,
  Users,
  Volume2,
  X,
} from "lucide-react";
import "./styles.css";

const API = "";

function formatDuration(ms) {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}

function App() {
  const [catalog, setCatalog] = useState([]);
  const [recommendations, setRecommendations] = useState([]);
  const [groups, setGroups] = useState([]);
  const [selectedGroupId, setSelectedGroupId] = useState("");
  const [recipientId, setRecipientId] = useState("");
  const [groupRecommendation, setGroupRecommendation] = useState(null);
  const [groupError, setGroupError] = useState("");
  const [groupBusy, setGroupBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [activeNav, setActiveNav] = useState("Home");
  const [current, setCurrent] = useState(null);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(24);
  const [durationMs, setDurationMs] = useState(0);
  const [repeatEnabled, setRepeatEnabled] = useState(false);
  const [volume, setVolume] = useState(0.72);
  const [liked, setLiked] = useState([]);
  const [authOpen, setAuthOpen] = useState(false);
  const [authMode, setAuthMode] = useState("login");
  const [authError, setAuthError] = useState("");
  const [user, setUser] = useState(() => JSON.parse(localStorage.getItem("museai_user") || "null"));
  const [mood, setMood] = useState(null);
  const [toast, setToast] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploadMessage, setUploadMessage] = useState("");
  const audioRef = useRef(null);

  const token = localStorage.getItem("museai_token");
  const headers = useMemo(() => ({
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }), [token]);

  async function loadCatalog() {
    const response = await fetch(`${API}/songs?limit=100`);
    if (response.ok) setCatalog(await response.json());
  }

  async function uploadLocalMusic(event) {
    const input = event.currentTarget;
    const files = Array.from(input.files || []);
    if (!files.length) return;
    if (!token) {
      setAuthOpen(true);
      setUploadError("Sign in, then select your files again to upload them.");
      input.value = "";
      return;
    }

    setUploading(true);
    setUploadError("");
    setUploadMessage("");
    try {
      let uploaded = 0;
      const errors = [];
      for (const file of files) {
        const body = new FormData();
        body.append("file", file);
        try {
          const response = await fetch(`${API}/songs/upload`, {
            method: "POST",
            headers: { Authorization: `Bearer ${token}` },
            body,
          });
          const data = await response.json();
          if (!response.ok) {
            errors.push(`${file.name}: ${data.detail || "Upload failed"}`);
          } else {
            uploaded += 1;
          }
        } catch {
          errors.push(`${file.name}: Unable to reach the music service`);
        }
      }
      if (uploaded) {
        setUploadMessage(`${uploaded} track${uploaded === 1 ? "" : "s"} added and analyzed locally.`);
        await Promise.all([loadCatalog(), loadRecommendations()]);
      }
      setUploadError(errors.join(" "));
    } finally {
      setUploading(false);
      input.value = "";
    }
  }

  async function loadRecommendations(selectedMood = mood) {
    if (!token) {
      const response = await fetch(`${API}/songs?limit=10`);
      if (response.ok) setRecommendations((await response.json()).map((song) => ({ song, score: 0.75, explanation: ["Seeded catalog track"] })));
      return;
    }
    const suffix = selectedMood ? `&mood=${selectedMood}` : "";
    const response = await fetch(`${API}/recommendations?limit=10${suffix}`, { headers });
    if (response.ok) setRecommendations(await response.json());
  }

  async function loadGroups() {
    if (!token) return;
    setGroupBusy(true);
    setGroupError("");
    try {
      const response = await fetch(`${API}/groups`, { headers });
      const data = await response.json();
      if (!response.ok) {
        setGroupError(data.detail || "Unable to load groups");
        return;
      }
      setGroups(data);
      const selected = data.find((group) => group.id === Number(selectedGroupId)) || data[0];
      if (selected) {
        setSelectedGroupId(String(selected.id));
        setRecipientId(String(
          selected.members.find((member) => member.id === user?.id)?.id
          || selected.members[0]?.id
          || "",
        ));
      }
    } catch {
      setGroupError("Unable to reach the groups service");
    } finally {
      setGroupBusy(false);
    }
  }

  async function createDemoGroup() {
    if (!token) {
      setAuthOpen(true);
      return;
    }
    setGroupBusy(true);
    setGroupError("");
    try {
      const response = await fetch(`${API}/groups/demo`, {
        method: "POST",
        headers,
        body: JSON.stringify({ name: "My Listening Circle" }),
      });
      const data = await response.json();
      if (!response.ok) {
        setGroupError(data.detail || "Unable to create the demo group");
        return;
      }
      setGroups((items) => [data, ...items]);
      setSelectedGroupId(String(data.id));
      setRecipientId(String(data.members.find((member) => member.id === user?.id)?.id || ""));
      setGroupRecommendation(null);
    } catch {
      setGroupError("Unable to reach the groups service");
    } finally {
      setGroupBusy(false);
    }
  }

  async function recommendForRecipient() {
    if (!selectedGroupId || !recipientId) return;
    setGroupBusy(true);
    setGroupError("");
    try {
      const response = await fetch(
        `${API}/groups/${selectedGroupId}/recommendations?recipient_id=${encodeURIComponent(recipientId)}`,
        { headers },
      );
      const data = await response.json();
      if (!response.ok) {
        setGroupError(data.detail || "Unable to create a recommendation");
        return;
      }
      setGroupRecommendation(data);
    } catch {
      setGroupError("Unable to reach the groups service");
    } finally {
      setGroupBusy(false);
    }
  }

  useEffect(() => {
    loadCatalog();
    loadRecommendations();
  }, []);

  useEffect(() => {
    if (activeNav === "Groups" && token) loadGroups();
  }, [activeNav, token]);

  async function search(value) {
    setQuery(value);
    if (!value.trim()) return loadCatalog();
    const response = await fetch(`${API}/discovery?q=${encodeURIComponent(value)}&limit=12`);
    if (response.ok) setCatalog(await response.json());
  }

  function playSong(song) {
    if (!song.playback_url) {
      setToast("Audio is not available for this track");
      return;
    }
    const audio = audioRef.current;
    audio.pause();
    audio.src = song.playback_url;
    audio.currentTime = 0;
    audio.volume = volume;
    setCurrent(song);
    setProgress(0);
    setDurationMs(song.duration_ms);
    setToast("");
    setPlaying(true);
    audio.play().catch(() => {
      setPlaying(false);
      setToast("Unable to play this track. Check your internet connection.");
    });
  }

  function changeTrack(direction) {
    const queue = recommendations.length ? recommendations.map((item) => item.song) : catalog;
    if (!queue.length) return;
    const currentIndex = queue.findIndex((song) => song.id === current?.id);
    const nextIndex = currentIndex < 0
      ? 0
      : (currentIndex + direction + queue.length) % queue.length;
    playSong(queue[nextIndex]);
  }

  function togglePlayback() {
    const audio = audioRef.current;
    if (!audio || !current) return;
    if (audio.paused) {
      audio.play().catch(() => {
        setPlaying(false);
        setToast("Unable to play this track. Check your internet connection.");
      });
    } else {
      audio.pause();
    }
  }

  function seek(event) {
    const value = Number(event.target.value);
    setProgress(value);
    const audio = audioRef.current;
    if (audio && Number.isFinite(audio.duration)) {
      audio.currentTime = audio.duration * value / 100;
    }
  }

  function handleTrackEnded() {
    if (repeatEnabled) {
      const audio = audioRef.current;
      audio.currentTime = 0;
      audio.play().catch(() => {
        setPlaying(false);
        setToast("Unable to replay this track.");
      });
      return;
    }
    changeTrack(1);
  }

  async function toggleLike(song) {
    const isLiked = liked.includes(song.id);
    setLiked((items) => isLiked ? items.filter((id) => id !== song.id) : [...items, song.id]);
    if (token) {
      await fetch(`${API}/feedback`, {
        method: "POST",
        headers,
        body: JSON.stringify({ song_id: song.id, event_type: isLiked ? "dislike" : "like", played_ms: 0 }),
      });
    }
  }

  async function handleMood(nextMood) {
    setMood(nextMood);
    if (token) {
      const response = await fetch(`${API}/mood/recommend`, {
        method: "POST",
        headers,
        body: JSON.stringify({ mood: nextMood, limit: 10 }),
      });
      if (response.ok) setRecommendations(await response.json());
    } else {
      setAuthOpen(true);
    }
  }

  async function submitAuth(event) {
    event.preventDefault();
    setAuthError("");
    const form = new FormData(event.currentTarget);
    const email = form.get("email");
    const password = form.get("password");
    const display_name = form.get("name") || email.split("@")[0];
    const body = authMode === "login" ? { email, password } : { display_name, email, password };
    const response = await fetch(`${API}/auth/${authMode}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) {
      setAuthError(data.detail || "Unable to continue");
      return;
    }
    localStorage.setItem("museai_token", data.access_token);
    localStorage.setItem("museai_user", JSON.stringify(data.user));
    setUser(data.user);
    setAuthOpen(false);
    setToast(`Welcome, ${data.user.display_name}`);
    window.location.reload();
  }

  function logout() {
    localStorage.removeItem("museai_token");
    localStorage.removeItem("museai_user");
    setUser(null);
  }

  const featured = recommendations[0]?.song || catalog[0];
  const visibleCatalog = catalog.slice(0, 6);
  const selectedGroup = groups.find((group) => group.id === Number(selectedGroupId));

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="brand" onClick={() => setActiveNav("Home")} aria-label="MUSEAI home">
          <span className="brand-mark"><span /></span>
          <span>MUSEAI</span>
        </button>

        <nav className="main-nav" aria-label="Primary">
          {[
            ["Home", Home],
            ["Search", Search],
            ["Mood Studio", Sparkles],
            ["Library", Library],
            ["Groups", Users],
          ].map(([label, Icon]) => (
            <button key={label} className={activeNav === label ? "active" : ""} onClick={() => setActiveNav(label)}>
              <Icon size={20} strokeWidth={1.8} />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-bottom">
          {user ? (
            <button className="profile-chip" onClick={logout} title="Sign out">
              <span className="avatar">{user.display_name.charAt(0).toUpperCase()}</span>
              <span>
                <strong>{user.display_name}</strong>
                <small>Listener</small>
              </span>
            </button>
          ) : (
            <button className="sign-in" onClick={() => setAuthOpen(true)}>Sign in</button>
          )}
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="history-controls">
            <button aria-label="Go back"><ChevronLeft size={18} /></button>
            <button aria-label="Go forward"><ChevronRight size={18} /></button>
          </div>
          <label className="search-box">
            <Search size={17} />
            <input value={query} onChange={(event) => search(event.target.value)} placeholder="Search songs, artists, genres..." />
            {query && <button onClick={() => { setQuery(""); loadCatalog(); }} aria-label="Clear search"><X size={15} /></button>}
          </label>
          <button className="bell" aria-label="Notifications"><Bell size={19} /><span /></button>
        </header>

        {activeNav === "Groups" ? (
          <section className="page groups-page">
            <p className="eyebrow">LISTEN TOGETHER</p>
            <h1>Group recommendations</h1>
            <p className="group-intro">Create a five-person circle and discover a track one listener might love, based on everyone else's listening taste.</p>
            {groupError && <p className="group-error">{groupError}</p>}
            {!user ? (
              <div className="group-panel group-sign-in">
                <h2>Sign in to start a listening circle</h2>
                <p>Your circle will include four demo listeners with distinct music histories.</p>
                <button className="play-primary" onClick={() => setAuthOpen(true)}>Sign in</button>
              </div>
            ) : (
              <>
                <div className="group-toolbar">
                  <div>
                    <h2>Your listening groups</h2>
                    <p>Create a demo group with four sample listeners and your account.</p>
                  </div>
                  <button className="play-primary" disabled={groupBusy} onClick={createDemoGroup}>
                    {groupBusy ? "Working..." : "Create demo group"}
                  </button>
                </div>
                {groupBusy && groups.length === 0 && <p className="group-hint">Loading groups...</p>}
                {!groupBusy && groups.length === 0 && (
                  <div className="group-panel group-empty">
                    <Users size={26} />
                    <h2>No listening groups yet</h2>
                    <p>Create a demo group to explore recommendations between five listeners.</p>
                  </div>
                )}
                {groups.length > 0 && (
                  <div className="group-layout">
                    <div className="group-panel group-list">
                      <h2>Groups</h2>
                      {groups.map((group) => (
                        <button
                          key={group.id}
                          className={`group-option ${String(group.id) === selectedGroupId ? "selected" : ""}`}
                          onClick={() => {
                            setSelectedGroupId(String(group.id));
                            setRecipientId(String(group.members.find((member) => member.id === user.id)?.id || group.members[0]?.id || ""));
                            setGroupRecommendation(null);
                          }}
                        >
                          <strong>{group.name}</strong>
                          <span>{group.members.length} members</span>
                        </button>
                      ))}
                    </div>
                    {selectedGroup && (
                      <div className="group-panel group-detail">
                        <div className="group-heading">
                          <div>
                            <h2>{selectedGroup.name}</h2>
                            <p>{selectedGroup.members.length} listeners sharing their taste</p>
                          </div>
                        </div>
                        <div className="member-grid">
                          {selectedGroup.members.map((member) => (
                            <article className="member-card" key={member.id}>
                              <span className="group-avatar">{member.display_name.charAt(0).toUpperCase()}</span>
                              <div className="member-name">
                                <strong>{member.display_name}{member.id === user.id ? " (you)" : ""}</strong>
                                <small>{member.listening_count} listening signals</small>
                              </div>
                              <p>{member.favorite_songs.map((song) => song.title).join(" · ") || "Taste is still developing"}</p>
                            </article>
                          ))}
                        </div>
                        <div className="group-recommend-controls">
                          <label>
                            Recommend one song for
                            <select value={recipientId} onChange={(event) => {
                              setRecipientId(event.target.value);
                              setGroupRecommendation(null);
                            }}>
                              {selectedGroup.members.map((member) => (
                                <option key={member.id} value={member.id}>{member.display_name}</option>
                              ))}
                            </select>
                          </label>
                          <button className="play-primary" disabled={groupBusy || !recipientId} onClick={recommendForRecipient}>
                            {groupBusy ? "Finding a match..." : "Recommend from group taste"}
                          </button>
                        </div>
                        {groupRecommendation && (
                          <div className="group-recommend-result">
                            <div>
                              <p className="eyebrow">A PICK FOR {groupRecommendation.recipient.display_name.toUpperCase()}</p>
                              <p>Suggested by {groupRecommendation.recommendation.suggested_by.join(", ")}</p>
                            </div>
                            <TrackCard
                              item={groupRecommendation.recommendation}
                              liked={liked.includes(groupRecommendation.recommendation.song.id)}
                              onPlay={() => playSong(groupRecommendation.recommendation.song)}
                              onLike={() => toggleLike(groupRecommendation.recommendation.song)}
                            />
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </>
            )}
          </section>
        ) : activeNav === "Mood Studio" ? (
          <section className="page mood-page">
            <p className="eyebrow">MOOD STUDIO</p>
            <h1>How do you want to feel?</h1>
            <div className="mood-grid">
              {[
                ["energetic", "High energy", "Electric", "linear-gradient(135deg,#ff7a50,#d946ef)"],
                ["relaxed", "Slow down", "Peaceful", "linear-gradient(135deg,#4ea5ff,#8be0cb)"],
                ["focus", "Find your flow", "Deep work", "linear-gradient(135deg,#6277eb,#8ac1ff)"],
                ["romantic", "Lean into feeling", "Warm", "linear-gradient(135deg,#ee79a8,#ffc1a6)"],
              ].map(([id, title, subtitle, background]) => (
                <button key={id} className={`mood-card ${mood === id ? "selected" : ""}`} style={{ background }} onClick={() => handleMood(id)}>
                  <span>{subtitle}</span>
                  <strong>{title}</strong>
                </button>
              ))}
            </div>
          </section>
        ) : activeNav === "Library" ? (
          <section className="page local-library">
            <p className="eyebrow">YOUR LOCAL COLLECTION</p>
            <h1>Local music library</h1>
            <p className="library-intro">
              Upload audio files to this computer's MUSEAI library. Essentia analyzes tempo, RMS energy, and spectral centroid locally; your audio is not sent to an external analysis service.
            </p>
            <div className="library-upload-row">
              <label className={`upload-button ${uploading ? "disabled" : ""}`}>
                <Upload size={17} />
                {uploading ? "Analyzing tracks..." : "Choose music files"}
                <input
                  type="file"
                  accept=".mp3,.wav,.flac,.ogg,.m4a,.aac"
                  multiple
                  disabled={uploading}
                  onChange={uploadLocalMusic}
                />
              </label>
              <span>MP3, WAV, FLAC, OGG, M4A, or AAC · up to 100 MB each</span>
            </div>
            {!token && <p className="library-hint">Sign in is required to add music to this local library.</p>}
            {uploadMessage && <p className="upload-success" role="status">{uploadMessage}</p>}
            {uploadError && <p className="upload-error" role="alert">{uploadError}</p>}
            {catalog.filter((song) => song.rights_status === "local").length ? (
              <div className="track-grid local-track-grid">
                {catalog.filter((song) => song.rights_status === "local").map((song) => (
                  <TrackCard
                    key={song.id}
                    item={{ song, score: 0, explanation: [] }}
                    liked={liked.includes(song.id)}
                    onPlay={() => playSong(song)}
                    onLike={() => toggleLike(song)}
                  />
                ))}
              </div>
            ) : (
              <div className="group-panel local-library-empty">
                <MusicIcon />
                <h2>No local tracks yet</h2>
                <p>Choose audio files above. They will be saved in the backend's local music library folder.</p>
              </div>
            )}
          </section>
        ) : (
          <section className="page">
            <div className="greeting-row">
              <div>
                <p className="eyebrow">MADE FOR YOU</p>
                <h1>{user ? `Good evening, ${user.display_name}` : "Find your next feeling"}</h1>
              </div>
              <button className="weekly" onClick={() => setActiveNav("Taste")}>Weekly mix <ChevronRight size={15} /></button>
            </div>

            {featured && (
              <article className="hero-card">
                <div className="hero-copy">
                  <span className="hero-label"><Sparkles size={14} /> TODAY'S DISCOVERY</span>
                  <h2>{featured.title}</h2>
                  <p>{featured.artist} · {featured.genre}</p>
                  <div className="hero-actions">
                    <button className="play-primary" onClick={() => playSong(featured)}><Play size={18} fill="currentColor" /> Play now</button>
                    <button className="heart-round" onClick={() => toggleLike(featured)} aria-label="Like track">
                      <Heart size={19} fill={liked.includes(featured.id) ? "currentColor" : "none"} />
                    </button>
                  </div>
                </div>
                <div className="hero-art">
                  <img src={featured.cover_url} alt="" />
                  <div className="orb orb-one" />
                  <div className="orb orb-two" />
                </div>
              </article>
            )}

            <div className="section-heading">
              <div>
                <p className="eyebrow">TUNE INTO YOU</p>
                <h2>Recommended for you</h2>
              </div>
              <button onClick={() => loadRecommendations()}>View all <ChevronRight size={16} /></button>
            </div>

            <div className="track-grid">
              {(recommendations.length ? recommendations : visibleCatalog.map((song) => ({ song, score: 0.7, explanation: [] }))).slice(0, 6).map((item) => (
                <TrackCard
                  key={item.song.id}
                  item={item}
                  liked={liked.includes(item.song.id)}
                  onPlay={() => playSong(item.song)}
                  onLike={() => toggleLike(item.song)}
                />
              ))}
            </div>

            {activeNav === "Library" && (
              <div className="library-panel">
                <h2>Your library</h2>
                <p>{liked.length} liked tracks</p>
              </div>
            )}
          </section>
        )}
      </main>

      <audio
        ref={audioRef}
        preload="none"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onTimeUpdate={(event) => {
          const audio = event.currentTarget;
          if (Number.isFinite(audio.duration) && audio.duration > 0) {
            setProgress(audio.currentTime / audio.duration * 100);
            setDurationMs(audio.duration * 1000);
          }
        }}
        onLoadedMetadata={(event) => setDurationMs(event.currentTarget.duration * 1000)}
        onEnded={handleTrackEnded}
        onError={() => {
          setPlaying(false);
          setToast("Unable to load this track. Check your internet connection.");
        }}
        style={{ display: "none" }}
      />

      <footer className="player-bar">
        {current ? (
          <>
            <div className="now-playing">
              <img src={current.cover_url} alt="" />
              <div><strong>{current.title}</strong><span>{current.artist}</span></div>
              <button className={liked.includes(current.id) ? "liked" : ""} onClick={() => toggleLike(current)} aria-label="Like"><Heart size={17} fill={liked.includes(current.id) ? "currentColor" : "none"} /></button>
            </div>
            <div className="player-controls">
              <div className="control-buttons">
                <button aria-label="Previous" onClick={() => changeTrack(-1)}><SkipBack size={18} /></button>
                <button className="play-pause" aria-label={playing ? "Pause" : "Play"} onClick={togglePlayback}>
                  {playing ? <Pause size={18} fill="currentColor" /> : <Play size={18} fill="currentColor" />}
                </button>
                <button aria-label="Next" onClick={() => changeTrack(1)}><SkipForward size={18} /></button>
                <button
                  aria-label={repeatEnabled ? "Disable repeat" : "Enable repeat"}
                  aria-pressed={repeatEnabled}
                  className={repeatEnabled ? "repeat-active" : ""}
                  onClick={() => setRepeatEnabled(!repeatEnabled)}
                ><Repeat2 size={16} /></button>
              </div>
              <div className="progress-row">
                <span>{formatDuration(durationMs * progress / 100)}</span>
                <input aria-label="Playback position" type="range" min="0" max="100" value={progress} onChange={seek} />
                <span>{formatDuration(durationMs)}</span>
              </div>
            </div>
            <div className="volume"><Volume2 size={18} /><input aria-label="Volume" type="range" min="0" max="1" step="0.01" value={volume} onChange={(event) => { const nextVolume = Number(event.target.value); setVolume(nextVolume); if (audioRef.current) audioRef.current.volume = nextVolume; }} /></div>
          </>
        ) : (
          <div className="empty-player"><MusicIcon /><span>Choose a track to start listening</span></div>
        )}
      </footer>

      {authOpen && (
        <div className="modal-backdrop" role="presentation" onMouseDown={() => setAuthOpen(false)}>
          <form className="auth-modal" onSubmit={submitAuth} onMouseDown={(event) => event.stopPropagation()}>
            <button type="button" className="modal-close" onClick={() => setAuthOpen(false)}><X size={18} /></button>
            <span className="brand-mark large"><span /></span>
            <h2>{authMode === "login" ? "Welcome back" : "Create your space"}</h2>
            <p>{authMode === "login" ? "Sign in to continue your listening journey." : "Start discovering music shaped around you."}</p>
            {authMode === "register" && <label>Name<input name="name" required minLength="2" placeholder="Your name" /></label>}
            <label>Email<input name="email" type="email" required placeholder="you@example.com" /></label>
            <label>Password<input name="password" type="password" required minLength="8" placeholder="At least 8 characters" /></label>
            {authError && <div className="form-error">{authError}</div>}
            <button className="auth-submit" type="submit">{authMode === "login" ? "Sign in" : "Create account"}</button>
            <button type="button" className="auth-switch" onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}>
              {authMode === "login" ? "New to MUSEAI? Create an account" : "Already have an account? Sign in"}
            </button>
          </form>
        </div>
      )}
      {toast && <button className="toast" onClick={() => setToast("")}>{toast}</button>}
    </div>
  );
}

function TrackCard({ item, liked, onPlay, onLike }) {
  const { song, score, explanation } = item;
  return (
    <article className="track-card">
      <button className="cover-button" onClick={onPlay} aria-label={`Play ${song.title}`}>
        {song.cover_url
          ? <img src={song.cover_url} alt={`${song.title} cover`} />
          : <span className="track-art-placeholder"><MusicIcon /></span>}
        <span className="cover-play"><Play size={18} fill="currentColor" /></span>
      </button>
      <div className="track-info">
        <div><strong>{song.title}</strong><span>{song.artist}</span></div>
        <button className={liked ? "liked" : ""} onClick={onLike} aria-label="Like track"><Heart size={16} fill={liked ? "currentColor" : "none"} /></button>
      </div>
      {explanation?.[0] && <p className="reason">{explanation[0]}</p>}
      {song.audio_features && (
        <p className="reason">
          {song.audio_features.tempo_bpm} BPM · energy {song.audio_features.rms_energy} · centroid {song.audio_features.spectral_centroid_hz} Hz
        </p>
      )}
    </article>
  );
}

function MusicIcon() {
  return <ListMusic size={22} />;
}

createRoot(document.getElementById("root")).render(<App />);
