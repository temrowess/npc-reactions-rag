using System;
using System.Collections;
using System.IO;
using System.Text;
using UnityEngine;
using UnityEngine.Networking;

public sealed class ArchiveNovel : MonoBehaviour
{
    private const string Endpoint = "http://127.0.0.1:8060/v1/reactions";
    private const float Width = 1440f;
    private const float Height = 900f;
    private readonly Color ink = new Color32(15, 23, 30, 255);
    private readonly Color paper = new Color32(239, 228, 204, 255);
    private readonly Color gold = new Color32(219, 173, 107, 255);
    private readonly Color muted = new Color32(190, 183, 168, 255);
    private readonly Color outline = new Color32(78, 92, 97, 255);

    private Font bodyFont;
    private Font titleFont;
    private Texture2D artwork;
    private Texture2D solid;
    private GUIStyle title;
    private GUIStyle heading;
    private GUIStyle body;
    private GUIStyle caption;
    private GUIStyle button;
    private GUIStyle quotation;
    private bool useRag = true;
    private bool busy;
    private string eventId;
    private string error;
    private Reaction result;

    [Serializable]
    private sealed class RequestData
    {
        public string scene_id = "archive";
        public string[] history;
        public string mode;
    }

    [Serializable]
    private sealed class Reaction
    {
        public string reaction;
        public string model;
        public string[] source_ids;
        public float total_ms;
        public float first_token_ms;
    }

    private void Awake()
    {
        Application.targetFrameRate = 60;
        artwork = Resources.Load<Texture2D>("Archive");
        solid = Texture2D.whiteTexture;
    }

    private IEnumerator Start()
    {
        string[] args = Environment.GetCommandLineArgs();
        int smoke = Array.IndexOf(args, "-npcSmokeTest");
        if (smoke < 0)
            yield break;

        eventId = "helped";
        yield return GetReaction();
        if (result == null || result.source_ids == null || result.source_ids.Length == 0)
        {
            Debug.LogError("Archive API smoke test failed: " + error);
            Application.Quit(1);
            yield break;
        }

        Debug.Log("Archive API smoke test passed: " + JsonUtility.ToJson(result));
        int screenshot = Array.IndexOf(args, "-npcScreenshot");
        if (screenshot >= 0 && screenshot + 1 < args.Length)
        {
            string path = Path.GetFullPath(args[screenshot + 1]);
            yield return new WaitForEndOfFrame();
            Texture2D frame = ScreenCapture.CaptureScreenshotAsTexture();
            File.WriteAllBytes(path, frame.EncodeToPNG());
            Destroy(frame);
        }
        Application.Quit(0);
    }

    private void OnGUI()
    {
        CreateStyles();
        Matrix4x4 previous = GUI.matrix;
        float scale = Mathf.Min(Screen.width / Width, Screen.height / Height);
        var offset = new Vector3((Screen.width - Width * scale) / 2, (Screen.height - Height * scale) / 2);
        GUI.matrix = Matrix4x4.TRS(offset, Quaternion.identity, new Vector3(scale, scale, 1));

        Box(new Rect(0, 0, Width, Height), ink);
        if (artwork != null)
            GUI.DrawTexture(new Rect(0, 0, Width, Height), artwork, ScaleMode.ScaleAndCrop);
        Box(new Rect(0, 0, 685, Height), new Color32(15, 23, 30, 222));
        Box(new Rect(49, 47, 3, 88), gold);

        GUI.Label(new Rect(70, 48, 572, 70), "Северный архив", title);
        GUI.Label(new Rect(74, 123, 570, 58), "Нера одна за читальным столом.\nВы нашли ключ от северного крыла.", body);

        ListChoices();
        DrawReply();
        GUI.matrix = previous;
    }

    private void ListChoices()
    {
        GUI.Label(new Rect(74, 201, 534, 30), "Что вы сделали с ключом?", heading);
        GUI.enabled = !busy;
        if (Choice(new Rect(74, 246, 248, 52), "Вернули Нере", eventId == "helped"))
            Choose("helped");
        if (Choice(new Rect(335, 246, 248, 52), "Спрятали у себя", eventId == "betrayed"))
            Choose("betrayed");
        GUI.enabled = true;

        if (!string.IsNullOrEmpty(eventId))
        {
            string history = eventId == "helped"
                ? "Вы вернули ключ и сохранили тайну Неры."
                : "Вы присвоили ключ и рассказали об этом посетителям.";
            GUI.Label(new Rect(74, 314, 516, 45), history, caption);
        }

        Box(new Rect(74, 373, 509, 1), outline);
        GUI.Label(new Rect(74, 394, 509, 28), "Режим ответа", heading);
        GUI.enabled = !busy;
        if (Choice(new Rect(74, 438, 248, 49), "С базой знаний", useRag))
            SelectMode(true);
        if (Choice(new Rect(335, 438, 248, 49), "Только промпт", !useRag))
            SelectMode(false);
        GUI.enabled = !busy && !string.IsNullOrEmpty(eventId);
        if (Choice(new Rect(74, 516, 509, 62), "Попросить открыть северный архив   →", true))
            StartCoroutine(GetReaction());
        GUI.enabled = true;
    }

    private void DrawReply()
    {
        var panel = new Rect(74, 616, 1292, 235);
        Box(panel, new Color32(15, 23, 30, 242));
        Box(new Rect(74, 616, 1292, 1), gold);
        GUI.Label(new Rect(101, 637, 1080, 32), "НЕРА  /  АРХИВИСТКА", heading);
        if (busy)
        {
            GUI.Label(new Rect(101, 688, 1100, 98), "Нера подбирает слова…", quotation);
            return;
        }
        if (!string.IsNullOrEmpty(error))
        {
            GUI.Label(new Rect(101, 688, 1100, 98), error, body);
            return;
        }
        if (result == null)
        {
            GUI.Label(new Rect(101, 688, 1100, 98),
                string.IsNullOrEmpty(eventId) ? "Выберите, что случилось с ключом." : "Теперь можете обратиться к Нере.",
                quotation);
            return;
        }
        string reply = "«" + result.reaction + "»";
        var replyStyle = new GUIStyle(quotation);
        while (replyStyle.fontSize > 18 && replyStyle.CalcHeight(new GUIContent(reply), 1200) > 117)
            replyStyle.fontSize--;
        GUI.Label(new Rect(101, 682, 1200, 117), reply, replyStyle);
        string sources = result.source_ids != null && result.source_ids.Length > 0
            ? "Найдено записей: " + result.source_ids.Length
            : useRag ? "Записей не найдено" : "Запрос без поиска по базе";
        string model = result.model == "gemma-4-e4b" ? "Gemma 4 E4B"
            : result.model == "gemma-4-e2b" ? "Gemma 4 E2B"
            : result.model == "deepseek/deepseek-v4.1-flash-1214" ? "DeepSeek V4.1 Flash 1214" : result.model;
        GUI.Label(new Rect(101, 805, 1170, 28),
            model + "   ·   " + sources + "   ·   Ответ за " + (result.total_ms / 1000).ToString("0.00") + " с", caption);
    }

    private void Choose(string id)
    {
        eventId = id;
        ClearReply();
    }

    private void SelectMode(bool rag)
    {
        if (useRag != rag)
            ClearReply();
        useRag = rag;
    }

    private void ClearReply()
    {
        result = null;
        error = null;
    }

    private IEnumerator GetReaction()
    {
        busy = true;
        ClearReply();
        var payload = new RequestData { history = new[] { eventId }, mode = useRag ? "rag" : "prompt" };
        using (var request = new UnityWebRequest(Endpoint, UnityWebRequest.kHttpVerbPOST))
        {
            request.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(JsonUtility.ToJson(payload)));
            request.downloadHandler = new DownloadHandlerBuffer();
            request.SetRequestHeader("Content-Type", "application/json; charset=utf-8");
            request.timeout = 50;
            yield return request.SendWebRequest();
            if (request.result == UnityWebRequest.Result.Success)
            {
                try
                {
                    result = JsonUtility.FromJson<Reaction>(request.downloadHandler.text);
                }
                catch (ArgumentException exception)
                {
                    Debug.LogWarning(exception.Message);
                }
                if (result == null || string.IsNullOrWhiteSpace(result.reaction))
                {
                    result = null;
                    error = "Сервис вернул пустую реплику. Попробуйте задать вопрос снова.";
                }
            }
            else
            {
                error = request.responseCode == 502 ? "Не удалось получить полную реплику. Повторите запрос."
                    : request.responseCode == 504 ? "Модель не ответила вовремя. Попробуйте ещё раз."
                    : "Сервис ответов недоступен. Проверьте, запущены ли сервер и модель.";
                Debug.LogWarning("Reaction request failed: " + request.responseCode + " " + request.error);
            }
        }
        busy = false;
    }

    private bool Choice(Rect rect, string text, bool selected)
    {
        Box(rect, selected ? gold : outline);
        Box(new Rect(rect.x + 1, rect.y + 1, rect.width - 2, rect.height - 2),
            selected ? new Color32(81, 63, 41, 255) : new Color32(32, 45, 52, 255));
        return GUI.Button(rect, text, button);
    }

    private void Box(Rect rect, Color color)
    {
        Color previous = GUI.color;
        GUI.color = color;
        GUI.DrawTexture(rect, solid);
        GUI.color = previous;
    }

    private GUIStyle TextStyle(Font font, int size, Color color, TextAnchor anchor)
    {
        var style = new GUIStyle(GUI.skin.label) {
            font = font, fontSize = size, alignment = anchor, wordWrap = true,
            padding = new RectOffset(), richText = false
        };
        style.normal.textColor = color;
        return style;
    }

    private void CreateStyles()
    {
        if (title != null)
            return;
        bodyFont = Font.CreateDynamicFontFromOSFont(new[] { "Segoe UI", "Arial" }, 24);
        titleFont = Font.CreateDynamicFontFromOSFont(new[] { "Georgia", "Times New Roman" }, 52);
        title = TextStyle(titleFont, 55, paper, TextAnchor.UpperLeft);
        heading = TextStyle(bodyFont, 21, gold, TextAnchor.UpperLeft);
        body = TextStyle(bodyFont, 22, paper, TextAnchor.UpperLeft);
        caption = TextStyle(bodyFont, 18, muted, TextAnchor.UpperLeft);
        quotation = TextStyle(titleFont, 33, paper, TextAnchor.UpperLeft);
        button = new GUIStyle(GUI.skin.button) {
            font = bodyFont, fontSize = 19, fontStyle = FontStyle.Bold,
            wordWrap = true, padding = new RectOffset(12, 12, 4, 4)
        };
        foreach (GUIStyleState state in new[] { button.normal, button.hover, button.active, button.focused })
        {
            state.background = null;
            state.textColor = paper;
        }
        button.hover.textColor = gold;
    }
}
