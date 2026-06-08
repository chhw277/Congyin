"""
音频下载器 - 从B站下载音频并转换格式
"""

import os
import re
import hashlib
import time
from pathlib import Path
from pydub import AudioSegment
from bilibili import get_video_info, get_audio_url, download_audio
from style_analyzer import get_audio_info, calculate_lofi_score

# 下载目录
MUSIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "BepInEx", "music")
DOWNLOAD_DIR = os.path.join(MUSIC_DIR, "downloaded")
FILTERED_DIR = os.path.join(MUSIC_DIR, "filtered")

# 支持的音频格式
SUPPORTED_FORMATS = {".mp3", ".wav", ".ogg", ".flac", ".aac", ".m4a", ".wma"}


def ensure_dirs():
    """确保目录存在"""
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    os.makedirs(FILTERED_DIR, exist_ok=True)


def sanitize_filename(name: str) -> str:
    """清理文件名"""
    # 移除非法字符
    name = re.sub(r'[<>:"/\\|?*]', "", name)
    # 限制长度
    if len(name) > 100:
        name = name[:100]
    return name.strip()


def convert_to_mp3(input_path: str, output_path: str) -> bool:
    """
    将音频转换为 MP3 格式

    Args:
        input_path: 输入文件路径
        output_path: 输出文件路径

    Returns:
        是否成功
    """
    try:
        audio = AudioSegment.from_file(input_path)
        audio.export(output_path, format="mp3", bitrate="192k")
        return True
    except Exception:
        return False


def download_from_bilibili(bvid: str, auto_filter: bool = True, min_score: int = 50) -> dict:
    """
    从B站下载音频

    Args:
        bvid: BV 号或链接
        auto_filter: 是否自动筛选 Lo-Fi 风格
        min_score: 最低 Lo-Fi 评分（0-100）

    Returns:
        下载结果
    """
    ensure_dirs()

    # 提取 BV 号
    from bilibili import extract_bvid
    extracted = extract_bvid(bvid)
    if extracted:
        bvid = extracted

    # 获取视频信息
    video_info = get_video_info(bvid)
    if "error" in video_info:
        return {"error": video_info["error"]}

    title = video_info.get("title", "unknown")
    author = video_info.get("owner", "unknown")
    safe_title = sanitize_filename(f"{author} - {title}")

    # 检查是否已下载
    existing = [f for f in os.listdir(DOWNLOAD_DIR) if f.startswith(safe_title)]
    if existing:
        return {
            "status": "already_exists",
            "file": existing[0],
            "title": title,
            "author": author,
        }

    # 获取音频 URL
    audio_info = get_audio_url(bvid, video_info.get("cid", 0))
    if "error" in audio_info:
        return {"error": audio_info["error"]}

    audio_url = audio_info.get("audio_url", "")
    if not audio_url:
        return {"error": "无法获取音频URL"}

    # 下载原始文件
    raw_ext = audio_info.get("format", "m4a")
    raw_path = os.path.join(DOWNLOAD_DIR, f"{safe_title}.{raw_ext}")

    success = download_audio(audio_url, raw_path)
    if not success:
        return {"error": "下载失败"}

    # 转换为 MP3
    mp3_path = os.path.join(DOWNLOAD_DIR, f"{safe_title}.mp3")
    if raw_ext != "mp3":
        if convert_to_mp3(raw_path, mp3_path):
            # 删除原始文件
            try:
                os.remove(raw_path)
            except OSError:
                pass
            final_path = mp3_path
        else:
            final_path = raw_path
    else:
        final_path = raw_path

    # Lo-Fi 风格分析
    lofi_result = calculate_lofi_score(final_path)
    score = lofi_result.get("total_score", 0)

    result = {
        "status": "downloaded",
        "file": os.path.basename(final_path),
        "title": title,
        "author": author,
        "bvid": bvid,
        "duration_sec": lofi_result.get("duration_sec", 0),
        "lofi_score": score,
        "lofi_recommendation": lofi_result.get("recommendation", ""),
        "bpm": lofi_result.get("bpm", 0),
    }

    # 自动筛选
    if auto_filter and score >= min_score:
        # 移动到筛选目录
        filtered_path = os.path.join(FILTERED_DIR, os.path.basename(final_path))
        try:
            os.rename(final_path, filtered_path)
            result["status"] = "filtered"
            result["moved_to"] = "filtered"
        except OSError:
            result["moved_to"] = "downloaded"
    elif auto_filter:
        result["status"] = "below_threshold"
        result["message"] = f"Lo-Fi 评分 {score} 低于阈值 {min_score}，保留在 downloaded 目录"

    return result


def get_downloaded_music() -> list:
    """获取已下载的音乐列表"""
    ensure_dirs()
    music_list = []

    for folder, category in [(DOWNLOAD_DIR, "downloaded"), (FILTERED_DIR, "filtered")]:
        if not os.path.exists(folder):
            continue
        for f in os.listdir(folder):
            ext = os.path.splitext(f)[1].lower()
            if ext not in SUPPORTED_FORMATS:
                continue

            path = os.path.join(folder, f)
            info = get_audio_info(path)
            music_list.append({
                "filename": f,
                "path": path,
                "category": category,
                "duration_sec": info.get("duration_sec", 0),
                "format": ext.lstrip("."),
                "size_kb": round(os.path.getsize(path) / 1024, 1),
            })

    return music_list


def delete_music(filename: str) -> bool:
    """删除音乐文件"""
    for folder in [DOWNLOAD_DIR, FILTERED_DIR]:
        path = os.path.join(folder, filename)
        if os.path.exists(path):
            os.remove(path)
            return True
    return False


def rescore_music(filename: str) -> dict:
    """重新评分音乐"""
    for folder in [DOWNLOAD_DIR, FILTERED_DIR]:
        path = os.path.join(folder, filename)
        if os.path.exists(path):
            return calculate_lofi_score(path)
    return {"error": "文件不存在"}
