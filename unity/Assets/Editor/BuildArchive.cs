using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class BuildArchive
{
    private const string ScenePath = "Assets/Scenes/Archive.unity";

    [MenuItem("Archive/Prepare scene")]
    public static void PrepareScene()
    {
        if (!File.Exists(ScenePath))
        {
            Directory.CreateDirectory("Assets/Scenes");
            var scene = EditorSceneManager.NewScene(NewSceneSetup.DefaultGameObjects, NewSceneMode.Single);
            var camera = Camera.main;
            camera.clearFlags = CameraClearFlags.SolidColor;
            camera.backgroundColor = new Color32(15, 23, 30, 255);
            new GameObject("Archive", typeof(ArchiveNovel));
            EditorSceneManager.SaveScene(scene, ScenePath);
        }
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(ScenePath, true) };
        PlayerSettings.productName = "Северный архив";
        PlayerSettings.companyName = "NpcReactions";
        PlayerSettings.defaultScreenWidth = 1280;
        PlayerSettings.defaultScreenHeight = 800;
        PlayerSettings.fullScreenMode = FullScreenMode.Windowed;
        PlayerSettings.runInBackground = true;
        PlayerSettings.SetScriptingBackend(UnityEditor.Build.NamedBuildTarget.Standalone, ScriptingImplementation.Mono2x);
        AssetDatabase.SaveAssets();
    }

    public static void BuildWindows()
    {
        PrepareScene();
        string[] args = Environment.GetCommandLineArgs();
        int index = Array.IndexOf(args, "-archiveBuildPath");
        string destination = index >= 0 && index + 1 < args.Length
            ? args[index + 1] : "../Build/Archive/Archive.exe";
        var options = new BuildPlayerOptions {
            scenes = new[] { ScenePath },
            locationPathName = Path.GetFullPath(destination),
            target = BuildTarget.StandaloneWindows64,
            options = BuildOptions.None
        };
        BuildReport report = BuildPipeline.BuildPlayer(options);
        if (report.summary.result != BuildResult.Succeeded)
            throw new InvalidOperationException("Windows build failed: " + report.summary.result);
        Debug.Log("Windows build created: " + options.locationPathName);
    }
}
