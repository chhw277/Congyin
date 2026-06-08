"""
Lo-Fi 音乐风格分析器
分析音频的 BPM、频谱特征，判断是否符合 Lo-Fi 风格
"""

import os
import struct
import wave
import math
from pydub import AudioSegment
import numpy as np

# Lo-Fi 风格参数范围
LOFI_BPM_RANGE = (55, 100)  # Lo-Fi 典型 BPM 范围
LOFI_DURATION_RANGE = (30, 600)  # 30秒到10分钟


def get_audio_info(file_path: str) -> dict:
    """
    获取音频文件基本信息

    Args:
        file_path: 音频文件路径

    Returns:
        音频信息字典
    """
    try:
        audio = AudioSegment.from_file(file_path)
        return {
            "duration_ms": len(audio),
            "duration_sec": len(audio) / 1000,
            "channels": audio.channels,
            "sample_rate": audio.frame_rate,
            "sample_width": audio.sample_width,
            "bitrate": os.path.getsize(file_path) * 8 / (len(audio) / 1000) if len(audio) > 0 else 0,
            "format": os.path.splitext(file_path)[1].lstrip("."),
        }
    except Exception as e:
        return {"error": str(e)}


def estimate_bpm(file_path: str) -> float:
    """
    估算音频的 BPM（节拍检测）

    使用简易的能量包络峰值检测方法

    Args:
        file_path: 音频文件路径

    Returns:
        估算的 BPM 值
    """
    try:
        audio = AudioSegment.from_file(file_path)

        # 转为单声道，降低采样率以加速处理
        audio = audio.set_channels(1).set_frame_rate(22050)

        # 只取前30秒分析
        max_samples = 22050 * 30
        samples = np.array(audio.get_array_of_samples(), dtype=np.float32)
        if len(samples) > max_samples:
            samples = samples[:max_samples]

        if len(samples) < 22050:  # 太短
            return 0.0

        # 计算能量包络（每帧 RMS 能量）
        frame_size = 1024
        hop_size = 512
        energies = []
        for i in range(0, len(samples) - frame_size, hop_size):
            frame = samples[i : i + frame_size]
            energy = np.sqrt(np.mean(frame ** 2))
            energies.append(energy)

        energies = np.array(energies)

        if len(energies) < 10:
            return 0.0

        # 计算能量差异（正向差异 = 节拍位置）
        diff = np.diff(energies)
        diff[diff < 0] = 0

        # 自相关分析找周期
        # 限制 BPM 范围 40-200
        min_lag = int(60.0 / 200.0 * (22050 / hop_size))  # 200 BPM
        max_lag = int(60.0 / 40.0 * (22050 / hop_size))   # 40 BPM

        if max_lag >= len(diff):
            return 0.0

        # 自相关
        correlation = np.correlate(diff, diff, mode="full")
        correlation = correlation[len(correlation) // 2:]

        if len(correlation) <= max_lag:
            return 0.0

        # 在有效范围内找峰值
        search_range = correlation[min_lag : max_lag + 1]
        if len(search_range) == 0:
            return 0.0

        peak_idx = np.argmax(search_range) + min_lag
        bpm = 60.0 / (peak_idx * hop_size / 22050.0)

        # 如果 BPM 太高，减半
        while bpm > 160:
            bpm /= 2
        # 如果 BPM 太低，加倍
        while bpm < 40:
            bpm *= 2

        return round(bpm, 1)

    except Exception:
        return 0.0


def analyze_spectrum(file_path: str) -> dict:
    """
    分析音频频谱特征

    Args:
        file_path: 音频文件路径

    Returns:
        频谱特征字典
    """
    try:
        audio = AudioSegment.from_file(file_path)
        audio = audio.set_channels(1).set_frame_rate(22050)

        # 取前15秒
        max_samples = 22050 * 15
        samples = np.array(audio.get_array_of_samples(), dtype=np.float32)
        if len(samples) > max_samples:
            samples = samples[:max_samples]

        if len(samples) < 2048:
            return {"error": "音频太短"}

        # FFT 频谱分析
        fft = np.fft.rfft(samples)
        magnitude = np.abs(fft)
        freqs = np.fft.rfftfreq(len(samples), 1.0 / 22050)

        # 计算各频段能量
        def band_energy(low, high):
            mask = (freqs >= low) & (freqs < high)
            return np.mean(magnitude[mask]) if np.any(mask) else 0

        sub_bass = band_energy(20, 60)       # 超低频
        bass = band_energy(60, 250)           # 低频
        low_mid = band_energy(250, 500)       # 中低频
        mid = band_energy(500, 2000)          # 中频
        high_mid = band_energy(2000, 4000)    # 中高频
        high = band_energy(4000, 8000)        # 高频
        very_high = band_energy(8000, 11000)  # 超高频

        total_energy = sub_bass + bass + low_mid + mid + high_mid + high + very_high
        if total_energy == 0:
            return {"error": "无法分析频谱"}

        # 归一化
        return {
            "sub_bass_pct": round(sub_bass / total_energy * 100, 1),
            "bass_pct": round(bass / total_energy * 100, 1),
            "low_mid_pct": round(low_mid / total_energy * 100, 1),
            "mid_pct": round(mid / total_energy * 100, 1),
            "high_mid_pct": round(high_mid / total_energy * 100, 1),
            "high_pct": round(high / total_energy * 100, 1),
            "very_high_pct": round(very_high / total_energy * 100, 1),
            # Lo-Fi 特征: 低频温暖 + 高频衰减
            "warmth": round((sub_bass + bass) / total_energy * 100, 1),
            "brightness": round((high + very_high) / total_energy * 100, 1),
        }

    except Exception as e:
        return {"error": str(e)}


def calculate_lofi_score(file_path: str) -> dict:
    """
    计算音频的 Lo-Fi 风格匹配评分

    评分维度:
    1. BPM (30分) - 在 Lo-Fi 范围内得分
    2. 时长 (10分) - 30s-10min 得分
    3. 温暖度 (30分) - 低频占比高得分
    4. 明亮度 (20分) - 高频衰减得分
    5. 格式质量 (10分) - 采样率/位深

    Args:
        file_path: 音频文件路径

    Returns:
        包含总分和各维度分数的字典
    """
    result = {
        "total_score": 0,
        "bpm_score": 0,
        "duration_score": 0,
        "warmth_score": 0,
        "brightness_score": 0,
        "quality_score": 0,
        "bpm": 0,
        "duration_sec": 0,
        "recommendation": "",
    }

    # 获取音频信息
    info = get_audio_info(file_path)
    if "error" in info:
        result["error"] = info["error"]
        return result

    duration = info["duration_sec"]
    result["duration_sec"] = duration

    # 1. 时长评分 (10分)
    if LOFI_DURATION_RANGE[0] <= duration <= LOFI_DURATION_RANGE[1]:
        result["duration_score"] = 10
    elif 15 <= duration < LOFI_DURATION_RANGE[0]:
        result["duration_score"] = 5
    elif duration > LOFI_DURATION_RANGE[1]:
        result["duration_score"] = max(0, 10 - (duration - LOFI_DURATION_RANGE[1]) / 60)
    else:
        result["duration_score"] = 0

    # 2. BPM 评分 (30分)
    bpm = estimate_bpm(file_path)
    result["bpm"] = bpm
    if bpm > 0:
        if LOFI_BPM_RANGE[0] <= bpm <= LOFI_BPM_RANGE[1]:
            result["bpm_score"] = 30
        elif 45 <= bpm < LOFI_BPM_RANGE[0]:
            result["bpm_score"] = 20
        elif LOFI_BPM_RANGE[1] < bpm <= 120:
            result["bpm_score"] = 15
        else:
            result["bpm_score"] = 5

    # 3-4. 频谱分析
    spectrum = analyze_spectrum(file_path)
    if "error" not in spectrum:
        warmth = spectrum.get("warmth", 0)
        brightness = spectrum.get("brightness", 0)

        # 温暖度评分 (30分): Lo-Fi 特点是低频温暖
        # 理想温暖度: 30-60%
        if 25 <= warmth <= 65:
            result["warmth_score"] = 30
        elif 15 <= warmth < 25:
            result["warmth_score"] = 20
        elif 65 < warmth <= 80:
            result["warmth_score"] = 20
        else:
            result["warmth_score"] = 10

        # 明亮度评分 (20分): Lo-Fi 特点是高频柔和衰减
        # 理想明亮度: 5-20%
        if 3 <= brightness <= 25:
            result["brightness_score"] = 20
        elif brightness < 3:
            result["brightness_score"] = 15  # 太暗
        elif 25 < brightness <= 40:
            result["brightness_score"] = 10  # 太亮
        else:
            result["brightness_score"] = 5

    # 5. 格式质量评分 (10分)
    sample_rate = info.get("sample_rate", 0)
    sample_width = info.get("sample_width", 0)
    if sample_rate >= 44100 and sample_width >= 2:
        result["quality_score"] = 10
    elif sample_rate >= 22050:
        result["quality_score"] = 7
    else:
        result["quality_score"] = 3

    # 总分
    result["total_score"] = (
        result["bpm_score"]
        + result["duration_score"]
        + result["warmth_score"]
        + result["brightness_score"]
        + result["quality_score"]
    )

    # 推荐等级
    score = result["total_score"]
    if score >= 80:
        result["recommendation"] = "perfect"
    elif score >= 60:
        result["recommendation"] = "good"
    elif score >= 40:
        result["recommendation"] = "acceptable"
    else:
        result["recommendation"] = "not_recommended"

    return result
