import math
from pathlib import Path


SAMPLE_RATE = 44100
MIN_AUDIO_SECONDS = 5


class AudioAnalysisError(ValueError):
    pass


class AudioAnalysisUnavailable(RuntimeError):
    pass


def analyze_audio_file(path: Path) -> dict[str, float | int]:
    try:
        import essentia.standard as es
    except ImportError as exc:
        raise AudioAnalysisUnavailable("Essentia is not installed in the backend environment") from exc

    try:
        audio = es.MonoLoader(filename=str(path), sampleRate=SAMPLE_RATE)()
        duration_ms = round(len(audio) * 1000 / SAMPLE_RATE)
        if duration_ms < MIN_AUDIO_SECONDS * 1000:
            raise AudioAnalysisError(f"Audio must be at least {MIN_AUDIO_SECONDS} seconds long")
        if duration_ms > 60 * 60 * 1000:
            raise AudioAnalysisError("Audio must be no longer than 60 minutes")

        bpm, _, _, _, _ = es.RhythmExtractor2013(method="multifeature")(audio)
        rms_energy = float(es.RMS()(audio))
        if not math.isfinite(rms_energy) or rms_energy < 0.0001:
            raise AudioAnalysisError("The uploaded file is silent or too quiet to analyze")

        centroid_algorithm = es.SpectralCentroidTime(sampleRate=SAMPLE_RATE)
        centroid_total = 0.0
        frame_count = 0
        for frame in es.FrameGenerator(audio, frameSize=2048, hopSize=1024, startFromZero=True):
            centroid_total += float(centroid_algorithm(frame))
            frame_count += 1

        spectral_centroid = centroid_total / frame_count if frame_count else 0.0
        if not math.isfinite(float(bpm)) or bpm <= 0 or not math.isfinite(spectral_centroid):
            raise AudioAnalysisError("Essentia could not extract usable features from this audio")

        return {
            "duration_ms": duration_ms,
            "tempo": float(bpm),
            "energy": min(rms_energy, 1.0),
            "spectral_centroid": spectral_centroid,
        }
    except AudioAnalysisError:
        raise
    except (RuntimeError, ValueError, TypeError, IndexError) as exc:
        raise AudioAnalysisError("Essentia could not decode or analyze this file") from exc
