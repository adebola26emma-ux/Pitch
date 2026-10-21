import { api, json } from './api.js';
import { PlaybackQueue } from './queue.js';

const audio = document.querySelector('#audio');
const queue = new PlaybackQueue();
let onTrackChange = () => {};
let historyTimer = null;
const timeLabel = (time) => `${Math.floor(time / 60)}:${String(Math.floor(time % 60)).padStart(2, '0')}`;

export function initPlayer(trackChanged) {
  onTrackChange = trackChanged;
  const play = document.querySelector('#play-button');
  play.addEventListener('click', () => audio.paused ? audio.play().catch(() => window.pitchToast('Playback was blocked. Press play to try again.')) : audio.pause());
  document.querySelector('#next-button').addEventListener('click', () => playTrack(queue.next()));
  document.querySelector('#previous-button').addEventListener('click', () => {
    if (audio.currentTime > 3) audio.currentTime = 0;
    else playTrack(queue.previous());
  });
  document.querySelector('#shuffle-button').addEventListener('click', (event) => {
    queue.shuffle = !queue.shuffle; event.currentTarget.classList.toggle('active', queue.shuffle);
    window.pitchToast(queue.shuffle ? 'Shuffle on' : 'Shuffle off');
  });
  document.querySelector('#repeat-button').addEventListener('click', (event) => {
    queue.repeat = ({ off: 'queue', queue: 'track', track: 'off' })[queue.repeat];
    event.currentTarget.classList.toggle('active', queue.repeat !== 'off');
    event.currentTarget.title = `Repeat ${queue.repeat}`; event.currentTarget.setAttribute('aria-label', `Repeat ${queue.repeat}`);
    window.pitchToast(`Repeat ${queue.repeat}`);
  });
  document.querySelector('#seek').addEventListener('input', (event) => {
    if (Number.isFinite(audio.duration)) audio.currentTime = (Number(event.currentTarget.value) / 1000) * audio.duration;
  });
  document.querySelector('#volume').addEventListener('input', (event) => { audio.volume = Number(event.currentTarget.value); });
  audio.volume = 0.72;
  audio.addEventListener('play', () => { play.textContent = 'Ⅱ'; play.title = 'Pause'; play.setAttribute('aria-label', 'Pause'); });
  audio.addEventListener('pause', () => { play.textContent = '▶'; play.title = 'Play'; play.setAttribute('aria-label', 'Play'); });
  audio.addEventListener('timeupdate', updateProgress);
  audio.addEventListener('loadedmetadata', updateProgress);
  audio.addEventListener('ended', () => { if (queue.repeat === 'track') { audio.currentTime = 0; audio.play(); } else playTrack(queue.next()); });
  audio.addEventListener('error', () => window.pitchToast('This audio could not be played. It may be unavailable.'));
  document.querySelector('#queue-button').addEventListener('click', () => window.pitchToast(`Queue: ${queue.tracks.length} track${queue.tracks.length === 1 ? '' : 's'}`));
  document.querySelector('#player-like').addEventListener('click', toggleCurrentLike);
}

function updateProgress() {
  const seek = document.querySelector('#seek');
  seek.value = Number.isFinite(audio.duration) && audio.duration > 0 ? String(Math.round(audio.currentTime / audio.duration * 1000)) : '0';
  document.querySelector('#elapsed').textContent = timeLabel(audio.currentTime || 0);
  document.querySelector('#duration').textContent = timeLabel(audio.duration || 0);
}

export function playCollection(tracks, track) {
  queue.set(tracks, track.id);
  playTrack(queue.current());
}

export function enqueue(track) { queue.add(track); window.pitchToast(`Added ${track.title} to queue`); }

function playTrack(track) {
  if (!track) return;
  const changed = queue.current()?.id !== track.id || audio.src !== new URL(track.stream_url, location.href).href;
  if (changed) {
    audio.src = track.stream_url;
    document.querySelector('#player-title').textContent = track.title;
    document.querySelector('#player-artist').textContent = track.artist;
    const art = document.querySelector('#player-art');
    art.innerHTML = track.cover_url ? `<img src="${track.cover_url}" alt="">` : 'P';
    onTrackChange(track);
    clearTimeout(historyTimer);
    historyTimer = setTimeout(() => api(`/library/history/${track.id}`, json('POST', { playback_seconds: Math.floor(audio.currentTime) })).catch(() => {}), 10000);
  }
  audio.play().catch(() => window.pitchToast('Press play to begin listening.'));
}

async function toggleCurrentLike() {
  const track = queue.current();
  if (!track) return;
  try {
    const items = (await api('/library/liked')).items;
    const liked = items.some((item) => item.id === track.id);
    await api(`/library/liked/${track.id}`, { method: liked ? 'DELETE' : 'POST' });
    window.pitchToast(liked ? 'Removed from Liked Songs' : 'Added to Liked Songs');
  } catch (error) { window.pitchToast(error.message); }
}

export function getAudioElement() { return audio; }