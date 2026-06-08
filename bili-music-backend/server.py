"""
BiliMusic 后端服务
为游戏 BepInEx 插件提供 HTTP API
"""

import os
import sys
import json
from flask import Flask, request, jsonify
from flask_cors import CORS

from bilibili import search_videos, get_video_info, get_audio_url, extract_bvid
from audio_downloader import (
    download_from_bilibili,
    get_downloaded_music,
    delete_music,
    rescore_music,
    ensure_dirs,
)
from style_analyzer import calculate_lofi_score, get_audio_info

app = Flask(__name__)
CORS(app)

# 配置
CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
DEFAULT_CONFIG = {
    "min_lofi_score": 50,
    "auto_filter": True,
    "max_download_count": 100,
    "server_port": 18900,
}


def load_config() -> dict:
    """加载配置"""
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return {**DEFAULT_CONFIG, **json.load(f)}
        except (json.JSONDecodeError, IOError):
            pass
    return DEFAULT_CONFIG.copy()


def save_config(config: dict):
    """保存配置"""
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


# ============ API 路由 ============


@app.route("/api/status", methods=["GET"])
def status():
    """服务状态"""
    music = get_downloaded_music()
    config = load_config()
    return jsonify({
        "status": "running",
        "downloaded_count": len([m for m in music if m["category"] == "downloaded"]),
        "filtered_count": len([m for m in music if m["category"] == "filtered"]),
        "config": config,
    })


@app.route("/api/search", methods=["GET"])
def search():
    """搜索B站音乐"""
    keyword = request.args.get("q", "")
    page = int(request.args.get("page", 1))
    page_size = int(request.args.get("page_size", 20))

    if not keyword:
        return jsonify({"error": "请输入搜索关键词"}), 400

    result = search_videos(keyword, page, page_size)
    return jsonify(result)


@app.route("/api/video/<bvid>", methods=["GET"])
def video_info(bvid):
    """获取视频信息"""
    result = get_video_info(bvid)
    return jsonify(result)


@app.route("/api/download", methods=["POST"])
def download():
    """下载B站音频"""
    data = request.get_json() or {}
    bvid = data.get("bvid", "")
    auto_filter = data.get("auto_filter", load_config()["auto_filter"])
    min_score = data.get("min_score", load_config()["min_lofi_score"])

    if not bvid:
        return jsonify({"error": "请提供 BV 号或链接"}), 400

    result = download_from_bilibili(bvid, auto_filter, min_score)
    return jsonify(result)


@app.route("/api/music", methods=["GET"])
def music_list():
    """获取已下载音乐列表"""
    music = get_downloaded_music()
    return jsonify({"music": music, "total": len(music)})


@app.route("/api/music/<filename>", methods=["DELETE"])
def delete_music_file(filename):
    """删除音乐文件"""
    if delete_music(filename):
        return jsonify({"status": "deleted"})
    return jsonify({"error": "文件不存在"}), 404


@app.route("/api/music/<filename>/score", methods=["GET"])
def score_music(filename):
    """获取音乐的 Lo-Fi 评分"""
    result = rescore_music(filename)
    return jsonify(result)


@app.route("/api/analyze", methods=["POST"])
def analyze():
    """分析本地音频文件"""
    data = request.get_json() or {}
    file_path = data.get("path", "")

    if not file_path or not os.path.exists(file_path):
        return jsonify({"error": "文件不存在"}), 400

    result = calculate_lofi_score(file_path)
    return jsonify(result)


@app.route("/api/config", methods=["GET"])
def get_config():
    """获取配置"""
    return jsonify(load_config())


@app.route("/api/config", methods=["POST"])
def update_config():
    """更新配置"""
    data = request.get_json() or {}
    config = load_config()

    for key in ["min_lofi_score", "auto_filter", "max_download_count"]:
        if key in data:
            config[key] = data[key]

    save_config(config)
    return jsonify(config)


@app.route("/api/batch_download", methods=["POST"])
def batch_download():
    """批量下载（搜索 + 自动筛选）"""
    data = request.get_json() or {}
    keyword = data.get("keyword", "")
    count = int(data.get("count", 5))
    min_score = int(data.get("min_score", load_config()["min_lofi_score"]))

    if not keyword:
        return jsonify({"error": "请输入搜索关键词"}), 400

    # 搜索
    search_result = search_videos(keyword, page_size=min(count * 2, 30))
    if "error" in search_result:
        return jsonify(search_result)

    results = []
    downloaded = 0

    for video in search_result.get("results", []):
        if downloaded >= count:
            break

        bvid = video.get("bvid", "")
        if not bvid:
            continue

        result = download_from_bilibili(bvid, auto_filter=True, min_score=min_score)
        results.append(result)

        if result.get("status") in ("downloaded", "filtered"):
            downloaded += 1

    return jsonify({
        "results": results,
        "downloaded": downloaded,
        "target": count,
    })


@app.route("/api/music_folder", methods=["GET"])
def music_folder():
    """获取音乐文件夹路径"""
    from audio_downloader import MUSIC_DIR, FILTERED_DIR, DOWNLOAD_DIR
    return jsonify({
        "music_dir": os.path.abspath(MUSIC_DIR),
        "download_dir": os.path.abspath(DOWNLOAD_DIR),
        "filtered_dir": os.path.abspath(FILTERED_DIR),
    })


def main():
    """启动服务"""
    ensure_dirs()
    config = load_config()
    port = config.get("server_port", 18900)

    print(f"""
╔══════════════════════════════════════════╗
║   BiliMusic 后端服务                      ║
║   Chill with You Lo-Fi Story 音乐插件     ║
╠══════════════════════════════════════════╣
║   API 地址: http://localhost:{port}        ║
║   状态:     http://localhost:{port}/api/status ║
║   搜索:     http://localhost:{port}/api/search?q=lofi ║
╚══════════════════════════════════════════╝
    """)

    app.run(host="127.0.0.1", port=port, debug=False)


if __name__ == "__main__":
    main()
