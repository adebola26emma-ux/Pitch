export class PlaybackQueue {
  tracks = [];
  index = -1;
  shuffle = false;
  repeat = 'off';
  played = new Set();

  set(tracks, startId = null) {
    this.tracks = [...tracks];
    this.index = startId == null ? (this.tracks.length ? 0 : -1) : this.tracks.findIndex((track) => track.id === startId);
    if (this.index < 0 && this.tracks.length) this.index = 0;
    this.played.clear();
  }
  add(track) { this.tracks.push(track); if (this.index < 0) this.index = 0; }
  current() { return this.tracks[this.index] || null; }
  next() {
    if (!this.tracks.length) return null;
    if (this.repeat === 'track') return this.current();
    if (this.shuffle && this.tracks.length > 1) {
      this.played.add(this.index);
      if (this.played.size >= this.tracks.length) this.played.clear();
      const candidates = this.tracks.map((_, index) => index).filter((index) => index !== this.index && !this.played.has(index));
      this.index = candidates[Math.floor(Math.random() * candidates.length)] ?? ((this.index + 1) % this.tracks.length);
    } else if (this.index < this.tracks.length - 1) this.index += 1;
    else if (this.repeat === 'queue') this.index = 0;
    else return null;
    return this.current();
  }
  previous() { if (this.index > 0) this.index -= 1; else if (this.repeat === 'queue' && this.tracks.length) this.index = this.tracks.length - 1; return this.current(); }
}