/**
 * The new-order chime: two soft notes made with the Web Audio API, no file.
 *
 * Browsers keep audio silent until the page has had a tap or a click, so the
 * "Sound" switch (a click) is what creates the audio context; `unlock` again on
 * the next tap covers a reload with the switch already on. Anything that goes
 * wrong is ignored: a missing chime is never worth an error.
 *
 * The switch is remembered on this device only, and is off until turned on.
 */

const KEY = 'stomatalworld.orders.sound'
let context = null

export function soundWanted() {
  try {
    return localStorage.getItem(KEY) === 'on'
  } catch {
    return false
  }
}

export function rememberSound(on) {
  try {
    if (on) localStorage.setItem(KEY, 'on')
    else localStorage.removeItem(KEY)
  } catch {
    /* private mode: it just won't be remembered */
  }
}

/** Make (or wake) the audio context. Call from a tap or a click. */
export function unlock() {
  try {
    const Context = window.AudioContext || window.webkitAudioContext
    if (!Context) return
    if (!context) context = new Context()
    if (context.state === 'suspended') context.resume().catch(() => {})
  } catch {
    context = null
  }
}

/** Two rising notes, a little under half a second in all. */
export function chime() {
  try {
    if (!context) unlock()
    if (!context || context.state !== 'running') return
    const start = context.currentTime + 0.02
    for (const [offset, frequency] of [
      [0, 784], // G5
      [0.18, 1047], // C6
    ]) {
      const tone = context.createOscillator()
      const volume = context.createGain()
      tone.type = 'sine'
      tone.frequency.value = frequency
      volume.gain.setValueAtTime(0.0001, start + offset)
      volume.gain.exponentialRampToValueAtTime(0.18, start + offset + 0.02)
      volume.gain.exponentialRampToValueAtTime(0.0001, start + offset + 0.32)
      tone.connect(volume).connect(context.destination)
      tone.start(start + offset)
      tone.stop(start + offset + 0.34)
    }
  } catch {
    /* no sound, no fuss */
  }
}
