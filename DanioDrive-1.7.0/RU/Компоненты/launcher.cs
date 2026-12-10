// SPDX-FileCopyrightText: 2026 Diana G. Sadikova
// SPDX-License-Identifier: GPL-3.0-or-later
using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class DanioLauncher
{
    static string Python()
    {
        string venv = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, @".venv\Scripts\pythonw.exe");
        if (File.Exists(venv)) return venv;
        string[] directories = (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';');
        foreach (string directory in directories)
        {
            if (String.IsNullOrWhiteSpace(directory)) continue;
            string filename = Path.Combine(directory.Trim().Trim('"'), "pythonw.exe");
            if (File.Exists(filename) && filename.IndexOf("WindowsApps",StringComparison.OrdinalIgnoreCase)<0) return filename;
        }
        foreach (RegistryKey hive in new RegistryKey[] {Registry.CurrentUser, Registry.LocalMachine})
        using (RegistryKey key = hive.OpenSubKey(@"Software\Python\PythonCore\3.14\InstallPath"))
        {
            if (key == null) continue;
            string filename = Path.Combine(Convert.ToString(key.GetValue("")), "pythonw.exe");
            if (File.Exists(filename)) return filename;
        }
        string standard = @"C:\Python314\pythonw.exe";
        if (File.Exists(standard)) return standard;
        throw new FileNotFoundException("Нужен Python с Tk, OpenCV, NumPy и Pillow. Подробности в файле «README.md».");
    }
    [STAThread]
    public static void Main()
    {
        try
        {
            string app = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Компоненты", "start.pyw");
            if (!File.Exists(app)) throw new FileNotFoundException("Папка «Компоненты» должна находиться рядом с программой.");
#if PRIVATE_RUNTIME
            string runtime = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Runtime");
            string interpreter = Path.Combine(runtime, "pythonw.exe");
            if (!File.Exists(interpreter))
                throw new FileNotFoundException("Установка программы повреждена. Запустите установщик ещё раз.");
            ProcessStartInfo info = new ProcessStartInfo(interpreter, "-B \"" + app + "\"");
            string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "Движение данио — рыбы");
            Directory.CreateDirectory(Path.Combine(data, "Видео"));
            Directory.CreateDirectory(Path.Combine(data, "Результаты"));
            info.EnvironmentVariables["DANIO_FISH_DATA_DIRECTORY"] = data;
            info.EnvironmentVariables["TCL_LIBRARY"] = Path.Combine(runtime, "tcl", "tcl8.6");
            info.EnvironmentVariables["TK_LIBRARY"] = Path.Combine(runtime, "tcl", "tk8.6");
#else
            ProcessStartInfo info = new ProcessStartInfo(Python(), "\"" + app + "\"");
#endif
            info.UseShellExecute = false;
            info.WorkingDirectory = AppDomain.CurrentDomain.BaseDirectory;
            Process.Start(info);
        }
        catch (Exception exc) {MessageBox.Show(exc.Message, "DanioDrive", MessageBoxButtons.OK, MessageBoxIcon.Error);}
    }
}
