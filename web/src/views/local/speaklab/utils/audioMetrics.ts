export const AUDIO_BAND_COUNT = 16

/**
 * Extracts real-time RMS energy (0..1) and speech-weighted frequency bands (0..1)
 * from a live WebAudio AnalyserNode.
 */
export function sampleAnalyserAudio(
  analyser: AnalyserNode,
  freqBuf: Uint8Array<ArrayBuffer>,
  timeBuf: Uint8Array<ArrayBuffer>,
  rmsScale = 4.2,
): { rms: number; energy: number; bands: number[] } {
  analyser.getByteTimeDomainData(timeBuf)
  let sumSq = 0
  for (let i = 0; i < timeBuf.length; i++) {
    const norm = (timeBuf[i] - 128) / 128
    sumSq += norm * norm
  }
  const rms = Math.sqrt(sumSq / timeBuf.length)
  const energy = rms < 0.008 ? 0 : Math.min(1, rms * rmsScale)

  analyser.getByteFrequencyData(freqBuf)
  const binCount = freqBuf.length
  // Focus on vocal fundamental + formant spectrum (roughly bottom ~45% of Nyquist bins)
  const maxSpeechBin = Math.max(AUDIO_BAND_COUNT + 1, Math.floor(binCount * 0.45))
  const bands = new Array<number>(AUDIO_BAND_COUNT)

  for (let b = 0; b < AUDIO_BAND_COUNT; b++) {
    const t0 = b / AUDIO_BAND_COUNT
    const t1 = (b + 1) / AUDIO_BAND_COUNT
    // Slightly logarithmic bin spacing so lower vocal bands get finer resolution
    const startBin = 1 + Math.floor(Math.pow(t0, 1.35) * (maxSpeechBin - 1))
    const endBin = Math.max(
      startBin + 1,
      1 + Math.floor(Math.pow(t1, 1.35) * (maxSpeechBin - 1)),
    )

    let peak = 0
    for (let k = startBin; k < Math.min(binCount, endBin); k++) {
      if (freqBuf[k] > peak) peak = freqBuf[k]
    }
    const norm = peak / 255
    // Soft noise-floor gate so background hiss stays quiet
    bands[b] = norm < 0.045 ? 0 : Math.min(1, (norm - 0.045) / 0.82)
  }

  return { rms, energy, bands }
}

export function createSilentBands(): number[] {
  return new Array<number>(AUDIO_BAND_COUNT).fill(0)
}
