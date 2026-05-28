import os
import sys
import json
import subprocess
import threading
import webbrowser
import shutil
import platform
from pathlib import Path
from flask import Flask, render_template, request, jsonify, session
from datetime import datetime
import tempfile

app = Flask(__name__)
app.secret_key = 'gitfacil_secret_2024_xk92'

CONFIG_FILE = os.path.join(os.path.expanduser("~"), ".gitfacil_config.json")


# ─── Helpers ───────────────────────────────────────────────────────────────────

def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                return json.load(f)
        except:
            pass
    return {}


def save_config(data):
    with open(CONFIG_FILE, "w") as f:
        json.dump(data, f, indent=2)


def get_ignored_files_path(repo_path):
    """Ruta del archivo que guarda archivos ignorados por el usuario"""
    return os.path.join(repo_path, ".gitfacil_ignored")


def load_ignored_files(repo_path):
    """Cargar lista de archivos ignorados para este repo"""
    ignored_path = get_ignored_files_path(repo_path)
    if os.path.exists(ignored_path):
        try:
            with open(ignored_path, "r") as f:
                return [line.strip() for line in f if line.strip()]
        except:
            pass
    return []


def save_ignored_files(repo_path, ignored_list):
    """Guardar lista de archivos ignorados para este repo"""
    ignored_path = get_ignored_files_path(repo_path)
    with open(ignored_path, "w") as f:
        f.write("\n".join(ignored_list))


def add_project_to_list(path):
    """Agregar un proyecto a la lista guardada"""
    cfg = load_config()
    if "projects" not in cfg:
        cfg["projects"] = []
    # No agregar duplicados
    if path not in cfg["projects"]:
        cfg["projects"].append(path)
    save_config(cfg)


def remove_project_from_list(path):
    """Remover un proyecto de la lista"""
    cfg = load_config()
    if "projects" in cfg:
        cfg["projects"] = [p for p in cfg["projects"] if p != path]
    save_config(cfg)


def run_git(args, cwd=None, env_extra=None):
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    cfg = load_config()
    token = cfg.get("token", "")
    username = cfg.get("username", "")
    if token:
        env["GIT_ASKPASS"] = ""
        env["GIT_USERNAME"] = username
        env["GIT_PASSWORD"] = token

    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            env=env,
            timeout=60
        )
        return {
            "ok": result.returncode == 0,
            "out": result.stdout.strip(),
            "err": result.stderr.strip()
        }
    except FileNotFoundError:
        return {"ok": False, "out": "", "err": "Git no encontrado. Por favor reiniciá la app."}
    except subprocess.TimeoutExpired:
        return {"ok": False, "out": "", "err": "El comando tardó demasiado. Verificá tu conexión."}


def get_repo_url_with_token(url):
    cfg = load_config()
    token = cfg.get("token", "")
    username = cfg.get("username", "")
    if token and "github.com" in url:
        url = url.replace("https://", f"https://{username}:{token}@")
    return url


def git_available():
    return shutil.which("git") is not None


def is_git_repo(path):
    return os.path.exists(os.path.join(path, ".git"))


# ─── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def status():
    cfg = load_config()
    projects = cfg.get("projects", [])
    # Filtrar proyectos que existan
    projects = [p for p in projects if os.path.isdir(p)]

    return jsonify({
        "git_available": git_available(),
        "logged_in": bool(cfg.get("token") or cfg.get("password")),
        "username": cfg.get("username", ""),
        "auth_type": cfg.get("auth_type", ""),
        "current_repo": cfg.get("current_repo", ""),
        "current_repo_name": os.path.basename(cfg.get("current_repo", "")) if cfg.get("current_repo") else "",
        "projects": projects
    })


@app.route("/api/install_git", methods=["POST"])
def install_git():
    if git_available():
        return jsonify({"ok": True, "msg": "Git ya está instalado."})
    try:
        if platform.system() == "Windows":
            url = "https://github.com/git-for-windows/git/releases/download/v2.44.0.windows.1/Git-2.44.0-64-bit.exe"
            tmp = os.path.join(tempfile.gettempdir(), "git_installer.exe")
            import urllib.request
            urllib.request.urlretrieve(url, tmp)
            subprocess.Popen([tmp, "/VERYSILENT", "/NORESTART"])
            return jsonify(
                {"ok": True, "msg": "Instalando Git... Esto puede tomar unos minutos. Reiniciá la app cuando termine."})
        else:
            return jsonify({"ok": False,
                            "msg": "Instalación automática solo disponible en Windows. Instalá Git manualmente desde https://git-scm.com"})
    except Exception as e:
        return jsonify({"ok": False, "msg": f"Error al descargar Git: {str(e)}"})


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    auth_type = data.get("auth_type", "token")
    username = data.get("username", "").strip()

    cfg = load_config()
    cfg["username"] = username
    cfg["auth_type"] = auth_type

    if auth_type == "token":
        token = data.get("token", "").strip()
        if not token:
            return jsonify({"ok": False, "msg": "El token no puede estar vacío."})
        # Verify token
        import urllib.request, urllib.error
        req = urllib.request.Request(
            "https://api.github.com/user",
            headers={"Authorization": f"token {token}", "User-Agent": "GitFacil"}
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                user_data = json.loads(resp.read())
                cfg["token"] = token
                cfg["username"] = user_data.get("login", username)
                save_config(cfg)
                return jsonify({"ok": True, "msg": f"¡Conectado como {cfg['username']}!", "username": cfg["username"]})
        except urllib.error.HTTPError as e:
            return jsonify({"ok": False, "msg": "Token inválido. Verificá que copiaste bien el token."})
        except Exception as e:
            return jsonify({"ok": False, "msg": f"No se pudo conectar a GitHub: {str(e)}"})
    else:
        password = data.get("password", "").strip()
        if not password:
            return jsonify({"ok": False, "msg": "La contraseña no puede estar vacía."})
        cfg["password"] = password
        cfg["token"] = password  # GitHub uses PAT as password now
        save_config(cfg)
        return jsonify({"ok": True, "msg": f"Credenciales guardadas para {username}."})


@app.route("/api/logout", methods=["POST"])
def logout():
    cfg = load_config()
    cfg.pop("token", None)
    cfg.pop("password", None)
    cfg.pop("auth_type", None)
    save_config(cfg)
    return jsonify({"ok": True})


@app.route("/api/projects", methods=["GET"])
def projects():
    """Obtener lista de todos los proyectos guardados"""
    cfg = load_config()
    projects_list = cfg.get("projects", [])
    # Filtrar proyectos que aún existan
    valid_projects = [p for p in projects_list if os.path.isdir(p)]

    # Si la lista cambió (se borraron carpetas), actualizar config
    if len(valid_projects) != len(projects_list):
        cfg["projects"] = valid_projects
        save_config(cfg)

    return jsonify({"ok": True, "projects": valid_projects})


@app.route("/api/switch_project", methods=["POST"])
def switch_project():
    """Cambiar a otro proyecto"""
    data = request.json
    path = data.get("path", "").strip()

    if not path or not os.path.isdir(path):
        return jsonify({"ok": False, "msg": "La carpeta no existe."})

    if not is_git_repo(path):
        return jsonify({"ok": False, "msg": "Esta carpeta no es un repositorio Git."})

    cfg = load_config()
    current_repo = cfg.get("current_repo", "")

    # Avisar si hay cambios sin guardar en el proyecto anterior
    has_pending = False
    if current_repo and os.path.isdir(current_repo):
        r = run_git(["status", "--short"], cwd=current_repo)
        if r["ok"] and r["out"]:
            has_pending = True

    cfg["current_repo"] = path
    save_config(cfg)

    return jsonify({
        "ok": True,
        "msg": f"Cambiado a: {os.path.basename(path)}",
        "has_pending_changes": has_pending,
        "pending_message": "⚠️ El proyecto anterior tiene cambios sin guardar a GitHub" if has_pending else ""
    })


@app.route("/api/init_and_link", methods=["POST"])
def init_and_link():
    """Inicializar una carpeta como repo Git y conectar a GitHub"""
    data = request.json
    path = data.get("path", "").strip()
    github_url = data.get("github_url", "").strip()

    if not path or not os.path.isdir(path):
        return jsonify({"ok": False, "msg": "La carpeta no existe."})

    # Inicializar Git
    if not is_git_repo(path):
        r = run_git(["init"], cwd=path)
        if not r["ok"]:
            return jsonify({"ok": False, "msg": f"Error al inicializar: {r['err']}"})

    # Configurar identidad
    cfg = load_config()
    username = cfg.get("username", "usuario")
    run_git(["config", "user.email", f"{username}@gitfacil.app"], cwd=path)
    run_git(["config", "user.name", username], cwd=path)

    # Conectar con GitHub si se proporciona URL
    if github_url:
        remote_r = run_git(["remote"], cwd=path)
        if "origin" not in (remote_r["out"] if remote_r["ok"] else ""):
            r = run_git(["remote", "add", "origin", github_url], cwd=path)
            if not r["ok"]:
                return jsonify({"ok": False, "msg": f"Error al conectar con GitHub: {r['err']}"})

    # Recargar config y actualizar
    cfg = load_config()
    cfg["current_repo"] = path

    # Agregar a lista de proyectos
    if "projects" not in cfg:
        cfg["projects"] = []
    if path not in cfg["projects"]:
        cfg["projects"].append(path)

    save_config(cfg)

    return jsonify({
        "ok": True,
        "msg": "✅ Proyecto inicializado correctamente.",
        "path": path
    })


@app.route("/api/open_repo", methods=["POST"])
def open_repo():
    data = request.json
    path = data.get("path", "").strip()
    if not path or not os.path.isdir(path):
        return jsonify({"ok": False, "msg": "La carpeta no existe."})
    if not is_git_repo(path):
        # Init new repo
        r = run_git(["init"], cwd=path)
        if not r["ok"]:
            return jsonify({"ok": False, "msg": r["err"]})

    # Cargar config
    cfg = load_config()
    cfg["current_repo"] = path

    # Agregar a lista de proyectos
    if "projects" not in cfg:
        cfg["projects"] = []
    if path not in cfg["projects"]:
        cfg["projects"].append(path)

    save_config(cfg)
    return jsonify({"ok": True, "msg": f"Proyecto abierto: {os.path.basename(path)}", "path": path})


@app.route("/api/clone", methods=["POST"])
def clone():
    data = request.json
    url = data.get("url", "").strip()
    dest = data.get("dest", "").strip()
    if not url:
        return jsonify({"ok": False, "msg": "La URL no puede estar vacía."})
    if not dest:
        return jsonify({"ok": False, "msg": "Elegí una carpeta de destino."})

    cfg = load_config()
    run_git(["config", "user.email", f"{cfg.get('username', 'user')}@gitfacil.app"])
    run_git(["config", "user.name", cfg.get('username', 'GitFacil User')])

    if not os.path.exists(dest):
        os.makedirs(dest)
    r = run_git(["clone", url, dest])
    if r["ok"]:
        repo_path = dest
        cfg = load_config()
        cfg["current_repo"] = repo_path

        # Agregar a lista de proyectos
        if "projects" not in cfg:
            cfg["projects"] = []
        if repo_path not in cfg["projects"]:
            cfg["projects"].append(repo_path)

        save_config(cfg)
        return jsonify({"ok": True, "msg": f"Proyecto descargado correctamente.", "path": repo_path})
    else:
        err = r["err"].replace(load_config().get("token", "NOTOKEN"), "***")
        return jsonify({"ok": False, "msg": f"Error al clonar: {err}"})


@app.route("/api/repo_info")
def repo_info():
    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path or not os.path.isdir(path):
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    # Branch actual
    branch_r = run_git(["branch", "--show-current"], cwd=path)
    branch = branch_r["out"] or "main"

    # Remote
    remote_r = run_git(["remote", "get-url", "origin"], cwd=path)
    remote = remote_r["out"] if remote_r["ok"] else "Sin remoto"

    # Status
    status_r = run_git(["status", "--short"], cwd=path)
    changed_files = []
    if status_r["ok"] and status_r["out"]:
        for line in status_r["out"].splitlines():
            if line.strip():
                changed_files.append({"status": line[:2].strip(), "file": line[3:]})

    # Branches
    branches_r = run_git(["branch", "-a"], cwd=path)
    branches = []
    if branches_r["ok"]:
        for b in branches_r["out"].splitlines():
            b = b.strip()
            if b.startswith("* "):
                b = b[2:]
            if "HEAD" not in b:
                branches.append(b)

    return jsonify({
        "ok": True,
        "branch": branch,
        "remote": remote,
        "changed_files": changed_files,
        "branches": branches,
        "path": path,
        "name": os.path.basename(path)
    })


@app.route("/api/save_changes", methods=["POST"])
def save_changes():
    data = request.json
    message = data.get("message", "").strip()
    files_to_add = data.get("files_to_add", [])  # Lista de archivos a agregar

    if not message:
        message = f"Guardado el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}"

    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    if not files_to_add:
        return jsonify({"ok": False, "msg": "Seleccioná al menos un archivo para guardar."})

    # Set git identity if not set
    run_git(["config", "user.email", f"{cfg.get('username', 'user')}@gitfacil.app"], cwd=path)
    run_git(["config", "user.name", cfg.get('username', 'GitFacil User')], cwd=path)

    # Add solo los archivos seleccionados
    for file in files_to_add:
        r = run_git(["add", file], cwd=path)
        if not r["ok"]:
            return jsonify({"ok": False, "msg": f"Error al agregar {file}: {r['err']}"})

    # Commit
    r = run_git(["commit", "-m", message], cwd=path)
    if not r["ok"]:
        if "nothing to commit" in r["out"] + r["err"]:
            return jsonify({"ok": False, "msg": "No hay cambios nuevos para guardar."})
        return jsonify({"ok": False, "msg": f"Error al guardar: {r['err']}"})

    # Push
    branch_r = run_git(["branch", "--show-current"], cwd=path)
    branch = branch_r["out"] or "main"

    remote_r = run_git(["remote"], cwd=path)
    if remote_r["ok"] and remote_r["out"]:
        r2 = run_git(["push", "origin", branch], cwd=path)
        if not r2["ok"]:
            if "set-upstream" in r2["err"]:
                r2 = run_git(["push", "--set-upstream", "origin", branch], cwd=path)
            if not r2["ok"]:
                return jsonify(
                    {"ok": True, "msg": f"✅ Guardado localmente. ⚠️ No se pudo subir a GitHub: {r2['err'][:100]}"})
        return jsonify({"ok": True, "msg": "✅ ¡Cambios guardados y subidos a GitHub correctamente!"})
    else:
        return jsonify({"ok": True, "msg": "✅ Cambios guardados localmente (no hay GitHub configurado)."})


@app.route("/api/toggle_ignore", methods=["POST"])
def toggle_ignore():
    """Ignorar o dejar de ignorar un archivo"""
    data = request.json
    file_path = data.get("file", "").strip()

    cfg = load_config()
    repo_path = cfg.get("current_repo", "")
    if not repo_path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    ignored = load_ignored_files(repo_path)

    if file_path in ignored:
        ignored.remove(file_path)
        action = "deignorado"
    else:
        ignored.append(file_path)
        action = "ignorado"

    save_ignored_files(repo_path, ignored)
    return jsonify({"ok": True, "msg": f"Archivo {action}.", "ignored": ignored})


@app.route("/api/get_ignored_files")
def get_ignored_files():
    """Obtener lista de archivos ignorados"""
    cfg = load_config()
    repo_path = cfg.get("current_repo", "")
    if not repo_path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto.", "ignored": []})

    ignored = load_ignored_files(repo_path)
    return jsonify({"ok": True, "ignored": ignored})


@app.route("/api/fetch_changes", methods=["POST"])
def fetch_changes():
    """Ver qué cambios hay para traer sin aplicarlos"""
    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    # Primero hacer fetch
    r = run_git(["fetch"], cwd=path)
    if not r["ok"]:
        return jsonify({"ok": False, "msg": f"Error al conectar con GitHub: {r['err']}"})

    # Obtener rama actual
    branch_r = run_git(["branch", "--show-current"], cwd=path)
    branch = branch_r["out"] or "main"

    # Ver si hay cambios para traer
    diff_r = run_git(["log", f"HEAD..origin/{branch}", "--oneline"], cwd=path)

    if not diff_r["ok"] or not diff_r["out"]:
        return jsonify({
            "ok": True,
            "has_changes": False,
            "msg": "✅ Tu proyecto está actualizado. No hay cambios nuevos."
        })

    # Si hay cambios, obtener detalles
    commits = []
    for line in diff_r["out"].splitlines():
        parts = line.split(None, 1)
        if parts:
            commits.append({
                "hash": parts[0],
                "message": parts[1] if len(parts) > 1 else ""
            })

    # Ver conflictos potenciales
    merge_r = run_git(["merge-base", f"origin/{branch}", "HEAD"], cwd=path)
    merge_base = merge_r["out"] if merge_r["ok"] else ""

    return jsonify({
        "ok": True,
        "has_changes": True,
        "branch": branch,
        "commits": commits,
        "message": f"📥 Hay {len(commits)} cambio(s) para traer"
    })


@app.route("/api/pull", methods=["POST"])
def pull():
    cfg = load_config()
    path = cfg.get("current_repo", "")

    # Primero, ver si hay cambios locales sin guardar
    status_r = run_git(["status", "--short"], cwd=path)
    has_local_changes = status_r["ok"] and bool(status_r["out"])

    if has_local_changes:
        return jsonify({
            "ok": False,
            "msg": "⚠️ Tenés cambios sin guardar a GitHub. Guardá primero antes de traer cambios.",
            "needs_save": True
        })

    r = run_git(["pull"], cwd=path)
    if r["ok"]:
        return jsonify({"ok": True, "msg": "✅ Proyecto actualizado desde GitHub."})

    # Detectar conflictos
    if "conflict" in r["err"].lower() or "conflict" in r["out"].lower():
        return jsonify({
            "ok": False,
            "msg": "⚠️ Hay conflictos entre tus cambios y los de GitHub. Necesitás resolver esto manualmente.",
            "has_conflict": True,
            "details": r["err"] or r["out"]
        })

    return jsonify({"ok": False, "msg": r["err"]})


@app.route("/api/history")
def history():
    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    r = run_git([
        "log", "--pretty=format:%H|%h|%s|%an|%ad|%D",
        "--date=format:%d/%m/%Y %H:%M", "-50"
    ], cwd=path)

    if not r["ok"]:
        return jsonify({"ok": False, "msg": "No hay historial todavía. ¡Guardá tus primeros cambios!"})

    commits = []
    for line in r["out"].splitlines():
        parts = line.split("|", 5)
        if len(parts) >= 5:
            commits.append({
                "hash": parts[0],
                "short": parts[1],
                "message": parts[2],
                "author": parts[3],
                "date": parts[4],
                "refs": parts[5] if len(parts) > 5 else ""
            })

    return jsonify({"ok": True, "commits": commits})


@app.route("/api/rollback", methods=["POST"])
def rollback():
    data = request.json
    commit_hash = data.get("hash", "").strip()
    mode = data.get("mode", "safe")  # safe = new commit reverting, hard = reset

    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    if mode == "hard":
        r = run_git(["reset", "--hard", commit_hash], cwd=path)
        if not r["ok"]:
            return jsonify({"ok": False, "msg": f"Error: {r['err']}"})
        return jsonify(
            {"ok": True, "msg": "✅ Proyecto restaurado a esa versión. Los cambios posteriores fueron eliminados."})
    else:
        # Create a restore commit
        r = run_git(["diff", "--quiet", "HEAD"], cwd=path)
        r2 = run_git(["checkout", commit_hash, "--", "."], cwd=path)
        if not r2["ok"]:
            return jsonify({"ok": False, "msg": f"Error al restaurar: {r2['err']}"})

        run_git(["config", "user.email", f"{cfg.get('username', 'user')}@gitfacil.app"], cwd=path)
        run_git(["config", "user.name", cfg.get('username', 'GitFacil User')], cwd=path)

        r3 = run_git(["commit", "-m", f"🔄 Restaurado a versión {commit_hash[:7]}"], cwd=path)
        if not r3["ok"] and "nothing to commit" not in (r3["out"] + r3["err"]):
            return jsonify({"ok": False, "msg": f"Error al crear commit de restauración: {r3['err']}"})

        return jsonify(
            {"ok": True, "msg": f"✅ Proyecto restaurado a esa versión. Se guardó un nuevo punto de control."})


@app.route("/api/diff")
def diff():
    hash1 = request.args.get("h1", "")
    hash2 = request.args.get("h2", "HEAD")
    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    r = run_git(["diff", hash1, hash2, "--stat"], cwd=path)
    r2 = run_git(["diff", hash1, hash2], cwd=path)

    return jsonify({
        "ok": True,
        "stat": r["out"],
        "diff": r2["out"][:50000]  # Limit size
    })


@app.route("/api/branches", methods=["GET"])
def get_branches():
    cfg = load_config()
    path = cfg.get("current_repo", "")
    if not path:
        return jsonify({"ok": False, "msg": "No hay proyecto abierto."})

    r = run_git(["branch", "-a", "-v"], cwd=path)
    current_r = run_git(["branch", "--show-current"], cwd=path)
    current = current_r["out"]

    branches = []
    if r["ok"]:
        for line in r["out"].splitlines():
            is_current = line.startswith("*")
            line = line.strip().lstrip("* ")
            parts = line.split(None, 2)
            if parts and "HEAD" not in parts[0]:
                branches.append({
                    "name": parts[0],
                    "hash": parts[1] if len(parts) > 1 else "",
                    "msg": parts[2] if len(parts) > 2 else "",
                    "current": parts[0] == current
                })

    return jsonify({"ok": True, "branches": branches, "current": current})


@app.route("/api/create_branch", methods=["POST"])
def create_branch():
    data = request.json
    name = data.get("name", "").strip().replace(" ", "-")
    cfg = load_config()
    path = cfg.get("current_repo", "")

    r = run_git(["checkout", "-b", name], cwd=path)
    if r["ok"]:
        return jsonify({"ok": True, "msg": f"✅ Rama '{name}' creada y activada."})
    return jsonify({"ok": False, "msg": r["err"]})


@app.route("/api/switch_branch", methods=["POST"])
def switch_branch():
    data = request.json
    name = data.get("name", "").strip()
    cfg = load_config()
    path = cfg.get("current_repo", "")

    r = run_git(["checkout", name], cwd=path)
    if r["ok"]:
        return jsonify({"ok": True, "msg": f"✅ Cambiado a la rama '{name}'."})
    return jsonify({"ok": False, "msg": r["err"]})


@app.route("/api/my_repos")
def my_repos():
    cfg = load_config()
    token = cfg.get("token", "")
    username = cfg.get("username", "")
    if not token:
        return jsonify({"ok": False, "msg": "Necesitás iniciar sesión primero."})

    import urllib.request, urllib.error
    req = urllib.request.Request(
        f"https://api.github.com/user/repos?per_page=50&sort=updated",
        headers={"Authorization": f"token {token}", "User-Agent": "GitFacil"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            repos = json.loads(resp.read())
            result = [{"name": r["name"], "url": r["clone_url"],
                       "description": r.get("description") or "",
                       "updated": r.get("updated_at", "")[:10],
                       "private": r.get("private", False)} for r in repos]
            return jsonify({"ok": True, "repos": result})
    except Exception as e:
        return jsonify({"ok": False, "msg": str(e)})


@app.route("/api/set_remote", methods=["POST"])
def set_remote():
    data = request.json
    url = data.get("url", "").strip()
    cfg = load_config()
    path = cfg.get("current_repo", "")

    remote_r = run_git(["remote"], cwd=path)
    if remote_r["ok"] and "origin" in remote_r["out"]:
        run_git(["remote", "set-url", "origin", url], cwd=path)
    else:
        run_git(["remote", "add", "origin", url], cwd=path)

    return jsonify({"ok": True, "msg": "✅ GitHub configurado para este proyecto."})


def open_browser():
    import time
    time.sleep(1.2)
    webbrowser.open("http://127.0.0.1:5000")


if __name__ == "__main__":
    threading.Thread(target=open_browser, daemon=True).start()
    app.run(debug=False, port=5000, host="127.0.0.1")