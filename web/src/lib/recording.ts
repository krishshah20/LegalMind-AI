const RATE = 16000 // what speech recognition works with

export class SilentRecording extends Error {}

/** One clear, evenly loud WAV file, whatever format this browser records in. */
export async function clearSpeech(recording: Blob): Promise<Blob> {
  const context = new AudioContext()
  let sound: AudioBuffer
  try {
    sound = await context.decodeAudioData(await recording.arrayBuffer())
  } catch {
    return recording // the server can still try the original
  } finally {
    void context.close()
  }
  const offline = new OfflineAudioContext(1, Math.max(1, Math.ceil(sound.duration * RATE)), RATE)
  const source = offline.createBufferSource()
  source.buffer = sound
  source.connect(offline.destination)
  source.start()
  const samples = (await offline.startRendering()).getChannelData(0)
  const peak = samples.reduce((most, one) => Math.max(most, Math.abs(one)), 0)
  if (peak < 0.004) throw new SilentRecording('No sound came from the microphone. Check in your browser which microphone it uses, then try again.')
  return wav(samples, Math.min(20, 0.9 / peak))
}

function wav(samples: Float32Array, gain: number): Blob {
  const view = new DataView(new ArrayBuffer(44 + samples.length * 2))
  const text = (at: number, word: string) => [...word].forEach((letter, i) => view.setUint8(at + i, letter.charCodeAt(0)))
  text(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  text(8, 'WAVEfmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, RATE, true)
  view.setUint32(28, RATE * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  text(36, 'data')
  view.setUint32(40, samples.length * 2, true)
  samples.forEach((one, i) => view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, one * gain)) * 32767, true))
  return new Blob([view], { type: 'audio/wav' })
}
