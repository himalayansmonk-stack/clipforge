using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;
using System.Diagnostics;

public sealed class RuntimeAsset {
    public string name { get; set; }
    public string version { get; set; }
    public string url { get; set; }
    public string archive { get; set; }
    public string sha256 { get; set; }
}
public sealed class RuntimeLock {
    public RuntimeAsset[] runtimes { get; set; }
}
internal static class Provision {
    internal static int Run(string install, string cache) {
        try {
            File.Delete(Path.Combine(install, "runtime-ready.json"));
            RuntimeLock manifest = new JavaScriptSerializer().Deserialize<RuntimeLock>(File.ReadAllText(Path.Combine(install, "runtimes.lock.json")));
            foreach (RuntimeAsset asset in manifest.runtimes) {
                string archive = Path.Combine(cache, asset.archive);
                string digest;
                using (SHA256 hash = SHA256.Create())
                using (FileStream stream = File.OpenRead(archive))
                    digest = BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
                if (!String.Equals(digest, asset.sha256, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Checksum mismatch for " + asset.name);
            }
            Directory.CreateDirectory(Path.Combine(install, "bin"));
            Directory.CreateDirectory(Path.Combine(install, "licenses"));
            foreach (RuntimeAsset asset in manifest.runtimes) {
                using (ZipArchive zip = ZipFile.OpenRead(Path.Combine(cache, asset.archive))) {
                    foreach (ZipArchiveEntry entry in zip.Entries) {
                        if (String.IsNullOrEmpty(entry.Name)) continue;
                        string relative = entry.FullName.Replace('\\', '/');
                        string target = null;
                        if (asset.name == "Python") target = Path.Combine("runtime", relative.Replace('/', Path.DirectorySeparatorChar));
                        else if (asset.name == "Node.js" && entry.Name == "node.exe") target = Path.Combine("bin", "node.exe");
                        else if (asset.name == "FFmpeg" && (entry.Name == "ffmpeg.exe" || entry.Name == "ffprobe.exe")) target = Path.Combine("bin", entry.Name);
                        else if (asset.name == "Node.js" && entry.Name.Equals("LICENSE", StringComparison.OrdinalIgnoreCase) && relative.IndexOf('/') == relative.LastIndexOf('/'))
                            target = Path.Combine("licenses", "Nodejs-LICENSE.txt");
                        else if (asset.name == "FFmpeg" && (relative.IndexOf("/LICENSE", StringComparison.OrdinalIgnoreCase) >= 0 || entry.Name.Equals("README.txt", StringComparison.OrdinalIgnoreCase))) {
                            string shortId;
                            using (SHA256 hash = SHA256.Create()) shortId = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(relative))).Replace("-", "").Substring(0, 10);
                            string shortName = entry.Name.Length > 65 ? entry.Name.Substring(0, 65) : entry.Name;
                            target = Path.Combine("licenses", "FFmpeg-" + shortId + "-" + shortName);
                        }
                        if (target == null) continue;
                        string full = Path.GetFullPath(Path.Combine(install, target));
                        if (!full.StartsWith(Path.GetFullPath(install).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                            throw new InvalidDataException("Archive entry is outside the installation folder.");
                        Directory.CreateDirectory(Path.GetDirectoryName(full));
                        entry.ExtractToFile(full, true);
                    }
                }
            }
            string runtime = Path.Combine(install, "runtime");
            string[] paths = Directory.GetFiles(runtime, "python*._pth");
            if (paths.Length != 1) throw new InvalidDataException("Unexpected embedded Python layout.");
            string zipName = Path.GetFileNameWithoutExtension(paths[0]) + ".zip";
            File.WriteAllText(paths[0], zipName + "\n.\n..\\packages\n..\\app\n", new UTF8Encoding(false));
            foreach (string file in new string[] { "runtime\\python.exe", "bin\\node.exe", "bin\\ffmpeg.exe", "bin\\ffprobe.exe" })
                if (!File.Exists(Path.Combine(install, file))) throw new FileNotFoundException("Missing private runtime: " + file);
            VerifyProgram(Path.Combine(runtime, "python.exe"), "-I -B -c \"import sqlite3, ssl, yt_dlp, yt_dlp_ejs, brotli, requests, Cryptodome.Cipher.AES\"");
            VerifyProgram(Path.Combine(install, "bin", "node.exe"), "--version");
            VerifyProgram(Path.Combine(install, "bin", "ffmpeg.exe"), "-version");
            VerifyProgram(Path.Combine(install, "bin", "ffprobe.exe"), "-version");
            File.WriteAllText(Path.Combine(install, "runtime-ready.json"), "{\"ready\":true}");
            File.WriteAllText(Path.Combine(install, "setup-runtime.log"), "Verified private runtimes installed successfully.\r\n");
            return 0;
        } catch (Exception error) {
            File.WriteAllText(Path.Combine(install, "setup-runtime.log"), error.ToString());
            return 1;
        }
    }
    private static void VerifyProgram(string executable, string arguments) {
        ProcessStartInfo info = new ProcessStartInfo(executable, arguments);
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        using (Process process = new Process()) {
            process.StartInfo = info;
            StringBuilder errors = new StringBuilder();
            process.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) errors.AppendLine(e.Data); };
            process.Start();
            process.BeginOutputReadLine();
            process.BeginErrorReadLine();
            if (!process.WaitForExit(30000)) { process.Kill(); throw new InvalidDataException("Runtime readiness check timed out."); }
            process.WaitForExit();
            if (process.ExitCode != 0) throw new InvalidDataException("Runtime readiness check failed: " + errors.ToString());
        }
    }
}
