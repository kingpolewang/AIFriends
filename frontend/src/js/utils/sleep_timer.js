export function createSleepTimer({ onExpire, onChange = () => {}, now = () => Date.now(), schedule = setTimeout, unschedule = clearTimeout }) {
  let handle, deadline = 0, mode = 'off'
  function snapshot() { return { mode, deadline, remaining: mode === 'time' ? Math.max(0,Math.ceil((deadline-now())/1000)) : 0 } }
  function cancel() { unschedule(handle); handle = null; deadline = 0; mode = 'off'; onChange(snapshot()) }
  function expire() { if (mode === 'off') return; cancel(); onExpire() }
  function check() {
    unschedule(handle); handle = null
    if (mode === 'time' && now() >= deadline) { expire(); return }
    onChange(snapshot())
    if (mode === 'time') handle = schedule(check,Math.min(1000,Math.max(1,deadline-now())))
  }
  return {
    start(minutes) { const value=Number(minutes); if (!Number.isFinite(value) || value < 1 || value > 240) return false; cancel(); mode='time'; deadline=now()+Math.round(value*60000); check(); return true },
    afterTrack() { cancel(); mode='track'; onChange(snapshot()) },
    trackEnded() { if(mode==='track') { expire(); return true } return false },
    check, cancel, snapshot,
  }
}
