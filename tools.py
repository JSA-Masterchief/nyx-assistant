import os
import subprocess
import webbrowser
import platform
import shutil
from datetime import datetime


# -------------------------
# Helpers
# -------------------------

def _normalize_path(path):
    path = os.path.expandvars(os.path.expanduser(path))
    return os.path.abspath(path)


def _run_powershell(command):
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                command,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )

        if result.returncode != 0:
            return None

        return result.stdout.strip()

    except Exception:
        return None


# -------------------------
# Applications
# -------------------------

def open_app(app):
    apps = {
        "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        "notepad": "notepad.exe",
        "calculator": "calc.exe",
        "explorer": "explorer.exe",
        "cmd": "cmd.exe",
        "powershell": "powershell.exe",
    }

    app = app.lower().strip()

    if app not in apps:
        return f"I don't know how to open {app} yet."

    try:
        subprocess.Popen(apps[app])
        return f"Opened {app}."

    except Exception as e:
        return f"Failed to open {app}: {e}"


# -------------------------
# Web
# -------------------------

def open_url(url):
    try:
        webbrowser.open(url)
        return f"Opened {url}."

    except Exception as e:
        return f"Failed to open URL: {e}"


def search_web(query):
    try:
        url = "https://www.google.com/search?q=" + query.replace(" ", "+")
        webbrowser.open(url)
        return f"Opened a web search for {query}."

    except Exception as e:
        return f"Failed to search the web: {e}"


# -------------------------
# System Information
# -------------------------

def get_system_info():
    try:
        cpu = _run_powershell(
            "(Get-CimInstance Win32_Processor | "
            "Select-Object -First 1 -ExpandProperty Name)"
        )

        gpu = _run_powershell(
            "(Get-CimInstance Win32_VideoController | "
            "Where-Object {$_.Name} | "
            "Select-Object -First 1 -ExpandProperty Name)"
        )

        ram_bytes = _run_powershell(
            "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"
        )

        windows_version = _run_powershell(
            "(Get-CimInstance Win32_OperatingSystem).Caption"
        )

        ram_gb = None

        if ram_bytes:
            try:
                ram_gb = int(ram_bytes) / (1024 ** 3)
            except ValueError:
                pass

        lines = [
            f"Operating system: {windows_version or platform.system() + ' ' + platform.release()}",
            f"Computer: {platform.node()}",
            f"CPU: {cpu or platform.processor()}",
            f"GPU: {gpu or 'Unknown'}",
            f"RAM: {ram_gb:.1f} GB" if ram_gb else "RAM: Unknown",
            f"Python: {platform.python_version()}",
        ]

        return "\n".join(lines)

    except Exception as e:
        return f"Failed to get system information: {e}"


def get_disk_space():
    try:
        usage = shutil.disk_usage("C:\\")

        total_gb = usage.total / (1024 ** 3)
        used_gb = usage.used / (1024 ** 3)
        free_gb = usage.free / (1024 ** 3)

        return (
            f"C: drive: {used_gb:.1f} GB used, "
            f"{free_gb:.1f} GB free, "
            f"{total_gb:.1f} GB total."
        )

    except Exception as e:
        return f"Failed to get disk space: {e}"


def get_running_processes():
    try:
        command = (
            "Get-Process | "
            "Where-Object {$_.MainWindowTitle -ne ''} | "
            "Select-Object ProcessName, Id, MainWindowTitle | "
            "Sort-Object ProcessName | "
            "Format-Table -AutoSize | "
            "Out-String -Width 200"
        )

        result = _run_powershell(command)

        if not result:
            return "I couldn't retrieve the running applications."

        return result

    except Exception as e:
        return f"Failed to get running processes: {e}"


# -------------------------
# Files and Folders
# -------------------------

def open_file(path):
    try:
        path = _normalize_path(path)

        if not os.path.exists(path):
            return f"The file or folder does not exist: {path}"

        os.startfile(path)

        if os.path.isdir(path):
            return f"Opened folder: {path}"

        return f"Opened file: {path}"

    except Exception as e:
        return f"Failed to open {path}: {e}"


def list_directory(path="."):
    try:
        path = _normalize_path(path)

        if not os.path.isdir(path):
            return f"Directory does not exist: {path}"

        entries = os.listdir(path)

        if not entries:
            return f"{path} is empty."

        entries.sort(key=str.lower)

        return "\n".join(entries[:100])

    except Exception as e:
        return f"Failed to list directory: {e}"


def search_files(filename, directory=None):
    try:
        if directory is None:
            directory = os.path.expanduser("~")

        directory = _normalize_path(directory)

        if not os.path.isdir(directory):
            return f"Directory does not exist: {directory}"

        matches = []

        for root, dirs, files in os.walk(directory):

            dirs[:] = [
                d for d in dirs
                if d.lower() not in {
                    "appdata",
                    "node_modules",
                    ".git",
                    "__pycache__",
                    ".venv",
                    "venv",
                }
            ]

            for file in files:
                if filename.lower() in file.lower():
                    matches.append(os.path.join(root, file))

                    if len(matches) >= 20:
                        return "\n".join(matches)

        if not matches:
            return f"No files matching '{filename}' were found."

        return "\n".join(matches)

    except Exception as e:
        return f"Failed to search files: {e}"


def find_folder(folder_name, directory=None):
    try:
        if directory is None:
            directory = os.path.expanduser("~")

        directory = _normalize_path(directory)

        if not os.path.isdir(directory):
            return f"Directory does not exist: {directory}"

        matches = []
        target = folder_name.lower().strip()

        for root, dirs, files in os.walk(directory):

            dirs[:] = [
                d for d in dirs
                if d.lower() not in {
                    "appdata",
                    "node_modules",
                    ".git",
                    "__pycache__",
                    ".venv",
                    "venv",
                }
            ]

            for folder in dirs:
                if target in folder.lower():
                    matches.append(os.path.join(root, folder))

                    if len(matches) >= 20:
                        return "\n".join(matches)

        if not matches:
            return f"No folders matching '{folder_name}' were found."

        return "\n".join(matches)

    except Exception as e:
        return f"Failed to search for folders: {e}"


def find_and_open_folder(folder_name, directory=None):
    try:
        result = find_folder(folder_name, directory)

        if result.startswith("No folders matching"):
            return result

        if result.startswith("Failed"):
            return result

        matches = result.splitlines()

        if len(matches) == 1:
            return open_file(matches[0])

        return (
            f"I found multiple folders matching '{folder_name}':\n"
            + "\n".join(matches[:10])
            + "\nPlease specify which one you want."
        )

    except Exception as e:
        return f"Failed to find and open folder: {e}"


# -------------------------
# Time
# -------------------------

def get_current_time():
    return datetime.now().strftime("%I:%M %p")


def get_current_date():
    return datetime.now().strftime("%A, %B %d, %Y")
