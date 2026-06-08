"""
Bilibili API client - 搜索视频、获取音频流
"""

import re
import json
import time
import hashlib
import urllib.parse
import requests

# B站 API 基础配置
SEARCH_API = "https://api.bilibili.com/x/web-interface/search/type"
VIDEO_INFO_API = "https://api.bilibili.com/x/web-interface/view"
PLAYURL_API = "https://api.bilibili.com/x/player/playurl"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

# 请求头
HEADERS = {
    "User-Agent": USER_AGENT,
    "Referer": "https://www.bilibili.com",
    "Accept": "application/json, text/plain, */*",
}


def extract_bvid(text: str) -> str | None:
    """从文本中提取 BV 号"""
    # 支持完整链接和纯 BV 号
    patterns = [
        r"(BV[a-zA-Z0-9]{10})",
        r"(av\d+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return None


def extract_av_number(text: str) -> int | None:
    """从 AV 号提取数字"""
    match = re.search(r"av(\d+)", text)
    if match:
        return int(match.group(1))
    return None


def search_videos(keyword: str, page: int = 1, page_size: int = 20) -> dict:
    """
    搜索B站视频（音乐区）

    Args:
        keyword: 搜索关键词
        page: 页码
        page_size: 每页数量

    Returns:
        包含视频列表的字典
    """
    params = {
        "search_type": "video",
        "keyword": keyword,
        "page": page,
        "pagesize": page_size,
        "order": "totalrank",  # 综合排序
        "tids": 3,  # 音乐区分类
    }

    try:
        resp = requests.get(SEARCH_API, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("code") != 0:
            return {"error": data.get("message", "搜索失败"), "results": []}

        results = []
        for item in data.get("data", {}).get("result", []):
            # 清理 HTML 标签
            title = re.sub(r"<[^>]+>", "", item.get("title", ""))
            results.append({
                "bvid": item.get("bvid", ""),
                "aid": item.get("aid", 0),
                "title": title,
                "author": item.get("author", ""),
                "duration": item.get("duration", "0:00"),
                "play": item.get("play", 0),
                "description": item.get("description", ""),
                "pic": item.get("pic", ""),
                "tag": item.get("tag", ""),
            })

        return {"results": results, "total": data.get("data", {}).get("numResults", 0)}

    except requests.RequestException as e:
        return {"error": str(e), "results": []}


def get_video_info(bvid: str) -> dict:
    """
    获取视频详细信息

    Args:
        bvid: BV 号或 AV 号

    Returns:
        视频信息字典
    """
    params = {}
    if bvid.startswith("BV"):
        params["bvid"] = bvid
    elif bvid.startswith("av"):
        params["aid"] = int(bvid[2:])
    else:
        params["bvid"] = bvid

    try:
        resp = requests.get(VIDEO_INFO_API, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("code") != 0:
            return {"error": data.get("message", "获取视频信息失败")}

        info = data.get("data", {})
        return {
            "bvid": info.get("bvid", ""),
            "aid": info.get("aid", 0),
            "title": info.get("title", ""),
            "desc": info.get("desc", ""),
            "owner": info.get("owner", {}).get("name", ""),
            "duration": info.get("duration", 0),
            "pic": info.get("pic", ""),
            "cid": info.get("cid", 0),
            "pages": [
                {
                    "cid": p.get("cid", 0),
                    "part": p.get("part", ""),
                    "duration": p.get("duration", 0),
                }
                for p in info.get("pages", [])
            ],
        }

    except requests.RequestException as e:
        return {"error": str(e)}


def get_audio_url(bvid: str, cid: int = 0) -> dict:
    """
    获取视频的音频流 URL

    Args:
        bvid: BV 号
        cid: 视频 CID（如果为 0 则自动获取）

    Returns:
        音频 URL 信息
    """
    # 先获取视频信息以拿到 cid
    if cid == 0:
        video_info = get_video_info(bvid)
        if "error" in video_info:
            return video_info
        if not video_info.get("pages"):
            return {"error": "视频没有分P"}
        cid = video_info["pages"][0]["cid"]

    # 获取音频流
    params = {
        "bvid": bvid if bvid.startswith("BV") else "",
        "cid": cid,
        "fnval": 16,  # 获取音频流
        "qn": 64,
    }
    if bvid.startswith("av"):
        params["avid"] = int(bvid[2:])
        params["bvid"] = ""

    try:
        resp = requests.get(PLAYURL_API, params=params, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        if data.get("code") != 0:
            return {"error": data.get("message", "获取音频流失败")}

        dash = data.get("data", {}).get("dash", {})
        audio_streams = dash.get("audio", [])

        if not audio_streams:
            # 尝试直接获取 durl
            durls = data.get("data", {}).get("durl", [])
            if durls:
                return {"audio_url": durls[0].get("url", ""), "format": "mp4"}
            return {"error": "未找到音频流"}

        # 选择最高质量的音频流
        best_audio = max(audio_streams, key=lambda x: x.get("bandwidth", 0))

        return {
            "audio_url": best_audio.get("baseUrl", "") or best_audio.get("base_url", ""),
            "backup_url": best_audio.get("backupUrl", []) or best_audio.get("backup_url", []),
            "bandwidth": best_audio.get("bandwidth", 0),
            "codecs": best_audio.get("codecs", ""),
            "format": "m4a",
        }

    except requests.RequestException as e:
        return {"error": str(e)}


def download_audio(audio_url: str, save_path: str) -> bool:
    """
    下载音频文件

    Args:
        audio_url: 音频流 URL
        save_path: 保存路径

    Returns:
        是否成功
    """
    headers = {
        **HEADERS,
        "Range": "bytes=0-",
    }

    try:
        resp = requests.get(audio_url, headers=headers, stream=True, timeout=30)
        resp.raise_for_status()

        with open(save_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)

        return True

    except requests.RequestException:
        return False
