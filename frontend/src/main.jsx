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
  BarChart3,
  FlaskConical,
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
  const [intelligence, setIntelligence] = useState(null);
  const [intelligenceError, setIntelligenceError] = useState("");
  const [intelligenceBusy, setIntelligenceBusy] = useState(false);
  const [contentWeight, setContentWeight] = useState(0.6);
  const [collaborativeWeight, setCollaborativeWeight] = useState(0.4);
  const playbackLoggedTime = useRef(0);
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

  async function loadIntelligence() {
    if (!token) return;
    setIntelligenceBusy(true);
    setIntelligenceError("");
    try {
      const params = new URLSearchParams({
        limit: "20",
        content_weight: String(contentWeight),
        collaborative_weight: String(collaborativeWeight),
      });
      const responses = await Promise.all([
        fetch(`${API}/analytics/listening`, { headers }),
        fetch(`${API}/analytics/profile`, { headers }),
        fetch(`${API}/analytics/collaborative`, { headers }),
        fetch(`${API}/analytics/evaluation`, { headers }),
        fetch(`${API}/recommendations?${params}`, { headers }),
        fetch(`${API}/recommendations/individual?limit=10`, { headers }),
        fetch(`${API}/recommendations/collaborative?limit=10`, { headers }),
        fetch(`${API}/recommendations/item-based?limit=10`, { headers }),
      ]);
      const bodies = await Promise.all(responses.map((response) => response.json()));
      const failed = responses.findIndex((response) => !response.ok);
      if (failed >= 0) throw new Error(bodies[failed].detail || "Unable to load recommendation analytics");
      setIntelligence({
        listening: bodies[0],
        profile: bodies[1],
        collaborative: bodies[2],
        evaluation: bodies[3],
        recommendations: bodies[4],
        individual: bodies[5],
        collaborativeRecommendations: bodies[6],
        itemBased: bodies[7],
      });
    } catch (error) {
      setIntelligenceError(error.message || "Unable to load recommendation analytics");
    } finally {
      setIntelligenceBusy(false);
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

  useEffect(() => {
    if (activeNav === "Recommendation Intelligence" && token) loadIntelligence();
  }, [activeNav, token, contentWeight, collaborativeWeight]);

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
    playbackLoggedTime.current = 0;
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

  async function recordPlayback(eventType, explicitPlayedMs) {
    if (!token || !current) return;
    const position = audioRef.current?.currentTime || 0;
    const playedMs = explicitPlayedMs ?? Math.max(0, Math.round((position - playbackLoggedTime.current) * 1000));
    playbackLoggedTime.current = position;
    try {
      const response = await fetch(`${API}/playback/events`, {
        method: "POST",
        headers,
        body: JSON.stringify({ song_id: current.id, event_type: eventType, played_ms: playedMs }),
      });
      if (!response.ok) setToast("Listening activity could not be saved.");
    } catch {
      setToast("Listening activity could not be saved.");
    }
  }

  function changeTrack(direction) {
    if (current && progress < 80) recordPlayback("skip");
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
    recordPlayback("completed");
    if (repeatEnabled) {
      playbackLoggedTime.current = 0;
      recordPlayback("replay", 0);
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
            ["Recommendation Intelligence", BarChart3],
            ["Experiment Lab", FlaskConical],
          ].map(([label, Icon]) => (
            <button key={label} className={activeNav === label ? "active" : ""} onClick={() => setActiveNav(label)} title={label}>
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

        {activeNav === "Experiment Lab" ? (
          <ExperimentLab user={user} catalog={catalog} headers={headers} token={token} />
        ) : activeNav === "Recommendation Intelligence" ? (
          <RecommendationDashboard
            user={user}
            data={intelligence}
            error={intelligenceError}
            loading={intelligenceBusy}
            contentWeight={contentWeight}
            collaborativeWeight={collaborativeWeight}
            onContentWeight={(value) => {
              const next = Number(value);
              setContentWeight(next);
              if (next === 0 && collaborativeWeight === 0) setCollaborativeWeight(1);
            }}
            onCollaborativeWeight={(value) => {
              const next = Number(value);
              setCollaborativeWeight(next);
              if (next === 0 && contentWeight === 0) setContentWeight(1);
            }}
            onRefresh={loadIntelligence}
          />
        ) : activeNav === "Groups" ? (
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
        onPlay={() => { setPlaying(true); recordPlayback("play"); }}
        onPause={() => { setPlaying(false); recordPlayback("pause"); }}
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

function ExperimentLab({ user, catalog, headers, token }) {
  const [users, setUsers] = useState([]);
  const [targetId, setTargetId] = useState("");
  const [songId, setSongId] = useState("");
  const [eventType, setEventType] = useState("like");
  const [contentWeight, setContentWeight] = useState(0.6);
  const [collaborativeWeight, setCollaborativeWeight] = useState(0.4);
  const [result, setResult] = useState(null);
  const [beforeResult, setBeforeResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const genres = [...new Set(catalog.map((song) => song.genre).filter(Boolean))];
  const languages = [...new Set(catalog.map((song) => song.language).filter(Boolean))];
  const artists = [...new Set(catalog.map((song) => song.artist).filter(Boolean))];

  useEffect(() => {
    if (catalog.length < 3 || users.length) return;
    const seeded = [
      { id: "synthetic-1", display_name: "Synthetic Listener 1", favorite_genres: genres.slice(0, 1), favorite_artists: artists.slice(0, 1), preferred_languages: languages.slice(0, 1), interactions: [
        { song_id: catalog[0].id, event_type: "like", played_ms: 0 },
        { song_id: catalog[1].id, event_type: "completed", played_ms: catalog[1].duration_ms },
      ] },
      { id: "synthetic-2", display_name: "Synthetic Listener 2", favorite_genres: genres.slice(1, 2), favorite_artists: artists.slice(1, 2), preferred_languages: languages.slice(1, 2), interactions: [
        { song_id: catalog[1].id, event_type: "like", played_ms: 0 },
        { song_id: catalog[2].id, event_type: "replay", played_ms: catalog[2].duration_ms },
      ] },
      { id: "synthetic-3", display_name: "Synthetic Listener 3", favorite_genres: genres.slice(2, 3), favorite_artists: artists.slice(2, 3), preferred_languages: languages.slice(2, 3), interactions: [
        { song_id: catalog[2].id, event_type: "like", played_ms: 0 },
        { song_id: catalog[3 % catalog.length].id, event_type: "skip", played_ms: 30000 },
      ] },
    ];
    setUsers(seeded);
    setTargetId(seeded[0].id);
    setSongId(String(catalog[0].id));
  }, [catalog, users.length]);

  async function simulate(nextUsers = users, nextTarget = targetId) {
    if (!token || !nextUsers.length || !nextTarget) return;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API}/experiments/simulate`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          users: nextUsers,
          target_user_id: nextTarget,
          content_weight: contentWeight,
          collaborative_weight: collaborativeWeight,
        }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || "Unable to run the synthetic experiment");
      setResult(body);
    } catch (requestError) {
      setError(requestError.message || "Unable to run the synthetic experiment");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (token && users.length >= 2 && !result && targetId) simulate(users, targetId);
  }, [users.length, token, targetId]);

  async function addInteraction() {
    if (!songId || !targetId) return;
    setBeforeResult(result);
    const selectedSong = catalog.find((song) => song.id === Number(songId));
    const nextUsers = users.map((item) => item.id === targetId
      ? {
          ...item,
          interactions: [
            ...item.interactions,
            {
              song_id: Number(songId),
              event_type: eventType,
              played_ms: eventType === "completed" || eventType === "replay" ? selectedSong?.duration_ms || 0 : 30000,
            },
          ],
        }
      : item);
    setUsers(nextUsers);
    await simulate(nextUsers);
  }

  function addSyntheticUser() {
    const index = users.length + 1;
    const newUser = {
      id: `synthetic-${index}`,
      display_name: `Synthetic Listener ${index}`,
      favorite_genres: genres[index % Math.max(genres.length, 1)] ? [genres[index % genres.length]] : [],
      favorite_artists: artists[index % Math.max(artists.length, 1)] ? [artists[index % artists.length]] : [],
      preferred_languages: languages[index % Math.max(languages.length, 1)] ? [languages[index % languages.length]] : [],
      interactions: [],
    };
    const nextUsers = [...users, newUser];
    setUsers(nextUsers);
    setTargetId(newUser.id);
  }

  function updatePreference(userId, key, value) {
    setUsers((items) => items.map((item) => item.id === userId
      ? { ...item, [key]: value ? [value] : [] }
      : item));
  }

  if (!user) {
    return <section className="page analytics-page"><p className="eyebrow">ACADEMIC DEMONSTRATION</p><h1>Recommendation Experiment Lab</h1><div className="analytics-panel"><h2>Sign in to run isolated experiments</h2><p>Synthetic data is kept separate from real listening records.</p></div></section>;
  }

  return (
    <section className="page analytics-page experiment-page">
      <div className="analytics-title-row">
        <div><p className="eyebrow">ACADEMIC DEMONSTRATION · ISOLATED DATA</p><h1>Recommendation Experiment Lab</h1><p className="analytics-subtitle">Create fictional listeners, change their signals, and compare the actual ranking code without writing synthetic events to your account.</p></div>
        <span className="synthetic-badge">SYNTHETIC ONLY</span>
      </div>
      {error && <p className="analytics-error" role="alert">{error}</p>}
      <section className="analytics-panel experiment-users">
        <div className="analytics-panel-heading"><div><p className="eyebrow">TEST USER PROFILES</p><h2>Preferences and interactions</h2></div><button className="analytics-refresh" onClick={addSyntheticUser} disabled={users.length >= 10}>Add synthetic user</button></div>
        <div className="experiment-user-grid">{users.map((item) => (
          <article className="experiment-user" key={item.id}>
            <div><b>{item.display_name}</b><small>{item.interactions.length} simulated events</small></div>
            <label>Genre<select value={item.favorite_genres[0] || ""} onChange={(event) => updatePreference(item.id, "favorite_genres", event.target.value)}>
              <option value="">No preference</option>{genres.map((genre) => <option key={genre}>{genre}</option>)}
            </select></label>
            <label>Artist<select value={item.favorite_artists[0] || ""} onChange={(event) => updatePreference(item.id, "favorite_artists", event.target.value)}>
              <option value="">No preference</option>{artists.map((artist) => <option key={artist}>{artist}</option>)}
            </select></label>
            <label>Language<select value={item.preferred_languages[0] || ""} onChange={(event) => updatePreference(item.id, "preferred_languages", event.target.value)}>
              <option value="">No preference</option>{languages.map((language) => <option key={language}>{language}</option>)}
            </select></label>
          </article>
        ))}</div>
      </section>

      <section className="analytics-panel">
        <div className="analytics-panel-heading"><div><p className="eyebrow">INTERACTION SIMULATOR</p><h2>Apply an event to the target listener</h2></div></div>
        <div className="experiment-controls">
          <label>Target user<select value={targetId} onChange={(event) => { setBeforeResult(result); setTargetId(event.target.value); }}>
            {users.map((item) => <option key={item.id} value={item.id}>{item.display_name}</option>)}
          </select></label>
          <label>Song<select value={songId} onChange={(event) => setSongId(event.target.value)}>
            {catalog.map((song) => <option key={song.id} value={song.id}>{song.title} · {song.artist}</option>)}
          </select></label>
          <label>Simulated event<select value={eventType} onChange={(event) => setEventType(event.target.value)}>
            {["like", "dislike", "skip", "replay", "completed", "play", "save"].map((kind) => <option key={kind}>{kind}</option>)}
          </select></label>
          <button className="play-primary" disabled={busy || !songId} onClick={addInteraction}>{busy ? "Recalculating..." : "Add event & recalculate"}</button>
        </div>
        <div className="analytics-model-controls experiment-weights">
          <label>Content weight · {(contentWeight * 100).toFixed(0)}%<input type="range" min="0" max="1" step="0.05" value={contentWeight} onChange={(event) => setContentWeight(Number(event.target.value))} /></label>
          <label>Collaborative weight · {(collaborativeWeight * 100).toFixed(0)}%<input type="range" min="0" max="1" step="0.05" value={collaborativeWeight} onChange={(event) => setCollaborativeWeight(Number(event.target.value))} /></label>
        </div>
        <button className="analytics-refresh" disabled={busy || users.length < 2} onClick={() => simulate()}>{busy ? "Calculating..." : "Run current experiment"}</button>
      </section>

      {beforeResult && result && (
        <div className="experiment-diff">
          <span>Before: {beforeResult.recommendations.hybrid[0]?.song.title || "No candidate"}</span>
          <strong>→</strong>
          <span>After: {result.recommendations.hybrid[0]?.song.title || "No candidate"}</span>
          <small>Hybrid top recommendation after the latest simulated event</small>
        </div>
      )}
      {result && (
        <>
          <div className="synthetic-warning">{result.classification}</div>
          <div className="analytics-grid-two">
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">SIMILARITY CALCULATION</p><h2>Similar synthetic listeners</h2></div></div>
              {result.similar_users.length ? result.similar_users.map((item) => <div className="analytics-bar-row" key={item.user}>
                <span>{item.user} · {item.common_songs} common songs</span><div className="analytics-bar-track"><i style={{ width: `${item.similarity * 100}%` }} /></div><b>{item.similarity.toFixed(3)}</b>
              </div>) : <p className="analytics-muted">Add shared positive interactions to produce user similarity.</p>}
              <p className="calculation-code">cosine(user A, user B) = dot(A, B) / (||A|| × ||B||)</p>
            </section>
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">MODEL OUTPUTS</p><h2>Recommendations by method</h2></div></div>
              <div className="model-preview experiment-output">{Object.entries(result.recommendations).map(([method, items]) => (
                <div key={method}><b>{method.replaceAll("_", " ")}</b>{items.slice(0, 4).map((item, index) => <small key={item.song.id}>
                  {index + 1}. {item.song.title} · final {item.score.toFixed(3)} · content {item.score_breakdown.weighted_individual.toFixed(3)} · CF {item.score_breakdown.weighted_collaborative.toFixed(3)}
                </small>)}</div>
              ))}</div>
            </section>
          </div>
          <section className="analytics-panel">
            <div className="analytics-panel-heading"><div><p className="eyebrow">SYNTHETIC USER-SONG MATRIX</p><h2>Interaction weights</h2></div></div>
            <div className="analytics-table-wrap"><table className="analytics-table experiment-matrix">
              <thead><tr><th>User</th>{result.interaction_matrix[0]?.interactions.map((item) => <th key={item.song_id}>{item.title}</th>)}</tr></thead>
              <tbody>{result.interaction_matrix.map((row) => <tr key={row.user}><td><b>{row.user}</b></td>{row.interactions.map((item) => <td key={item.song_id} className={item.affinity < 0 ? "matrix-negative" : ""}>{item.affinity.toFixed(2)}</td>)}</tr>)}</tbody>
            </table></div>
            <p className="calculation-code">Affinity = Σ(event weight × exp(-age_days / 90)); capped to [-3, 3] per user/song. Duplicate event types are capped at three.</p>
          </section>
          <section className="analytics-panel">
            <div className="analytics-panel-heading"><div><p className="eyebrow">MATH BEHIND THE RANKING</p><h2>Experiment configuration</h2></div></div>
            <div className="calculation-code">
              <p>{result.calculation.hybrid}</p>
              <p>Interaction weights: {Object.entries(result.calculation.event_weights).map(([name, weight]) => `${name} ${weight}`).join(" · ")}</p>
              <p>Similarity: {result.calculation.similarity}</p>
              <p>Decay: {result.calculation.time_decay} · {result.calculation.repetition_cap}</p>
            </div>
          </section>
        </>
      )}
    </section>
  );
}

function RecommendationDashboard({
  user,
  data,
  error,
  loading,
  contentWeight,
  collaborativeWeight,
  onContentWeight,
  onCollaborativeWeight,
  onRefresh,
}) {
  const [selectedSongId, setSelectedSongId] = useState("");
  if (!user) {
    return (
      <section className="page analytics-page">
        <p className="eyebrow">MUSEAI RESEARCH</p>
        <h1>Recommendation Intelligence</h1>
        <div className="analytics-panel">
          <h2>Sign in to view your analytics</h2>
          <p>Listening history and preference profiles are private to your account.</p>
        </div>
      </section>
    );
  }
  const listening = data?.listening;
  const evaluation = data?.evaluation;
  const recommendations = data?.recommendations || [];
  const collaborative = data?.collaborative;
  const selected = recommendations.find((item) => String(item.song.id) === selectedSongId)
    || recommendations[0];
  const selectedInfluence = collaborative?.influence.find((item) => item.song.id === selected?.song.id);
  const tasteKeys = ["tempo", "energy", "valence", "acousticness", "danceability", "spectral_centroid"];
  const tasteLabels = ["Tempo", "Energy", "Valence", "Acoustic", "Dance", "Centroid"];
  const preference = data?.profile?.audio_features || {};
  const songProfile = selected?.song.normalized_audio_profile || {};
  const radarPoints = (values) => tasteKeys.map((key, index) => {
    const angle = (Math.PI * 2 * index / tasteKeys.length) - Math.PI / 2;
    const value = Math.max(0, Math.min(1, Number(values[key] || 0)));
    return `${100 + Math.cos(angle) * value * 72},${100 + Math.sin(angle) * value * 72}`;
  }).join(" ");
  const TrendChart = ({ items, periodKey }) => {
    if (!items.length) return <p className="analytics-muted">No event history yet.</p>;
    const maxCount = Math.max(1, ...items.map((item) => item.count));
    const points = items.map((item, index) => {
      const x = items.length === 1 ? 10 : 10 + index * 280 / (items.length - 1);
      const y = 90 - item.count / maxCount * 75;
      return `${x},${y}`;
    }).join(" ");
    return <div className="trend-chart">
      <svg viewBox="0 0 300 100" role="img" aria-label={`${periodKey} listening events`}>
        <polyline points={points} />
        {items.map((item, index) => {
          const x = items.length === 1 ? 10 : 10 + index * 280 / (items.length - 1);
          const y = 90 - item.count / maxCount * 75;
          return <circle key={item[periodKey]} cx={x} cy={y} r="3" />;
        })}
      </svg>
      <div><small>{items[0][periodKey]}</small><small>{items[items.length - 1][periodKey]}</small></div>
    </div>;
  };
  const maxActivity = Math.max(1, ...(listening?.activity_by_hour || []).map((item) => item.count));
  const eventColors = { play: "#ae83ed", pause: "#8068bd", like: "#ec84b9", dislike: "#d96d6d", skip: "#edaa69", replay: "#62b8a5", completed: "#7ea5e8", save: "#c5a45d", playlist_add: "#78b8cf" };
  const eventTypeDistribution = listening?.event_type_distribution || [];
  const eventTotal = eventTypeDistribution.reduce((sum, item) => sum + item.count, 0);
  let eventOffset = 0;
  const eventGradient = eventTypeDistribution.map((item) => {
    const start = eventOffset;
    eventOffset += item.count / Math.max(eventTotal, 1) * 100;
    return `${eventColors[item.name] || "#85818d"} ${start}% ${eventOffset}%`;
  }).join(", ");
  const formatMinutes = (ms) => `${Math.round((ms || 0) / 60000)} min`;
  const modelNames = ["Popularity baseline", "Content-based", "User-based CF", "Item-based CF", "Hybrid"];

  return (
    <section className="page analytics-page">
      <div className="analytics-title-row">
        <div>
          <p className="eyebrow">MUSEAI RESEARCH · PRIVATE LISTENER VIEW</p>
          <h1>Recommendation Intelligence</h1>
          <p className="analytics-subtitle">A transparent view of your listening signals and the live recommendation models.</p>
        </div>
        <button className="analytics-refresh" onClick={onRefresh} disabled={loading}>{loading ? "Updating..." : "Refresh analysis"}</button>
      </div>
      {error && <p className="analytics-error" role="alert">{error}</p>}
      {loading && !data && <p className="analytics-muted">Loading actual account and catalog data...</p>}
      {!data && !loading && !error && <p className="analytics-muted">No analytics data is available yet.</p>}
      {data && (
        <>
          <div className="analytics-stat-grid">
            {[
              ["Songs played", listening.total_songs_played],
              ["Listening time", formatMinutes(listening.total_listening_ms)],
              ["Unique tracks", listening.unique_songs_listened],
              ["Like / dislike", `${listening.likes} / ${listening.dislikes}`],
              ["Replays", listening.replays],
              ["Skip rate", `${Math.round(listening.skip_rate * 100)}%`],
              ["Completion", listening.average_completion == null ? "—" : `${Math.round(listening.average_completion * 100)}%`],
              ["Recorded events", listening.event_count],
            ].map(([label, value]) => (
              <article className="analytics-stat" key={label}><span>{label}</span><strong>{value}</strong></article>
            ))}
          </div>

          <div className="analytics-grid-two">
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">TASTE SNAPSHOT</p><h2>Top genres</h2></div></div>
              {(listening.top_genres.length > 0) ? listening.top_genres.map((item) => (
                <div className="analytics-bar-row" key={item.name}>
                  <span>{item.name}</span><div className="analytics-bar-track"><i style={{ width: `${item.count / Math.max(1, listening.top_genres[0].count) * 100}%` }} /></div><b>{item.count}</b>
                </div>
              )) : <p className="analytics-muted">Listening data will build this profile.</p>}
              <h3>Preferred languages</h3>
              <div className="analytics-chip-row">{listening.preferred_languages.map((item) => <span key={item.name}>{item.name} · {item.count}</span>)}</div>
              <h3>Most-played artists</h3>
              <div className="analytics-chip-row">{listening.top_artists.map((item) => <span key={item.name}>{item.name} · {item.count}</span>)}</div>
              <h3>Interaction mix</h3>
              {eventTotal > 0 ? <div className="analytics-donut-layout">
                <div className="analytics-donut" style={{ background: `conic-gradient(${eventGradient})` }} role="img" aria-label="Listening event type distribution" />
                <div>{eventTypeDistribution.map((item) => <span key={item.name}><i style={{ backgroundColor: eventColors[item.name] || "#85818d" }} />{item.name} · {item.count}</span>)}</div>
              </div> : <p className="analytics-muted">No events recorded.</p>}
            </section>
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">WHEN YOU LISTEN</p><h2>Activity by hour</h2></div></div>
              <div className="hour-chart" role="img" aria-label="Listening events by hour">
                {listening.activity_by_hour.map((item) => (
                  <div className="hour-bar" key={item.hour} title={`${item.hour}:00 · ${item.count} events`}>
                    <i style={{ height: `${Math.max(3, item.count / maxActivity * 100)}%` }} />
                    {item.hour % 4 === 0 && <span>{item.hour}</span>}
                  </div>
                ))}
              </div>
              <div className="analytics-day-row">{listening.activity_by_day.map((item) => (
                <span key={item.day}><b>{item.count}</b>{item.day}</span>
              ))}</div>
            </section>
          </div>
          <div className="analytics-grid-two">
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">RECENT ACTIVITY</p><h2>Weekly listening trend</h2></div></div>
              <TrendChart items={listening.weekly_trend} periodKey="week" />
            </section>
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">LONG-TERM ACTIVITY</p><h2>Monthly listening trend</h2></div></div>
              <TrendChart items={listening.monthly_trend} periodKey="month" />
            </section>
          </div>

          <section className="analytics-panel analytics-model-controls">
            <div className="analytics-panel-heading">
              <div><p className="eyebrow">LIVE RANKING EXPERIMENT</p><h2>Hybrid score weights</h2></div>
              <span className="model-version">{evaluation.model_version}</span>
            </div>
            <label>Content-based · {(contentWeight * 100).toFixed(0)}%
              <input aria-label="Content recommendation weight" type="range" min="0" max="1" step="0.05" value={contentWeight} onChange={(event) => onContentWeight(event.target.value)} />
            </label>
            <label>Collaborative · {(collaborativeWeight * 100).toFixed(0)}%
              <input aria-label="Collaborative recommendation weight" type="range" min="0" max="1" step="0.05" value={collaborativeWeight} onChange={(event) => onCollaborativeWeight(event.target.value)} />
            </label>
            <p className="analytics-muted">Rankings recalculate from persisted listening events. The backend normalizes the two weights to sum to 1.</p>
          </section>

          <section className="analytics-panel">
            <div className="analytics-panel-heading"><div><p className="eyebrow">INDIVIDUAL RECOMMENDATION ANALYSIS</p><h2>Ranked tracks and explanations</h2></div></div>
            <div className="analytics-table-wrap">
              <table className="analytics-table">
                <thead><tr><th>Track</th><th>Genre</th><th>Content</th><th>Audio</th><th>Preference</th><th>Final</th><th>Why this track</th></tr></thead>
                <tbody>{recommendations.map((item) => (
                  <tr key={item.song.id} onClick={() => setSelectedSongId(String(item.song.id))} className={selected?.song.id === item.song.id ? "selected-row" : ""}>
                    <td><b>{item.song.title}</b><small>{item.song.artist}</small></td>
                    <td>{item.song.genre}</td><td>{Math.round(item.content_similarity * 100)}%</td>
                    <td>{Math.round(item.audio_similarity * 100)}%</td>
                    <td>{Math.round((item.genre_similarity + item.artist_preference_match + item.language_compatibility) / 3 * 100)}%</td>
                    <td><b>{item.score.toFixed(3)}</b></td><td>{item.explanation.join(" · ")}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            {selected && (
              <div className="analytics-selected">
                <div>
                  <p className="eyebrow">SELECTED SONG · #{selected.ranking_position}</p>
                  <h3>{selected.song.title}</h3><p>{selected.song.artist} · {selected.song.genre} · {selected.song.language}</p>
                  <div className="score-breakdown">{Object.entries(selected.score_breakdown).map(([label, value]) => (
                    <div key={label}><span>{label.replaceAll("_", " ")}</span><b>{Number(value).toFixed(3)}</b><i><em style={{ width: `${Math.min(100, Math.abs(Number(value)) * 100)}%` }} /></i></div>
                  ))}</div>
                </div>
                <div className="radar-wrap">
                  {Object.keys(preference).length > 0 && Object.keys(songProfile).length > 0 ? (
                    <>
                      <svg viewBox="0 0 200 200" role="img" aria-label="Taste profile compared with selected track">
                        {[0.25, 0.5, 0.75, 1].map((scale) => <polygon key={scale} points={tasteKeys.map((_, index) => {
                          const angle = (Math.PI * 2 * index / tasteKeys.length) - Math.PI / 2;
                          return `${100 + Math.cos(angle) * scale * 72},${100 + Math.sin(angle) * scale * 72}`;
                        }).join(" ")} />)}
                        <polygon className="radar-song" points={radarPoints(songProfile)} />
                        <polygon className="radar-taste" points={radarPoints(preference)} />
                      </svg>
                      <div className="radar-legend"><span>● Your taste</span><span>● Selected song</span></div>
                      <div className="radar-labels">{tasteLabels.map((label) => <small key={label}>{label}</small>)}</div>
                    </>
                  ) : <p className="analytics-muted">Audio-profile comparison appears when the catalog and your listening history contain measured features.</p>}
                </div>
              </div>
            )}
          </section>

          <div className="analytics-grid-two">
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">COLLABORATIVE FILTERING</p><h2>Similar listeners</h2></div><span className="privacy-tag">Anonymized</span></div>
              {collaborative.similar_users.length ? collaborative.similar_users.map((peer) => (
                <article className="peer-row" key={peer.label}>
                  <div><b>{peer.label}</b><small>{peer.common_songs} common tracks · {peer.recommendation_candidates} candidates</small></div>
                  <strong>{Math.round(peer.similarity * 100)}%</strong>
                  <p>{[...peer.shared_genres, ...peer.shared_artists].slice(0, 4).join(" · ") || "Shared listening pattern"}</p>
                </article>
              )) : <p className="analytics-muted">More listeners and interactions are needed to identify similar users.</p>}
              <h3>Your interaction matrix</h3>
              <div className="interaction-list">{collaborative.own_interaction_matrix.slice(0, 8).map((item) => (
                <div key={item.song_id}><span>{item.title}</span><i className={item.affinity < 0 ? "negative" : ""} style={{ width: `${Math.max(4, Math.abs(item.affinity) / 3 * 100)}%` }} /><b>{item.affinity.toFixed(2)}</b></div>
              ))}</div>
              <p className="analytics-muted">{collaborative.privacy}</p>
            </section>
            <section className="analytics-panel">
              <div className="analytics-panel-heading"><div><p className="eyebrow">USER SIMILARITY</p><h2>Cosine similarity heatmap</h2></div></div>
              {collaborative.similarity_heatmap.length > 1 ? (
                <div className="heatmap-wrap"><table className="heatmap-table"><tbody>{collaborative.similarity_heatmap.map((row) => (
                  <tr key={row.label}><th>{row.label}</th>{row.values.map((value, index) => (
                    <td key={`${row.label}-${index}`} style={{ backgroundColor: `rgba(160, 115, 245, ${Math.max(0.08, value)})` }} title={`${Math.round(value * 100)}%`}>{value.toFixed(2)}</td>
                  ))}</tr>
                ))}</tbody></table></div>
              ) : <p className="analytics-muted">A similarity matrix is shown when peer interaction data exists.</p>}
              <h3>Actual recommendation methods</h3>
              <div className="model-preview">
                {[["Individual", data.individual], ["User-based", data.collaborativeRecommendations], ["Item-based", data.itemBased]].map(([label, items]) => (
                  <div key={label}><b>{label}</b>{items.slice(0, 3).map((item, index) => <small key={item.song.id}>{index + 1}. {item.song.title} · {item.score.toFixed(3)}</small>)}</div>
                ))}
              </div>
            </section>
          </div>

          <section className="analytics-panel">
            <div className="analytics-panel-heading"><div><p className="eyebrow">RECOMMENDATION INFLUENCE</p><h2>How a candidate was ranked</h2></div></div>
            {selected && (() => {
              const path = selectedInfluence;
              const neighbors = path?.neighbors || [];
              return <div className="influence-card">
                <p>{(path?.path || ["You", "Shared preferences", "Similar listeners", selected.song.title]).join("  →  ")}</p>
                <strong>Final score: {selected.score.toFixed(3)}</strong>
                <svg className="influence-network" viewBox="0 0 360 170" role="img" aria-label="Recommendation influence network">
                  {neighbors.map((neighbor, index) => {
                    const y = 35 + index * 100 / Math.max(neighbors.length, 1);
                    return <g key={neighbor.neighbor}>
                      <line x1="52" y1="85" x2="165" y2={y} strokeWidth={Math.max(1, neighbor.similarity * 5)} />
                      <line x1="195" y1={y} x2="306" y2="85" strokeWidth={Math.max(1, neighbor.collaborative_contribution * 10)} />
                      <circle cx="180" cy={y} r="18" /><text x="180" y={y + 3}>{neighbor.neighbor.replace("Listener ", "L")}</text>
                    </g>;
                  })}
                  <circle cx="40" cy="85" r="22" /><text x="40" y="89">You</text>
                  <circle cx="320" cy="85" r="25" /><text x="320" y="89">Song</text>
                </svg>
                {neighbors.length ? neighbors.map((neighbor) => (
                  <div className="analytics-bar-row" key={neighbor.neighbor}><span>{neighbor.neighbor}</span><div className="analytics-bar-track"><i style={{ width: `${neighbor.collaborative_contribution * 100}%` }} /></div><b>{neighbor.collaborative_contribution.toFixed(3)}</b></div>
                )) : <p className="analytics-muted">No positive eligible-neighbor contribution for this candidate.</p>}
              </div>;
            })()}
          </section>

          <section className="analytics-panel">
            <div className="analytics-panel-heading"><div><p className="eyebrow">MODEL PERFORMANCE & RESEARCH</p><h2>Offline evaluation</h2></div><span className="model-version">{evaluation.model_version}</span></div>
            <div className="dataset-stats">
              <span>{evaluation.dataset.users} users</span><span>{evaluation.dataset.active_users} active</span>
              <span>{evaluation.dataset.songs} songs</span><span>{evaluation.dataset.interaction_events} events</span>
              <span>{(evaluation.dataset.matrix_sparsity * 100).toFixed(2)}% matrix sparsity</span>
              {evaluation.dataset.synthetic_users > 0 && <span>Separate demo data: {evaluation.dataset.synthetic_users} users / {evaluation.dataset.synthetic_events} events</span>}
            </div>
            <div className="analytics-table-wrap"><table className="analytics-table">
              <thead><tr><th>Model</th><th>Precision@5</th><th>Precision@10</th><th>Recall@5</th><th>Recall@10</th><th>NDCG@10</th><th>MAP@10</th><th>Coverage</th><th>Diversity</th><th>Novelty</th><th>Latency (ms)</th><th>Evaluation</th></tr></thead>
              <tbody>{modelNames.map((name) => {
                const result = evaluation.models?.find((model) => model.name === name);
                const formatMetric = (value) => Number.isFinite(value) ? value.toFixed(3) : "—";
                return <tr key={name}>
                  <td>{name}</td>
                  <td>{formatMetric(result?.precision_at_5)}</td>
                  <td>{formatMetric(result?.precision_at_10)}</td>
                  <td>{formatMetric(result?.recall_at_5)}</td>
                  <td>{formatMetric(result?.recall_at_10)}</td>
                  <td>{formatMetric(result?.ndcg_at_10)}</td>
                  <td>{formatMetric(result?.map_at_10)}</td>
                  <td>{formatMetric(result?.catalog_coverage)}</td>
                  <td>{formatMetric(result?.recommendation_diversity)}</td>
                  <td>{formatMetric(result?.novelty)}</td>
                  <td>{formatMetric(result?.recommendation_latency_ms)}</td>
                  <td>{evaluation.status === "evaluated" ? "Evaluated" : "Insufficient data"}</td>
                </tr>;
              })}</tbody>
            </table></div>
            {evaluation.status === "evaluated" && (
              <div className="evaluation-comparison">
                <h3>Comparative ranking quality · actual held-out results</h3>
                {evaluation.models.map((model) => (
                  <div className="analytics-bar-row" key={model.name}>
                    <span>{model.name}</span>
                    <div className="analytics-bar-track">
                      <i style={{ width: `${Math.min(100, model.ndcg_at_10 * 100)}%` }} />
                    </div>
                    <b>{model.ndcg_at_10.toFixed(3)}</b>
                  </div>
                ))}
                <p className="analytics-muted">Bars show NDCG@10; coverage, diversity, novelty, latency and the other ranking metrics are reported in the table.</p>
              </div>
            )}
            <p className="evaluation-note">{evaluation.message} A chronological train/validation/test evaluation will only be reported when enough real held-out interactions are available.</p>
          </section>
        </>
      )}
    </section>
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
