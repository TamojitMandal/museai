import math
import wave
from array import array

from app.audio_analysis import analyze_audio_file


def test_essentia_extracts_tempo_energy_and_spectral_centroid(tmp_path):
    sample_rate = 44100
    sample_count = sample_rate * 20
    samples = array(
        "h",
        (
            int(12000 * math.sin(2 * math.pi * 440 * index / sample_rate))
            for index in range(sample_count)
        ),
    )
    audio_path = tmp_path / "440hz.wav"
    with wave.open(str(audio_path), "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(sample_rate)
        audio_file.writeframes(samples.tobytes())

    features = analyze_audio_file(audio_path)

    assert features["duration_ms"] == 20000
    assert 0 < features["tempo"] < 300
    assert 0.1 < features["energy"] < 0.4
    assert 400 < features["spectral_centroid"] < 480
    assert features["spectral_bandwidth"] > 0
    assert len(features["mfcc"]) == 13
    assert len(features["chroma"]) == 12
