using System;
using System.ComponentModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

// Проверка: какие именно варианты пути/API не дают создать папку в TEMP.
// Запускается в обычной сессии пользователя, пишет отчёт в файл (без окон).
public static class Probe
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern bool CreateDirectoryW(string path, IntPtr sa);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern uint GetTempPathW(uint n, StringBuilder buf);

    const string OUT = @"C:\fcmini\probe.txt";

    static void Try(string label, string path, StringBuilder log)
    {
        try
        {
            bool ok = CreateDirectoryW(path, IntPtr.Zero);
            int err = Marshal.GetLastWin32Error();
            if (ok)
            {
                log.AppendLine("OK    " + label + " -> " + path);
                try { Directory.Delete(path); } catch { }
            }
            else
            {
                log.AppendLine("FAIL  " + label + " -> код " + err + " (" + new Win32Exception(err).Message + ")");
            }
        }
        catch (Exception e)
        {
            log.AppendLine("EXC   " + label + " -> " + e.GetType().Name + ": " + e.Message);
        }
    }

    public static void Main()
    {
        var log = new StringBuilder();
        log.AppendLine("=== проверка TEMP, " + DateTime.Now.ToString("dd.MM.yyyy HH:mm:ss") + " ===");
        string tempEnv = Environment.GetEnvironmentVariable("TEMP") ?? "";
        string tmpEnv = Environment.GetEnvironmentVariable("TMP") ?? "";
        var sb = new StringBuilder(1024);
        GetTempPathW((uint)sb.Capacity, sb);
        string apiTemp = sb.ToString().TrimEnd('\\');
        log.AppendLine("TEMP (env)      = " + tempEnv);
        log.AppendLine("TMP  (env)      = " + tmpEnv);
        log.AppendLine("GetTempPath     = " + apiTemp);
        log.AppendLine("USERPROFILE     = " + Environment.GetEnvironmentVariable("USERPROFILE"));
        log.AppendLine("");

        string n = "is-" + Guid.NewGuid().ToString("N").Substring(0, 10).ToUpperInvariant() + ".tmp";
        string longPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Temp");

        Try("apiTemp\\" + n, Path.Combine(apiTemp, n), log);
        Try("TEMP\\" + n, Path.Combine(tempEnv, n), log);
        Try("длинный путь\\" + n, Path.Combine(longPath, n), log);
        Try(@"\\?\ + apiTemp\\" + n, @"\\?\" + Path.Combine(apiTemp, n), log);
        Try(@"\\?\ + длинный\\" + n, @"\\?\" + Path.Combine(longPath, n), log);

        // и файл рядом — вдруг каталог создаётся, а файл нет
        try
        {
            string f = Path.Combine(apiTemp, "probe-file.txt");
            File.WriteAllText(f, "x");
            File.Delete(f);
            log.AppendLine("OK    файл в apiTemp");
        }
        catch (Exception e)
        {
            log.AppendLine("FAIL  файл в apiTemp -> " + e.GetType().Name + ": " + e.Message);
        }

        try
        {
            Directory.CreateDirectory(@"C:\fcmini");
            File.WriteAllText(OUT, log.ToString(), Encoding.UTF8);
        }
        catch { }
    }
}
