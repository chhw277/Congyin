# BiliMusic Plugin

BepInEx 插件，为 **Chill with You Lo-Fi Story** 游戏添加 B 站音乐搜索、下载和播放功能。

## 功能

- **🎵 独立播放器** — 不替换游戏原声，独立播放音乐
- **🔍 B 站搜索** — 通过 Python 后端搜索 B 站音乐区
- **📥 一键下载** — 自动下载并转码为 MP3，Lo-Fi 风格评分筛选
- **📂 本地导入** — 导入本地音乐文件（mp3/wav/ogg/flac/aac/m4a）
- **✨ Lo-Fi 筛选** — 自动分析 BPM、频谱，筛选适合 Lo-Fi 场景的音乐

## 使用

### 1. 启动 Python 后端

```bash
cd bili-music-backend
uv venv --python 3.12
uv pip install --index-url https://mirrors.aliyun.com/pypi/simple/ flask flask-cors pydub numpy requests
.venv/Scripts/python.exe server.py
```

### 2. 启动游戏

将 `BiliMusicPlugin.dll` 放入 `BepInEx/plugins/` 目录，启动游戏后按 **F9** 打开面板。

## 编译

需要 .NET 8 SDK：

```bash
dotnet build -c Release
```

## 技术栈

- **插件**: C# + BepInEx 5 + Unity IMGUI
- **后端**: Python + Flask + pydub + numpy
- **API**: localhost:18900
