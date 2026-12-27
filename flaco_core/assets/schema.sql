
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS artists(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, sort TEXT);
CREATE TABLE IF NOT EXISTS albums(id INTEGER PRIMARY KEY, artist_id INTEGER NOT NULL, name TEXT NOT NULL,
  year TEXT, kind TEXT DEFAULT 'album', cover TEXT, added REAL, path TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS tracks(id INTEGER PRIMARY KEY, album_id INTEGER NOT NULL, rel TEXT UNIQUE NOT NULL,
  title TEXT, no INTEGER DEFAULT 0, disc INTEGER DEFAULT 1, dur REAL, codec TEXT, sr INTEGER, bits INTEGER,
  ch INTEGER, kbps INTEGER, size INTEGER, mtime REAL, lyr INTEGER DEFAULT 0, ord INTEGER DEFAULT 0, seen REAL);
CREATE INDEX IF NOT EXISTS ix_tr_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS ix_al_artist ON albums(artist_id);
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, name TEXT, created REAL, settings TEXT DEFAULT '{}',
  share_now INTEGER DEFAULT 1, now_track INTEGER, now_ts REAL, now_playing INTEGER DEFAULT 0, jam TEXT, pw TEXT,
  code TEXT, allow_req INTEGER DEFAULT 1);
CREATE UNIQUE INDEX IF NOT EXISTS ix_users_code ON users(code);
CREATE TABLE IF NOT EXISTS sessions(tok TEXT PRIMARY KEY, user_id TEXT NOT NULL, created REAL, seen REAL, cf TEXT);
CREATE TABLE IF NOT EXISTS rl(k TEXT NOT NULL, ts REAL NOT NULL, w REAL DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_rl ON rl(k, ts);
CREATE TABLE IF NOT EXISTS likes(user_id TEXT NOT NULL, rel TEXT NOT NULL, ts REAL, PRIMARY KEY(user_id, rel));
CREATE TABLE IF NOT EXISTS plays(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, rel TEXT NOT NULL, ts REAL);
CREATE INDEX IF NOT EXISTS ix_plays_u ON plays(user_id, ts);
CREATE TABLE IF NOT EXISTS playlists(id INTEGER PRIMARY KEY, user_id TEXT, name TEXT, shared INTEGER DEFAULT 0, created REAL, updated REAL);
CREATE TABLE IF NOT EXISTS playlist_tracks(id INTEGER PRIMARY KEY, playlist_id INTEGER, rel TEXT NOT NULL, pos INTEGER);
CREATE INDEX IF NOT EXISTS ix_pt_pl ON playlist_tracks(playlist_id, pos);
CREATE TABLE IF NOT EXISTS friends(a TEXT, b TEXT, status TEXT, ts REAL, PRIMARY KEY(a, b));
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS donations(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, user_name TEXT, track_id INTEGER, track_rel TEXT NOT NULL,
  title TEXT, artist TEXT, album TEXT, album_path TEXT, orig_codec TEXT, status TEXT DEFAULT 'processing', reason TEXT,
  filename TEXT, size INTEGER DEFAULT 0, dur REAL DEFAULT 0, probe TEXT, client_check TEXT, server_check TEXT,
  tos_version TEXT, tos_ts REAL, created REAL, reviewed REAL, reviewer TEXT, points INTEGER DEFAULT 0, bonus INTEGER DEFAULT 0,
  hires INTEGER DEFAULT 0, new_rel TEXT, replaced TEXT, seen INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_don_user ON donations(user_id, status);
CREATE INDEX IF NOT EXISTS ix_don_rel ON donations(track_rel);
CREATE TABLE IF NOT EXISTS views(rel TEXT PRIMARY KEY, n INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS ratings(user_id TEXT NOT NULL, rel TEXT NOT NULL, stars REAL NOT NULL, ts REAL, PRIMARY KEY(user_id, rel));
CREATE INDEX IF NOT EXISTS ix_rt_rel ON ratings(rel);
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY, rel TEXT NOT NULL, user_id TEXT NOT NULL, text TEXT NOT NULL, ts REAL);
CREATE INDEX IF NOT EXISTS ix_cm_rel ON comments(rel, ts);
CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, user_id TEXT, user_name TEXT, text TEXT NOT NULL, ctx TEXT,
  ts REAL, status TEXT DEFAULT 'open', note TEXT, reviewed REAL);
CREATE INDEX IF NOT EXISTS ix_fb_st ON feedback(status, ts);
CREATE TABLE IF NOT EXISTS lyrics_don(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, user_name TEXT, track_id INTEGER, track_rel TEXT NOT NULL,
  title TEXT, artist TEXT, album TEXT, fmt TEXT, filename TEXT, size INTEGER DEFAULT 0, status TEXT DEFAULT 'pending', reason TEXT,
  check_json TEXT, tos_version TEXT, tos_ts REAL, created REAL, reviewed REAL, reviewer TEXT, points INTEGER DEFAULT 0, seen INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_ly_rel ON lyrics_don(track_rel, status);
CREATE INDEX IF NOT EXISTS ix_ly_user ON lyrics_don(user_id, status);
CREATE TABLE IF NOT EXISTS lyrics_tr(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, user_name TEXT, track_id INTEGER, track_rel TEXT NOT NULL,
  title TEXT, artist TEXT, album TEXT, lang TEXT, fmt TEXT, filename TEXT, size INTEGER DEFAULT 0, status TEXT DEFAULT 'pending', reason TEXT,
  check_json TEXT, tos_version TEXT, tos_ts REAL, created REAL, reviewed REAL, reviewer TEXT, points INTEGER DEFAULT 0, seen INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_ltr_rel ON lyrics_tr(track_rel, lang, status);
CREATE INDEX IF NOT EXISTS ix_ltr_user ON lyrics_tr(user_id, status);
CREATE TABLE IF NOT EXISTS notifs(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT, title TEXT, body TEXT, link TEXT, ts REAL, seen INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS ix_nf_user ON notifs(user_id, seen);
CREATE TABLE IF NOT EXISTS rec_sig(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, rel TEXT NOT NULL, ts REAL, sec REAL, kind TEXT);
CREATE INDEX IF NOT EXISTS ix_rsig_u ON rec_sig(user_id, ts);
CREATE INDEX IF NOT EXISTS ix_rsig_rel ON rec_sig(rel);
CREATE TABLE IF NOT EXISTS rec_log(user_id TEXT NOT NULL, rel TEXT NOT NULL, src TEXT, ts REAL, done INTEGER DEFAULT 0, PRIMARY KEY(user_id, rel));
CREATE TABLE IF NOT EXISTS rec_arm(user_id TEXT NOT NULL, src TEXT NOT NULL, a REAL DEFAULT 1.5, b REAL DEFAULT 1.5, ts REAL, PRIMARY KEY(user_id, src));
CREATE TABLE IF NOT EXISTS rec_hide(user_id TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, ts REAL, PRIMARY KEY(user_id, kind, key));
CREATE TABLE IF NOT EXISTS audio_feat(rel TEXT PRIMARY KEY, ver INTEGER NOT NULL, mtime REAL, size INTEGER, ts REAL, err TEXT, emb TEXT,
  dur_a REAL, bpm REAL, pulse REAL, onset REAL, rms_db REAL, lra REAL, crest REAL, cent REAL, roll REAL, flat REAL, flux REAL, zcr REAL,
  bass REAL, bright REAL, key INTEGER, mode INTEGER, kconf REAL, e_in REAL, e_mid REAL, e_out REAL, lead REAL, tail REAL, move REAL, inten REAL);
CREATE INDEX IF NOT EXISTS ix_af_move ON audio_feat(move);
CREATE TABLE IF NOT EXISTS ai_use(user_id TEXT NOT NULL, day TEXT NOT NULL, n INTEGER DEFAULT 0, err INTEGER DEFAULT 0, ms INTEGER DEFAULT 0, PRIMARY KEY(user_id, day));
CREATE TABLE IF NOT EXISTS audio_ref(rel TEXT PRIMARY KEY, label INTEGER NOT NULL, ts REAL);
CREATE TABLE IF NOT EXISTS flac_audit(rel TEXT PRIMARY KEY, ver INTEGER NOT NULL, mtime REAL, size INTEGER, ts REAL, err TEXT, verdict TEXT, kind TEXT,
  cutoff_hz INTEGER, drop_db REAL, spread_hz INTEGER, nwin INTEGER, nsig INTEGER, nyq INTEGER, sr INTEGER, bits INTEGER, eff_bits INTEGER,
  hint TEXT, reasons TEXT, wins TEXT, prof TEXT);
CREATE INDEX IF NOT EXISTS ix_fa_verdict ON flac_audit(verdict);
CREATE TABLE IF NOT EXISTS flac_mark(rel TEXT PRIMARY KEY, mark TEXT NOT NULL, author TEXT, ts REAL, note TEXT);
CREATE TABLE IF NOT EXISTS infractions(id INTEGER PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT NOT NULL, pts INTEGER DEFAULT 1, detail TEXT, note TEXT,
  author TEXT DEFAULT 'auto', ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_inf_user ON infractions(user_id, ts);
CREATE TABLE IF NOT EXISTS album_discs(album_id INTEGER NOT NULL, disc INTEGER NOT NULL, name TEXT NOT NULL, PRIMARY KEY(album_id, disc));
CREATE TABLE IF NOT EXISTS album_formats(album_id INTEGER PRIMARY KEY, fmt TEXT NOT NULL, color TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS secret_albums(id INTEGER PRIMARY KEY, album_id INTEGER NOT NULL, album_path TEXT, title TEXT, mode TEXT DEFAULT 'all', conds TEXT DEFAULT '[]',
  hint TEXT, hint_public INTEGER DEFAULT 0, msg TEXT, enabled INTEGER DEFAULT 1, created REAL, updated REAL, author TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ix_sa_album ON secret_albums(album_id);
CREATE TABLE IF NOT EXISTS secret_unlocks(user_id TEXT NOT NULL, secret_id INTEGER NOT NULL, ts REAL, how TEXT, PRIMARY KEY(user_id, secret_id));
CREATE TABLE IF NOT EXISTS secret_flags(user_id TEXT NOT NULL, key TEXT NOT NULL, ts REAL, PRIMARY KEY(user_id, key));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, slug TEXT NOT NULL UNIQUE, title TEXT NOT NULL, subtitle TEXT, descr TEXT, state TEXT DEFAULT 'draft',
  start_ts REAL, end_ts REAL, popup INTEGER DEFAULT 1, popup_text TEXT, video TEXT, video_lite TEXT, poster TEXT,
  facts TEXT DEFAULT '[]', timeline TEXT DEFAULT '[]', tracks TEXT DEFAULT '[]', exp TEXT DEFAULT '{}', created REAL, updated REAL, author TEXT);
CREATE TABLE IF NOT EXISTS event_seen(user_id TEXT NOT NULL, event_id INTEGER NOT NULL, ts REAL, PRIMARY KEY(user_id, event_id));
