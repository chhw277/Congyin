using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using BepInEx;
using BepInEx.Configuration;
using UnityEngine;
using UnityEngine.Networking;

namespace BiliMusicPlugin
{
    [BepInPlugin("com.bilimusic.plugin", "BiliMusic Plugin", "1.0.0")]
    public class BiliMusicPlugin : BaseUnityPlugin
    {
        // 配置
        private ConfigEntry<string> cfgServerUrl;
        private ConfigEntry<KeyCode> cfgToggleKey;
        private ConfigEntry<int> cfgMinScore;

        // UI
        private bool showWindow = false;
        private Rect winRect = new Rect(30, 30, 480, 580);
        private int curTab = 0; // 0=播放 1=搜索 2=库 3=导入
        private Vector2 scrollPos;

        // 服务
        private bool serverOnline = false;

        // 搜索
        private string searchInput = "";
        private List<SearchResult> searchResults = new List<SearchResult>();
        private bool isSearching = false;
        private int searchPage = 1;

        // 音乐库
        private List<MusicItem> musicList = new List<MusicItem>();
        private bool isLoading = false;

        // 导入
        private string importPath = "";

        // 下载
        private bool isDownloading = false;

        // 播放器
        private AudioSource audioSource;
        private MusicItem curTrack;
        private bool isPlaying = false;
        private float volume = 0.7f;
        private float progress = 0f;
        private float duration = 0f;
        private bool loop = true;
        private Dictionary<string, AudioClip> clipCache = new Dictionary<string, AudioClip>();

        // 样式
        private GUIStyle styleHeader;
        private GUIStyle styleSubHeader;
        private GUIStyle styleTrack;
        private GUIStyle styleActive;
        private bool stylesReady = false;

        // 状态
        private string statusMsg = "";
        private float statusTimer = 0;

        private void Awake()
        {
            cfgServerUrl = Config.Bind("Server", "Url", "http://localhost:18900", "后端服务地址");
            cfgToggleKey = Config.Bind("UI", "ToggleKey", KeyCode.F9, "打开/关闭面板快捷键");
            cfgMinScore = Config.Bind("Filter", "MinLofiScore", 50, "Lo-Fi 最低评分");

            var go = new GameObject("BiliMusic_Audio");
            go.transform.SetParent(transform);
            audioSource = go.AddComponent<AudioSource>();
            audioSource.playOnAwake = false;
            audioSource.loop = true;
            audioSource.volume = volume;

            Logger.LogInfo("BiliMusic Plugin loaded. Press F8 to open.");
            StartCoroutine(CheckServer());
        }

        private void Update()
        {
            if (Input.GetKeyDown(cfgToggleKey.Value))
                showWindow = !showWindow;

            if (isPlaying && audioSource.clip != null)
                progress = audioSource.time;

            if (statusTimer > 0f)
            {
                statusTimer -= Time.deltaTime;
                if (statusTimer <= 0f) statusMsg = "";
            }
        }

        private void OnDestroy()
        {
            if (audioSource != null) audioSource.Stop();
            foreach (var kv in clipCache)
                if (kv.Value != null) Destroy(kv.Value);
        }

        // ======================== GUI ========================

        private void InitStyles()
        {
            if (stylesReady) return;
            styleHeader = new GUIStyle(GUI.skin.label);
            styleHeader.fontSize = 15;
            styleHeader.fontStyle = FontStyle.Bold;
            styleHeader.normal.textColor = new Color(0.85f, 0.65f, 1f);

            styleSubHeader = new GUIStyle(GUI.skin.label);
            styleSubHeader.fontSize = 12;
            styleSubHeader.fontStyle = FontStyle.Bold;
            styleSubHeader.normal.textColor = new Color(0.7f, 0.85f, 1f);

            styleTrack = new GUIStyle(GUI.skin.label);
            styleTrack.fontSize = 11;
            styleTrack.wordWrap = true;
            styleTrack.normal.textColor = Color.white;

            styleActive = new GUIStyle(styleTrack);
            styleActive.normal.textColor = new Color(0.4f, 1f, 0.7f);

            stylesReady = true;
        }

        private void OnGUI()
        {
            if (!showWindow) return;
            InitStyles();
            GUI.backgroundColor = new Color(0.08f, 0.08f, 0.12f, 0.95f);
            winRect = GUI.Window(77001, winRect, DrawWindow, "BiliMusic");
        }

        private void DrawWindow(int id)
        {
            GUILayout.BeginVertical();

            // 顶部
            GUILayout.BeginHorizontal();
            var oc = GUI.contentColor;
            GUI.contentColor = serverOnline ? Color.green : Color.red;
            GUILayout.Label(serverOnline ? "● 已连接" : "● 离线", GUILayout.Width(60));
            GUI.contentColor = oc;
            GUILayout.FlexibleSpace();
            GUILayout.Label("库: " + musicList.Count.ToString() + " 首", GUILayout.Width(80));
            GUILayout.EndHorizontal();

            // 标签
            GUILayout.BeginHorizontal();
            if (TabBtn("▶ 播放", 0)) curTab = 0;
            if (TabBtn("搜索", 1)) curTab = 1;
            if (TabBtn("库", 2)) curTab = 2;
            if (TabBtn("导入", 3)) curTab = 3;
            GUILayout.EndHorizontal();
            GUILayout.Space(4);

            if (curTab == 0) DrawPlayerTab();
            else if (curTab == 1) DrawSearchTab();
            else if (curTab == 2) DrawLibraryTab();
            else if (curTab == 3) DrawImportTab();

            if (!string.IsNullOrEmpty(statusMsg))
            {
                var gc = GUI.color;
                GUI.color = new Color(1f, 1f, 0.6f);
                GUILayout.Label(statusMsg);
                GUI.color = gc;
            }

            GUILayout.EndVertical();
            GUI.DragWindow();
        }

        private bool TabBtn(string label, int idx)
        {
            var ob = GUI.backgroundColor;
            if (curTab == idx) GUI.backgroundColor = new Color(0.3f, 0.3f, 0.5f);
            bool clicked = GUILayout.Button(label, GUILayout.Height(26));
            GUI.backgroundColor = ob;
            return clicked;
        }

        // ---- 播放器 ----

        private void DrawPlayerTab()
        {
            GUILayout.BeginVertical("box");

            if (curTrack != null)
            {
                string name = curTrack.filename;
                if (name.Length > 50) name = name.Substring(0, 47) + "...";
                GUILayout.Label("♪ " + name, styleSubHeader);
            }
            else
            {
                GUILayout.Label("♪ 未播放", styleSubHeader);
            }

            // 进度条
            if (duration > 0f)
            {
                GUILayout.BeginHorizontal();
                GUILayout.Label(FmtTime(progress), GUILayout.Width(40));
                float p = progress / duration;
                float np = GUILayout.HorizontalSlider(p, 0f, 1f);
                if (Mathf.Abs(np - p) > 0.02f)
                    audioSource.time = np * duration;
                GUILayout.Label(FmtTime(duration), GUILayout.Width(40));
                GUILayout.EndHorizontal();
            }

            // 控制
            GUILayout.BeginHorizontal();
            if (SmallBtn(isPlaying ? "⏸" : "▶", 40)) TogglePlay();
            if (SmallBtn("⏹", 30)) StopPlay();
            if (SmallBtn("⏭", 30)) NextTrack();
            GUILayout.Space(10);
            GUILayout.Label("音量", GUILayout.Width(30));
            volume = GUILayout.HorizontalSlider(volume, 0f, 1f, GUILayout.Width(80));
            audioSource.volume = volume;
            if (SmallBtn(loop ? "循环开" : "循环关", 50))
            {
                loop = !loop;
                audioSource.loop = loop;
            }
            GUILayout.EndHorizontal();

            GUILayout.EndVertical();

            // 快速列表
            GUILayout.Space(6);
            GUILayout.Label("快速播放", styleSubHeader);
            scrollPos = GUILayout.BeginScrollView(scrollPos, GUILayout.Height(250));

            var filtered = musicList.Where(m => m.category == "filtered").ToList();
            if (filtered.Count > 0)
            {
                GUILayout.Label("精选", styleSubHeader);
                foreach (var m in filtered) DrawTrackRow(m);
            }

            var others = musicList.Where(m => m.category == "downloaded").ToList();
            if (others.Count > 0)
            {
                GUILayout.Label("其他", styleSubHeader);
                foreach (var m in others) DrawTrackRow(m);
            }

            if (musicList.Count == 0)
                GUILayout.Label("  音乐库为空，请先搜索下载或导入");

            GUILayout.EndScrollView();
        }

        private void DrawTrackRow(MusicItem item)
        {
            bool isCur = curTrack != null && curTrack.filename == item.filename;
            var st = isCur ? styleActive : styleTrack;
            string icon = (isCur && isPlaying) ? "▶" : "♪";

            GUILayout.BeginHorizontal();
            string dn = item.filename;
            if (dn.Length > 38) dn = dn.Substring(0, 35) + "...";
            GUILayout.Label(icon + " " + dn, st, GUILayout.Width(300));
            GUILayout.Label(item.duration_sec.ToString("F0") + "s", GUILayout.Width(35));
            if (SmallBtn("播放", 36)) StartCoroutine(PlayLocal(item));
            if (SmallBtn("X", 22)) StartCoroutine(DeleteMusic(item.filename));
            GUILayout.EndHorizontal();
        }

        // ---- 搜索 ----

        private void DrawSearchTab()
        {
            GUILayout.BeginHorizontal();
            searchInput = GUILayout.TextField(searchInput, GUILayout.Height(26));
            if (GUILayout.Button("搜索", GUILayout.Width(50), GUILayout.Height(26)))
            {
                if (!string.IsNullOrEmpty(searchInput))
                    StartCoroutine(DoSearch(searchInput));
            }
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            if (GUILayout.Button("lofi hip hop", GUILayout.Height(22)))
                StartCoroutine(DoSearch("lofi hip hop"));
            if (GUILayout.Button("治愈钢琴", GUILayout.Height(22)))
                StartCoroutine(DoSearch("治愈钢琴"));
            if (GUILayout.Button("深夜电台", GUILayout.Height(22)))
                StartCoroutine(DoSearch("深夜电台"));
            if (GUILayout.Button("jazz hiphop", GUILayout.Height(22)))
                StartCoroutine(DoSearch("jazz hiphop"));
            GUILayout.EndHorizontal();

            if (isSearching) GUILayout.Label("搜索中...");

            scrollPos = GUILayout.BeginScrollView(scrollPos, GUILayout.Height(310));
            foreach (var r in searchResults)
            {
                GUILayout.BeginVertical("box");
                string title = r.title;
                if (title.Length > 40) title = title.Substring(0, 37) + "...";
                GUILayout.Label(title, styleTrack);
                GUILayout.BeginHorizontal();
                string info = "👤 " + r.author + "  ⏱ " + r.duration + "  ▶ " + r.play.ToString();
                GUILayout.Label(info, GUILayout.Width(320));
                GUILayout.FlexibleSpace();
                if (SmallBtn("下载", 44)) StartCoroutine(DownloadBili(r.bvid));
                GUILayout.EndHorizontal();
                GUILayout.EndVertical();
            }
            GUILayout.EndScrollView();

            if (searchResults.Count > 0)
            {
                GUILayout.BeginHorizontal();
                if (searchPage > 1 && SmallBtn("上一页", 55))
                {
                    searchPage--;
                    StartCoroutine(DoSearch(searchInput, searchPage));
                }
                GUILayout.Label("第 " + searchPage.ToString() + " 页");
                if (SmallBtn("下一页", 55))
                {
                    searchPage++;
                    StartCoroutine(DoSearch(searchInput, searchPage));
                }
                GUILayout.EndHorizontal();
            }
        }

        // ---- 音乐库 ----

        private void DrawLibraryTab()
        {
            GUILayout.BeginHorizontal();
            if (SmallBtn("刷新", 45)) StartCoroutine(LoadMusic());
            if (SmallBtn("打开目录", 60)) OpenFolder();
            GUILayout.EndHorizontal();

            if (isLoading) { GUILayout.Label("加载中..."); return; }

            scrollPos = GUILayout.BeginScrollView(scrollPos, GUILayout.Height(370));

            var filtered = musicList.Where(m => m.category == "filtered").ToList();
            var downloaded = musicList.Where(m => m.category == "downloaded").ToList();

            if (filtered.Count > 0)
            {
                GUILayout.Label("精选 Lo-Fi (" + filtered.Count.ToString() + ")", styleSubHeader);
                foreach (var m in filtered) DrawTrackRow(m);
            }
            if (downloaded.Count > 0)
            {
                GUILayout.Label("待筛选 (" + downloaded.Count.ToString() + ")", styleSubHeader);
                foreach (var m in downloaded) DrawTrackRow(m);
            }
            if (musicList.Count == 0)
                GUILayout.Label("  空空如也~");

            GUILayout.EndScrollView();
        }

        // ---- 导入 ----

        private void DrawImportTab()
        {
            GUILayout.Label("导入本地音乐", styleSubHeader);
            GUILayout.Label("支持: mp3, wav, ogg, flac, aac, m4a, wma");
            GUILayout.Space(4);

            GUILayout.Label("文件路径:");
            GUILayout.BeginHorizontal();
            importPath = GUILayout.TextField(importPath);
            if (SmallBtn("导入", 45)) DoImportFile(importPath);
            GUILayout.EndHorizontal();

            GUILayout.Space(8);
            GUILayout.Label("或把音乐文件放到以下文件夹:");
            string musicDir = Path.Combine(Paths.PluginPath, "..", "music", "downloaded");
            GUILayout.BeginHorizontal();
            GUILayout.Label(musicDir, GUILayout.Height(22));
            if (SmallBtn("复制路径", 55))
            {
                GUIUtility.systemCopyBuffer = musicDir;
                SetStatus("已复制到剪贴板");
            }
            GUILayout.EndHorizontal();

            GUILayout.Space(8);
            if (GUILayout.Button("扫描 music/downloaded 并刷新列表", GUILayout.Height(24)))
            {
                SetStatus("扫描中...");
                StartCoroutine(LoadMusic());
            }
            if (GUILayout.Button("扫描 music/filtered 并刷新列表", GUILayout.Height(24)))
            {
                SetStatus("扫描中...");
                StartCoroutine(LoadMusic());
            }

            GUILayout.Space(10);
            GUILayout.Label("提示: 放入文件后点击扫描，即可在「库」和「播放」中看到");
        }

        // ======================== 网络 ========================

        private IEnumerator CheckServer()
        {
            var url = cfgServerUrl.Value + "/api/status";
            using (var r = UnityWebRequest.Get(url))
            {
                r.timeout = 3;
                yield return r.SendWebRequest();
                serverOnline = (r.result == UnityWebRequest.Result.Success);
                if (serverOnline) StartCoroutine(LoadMusic());
            }
        }

        private IEnumerator DoSearch(string keyword, int page)
        {
            isSearching = true;
            searchPage = page;
            string url = cfgServerUrl.Value + "/api/search?q=" + UEscape(keyword) + "&page=" + page.ToString() + "&page_size=15";

            using (var r = UnityWebRequest.Get(url))
            {
                r.timeout = 15;
                yield return r.SendWebRequest();
                if (r.result == UnityWebRequest.Result.Success)
                {
                    var resp = JsonUtility.FromJson<SearchResponse>(r.downloadHandler.text);
                    searchResults = (resp != null && resp.results != null) ? resp.results : new List<SearchResult>();
                    SetStatus("找到 " + searchResults.Count.ToString() + " 个结果");
                }
                else
                {
                    SetStatus("搜索失败: " + r.error);
                }
            }
            isSearching = false;
        }

        private IEnumerator DoSearch(string keyword)
        {
            yield return DoSearch(keyword, 1);
        }

        private IEnumerator LoadMusic()
        {
            isLoading = true;
            using (var r = UnityWebRequest.Get(cfgServerUrl.Value + "/api/music"))
            {
                r.timeout = 10;
                yield return r.SendWebRequest();
                if (r.result == UnityWebRequest.Result.Success)
                {
                    var resp = JsonUtility.FromJson<MusicListResponse>(r.downloadHandler.text);
                    musicList = (resp != null && resp.music != null) ? resp.music : new List<MusicItem>();
                }
            }
            isLoading = false;
        }

        private IEnumerator DownloadBili(string bvid)
        {
            isDownloading = true;
            SetStatus("正在下载 " + bvid + " ...");

            var req = new DownloadReq();
            req.bvid = bvid;
            req.auto_filter = true;
            req.min_score = cfgMinScore.Value;
            string json = JsonUtility.ToJson(req);

            using (var r = new UnityWebRequest(cfgServerUrl.Value + "/api/download", "POST"))
            {
                r.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
                r.downloadHandler = new DownloadHandlerBuffer();
                r.SetRequestHeader("Content-Type", "application/json");
                r.timeout = 60;
                yield return r.SendWebRequest();

                if (r.result == UnityWebRequest.Result.Success)
                {
                    SetStatus("下载完成");
                    StartCoroutine(LoadMusic());
                }
                else
                {
                    SetStatus("下载失败: " + r.error);
                }
            }
            isDownloading = false;
        }

        private IEnumerator DeleteMusic(string filename)
        {
            string url = cfgServerUrl.Value + "/api/music/" + UEscape(filename);
            using (var r = UnityWebRequest.Delete(url))
            {
                r.timeout = 10;
                yield return r.SendWebRequest();
                if (r.result == UnityWebRequest.Result.Success)
                {
                    if (curTrack != null && curTrack.filename == filename)
                    {
                        audioSource.Stop();
                        isPlaying = false;
                        curTrack = null;
                    }
                    SetStatus("已删除");
                    StartCoroutine(LoadMusic());
                }
                else
                {
                    SetStatus("删除失败: " + r.error);
                }
            }
        }

        // ======================== 播放 ========================

        private IEnumerator PlayLocal(MusicItem item)
        {
            AudioClip cached = null;
            if (clipCache.TryGetValue(item.filename, out cached))
            {
                StartPlay(cached, item);
                yield break;
            }

            string path = item.path.Replace("\\", "/");
            if (!path.StartsWith("file://")) path = "file:///" + path;

            using (var r = UnityWebRequestMultimedia.GetAudioClip(path, AudioType.MPEG))
            {
                r.timeout = 15;
                yield return r.SendWebRequest();
                if (r.result == UnityWebRequest.Result.Success)
                {
                    var clip = DownloadHandlerAudioClip.GetContent(r);
                    if (clip != null)
                    {
                        clipCache[item.filename] = clip;
                        StartPlay(clip, item);
                    }
                    else
                    {
                        SetStatus("无法加载音频");
                    }
                }
                else
                {
                    SetStatus("加载失败: " + r.error);
                }
            }
        }

        private void StartPlay(AudioClip clip, MusicItem item)
        {
            audioSource.clip = clip;
            audioSource.Play();
            isPlaying = true;
            curTrack = item;
            duration = clip.length;
            progress = 0f;
            SetStatus("▶ " + item.filename);
        }

        private void TogglePlay()
        {
            if (audioSource.clip == null) return;
            if (isPlaying)
            {
                audioSource.Pause();
                isPlaying = false;
            }
            else
            {
                audioSource.UnPause();
                isPlaying = true;
            }
        }

        private void StopPlay()
        {
            audioSource.Stop();
            isPlaying = false;
            progress = 0f;
        }

        private void NextTrack()
        {
            if (musicList.Count == 0) return;
            var list = musicList.Where(m => m.category == "filtered").ToList();
            if (list.Count == 0) list = musicList.ToList();
            if (curTrack == null)
            {
                StartCoroutine(PlayLocal(list[0]));
                return;
            }
            int idx = list.FindIndex(m => m.filename == curTrack.filename);
            idx = (idx + 1) % list.Count;
            StartCoroutine(PlayLocal(list[idx]));
        }

        // ======================== 辅助 ========================

        private void DoImportFile(string path)
        {
            if (string.IsNullOrEmpty(path)) { SetStatus("请输入文件路径"); return; }
            if (!File.Exists(path)) { SetStatus("文件不存在"); return; }

            string ext = Path.GetExtension(path).ToLower();
            if (ext != ".mp3" && ext != ".wav" && ext != ".ogg" &&
                ext != ".flac" && ext != ".aac" && ext != ".m4a" && ext != ".wma")
            {
                SetStatus("不支持的格式");
                return;
            }

            string targetDir = Path.Combine(Paths.PluginPath, "..", "music", "downloaded");
            Directory.CreateDirectory(targetDir);
            string target = Path.Combine(targetDir, Path.GetFileName(path));
            if (!File.Exists(target))
            {
                File.Copy(path, target);
                SetStatus("已导入: " + Path.GetFileName(path));
            }
            else
            {
                SetStatus("文件已存在");
            }
            StartCoroutine(LoadMusic());
        }

        private void OpenFolder()
        {
            string dir = Path.Combine(Paths.PluginPath, "..", "music");
            if (Directory.Exists(dir))
                System.Diagnostics.Process.Start("explorer.exe", dir);
        }

        private bool SmallBtn(string label, float width)
        {
            return GUILayout.Button(label, GUILayout.Width(width), GUILayout.Height(22));
        }

        private string FmtTime(float s)
        {
            int min = Mathf.FloorToInt(s / 60f);
            int sec = Mathf.FloorToInt(s % 60f);
            return min.ToString("00") + ":" + sec.ToString("00");
        }

        private string UEscape(string s)
        {
            return UnityWebRequest.EscapeURL(s);
        }

        private void SetStatus(string msg)
        {
            statusMsg = msg;
            statusTimer = 6f;
        }
    }

    // ======================== 数据模型 ========================

    [Serializable]
    public class SearchResponse
    {
        public List<SearchResult> results;
        public int total;
    }

    [Serializable]
    public class SearchResult
    {
        public string bvid;
        public string title;
        public string author;
        public string duration;
        public int play;
    }

    [Serializable]
    public class MusicListResponse
    {
        public List<MusicItem> music;
        public int total;
    }

    [Serializable]
    public class MusicItem
    {
        public string filename;
        public string path;
        public string category;
        public float duration_sec;
        public string format;
        public float size_kb;
    }

    [Serializable]
    public class DownloadReq
    {
        public string bvid;
        public bool auto_filter;
        public int min_score;
    }
}
