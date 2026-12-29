using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("ClipForge")]
[assembly: System.Reflection.AssemblyProduct("ClipForge")]
[assembly: System.Reflection.AssemblyVersion("0.5.0.1")]

internal static class Program {
    internal static readonly string Install = AppDomain.CurrentDomain.BaseDirectory;
    internal static string Home;

    [STAThread]
    private static int Main(string[] args) {
        if (args.Length == 2 && args[0] == "--provision")
            return Provision.Run(Install, args[1]);
        Home = Environment.GetEnvironmentVariable("CLIPFORGE_USER_HOME");
        if (String.IsNullOrEmpty(Home))
            Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ClipForge");
        Home = Path.GetFullPath(Home);
        Directory.CreateDirectory(Home);
        string suffix;
        using (SHA256 hash = SHA256.Create())
            suffix = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(Home.ToLowerInvariant()))).Replace("-", "").Substring(0, 24);
        string name = "Local\\ClipForge-" + suffix;
        bool created;
        using (Mutex mutex = new Mutex(true, name, out created)) {
            if (!created) {
                bool stop = Array.IndexOf(args, "--stop") >= 0;
                if (!stop && Array.IndexOf(args, "--no-browser") >= 0) return 0;
                for (int i = 0; i < 30; i++) {
                    try {
                        using (EventWaitHandle signal = EventWaitHandle.OpenExisting(name + (stop ? "-stop" : "-open"))) signal.Set();
                        if (stop) {
                            try { if (!mutex.WaitOne(30000)) return 2; }
                            catch (AbandonedMutexException) { }
                            mutex.ReleaseMutex();
                        }
                        return 0;
                    } catch (WaitHandleCannotBeOpenedException) { Thread.Sleep(100); }
                }
                return 3;
            }
            try {
                if (Array.IndexOf(args, "--stop") >= 0) return 0;
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (DesktopContext context = new DesktopContext(name, Array.IndexOf(args, "--no-browser") < 0))
                    Application.Run(context);
                return 0;
            } catch (Exception error) {
                if (Array.IndexOf(args, "--no-browser") < 0)
                    MessageBox.Show("ClipForge could not start.\n\n" + error.Message, "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            } finally { mutex.ReleaseMutex(); }
        }
    }
}

internal sealed class DesktopContext : ApplicationContext {
    private readonly Control dispatch = new Control();
    private readonly NotifyIcon tray;
    private readonly EventWaitHandle openEvent;
    private readonly EventWaitHandle stopEvent;
    private readonly RegisteredWaitHandle openWait;
    private readonly RegisteredWaitHandle stopWait;
    private readonly System.Windows.Forms.Timer startup = new System.Windows.Forms.Timer();
    private readonly StreamWriter log;
    private readonly Process engine;
    private bool quitting;
    private bool browserRequested;
    private readonly bool quietErrors;
    private string url;

    internal DesktopContext(string name, bool autoOpen) {
        browserRequested = autoOpen;
        quietErrors = !autoOpen;
        IntPtr handle = dispatch.Handle;
        string logFolder = Path.Combine(Program.Home, "logs");
        Directory.CreateDirectory(logFolder);
        log = new StreamWriter(new FileStream(Path.Combine(logFolder, "desktop.log"), FileMode.Append, FileAccess.Write, FileShare.ReadWrite), Encoding.UTF8);
        log.AutoFlush = true;
        tray = new NotifyIcon();
        tray.Icon = SystemIcons.Application;
        tray.Text = "ClipForge - starting";
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add("Open ClipForge", null, delegate { OpenBrowser(); });
        menu.Items.Add("Open logs folder", null, delegate { Process.Start(new ProcessStartInfo(logFolder) { UseShellExecute = true }); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Exit ClipForge", null, delegate { ExitThread(); });
        tray.ContextMenuStrip = menu;
        tray.DoubleClick += delegate { OpenBrowser(); };
        tray.Visible = true;
        openEvent = new EventWaitHandle(false, EventResetMode.AutoReset, name + "-open");
        stopEvent = new EventWaitHandle(false, EventResetMode.AutoReset, name + "-stop");
        openWait = ThreadPool.RegisterWaitForSingleObject(openEvent, delegate { OnUi(OpenBrowser); }, null, -1, false);
        stopWait = ThreadPool.RegisterWaitForSingleObject(stopEvent, delegate { OnUi(ExitThread); }, null, -1, false);
        ProcessStartInfo info = new ProcessStartInfo(Path.Combine(Program.Install, "runtime", "python.exe"));
        info.Arguments = "-I -B \"" + Path.Combine(Program.Install, "app", "desktop_entry.py") + "\"";
        info.WorkingDirectory = Program.Install;
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        info.RedirectStandardInput = true;
        info.RedirectStandardOutput = true;
        info.RedirectStandardError = true;
        info.EnvironmentVariables["CLIPFORGE_USER_HOME"] = Program.Home;
        info.EnvironmentVariables.Remove("PYTHONHOME");
        info.EnvironmentVariables.Remove("PYTHONPATH");
        info.EnvironmentVariables.Remove("CLIPFORGE_PYTHON_PATH");
        engine = new Process();
        engine.StartInfo = info;
        engine.EnableRaisingEvents = true;
        engine.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) {
            WriteLog(e.Data);
            if (e.Data != null && e.Data.StartsWith("CLIPFORGE_READY ")) {
                string ready = e.Data.Substring(16);
                OnUi(delegate {
                    Uri parsed;
                    if (!Uri.TryCreate(ready, UriKind.Absolute, out parsed) || parsed.Scheme != "http" || parsed.Host != "127.0.0.1") return;
                    url = ready;
                    startup.Stop();
                    tray.Text = "ClipForge - running";
                    if (browserRequested) OpenBrowser();
                });
            }
        };
        engine.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { WriteLog(e.Data); };
        engine.Exited += delegate { OnUi(delegate { if (!quitting) { ShowError("The local engine stopped."); ExitThread(); } }); };
        startup.Interval = 60000;
        startup.Tick += delegate { ShowError("The local engine did not become ready within one minute."); ExitThread(); };
        startup.Start();
        engine.Start();
        engine.BeginOutputReadLine();
        engine.BeginErrorReadLine();
    }

    private void WriteLog(string text) {
        if (text == null) return;
        lock (log) { log.WriteLine(DateTime.Now.ToString("s") + " " + text); }
    }
    private void OnUi(Action action) {
        if (!quitting && !dispatch.IsDisposed) {
            try { dispatch.BeginInvoke(action); } catch (InvalidOperationException) { }
        }
    }
    private void ShowError(string message) {
        WriteLog(message);
        if (!quietErrors) MessageBox.Show(message + "\n\nLogs: " + Path.Combine(Program.Home, "logs", "desktop.log"), "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
    private void OpenBrowser() {
        browserRequested = true;
        if (url == null) return;
        try { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); }
        catch (Exception) { MessageBox.Show("Open this address in your browser:\n" + url, "ClipForge"); }
    }
    protected override void ExitThreadCore() {
        if (quitting) return;
        quitting = true;
        startup.Stop();
        if (engine != null) {
            try {
                if (!engine.HasExited) {
                    engine.StandardInput.WriteLine("quit");
                    engine.StandardInput.Close();
                    if (!engine.WaitForExit(25000)) {
                        ProcessStartInfo kill = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "taskkill.exe"), "/PID " + engine.Id + " /T /F");
                        kill.UseShellExecute = false;
                        kill.CreateNoWindow = true;
                        using (Process killer = Process.Start(kill)) killer.WaitForExit(10000);
                    }
                }
                engine.WaitForExit(2000);
            } catch (Exception error) { WriteLog(error.Message); }
        }
        tray.Visible = false;
        openWait.Unregister(null);
        stopWait.Unregister(null);
        openEvent.Dispose();
        stopEvent.Dispose();
        tray.Dispose();
        startup.Dispose();
        engine.Dispose();
        dispatch.Dispose();
        base.ExitThreadCore();
    }
}
