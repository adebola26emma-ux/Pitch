import { api, json } from './api.js';
import { initPlayer, playCollection } from './player.js';

const view = document.querySelector('#view');
let user = null;
let currentTracks = [];
let authMode = 'login';
let toastTimer;

window.pitchToast = (message) => {
  const toast = document.querySelector('#toast');
  toast.textContent = message;
  toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('visible'), 2500);
};

initPlayer(() => {});
document.querySelector('#back-button').addEventListener('click', () => history.back());
document.querySelector('#forward-button').addEventListener('click', () => history.forward());
document.querySelectorAll('[data-route]').forEach((link) => link.addEventListener('click', () => {}));
document.querySelector('#auth-button').addEventListener('click', () => openAuth());
document.querySelector('#account-button').addEventListener('click', () => user ? logout() : openAuth());
document.querySelectorAll('[data-auth-mode]').forEach((button) => button.addEventListener('click', () => setAuthMode(button.dataset.authMode)));
document.querySelector('#auth-form').addEventListener('submit', submitAuth);
document.querySelector('#playlist-form').addEventListener('submit', submitPlaylist);
document.querySelector('#add-to-playlist-form').addEventListener('submit', submitAddToPlaylist);
document.querySelector('#add-to-playlist-dialog .dialog-close').addEventListener('click', () => document.querySelector('#add-to-playlist-dialog').close());
document.querySelector('#rename-playlist-form').addEventListener('submit', submitPlaylistRename);
document.querySelector('#rename-playlist-dialog .dialog-close').addEventListener('click', () => document.querySelector('#rename-playlist-dialog').close());
document.querySelector('#upload-form').addEventListener('submit', submitUpload);
document.querySelector('#edit-song-form').addEventListener('submit', submitSongEdit);
document.querySelector('#edit-song-dialog .dialog-close').addEventListener('click', () => document.querySelector('#edit-song-dialog').close());
window.addEventListener('hashchange', renderRoute);

await loadUser();
renderRoute();

async function loadUser() {
  try { user = await api('/auth/me'); } catch { user = null; }
  updateAccountUI();
}

function updateAccountUI() {
  document.querySelector('#auth-button').textContent = user ? 'Log out' : 'Log in';
  document.querySelector('#account-button').textContent = user ? user.username : 'Sign in';
  document.querySelector('#sidebar-user').innerHTML = user
    ? `<span class="avatar">${escapeHtml(user.username[0].toUpperCase())}</span><span>${escapeHtml(user.username)}</span>`
    : '<span class="avatar">P</span><span>Listening freely</span>';
  document.querySelectorAll('.artist-link').forEach((link) => link.classList.toggle('hidden', user?.role !== 'artist'));
}

function openAuth(mode = 'login') {
  setAuthMode(mode);
  document.querySelector('#auth-error').textContent = '';
  document.querySelector('#auth-dialog').showModal();
}

function setAuthMode(mode) {
  authMode = mode;
  document.querySelectorAll('[data-auth-mode]').forEach((button) => button.classList.toggle('active', button.dataset.authMode === mode));
  const registering = mode === 'register';
  document.querySelector('#auth-title').textContent = registering ? 'Make yourself at home.' : 'Find your frequency.';
  document.querySelector('#username-field').hidden = !registering;
  document.querySelector('#role-field').hidden = !registering;
  document.querySelector('#auth-form [name="password"]').autocomplete = registering ? 'new-password' : 'current-password';
  document.querySelector('.auth-submit').textContent = registering ? 'Create account' : 'Log in';
}

async function submitAuth(event) {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const payload = Object.fromEntries(form.entries());
  try {
    const result = await api(`/auth/${authMode === 'register' ? 'register' : 'login'}`, json('POST', payload));
    user = result.user;
    updateAccountUI();
    document.querySelector('#auth-dialog').close();
    window.pitchToast(`Welcome${authMode === 'register' ? ' to Pitch' : ' back'}, ${user.username}`);
    renderRoute();
  } catch (error) { document.querySelector('#auth-error').textContent = error.message; }
}

async function logout() {
  try { await api('/auth/logout', { method: 'POST' }); } catch (error) { window.pitchToast(error.message); return; }
  user = null; updateAccountUI(); window.pitchToast('You are signed out'); renderRoute();
}

function route() { return location.hash.slice(1).split('/')[0] || 'home'; }

async function renderRoute() {
  const current = route();
  document.querySelectorAll('[data-route]').forEach((link) => link.classList.toggle('active', link.dataset.route === current));
  view.innerHTML = '<div class="loading-line"><span class="skeleton"></span><span class="skeleton"></span></div>'.repeat(3);
  try {
    if (current === 'search') return await renderSearch();
    if (current === 'library') return await renderLibrary();
    if (current === 'liked') return await renderLiked();
    if (current === 'studio') return await renderStudio();
    if (current === 'artist') return await renderArtist(Number(location.hash.split('/')[1]));
    if (current === 'album') return await renderAlbum(Number(location.hash.split('/')[1]));
    return await renderHome();
  } catch (error) {
    view.innerHTML = `<div class="empty-state"><div class="empty-mark">!</div><h3>That didn't load</h3><p>${escapeHtml(error.message)}</p><button class="button button-secondary" onclick="location.reload()">Try again</button></div>`;
  }
}

async function renderHome() {
  const data = await api('/songs?limit=40');
  currentTracks = data.items;
  const tracks = data.items;
  const fresh = tracks.slice(0, 5);
  view.innerHTML = `<div class="hero fade-in"><div class="hero-copy"><span class="eyebrow">A HOME FOR WHAT'S NEXT</span><h1>Independent sound.<br>In tune with you.</h1><p>Discover new voices, follow your instincts, and find the track that stays.</p><button class="button button-primary" data-action="explore">Explore the catalog</button></div></div>
    <div class="section-head"><div><h2>Recently added</h2><p>Fresh tracks from independent artists</p></div><button data-route-link="search">Search music →</button></div>
    ${tracks.length ? trackGrid(fresh) : empty('The first note is yours to make.', 'There are no published tracks yet. Check back as independent artists join Pitch.', 'Browse artists', '#search')}
    ${tracks.length > 5 ? `<div class="section-head"><div><h2>All sound, no skipping</h2><p>${data.total} tracks in the catalog</p></div></div>${trackRows(tracks.slice(5, 17))}` : ''}`;
  view.querySelector('[data-action="explore"]')?.addEventListener('click', () => { location.hash = '#search'; });
  bindTracks(view, tracks);
  view.querySelector('[data-route-link]')?.addEventListener('click', () => { location.hash = '#search'; });
}

async function renderSearch() {
  view.innerHTML = `<span class="eyebrow">FIND YOUR NEXT FAVORITE</span><h1 class="page-heading">Search</h1><label class="search-box"><span>⌕</span><input id="search-input" type="search" placeholder="Songs, artists, genres..." autocomplete="off" aria-label="Search songs and artists"></label><div id="search-results"><div class="empty-state"><div class="empty-mark">⌕</div><h3>Follow a sound</h3><p>Search songs, artists, and genres from across Pitch.</p></div></div>`;
  const input = view.querySelector('#search-input');
  input.focus({ preventScroll: true });
  let timer;
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => doSearch(input.value), 220); });
  async function doSearch(term) {
    const target = view.querySelector('#search-results');
    if (!term.trim()) { target.innerHTML = '<div class="empty-state"><div class="empty-mark">⌕</div><h3>Follow a sound</h3><p>Search songs, artists, and genres from across Pitch.</p></div>'; return; }
    target.innerHTML = '<div class="loading-line"><span class="skeleton"></span><span class="skeleton"></span></div>';
    const results = await api(`/search?q=${encodeURIComponent(term)}`);
    currentTracks = results.songs;
    target.innerHTML = `${results.songs.length ? `<section class="result-group"><h2>Songs <span class="eyebrow">${results.songs.length}</span></h2>${trackRows(results.songs)}</section>` : ''}${results.artists.length ? `<section class="result-group"><h2>Artists</h2>${results.artists.map((artist) => `<div class="artist-row" data-artist="${artist.id}"><span class="artist-avatar">${escapeHtml(artist.name[0].toUpperCase())}</span><span><strong>${escapeHtml(artist.name)}</strong><small>Independent artist</small></span></div>`).join('')}</section>` : ''}${results.albums.length ? `<section class="result-group"><h2>Albums</h2>${results.albums.map((album) => `<div class="artist-row" data-album="${album.id}"><span class="artist-avatar">▤</span><span><strong>${escapeHtml(album.title)}</strong><small>${escapeHtml(album.artist)} · Album</small></span></div>`).join('')}</section>` : ''}${results.playlists.length ? `<section class="result-group"><h2>Playlists</h2>${results.playlists.map((playlist) => `<div class="artist-row" data-public-playlist="${playlist.id}"><span class="artist-avatar">♫</span><span><strong>${escapeHtml(playlist.name)}</strong><small>Public playlist</small></span></div>`).join('')}</section>` : ''}${!results.songs.length && !results.artists.length && !results.albums.length && !results.playlists.length ? '<div class="empty-state"><div class="empty-mark">⌕</div><h3>No matches just yet</h3><p>Try a different song, artist, or genre.</p></div>' : ''}`;
    bindTracks(target, results.songs);
    target.querySelectorAll('[data-artist]').forEach((row) => row.addEventListener('click', () => { location.hash = `#artist/${row.dataset.artist}`; }));
    target.querySelectorAll('[data-album]').forEach((row) => row.addEventListener('click', () => { location.hash = `#album/${row.dataset.album}`; }));
    target.querySelectorAll('[data-public-playlist]').forEach((row) => row.addEventListener('click', async () => {
      try { const playlist = await api(`/playlists/${row.dataset.publicPlaylist}`); view.innerHTML = `<span class="eyebrow">PUBLIC PLAYLIST</span><h1 class="page-heading">${escapeHtml(playlist.name)}</h1>${trackRows(playlist.songs)}`; bindTracks(view, playlist.songs); }
      catch (error) { window.pitchToast(error.message); }
    }));
  }
}

async function renderLibrary() {
  if (!user) return authRequired('Your library lives here.', 'Log in to keep playlists and songs in your own collection.');
  const [playlists, recently] = await Promise.all([api('/playlists'), api('/library/history')]);
  view.innerHTML = `<span class="eyebrow">YOUR COLLECTION</span><h1 class="page-heading">Your Library</h1><p class="page-subtitle">Everything you have saved, gathered in one place.</p><div class="playlist-toolbar"><button class="button button-primary" id="create-playlist">＋ Create playlist</button><a class="button button-secondary" href="#liked">♡ Liked Songs</a></div><div class="section-head"><div><h2>Playlists</h2><p>Your mixes, your rules</p></div></div>${playlists.items.length ? `<div class="playlist-list">${playlists.items.map((item) => `<article class="playlist-item"><div><strong>${escapeHtml(item.name)}</strong><br><span>${item.songs.length} tracks · ${item.visibility}</span></div><div class="playlist-actions"><button data-playlist="${item.id}">Open</button><button data-rename-playlist="${item.id}">Rename</button><button data-delete-playlist="${item.id}">Delete</button></div></article>`).join('')}</div>` : empty('A mix with your name on it.', 'Create a playlist for the tracks you want to come back to.', 'Create playlist', null)}<div class="section-head"><div><h2>Recently played</h2><p>Your listening, picked up where you left it</p></div></div>${recently.items.length ? trackRows(recently.items) : '<p class="page-subtitle">Your listening history will show up here after you play music.</p>'}`;
  view.querySelector('#create-playlist')?.addEventListener('click', () => document.querySelector('#playlist-dialog').showModal());
  bindTracks(view, recently.items);
  view.querySelectorAll('[data-playlist]').forEach((button) => button.addEventListener('click', () => openPlaylist(Number(button.dataset.playlist))));
  view.querySelectorAll('[data-rename-playlist]').forEach((button) => button.addEventListener('click', () => renamePlaylist(Number(button.dataset.renamePlaylist))));
  view.querySelectorAll('[data-delete-playlist]').forEach((button) => button.addEventListener('click', () => deletePlaylist(Number(button.dataset.deletePlaylist))));
  view.querySelector('.empty-state .button')?.addEventListener('click', () => document.querySelector('#playlist-dialog').showModal());
}

async function renderLiked() {
  if (!user) return authRequired('Keep the good ones close.', 'Log in to save tracks and build a library that follows you.');
  const data = await api('/library/liked');
  currentTracks = data.items;
  view.innerHTML = `<div class="artist-hero"><div class="artist-profile-art">♡</div><div><span class="eyebrow">YOUR COLLECTION</span><h1 class="page-heading">Liked Songs</h1><p class="page-subtitle">${data.items.length} saved tracks</p></div></div><div class="playlist-toolbar">${data.items.length ? '<button class="button button-primary" id="play-liked">▶ Play all</button>' : ''}</div>${data.items.length ? trackRows(data.items, { liked: true }) : empty('Songs worth keeping.', 'Tap the heart on any track and it will be waiting here.', 'Find music', '#search')}`;
  bindTracks(view, data.items);
  view.querySelector('#play-liked')?.addEventListener('click', () => playCollection(data.items, data.items[0]));
  view.querySelector('[data-route-link]')?.addEventListener('click', () => { location.hash = '#search'; });
}

async function renderStudio() {
  if (!user) return authRequired('Your sound deserves a stage.', 'Log in with an artist account to manage your releases.', 'artist');
  if (user.role !== 'artist') { view.innerHTML = '<div class="empty-state"><div class="empty-mark">◉</div><h3>Artist Studio</h3><p>Artist Studio is available to artist accounts.</p></div>'; return; }
  const data = await api('/studio/stats');
  currentTracks = data.songs;
  view.innerHTML = `<span class="eyebrow">YOUR WORK, OUT IN THE WORLD</span><h1 class="page-heading">Artist Studio</h1><p class="page-subtitle">Manage releases and keep an eye on your sound.</p><div class="studio-metrics"><div class="metric"><strong>${data.track_count}</strong><span>Uploaded tracks</span></div><div class="metric"><strong>${data.published_count}</strong><span>Published</span></div><div class="metric"><strong>${data.plays}</strong><span>Listening sessions</span></div></div><div class="section-head"><div><h2>Your releases</h2><p>Published tracks appear in the public catalog</p></div><button class="button button-primary" id="open-upload">＋ Upload track</button></div>${data.songs.length ? trackRows(data.songs, { manage: true }) : empty('The first release starts here.', 'Upload an MP3 you have the rights to distribute.', 'Upload a track', null)}`;
  bindTracks(view, data.songs);
  const openUpload = () => { loadUploadAlbums(); document.querySelector('#upload-dialog').showModal(); };
  view.querySelector('#open-upload')?.addEventListener('click', openUpload);
  view.querySelector('.empty-state .button')?.addEventListener('click', openUpload);
  view.querySelectorAll('[data-edit-song]').forEach((button) => button.addEventListener('click', () => editSong(Number(button.dataset.editSong))));
  view.querySelectorAll('[data-delete-song]').forEach((button) => button.addEventListener('click', () => deleteSong(Number(button.dataset.deleteSong))));
}

async function renderArtist(id) {
  const artist = await api(`/artists/${id}`);
  currentTracks = artist.songs;
  view.innerHTML = `<div class="artist-hero"><div class="artist-profile-art">${artist.image_url ? `<img src="${artist.image_url}" alt="">` : escapeHtml(artist.name[0].toUpperCase())}</div><div><span class="eyebrow">INDEPENDENT ARTIST</span><h1 class="page-heading">${escapeHtml(artist.name)}</h1><p class="page-subtitle">${escapeHtml(artist.bio || 'Making music on their own terms.')}</p></div></div><div class="section-head"><div><h2>Releases</h2><p>${artist.songs.length} tracks</p></div></div>${artist.songs.length ? trackRows(artist.songs) : '<p class="page-subtitle">No published releases yet.</p>'}`;
  bindTracks(view, artist.songs);
}

async function renderAlbum(id) {
  const album = await api(`/albums/${id}`);
  currentTracks = album.songs;
  view.innerHTML = `<div class="artist-hero"><div class="artist-profile-art">▤</div><div><span class="eyebrow">ALBUM · ${escapeHtml(album.artist)}</span><h1 class="page-heading">${escapeHtml(album.title)}</h1><p class="page-subtitle">${album.release_date || 'Independent release'}</p></div></div><div class="section-head"><div><h2>Tracks</h2><p>${album.songs.length} tracks</p></div></div>${album.songs.length ? trackRows(album.songs) : '<p class="page-subtitle">No published tracks in this album yet.</p>'}`;
  bindTracks(view, album.songs);
}

async function openPlaylist(id) {
  const item = await api(`/playlists/${id}`);
  currentTracks = item.songs;
  view.innerHTML = `<span class="eyebrow">YOUR COLLECTION</span><h1 class="page-heading">${escapeHtml(item.name)}</h1><p class="page-subtitle">${escapeHtml(item.description || `${item.songs.length} tracks`)}</p><div class="playlist-toolbar"><button class="button button-primary" id="play-all">▶ Play all</button></div>${item.songs.length ? trackRows(item.songs, { removeFrom: id }) : empty('This playlist is ready for a first track.', 'Find music, then add a track to this playlist.', 'Search music', '#search')}`;
  bindTracks(view, item.songs);
  view.querySelector('#play-all')?.addEventListener('click', () => playCollection(item.songs, item.songs[0]));
  view.querySelectorAll('[data-remove-song]').forEach((button) => button.addEventListener('click', async () => {
    try { await api(`/playlists/${id}/songs/${button.dataset.removeSong}`, { method: 'DELETE' }); openPlaylist(id); window.pitchToast('Removed from playlist'); }
    catch (error) { window.pitchToast(error.message); }
  }));
  view.querySelector('[data-route-link]')?.addEventListener('click', () => { location.hash = '#search'; });
}

async function submitPlaylist(event) {
  event.preventDefault();
  const formElement = event.currentTarget;
  const form = new FormData(formElement);
  try {
    await api('/playlists', json('POST', { name: form.get('name'), description: form.get('description'), visibility: 'private' }));
    document.querySelector('#playlist-dialog').close(); formElement.reset(); window.pitchToast('Playlist created'); renderLibrary();
  } catch (error) { window.pitchToast(error.message); }
}

async function deletePlaylist(id) {
  if (!confirm('Delete this playlist? This cannot be undone.')) return;
  try { await api(`/playlists/${id}`, { method: 'DELETE' }); window.pitchToast('Playlist deleted'); renderLibrary(); }
  catch (error) { window.pitchToast(error.message); }
}

async function renamePlaylist(id) {
  try {
    const playlist = await api(`/playlists/${id}`);
    const form = document.querySelector('#rename-playlist-form');
    form.elements.playlist_id.value = String(playlist.id);
    form.elements.name.value = playlist.name;
    document.querySelector('#rename-playlist-error').textContent = '';
    document.querySelector('#rename-playlist-dialog').showModal();
  } catch (error) { window.pitchToast(error.message); }
}

async function submitPlaylistRename(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const formData = new FormData(form);
  const playlistId = formData.get('playlist_id');
  const name = formData.get('name').trim();
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const playlist = await api(`/playlists/${playlistId}`);
    await api(`/playlists/${playlistId}`, json('PATCH', {
      name,
      description: playlist.description,
      visibility: playlist.visibility,
    }));
    document.querySelector('#rename-playlist-dialog').close();
    window.pitchToast('Playlist renamed');
    await renderLibrary();
  } catch (error) {
    document.querySelector('#rename-playlist-error').textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

async function submitUpload(event) {
  event.preventDefault();
  const formElement = event.currentTarget;
  const form = new FormData(formElement);
  if (!form.get('album_id')) form.delete('album_id');
  form.set('rights_confirmed', String(form.get('rights_confirmed') === 'on'));
  const submit = formElement.querySelector('button[type="submit"]');
  submit.disabled = true; submit.textContent = 'Uploading...';
  try {
    await api('/songs', { method: 'POST', body: form });
    document.querySelector('#upload-dialog').close(); formElement.reset(); window.pitchToast('Track uploaded'); renderStudio();
  } catch (error) { document.querySelector('#upload-error').textContent = error.message; }
  finally { submit.disabled = false; submit.textContent = 'Upload track'; }
}

async function editSong(id) {
  const track = currentTracks.find((item) => item.id === id);
  if (!track) return;
  const form = document.querySelector('#edit-song-form');
  form.elements.song_id.value = String(track.id);
  form.elements.title.value = track.title;
  form.elements.genre.value = track.genre || '';
  form.elements.description.value = track.description || '';
  document.querySelector('#edit-song-error').textContent = '';
  document.querySelector('#edit-song-dialog').showModal();
}

async function submitSongEdit(event) {
  event.preventDefault();
  const formElement = event.currentTarget;
  const form = new FormData(formElement);
  const songId = form.get('song_id');
  const submit = formElement.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    await api(`/songs/${songId}`, json('PATCH', {
      title: form.get('title').trim(),
      genre: form.get('genre').trim(),
      description: form.get('description').trim(),
    }));
    document.querySelector('#edit-song-dialog').close();
    window.pitchToast('Track details updated');
    await renderStudio();
  } catch (error) {
    document.querySelector('#edit-song-error').textContent = error.message;
  } finally {
    submit.disabled = false;
  }
}

async function deleteSong(id) {
  if (!confirm('Delete this track? This cannot be undone.')) return;
  try { await api(`/songs/${id}`, { method: 'DELETE' }); window.pitchToast('Track deleted'); renderStudio(); }
  catch (error) { window.pitchToast(error.message); }
}

async function loadUploadAlbums() {
  try {
    const items = (await api('/albums/mine')).items;
    const select = document.querySelector('#album-select');
    select.innerHTML = '<option value="">Single release</option>' + items.map((item) => `<option value="${item.id}">${escapeHtml(item.title)}</option>`).join('');
  } catch (error) { window.pitchToast(error.message); }
}

function authRequired(title, message, mode = 'login') {
  view.innerHTML = `<div class="empty-state"><div class="empty-mark">⌁</div><h3>${escapeHtml(title)}</h3><p>${escapeHtml(message)}</p><button class="button button-primary" id="sign-in-action">${mode === 'artist' ? 'Log in' : 'Sign in'}</button></div>`;
  view.querySelector('#sign-in-action').addEventListener('click', () => openAuth());
}

function empty(title, message, action, href) {
  return `<div class="empty-state"><div class="empty-mark">⌁</div><h3>${escapeHtml(title)}</h3><p>${escapeHtml(message)}</p>${action ? `<button class="button button-secondary" ${href ? `data-route-link="${href}"` : ''}>${escapeHtml(action)}</button>` : ''}</div>`;
}

function trackGrid(tracks) {
  return `<div class="track-grid">${tracks.map((track) => `<article class="track-card" data-track-card="${track.id}"><div class="cover">${track.cover_url ? `<img loading="lazy" src="${track.cover_url}" alt="Cover for ${escapeHtml(track.title)}">` : 'P'}<button class="play-overlay" aria-label="Play ${escapeHtml(track.title)}">▶</button></div><div class="track-meta"><strong>${escapeHtml(track.title)}</strong><span>${escapeHtml(track.artist)}</span></div></article>`).join('')}</div>`;
}

function trackRows(tracks, options = {}) {
  return `<div class="track-list">${tracks.map((track, index) => `<article class="track-row" data-track-card="${track.id}"><span class="row-number">${String(index + 1).padStart(2, '0')}</span>${track.cover_url ? `<img class="row-cover" src="${track.cover_url}" alt="">` : '<span class="row-cover">P</span>'}<div class="row-title"><strong>${escapeHtml(track.title)}</strong><span data-artist-link="${track.artist_id || ''}">${escapeHtml(track.artist)}</span></div><span class="row-genre">${escapeHtml(track.genre || 'Independent')}</span><span class="row-duration">${formatDuration(track.duration)}</span><button class="row-action" data-track-more="${track.id}" aria-label="Track actions">···</button>${options.removeFrom ? `<button class="row-action" data-remove-song="${track.id}" aria-label="Remove from playlist">×</button>` : options.manage ? `<span class="playlist-actions"><button data-edit-song="${track.id}">Edit</button><button data-delete-song="${track.id}">Delete</button></span>` : ''}</article>`).join('')}</div>`;
}

function bindTracks(root, tracks) {
  root.querySelectorAll('[data-track-card]').forEach((row) => {
    const track = tracks.find((item) => item.id === Number(row.dataset.trackCard));
    row.addEventListener('click', (event) => {
      if (event.target.closest('button[data-track-more], [data-remove-song], [data-edit-song], [data-delete-song]')) return;
      if (track) playCollection(tracks, track);
    });
    row.querySelector('[data-track-more]')?.addEventListener('click', (event) => { event.stopPropagation(); showTrackActions(track); });
  });
  root.querySelectorAll('[data-artist-link]').forEach((link) => link.addEventListener('click', (event) => {
    event.stopPropagation(); if (link.dataset.artistLink) location.hash = `#artist/${link.dataset.artistLink}`;
  }));
}

async function showTrackActions(track) {
  if (!track) return;
  if (!user) { openAuth(); return; }
  try {
    const playlists = await api('/playlists');
    if (!playlists.items.length) {
      window.pitchToast('Create a playlist before adding tracks');
      return;
    }
    const form = document.querySelector('#add-to-playlist-form');
    form.elements.playlist_id.innerHTML = playlists.items.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join('');
    form.dataset.songId = String(track.id);
    document.querySelector('#add-to-playlist-track').textContent = track.title;
    document.querySelector('#add-to-playlist-error').textContent = '';
    document.querySelector('#add-to-playlist-dialog').showModal();
  } catch (error) { window.pitchToast(error.message); }
}

async function submitAddToPlaylist(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const playlistId = form.elements.playlist_id.value;
  const songId = Number(form.dataset.songId);
  try {
    await api(`/playlists/${playlistId}/songs`, json('POST', { song_id: songId }));
    document.querySelector('#add-to-playlist-dialog').close();
    window.pitchToast('Track added to playlist');
  } catch (error) {
    document.querySelector('#add-to-playlist-error').textContent = error.message;
  }
}

function formatDuration(seconds) { return `${Math.floor((seconds || 0) / 60)}:${String((seconds || 0) % 60).padStart(2, '0')}`; }
function escapeHtml(value) { return String(value ?? '').replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]); }