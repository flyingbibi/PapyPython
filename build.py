"""Compile la console pour le système sur lequel ce script tourne.
Lancer : python build.py   (résultat dans le dossier dist)
"""
import os, platform, shutil, subprocess, sys, venv

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)
ENV = os.path.join(ROOT, ".venv-build")
arm = platform.machine().lower() in ("aarch64", "arm64", "armv7l")
mac, windows = sys.platform == "darwin", sys.platform == "win32"
name = "PapyPython"
system = "macos" if mac else "windows" if windows else "raspberry" if arm else "linux"

# environnement isolé : rien n'est installé dans le Python du système
venv.create(ENV, with_pip=True)
python = os.path.join(ENV, "Scripts", "python.exe") if windows else os.path.join(ENV, "bin", "python")
subprocess.check_call([python, "-m", "pip", "install", "pygame-ce", "pyinstaller"])

source = os.path.join(ROOT, "console.py")

# lecteur web intégré : l'export HTML fonctionne alors sans Python
web = []
try:
    subprocess.check_call([python, "-m", "pip", "install", "pygbag"])
    app = os.path.join(ROOT, "webbuild", "papygame")
    os.makedirs(app, exist_ok=True)
    shutil.copy(source, os.path.join(app, "main.py"))
    with open(os.path.join(app, "game.cart"), "w") as f:
        f.write("{}")  # remplacé à chaque export
    subprocess.check_call([python, "-m", "pygbag", "--icon", os.path.join(ROOT, "icon.png"),
                           "--build", app], timeout=300)
    archive = shutil.make_archive(os.path.join(ROOT, "webbuild", "web"), "zip",
                                  os.path.join(app, "build", "web"))
    web = ["--add-data", archive + os.pathsep + "players"]
except (OSError, subprocess.SubprocessError) as e:
    print("Lecteur web non intégré :", e)
# Windows et macOS intègrent l'icône au fichier ; ailleurs, seule la fenêtre l'a
icon = os.path.join(ROOT, "icon.ico" if windows else "icon.icns")
options = ["--icon", icon] if mac or windows else []
subprocess.check_call([
    python, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
    "--onedir" if mac else "--onefile",
    "--add-data", source + os.pathsep + ".",  # nécessaire pour les exports
    "--add-data", os.path.join(ROOT, "icon.png") + os.pathsep + ".",
    *web, *options, "--name", name, source])

if mac:  # une .app est un dossier : on la livre dans un seul zip
    app = os.path.join("dist", name + ".app")
    subprocess.check_call(["ditto", "-c", "-k", "--keepParent", app, os.path.join("dist", name + "-" + system + ".zip")])
    shutil.rmtree(app)
    shutil.rmtree(os.path.join("dist", name))
shutil.rmtree("build", ignore_errors=True)
shutil.rmtree("webbuild", ignore_errors=True)
os.remove(name + ".spec")
print("Terminé, voir le dossier dist :", os.listdir("dist"))
