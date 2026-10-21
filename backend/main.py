import secrets
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.config import settings
from backend.database import Base, engine, get_db
from backend.models import Album, ArtistProfile, LikedSong, ListeningHistory, Playlist, PlaylistSong, Song, User, UserSession
from backend.security import create_session, current_session, current_user, hash_password, require_csrf, token_digest, verify_password
from backend.storage import audio_path, cover_path, save_cover, save_mp3

Base.metadata.create_all(bind=engine)
settings.storage_dir.mkdir(parents=True, exist_ok=True)
(settings.storage_dir / "audio").mkdir(parents=True, exist_ok=True)
(settings.storage_dir / "covers").mkdir(parents=True, exist_ok=True)

app = FastAPI(title="Pitch API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin], allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-CSRF-Token", "Range"])

_attempts: dict[str, list[float]] = {}


class RegisterInput(BaseModel):
    username: str = Field(min_length=2, max_length=40, pattern=r"^[\w.-]+$")
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    account_type: str = Field(pattern="^(listener|artist)$")


class LoginInput(BaseModel):
    email: EmailStr
    password: str


class PlaylistInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    visibility: str = Field(default="private", pattern="^(private|public)$")


class TrackInput(BaseModel):
    playback_seconds: int = Field(default=0, ge=0)


def limited(request: Request) -> None:
    now = time.monotonic()
    key = request.client.host if request.client else "unknown"
    recent = [stamp for stamp in _attempts.get(key, []) if now - stamp < 60]
    if len(recent) >= 12:
        raise HTTPException(429, "Too many authentication attempts. Try again shortly.")
    recent.append(now)
    _attempts[key] = recent


def song_json(song: Song) -> dict:
    artist = song.artist
    return {"id": song.id, "title": song.title, "artist": artist.name if artist else "Unknown artist",
            "artist_id": artist.id if artist else None, "genre": song.genre, "description": song.description,
            "album": song.album.title if song.album else None,
            "duration": song.duration, "cover_url": f"/api/covers/{song.cover_key}" if song.cover_key else None,
            "stream_url": f"/api/songs/{song.id}/stream", "release_date": song.release_date.isoformat() if song.release_date else None,
            "published": song.published}


def playlist_json(playlist: Playlist) -> dict:
    return {"id": playlist.id, "name": playlist.name, "description": playlist.description,
            "visibility": playlist.visibility, "songs": [song_json(item.song) for item in playlist.tracks]}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterInput, request: Request, response: Response, db: Session = Depends(get_db)):
    limited(request)
    email = payload.email.lower()
    if db.query(User).filter(or_(User.email == email, User.username == payload.username)).first():
        raise HTTPException(409, "Email or username is already in use")
    user = User(username=payload.username, email=email, password_hash=hash_password(payload.password), role=payload.account_type)
    db.add(user)
    db.flush()
    if user.role == "artist":
        db.add(ArtistProfile(user_id=user.id, name=user.username))
    db.commit()
    db.refresh(user)
    csrf = create_session(user, response, db)
    return {"user": user_json(user), "csrf_token": csrf}


def user_json(user: User) -> dict:
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role,
            "artist_id": user.artist.id if user.artist else None}


@app.post("/api/auth/login")
def login(payload: LoginInput, request: Request, response: Response, db: Session = Depends(get_db)):
    limited(request)
    user = db.query(User).options(joinedload(User.artist)).filter_by(email=payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Email or password is incorrect")
    return {"user": user_json(user), "csrf_token": create_session(user, response, db)}


@app.post("/api/auth/logout", status_code=204)
def logout(request: Request, response: Response, user: User = Depends(require_csrf), pair=Depends(current_session), db: Session = Depends(get_db)):
    db.delete(pair[1]); db.commit()
    response.delete_cookie("pitch_session", path="/"); response.delete_cookie("pitch_csrf", path="/")


@app.get("/api/auth/me")
@app.get("/api/users/me")
def me(user: User = Depends(current_user)):
    return user_json(user)


@app.patch("/api/users/me")
def update_me(payload: dict, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    username = payload.get("username")
    if username is not None:
        if not isinstance(username, str) or not 2 <= len(username) <= 40:
            raise HTTPException(422, "Username must be between 2 and 40 characters")
        existing = db.query(User).filter(User.username == username, User.id != user.id).first()
        if existing:
            raise HTTPException(409, "Username is already in use")
        user.username = username
    db.commit(); db.refresh(user)
    return user_json(user)


@app.get("/api/users/{user_id}")
def public_user(user_id: int, db: Session = Depends(get_db)):
    user = db.query(User).options(joinedload(User.artist)).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(404, "User not found")
    return {"id": user.id, "username": user.username, "role": user.role}


@app.get("/api/songs")
def songs(page: int = Query(1, ge=1), limit: int = Query(24, ge=1, le=100), db: Session = Depends(get_db)):
    query = db.query(Song).options(joinedload(Song.artist)).filter_by(published=True).order_by(Song.created_at.desc())
    total = query.count()
    return {"items": [song_json(song) for song in query.offset((page - 1) * limit).limit(limit)], "page": page, "total": total}


@app.get("/api/songs/{song_id}")
def song_detail(song_id: int, db: Session = Depends(get_db)):
    song = db.query(Song).options(joinedload(Song.artist)).filter_by(id=song_id, published=True).first()
    if not song:
        raise HTTPException(404, "Song not found")
    return song_json(song)


@app.post("/api/songs", status_code=201)
async def upload_song(title: Annotated[str, Form(min_length=1, max_length=160)], genre: Annotated[str, Form(max_length=80)],
                      rights_confirmed: Annotated[bool, Form()], audio: UploadFile = File(...),
                      description: Annotated[str, Form()] = "", release_date: Annotated[date | None, Form()] = None,
                      album_id: Annotated[int | None, Form()] = None, cover: UploadFile | None = File(default=None),
                      user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    if user.role != "artist" or not user.artist:
        raise HTTPException(403, "Artist account required")
    if not rights_confirmed:
        raise HTTPException(400, "Confirm that you have the rights to distribute this music")
    audio_key, duration = await save_mp3(audio, "audio")
    try:
        if album_id is not None and not db.query(Album).filter_by(id=album_id, artist_id=user.artist.id).first():
            raise HTTPException(404, "Album not found in your catalog")
        cover_key = await save_cover(cover)
        song = Song(artist_id=user.artist.id, title=title.strip(), genre=genre.strip(), description=description.strip(),
                    album_id=album_id, audio_key=audio_key, cover_key=cover_key, duration=duration, release_date=release_date)
        db.add(song); db.commit(); db.refresh(song)
    except Exception:
        audio_path(audio_key).unlink(missing_ok=True)
        raise
    return song_json(db.query(Song).options(joinedload(Song.artist)).filter_by(id=song.id).one())


@app.patch("/api/songs/{song_id}")
def edit_song(song_id: int, payload: dict, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    song = db.query(Song).options(joinedload(Song.artist)).filter_by(id=song_id).first()
    if not song:
        raise HTTPException(404, "Song not found")
    if user.role != "admin" and (not user.artist or song.artist_id != user.artist.id):
        raise HTTPException(403, "You cannot edit this song")
    for field in ("title", "genre", "description"):
        if field in payload:
            setattr(song, field, str(payload[field])[:160 if field == "title" else 1000])
    db.commit(); db.refresh(song)
    return song_json(song)


@app.delete("/api/songs/{song_id}", status_code=204)
def delete_song(song_id: int, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    song = db.query(Song).filter_by(id=song_id).first()
    if not song:
        raise HTTPException(404, "Song not found")
    if user.role != "admin" and (not user.artist or song.artist_id != user.artist.id):
        raise HTTPException(403, "You cannot delete this song")
    audio_path(song.audio_key).unlink(missing_ok=True)
    if song.cover_key: cover_path(song.cover_key).unlink(missing_ok=True)
    db.delete(song); db.commit()


@app.get("/api/songs/{song_id}/stream")
def stream_song(song_id: int, request: Request, db: Session = Depends(get_db)):
    song = db.query(Song).filter_by(id=song_id, published=True).first()
    if not song:
        raise HTTPException(404, "Song not found")
    path = audio_path(song.audio_key)
    if not path.is_file():
        raise HTTPException(404, "Audio file is unavailable")
    size = path.stat().st_size
    range_header = request.headers.get("range")
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-cache"}
    if not range_header:
        return FileResponse(path, media_type="audio/mpeg", headers={**headers, "Content-Length": str(size)})
    try:
        unit, requested = range_header.strip().split("=", 1)
        if unit != "bytes" or "," in requested: raise ValueError
        first, last = requested.split("-", 1)
        if first:
            start = int(first); end = min(int(last), size - 1) if last else size - 1
        else:
            suffix = int(last); start = max(0, size - suffix); end = size - 1
        if start < 0 or end < start or start >= size: raise ValueError
    except (ValueError, TypeError):
        return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
    length = end - start + 1
    def chunks():
        with path.open("rb") as stream:
            stream.seek(start)
            remaining = length
            while remaining:
                data = stream.read(min(64 * 1024, remaining))
                if not data: break
                remaining -= len(data)
                yield data
    return StreamingResponse(chunks(), status_code=206, media_type="audio/mpeg",
                             headers={**headers, "Content-Range": f"bytes {start}-{end}/{size}", "Content-Length": str(length)})


@app.get("/api/covers/{key}")
def get_cover(key: str):
    if "/" in key or ".." in key: raise HTTPException(404, "Cover not found")
    path = cover_path(key)
    if not path.is_file(): raise HTTPException(404, "Cover not found")
    return FileResponse(path)


@app.get("/api/artists")
def artists(page: int = Query(1, ge=1), limit: int = Query(24, ge=1, le=100), db: Session = Depends(get_db)):
    query = db.query(ArtistProfile).order_by(ArtistProfile.name)
    return {"items": [{"id": artist.id, "name": artist.name, "bio": artist.bio,
                       "image_url": f"/api/covers/{artist.image_key}" if artist.image_key else None}
                      for artist in query.offset((page - 1) * limit).limit(limit)], "page": page, "total": query.count()}


@app.get("/api/albums")
def albums(page: int = Query(1, ge=1), limit: int = Query(24, ge=1, le=100), db: Session = Depends(get_db)):
    query = db.query(Album).order_by(Album.release_date.desc().nullslast(), Album.title)
    return {"items": [{"id": album.id, "title": album.title, "artist": album.artist.name,
                       "artist_id": album.artist_id, "release_date": album.release_date.isoformat() if album.release_date else None,
                       "cover_url": f"/api/covers/{album.cover_key}" if album.cover_key else None}
                      for album in query.offset((page - 1) * limit).limit(limit)], "page": page, "total": query.count()}


@app.get("/api/albums/mine")
def my_albums(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "artist" or not user.artist: raise HTTPException(403, "Artist account required")
    items = db.query(Album).filter_by(artist_id=user.artist.id).order_by(Album.title).all()
    return {"items": [{"id": album.id, "title": album.title} for album in items]}


@app.get("/api/albums/{album_id}")
def album_detail(album_id: int, db: Session = Depends(get_db)):
    album = db.get(Album, album_id)
    if not album: raise HTTPException(404, "Album not found")
    tracks = db.query(Song).options(joinedload(Song.artist)).filter_by(album_id=album_id, published=True).order_by(Song.created_at).all()
    return {"id": album.id, "title": album.title, "artist": album.artist.name, "artist_id": album.artist_id,
            "release_date": album.release_date.isoformat() if album.release_date else None, "songs": [song_json(track) for track in tracks]}


@app.post("/api/albums", status_code=201)
def create_album(payload: dict, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    if user.role != "artist" or not user.artist: raise HTTPException(403, "Artist account required")
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 160:
        raise HTTPException(422, "Album title is required and must be at most 160 characters")
    release = date.fromisoformat(payload["release_date"]) if payload.get("release_date") else None
    album = Album(artist_id=user.artist.id, title=title.strip(), release_date=release)
    db.add(album); db.commit(); db.refresh(album)
    return {"id": album.id, "title": album.title, "artist": user.artist.name, "artist_id": album.artist_id,
            "release_date": album.release_date.isoformat() if album.release_date else None}


@app.get("/api/artists/{artist_id}")
def artist_detail(artist_id: int, db: Session = Depends(get_db)):
    artist = db.get(ArtistProfile, artist_id)
    if not artist: raise HTTPException(404, "Artist not found")
    tracks = db.query(Song).options(joinedload(Song.artist)).filter_by(artist_id=artist_id, published=True).order_by(Song.created_at.desc()).all()
    return {"id": artist.id, "name": artist.name, "bio": artist.bio,
            "image_url": f"/api/covers/{artist.image_key}" if artist.image_key else None,
            "songs": [song_json(song) for song in tracks]}


@app.get("/api/artists/{artist_id}/songs")
def artist_songs(artist_id: int, db: Session = Depends(get_db)):
    return {"items": [song_json(song) for song in db.query(Song).options(joinedload(Song.artist)).filter_by(artist_id=artist_id, published=True).all()]}


@app.patch("/api/artists/me")
def edit_artist(payload: dict, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    if user.role != "artist" or not user.artist: raise HTTPException(403, "Artist account required")
    if "name" in payload: user.artist.name = str(payload["name"])[:100]
    if "bio" in payload: user.artist.bio = str(payload["bio"])[:4000]
    db.commit()
    return {"id": user.artist.id, "name": user.artist.name, "bio": user.artist.bio}


@app.get("/api/playlists")
def list_playlists(user: User = Depends(current_user), db: Session = Depends(get_db)):
    items = db.query(Playlist).options(joinedload(Playlist.tracks).joinedload(PlaylistSong.song).joinedload(Song.artist)).filter_by(owner_id=user.id).order_by(Playlist.created_at.desc()).all()
    return {"items": [playlist_json(item) for item in items]}


@app.post("/api/playlists", status_code=201)
def create_playlist(payload: PlaylistInput, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    item = Playlist(owner_id=user.id, name=payload.name, description=payload.description, visibility=payload.visibility)
    db.add(item); db.commit(); db.refresh(item)
    return playlist_json(item)


def owned_playlist(playlist_id: int, user: User, db: Session) -> Playlist:
    item = db.query(Playlist).options(joinedload(Playlist.tracks).joinedload(PlaylistSong.song).joinedload(Song.artist)).filter_by(id=playlist_id).first()
    if not item: raise HTTPException(404, "Playlist not found")
    if item.owner_id != user.id and item.visibility != "public": raise HTTPException(403, "You cannot access this playlist")
    return item


@app.get("/api/playlists/{playlist_id}")
def get_playlist(playlist_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return playlist_json(owned_playlist(playlist_id, user, db))


@app.patch("/api/playlists/{playlist_id}")
def update_playlist(playlist_id: int, payload: PlaylistInput, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    item = owned_playlist(playlist_id, user, db)
    if item.owner_id != user.id: raise HTTPException(403, "You cannot edit this playlist")
    item.name = payload.name; item.description = payload.description; item.visibility = payload.visibility
    db.commit(); db.refresh(item)
    return playlist_json(item)


@app.delete("/api/playlists/{playlist_id}", status_code=204)
def remove_playlist(playlist_id: int, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    item = owned_playlist(playlist_id, user, db)
    if item.owner_id != user.id: raise HTTPException(403, "You cannot delete this playlist")
    db.delete(item); db.commit()


@app.post("/api/playlists/{playlist_id}/songs", status_code=201)
def add_playlist_song(playlist_id: int, payload: dict, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    item = owned_playlist(playlist_id, user, db)
    if item.owner_id != user.id: raise HTTPException(403, "You cannot edit this playlist")
    song_id = payload.get("song_id")
    song = db.query(Song).filter_by(id=song_id, published=True).first()
    if not song: raise HTTPException(404, "Song not found")
    if any(track.song_id == song.id for track in item.tracks): raise HTTPException(409, "Song is already in this playlist")
    db.add(PlaylistSong(playlist_id=item.id, song_id=song.id, position=len(item.tracks))); db.commit()
    return {"status": "added"}


@app.delete("/api/playlists/{playlist_id}/songs/{song_id}", status_code=204)
def delete_playlist_song(playlist_id: int, song_id: int, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    item = owned_playlist(playlist_id, user, db)
    if item.owner_id != user.id: raise HTTPException(403, "You cannot edit this playlist")
    track = db.query(PlaylistSong).filter_by(playlist_id=item.id, song_id=song_id).first()
    if not track: raise HTTPException(404, "Song not found in playlist")
    db.delete(track); db.commit()
    tracks = db.query(PlaylistSong).filter_by(playlist_id=item.id).order_by(PlaylistSong.position).all()
    for position, entry in enumerate(tracks): entry.position = position
    db.commit()


@app.get("/api/library/liked")
def liked(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(LikedSong).options(joinedload(LikedSong.song).joinedload(Song.artist)).filter_by(user_id=user.id).order_by(LikedSong.created_at.desc()).all()
    return {"items": [song_json(row.song) for row in rows]}


@app.post("/api/library/liked/{song_id}", status_code=201)
def like_song(song_id: int, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    if not db.query(Song).filter_by(id=song_id, published=True).first(): raise HTTPException(404, "Song not found")
    if not db.query(LikedSong).filter_by(user_id=user.id, song_id=song_id).first():
        db.add(LikedSong(user_id=user.id, song_id=song_id)); db.commit()
    return {"status": "liked"}


@app.delete("/api/library/liked/{song_id}", status_code=204)
def unlike_song(song_id: int, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    row = db.query(LikedSong).filter_by(user_id=user.id, song_id=song_id).first()
    if row: db.delete(row); db.commit()


@app.get("/api/library/history")
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(ListeningHistory).join(Song).options(joinedload(ListeningHistory.song).joinedload(Song.artist)).filter(ListeningHistory.user_id == user.id).order_by(ListeningHistory.played_at.desc()).limit(100).all()
    return {"items": [{**song_json(row.song), "played_at": row.played_at.isoformat(), "playback_seconds": row.playback_seconds} for row in rows]}


@app.post("/api/library/history/{song_id}", status_code=201)
def record_history(song_id: int, payload: TrackInput, user: User = Depends(require_csrf), db: Session = Depends(get_db)):
    if not db.query(Song).filter_by(id=song_id, published=True).first(): raise HTTPException(404, "Song not found")
    db.add(ListeningHistory(user_id=user.id, song_id=song_id, playback_seconds=payload.playback_seconds)); db.commit()
    return {"status": "recorded"}


@app.get("/api/search")
def search(q: str = Query(min_length=1, max_length=100), page: int = Query(1, ge=1), limit: int = Query(20, ge=1, le=50), db: Session = Depends(get_db)):
    pattern = f"%{q.strip()}%"
    tracks = db.query(Song).options(joinedload(Song.artist)).join(ArtistProfile).filter(Song.published.is_(True), or_(Song.title.ilike(pattern), Song.genre.ilike(pattern), ArtistProfile.name.ilike(pattern))).order_by(Song.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
    artist_rows = db.query(ArtistProfile).filter(ArtistProfile.name.ilike(pattern)).limit(limit).all()
    album_rows = db.query(Album).join(ArtistProfile).filter(or_(Album.title.ilike(pattern), ArtistProfile.name.ilike(pattern))).limit(limit).all()
    playlist_rows = db.query(Playlist).filter(Playlist.visibility == "public", Playlist.name.ilike(pattern)).limit(limit).all()
    return {"songs": [song_json(song) for song in tracks], "artists": [{"id": artist.id, "name": artist.name, "bio": artist.bio} for artist in artist_rows],
            "albums": [{"id": album.id, "title": album.title, "artist": album.artist.name, "artist_id": album.artist_id} for album in album_rows],
            "playlists": [{"id": item.id, "name": item.name, "description": item.description} for item in playlist_rows]}


@app.get("/api/studio/stats")
def studio_stats(user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != "artist" or not user.artist: raise HTTPException(403, "Artist account required")
    tracks = db.query(Song).filter_by(artist_id=user.artist.id).all()
    return {"track_count": len(tracks), "published_count": sum(track.published for track in tracks),
            "plays": db.query(ListeningHistory).join(Song).filter(Song.artist_id == user.artist.id).count(),
            "songs": [song_json(track) for track in tracks]}


frontend = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")