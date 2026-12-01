import math
from pathlib import Path


SAMPLE_RATE = 44100
MIN_AUDIO_SECONDS = 5


class AudioAnalysisError(ValueError):
    pass


class AudioAnalysisUnavailable(RuntimeError):
    pass


def analyze_audio_file(path: Path) -> dict[str, float | int | list[float]]:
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
        windowing = es.Windowing(type="hann")
        spectrum_algorithm = es.Spectrum()
        mfcc_algorithm = es.MFCC(inputSize=1025, numberCoefficients=13)
        peak_algorithm = es.SpectralPeaks(sampleRate=SAMPLE_RATE, maxPeaks=100)
        hpcp_algorithm = es.HPCP(size=12)
        centroid_total = 0.0
        bandwidth_total = 0.0
        frame_count = 0
        feature_frame_count = 0
        mfcc_total = [0.0] * 13
        chroma_total = [0.0] * 12
        for frame in es.FrameGenerator(audio, frameSize=2048, hopSize=1024, startFromZero=True):
            centroid_total += float(centroid_algorithm(frame))
            spectrum = spectrum_algorithm(windowing(frame))
            magnitude_total = sum(float(value) for value in spectrum)
            if magnitude_total > 0:
                frame_centroid = sum(
                    index * SAMPLE_RATE / 2048 * float(magnitude)
                    for index, magnitude in enumerate(spectrum)
                ) / magnitude_total
                bandwidth_total += math.sqrt(
                    sum(
                        float(magnitude) * (index * SAMPLE_RATE / 2048 - frame_centroid) ** 2
                        for index, magnitude in enumerate(spectrum)
                    ) / magnitude_total
                )
                _, coefficients = mfcc_algorithm(spectrum)
                frequencies, magnitudes = peak_algorithm(spectrum)
                chroma = hpcp_algorithm(frequencies, magnitudes)
                for index, value in enumerate(coefficients):
                    mfcc_total[index] += float(value)
                for index, value in enumerate(chroma):
                    chroma_total[index] += float(value)
                feature_frame_count += 1
            frame_count += 1

        spectral_centroid = centroid_total / frame_count if frame_count else 0.0
        spectral_bandwidth = bandwidth_total / frame_count if frame_count else 0.0
        mfcc_features = [value / feature_frame_count for value in mfcc_total] if feature_frame_count else []
        chroma_features = [value / feature_frame_count for value in chroma_total] if feature_frame_count else []
        if (
            not math.isfinite(float(bpm))
            or bpm <= 0
            or not math.isfinite(spectral_centroid)
            or not math.isfinite(spectral_bandwidth)
            or not all(math.isfinite(value) for value in mfcc_features + chroma_features)
        ):
            raise AudioAnalysisError("Essentia could not extract usable features from this audio")

        return {
            "duration_ms": duration_ms,
            "tempo": float(bpm),
            "energy": min(rms_energy, 1.0),
            "spectral_centroid": spectral_centroid,
            "spectral_bandwidth": spectral_bandwidth,
            "mfcc": mfcc_features,
            "chroma": chroma_features,
        }
    except AudioAnalysisError:
        raise
    except (RuntimeError, ValueError, TypeError, IndexError) as exc:
        raise AudioAnalysisError("Essentia could not decode or analyze this file") from exc
