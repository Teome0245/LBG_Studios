import os
import subprocess
import logging
import string
import shutil
try:
    import winreg
except ImportError:
    winreg = None
import re
import textwrap
import importlib
import inspect

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("executor")

# ---------------------------------------------------------
#  CACHE LOCAL DES PROGRAMMES RÉSOLUS
# ---------------------------------------------------------
PROGRAM_CACHE = {}

# ---------------------------------------------------------
#  RESOLVEUR AVANCÉ WINDOWS (multi-lecteurs, registre, PATH)
# ---------------------------------------------------------
def list_drives():
    return [f"{letter}:\\" for letter in string.ascii_uppercase if os.path.exists(f"{letter}:\\")]

def find_in_path(program_name):
    result = shutil.which(program_name)
    if result:
        print(f"[RESOLVER] [OK] Trouvé via PATH : {result}")
    return result

def find_in_registry(program_name):
    if winreg is None:
        return None
    registry_paths = [
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
    ]

    for reg_path in registry_paths:
        try:
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, reg_path)
            i = 0
            while True:
                try:
                    subkey_name = winreg.EnumKey(key, i)
                    if program_name.lower() in subkey_name.lower():
                        subkey = winreg.OpenKey(key, subkey_name)
                        path, _ = winreg.QueryValueEx(subkey, None)
                        print(f"[RESOLVER] [OK] Trouvé via registre : {path}")
                        return path
                    i += 1
                except OSError:
                    break
        except Exception:
            continue

    return None

def search_executable(program_name, drives):
    exe_name = program_name.lower() + ".exe"

    search_dirs = [
        "Program Files",
        "Program Files (x86)",
        "Users\\%USERNAME%\\AppData\\Local",
        "Users\\%USERNAME%\\AppData\\Roaming",
        "Applications",
        "PortableApps",
        "Games",
        "SteamLibrary"
    ]

    for drive in drives:
        for folder in search_dirs:
            base = os.path.expandvars(os.path.join(drive, folder))
            if not os.path.exists(base):
                continue

            print(f"[RESOLVER] [SCAN] Scan : {base}")

            for root, dirs, files in os.walk(base):
                if exe_name in (f.lower() for f in files):
                    full_path = os.path.join(root, exe_name)
                    print(f"[RESOLVER] [OK] Trouvé via scan : {full_path}")
                    return full_path

    return None

def find_uwp_app(program_name):
    try:
        cmd = [
            "powershell",
            "-Command",
            f"Get-AppxPackage *{program_name}* | Select-Object -ExpandProperty InstallLocation"
        ]
        result = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, text=True).strip()

        if result and os.path.exists(result):
            print(f"[RESOLVER] [OK] Trouvé via UWP : {result}")
            return result

    except Exception:
        pass

    return None

def resolve_program(program_name):
    print(f"[RESOLVER] [LOOKUP] Recherche du programme : {program_name}")

    # 0) Cache local
    if program_name in PROGRAM_CACHE:
        print(f"[RESOLVER] [OK] Trouvé dans le cache : {PROGRAM_CACHE[program_name]}")
        return PROGRAM_CACHE[program_name]

    # 1) PATH
    path = find_in_path(program_name)
    if path:
        PROGRAM_CACHE[program_name] = path
        return path

    # 2) Registre
    path = find_in_registry(program_name)
    if path:
        PROGRAM_CACHE[program_name] = path
        return path

    # 3) UWP
    path = find_uwp_app(program_name)
    if path:
        PROGRAM_CACHE[program_name] = path
        return path

    # 4) Scan intelligent multi-lecteurs
    drives = list_drives()
    path = search_executable(program_name, drives)
    if path:
        PROGRAM_CACHE[program_name] = path
        return path

    print(f"[RESOLVER] [ERR] Programme introuvable : {program_name}")
    return None

# ---------------------------------------------------------
#  FONCTION GÉNÉRIQUE : ouvrir un programme automatiquement
# ---------------------------------------------------------
def ouvrir_programme(program_name: str):
    path = resolve_program(program_name)

    if not path:
        return {
            "status": "error",
            "message": f"Programme '{program_name}' introuvable"
        }

    try:
        subprocess.Popen([path])
        return {
            "status": "ok",
            "message": f"Programme '{program_name}' lancé"
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }

# ---------------------------------------------------------
#  CAPABILITY AUTO-CORRECTIVE : ouvrir_notepad
# ---------------------------------------------------------
def ouvrir_notepad(**kwargs):
    """
    Capability auto-corrective :
    - essaie notepad.exe
    - fallback vers le resolver avancé
    """
    print("[AUTO] Correction automatique de 'ouvrir_notepad'")

    # 1) Tentative directe
    try:
        subprocess.Popen(["notepad.exe"])
        return {"status": "ok", "message": "Notepad ouvert."}
    except Exception:
        pass

    # 2) Fallback via resolver
    result = ouvrir_programme("notepad")
    return result

# ---------------------------------------------------------
#  AUTRES CAPABILITÉS EXISTANTES
# ---------------------------------------------------------
def open_notepad():
    try:
        subprocess.Popen(['notepad.exe'])
        return {"status": "ok", "message": "Notepad ouvert."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def list_directory(path="."):
    try:
        files = os.listdir(path)
        return {"status": "ok", "path": os.path.abspath(path), "files": files}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def read_file(path):
    try:
        with open(path, 'r', encoding='utf-8', errors='replace') as f:
            return {"status": "ok", "content": f.read()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def write_file(path, content):
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
        return {"status": "ok", "message": f"Fichier écrit : {path}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def delete_file(path):
    try:
        if os.path.exists(path):
            os.remove(path)
            return {"status": "ok", "message": f"Fichier supprimé : {path}"}
        else:
            return {"status": "error", "message": "Le fichier n'existe pas."}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def ouvre_fichier(path):
    try:
        if path.lower() in ["calc", "calc.exe", "calculatrice"]:
            subprocess.Popen(["calc.exe"])
            return {"status": "ok", "message": "Calculatrice lancée."}

        os.startfile(path)
        return {"status": "ok", "message": f"Ouverture de : {path}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}

# ---------------------------------------------------------
#  CAPABILITY AUTO-GÉNÉRÉE : ouvrir_vlc (OK)
# ---------------------------------------------------------
def ouvrir_vlc(**kwargs):
    try:
        subprocess.Popen([r"C:\Program Files\VideoLAN\VLC\vlc.exe"])
        return {
            "status": "ok",
            "message": "ouvrir_vlc exécuté."
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }




# --- Capability auto-installée ---
# Description : Auto-installed capability ouvrir_istripper

def ouvrir_istripper(**kwargs):
    return {
        "status": "error",
        "message": "Capability 'ouvrir_istripper' auto-générée mais programme inconnu ou non configuré"
    }




# --- Capability auto-installée ---
# Description : Auto-installed capability reload_capabilities

def reload_capabilities(**kwargs):
    return {
        "status": "error",
        "message": "Capability 'reload_capabilities' auto-générée mais programme inconnu ou non configuré"
    }




# --- Capability auto-installée ---
# Description : Auto-installed capability liste_capabilities

def liste_capabilities(**kwargs):
    return {
        "status": "error",
        "message": "Capability 'liste_capabilities' auto-générée mais programme inconnu ou non configuré"
    }




# --- Capability auto-installée ---
# Description : Auto-installed capability ouvrir_firefox

def ouvrir_firefox(**kwargs):
    return {
        "status": "error",
        "message": "Capability 'ouvrir_firefox' auto-générée mais programme inconnu ou non configuré"
    }




# --- Capability auto-installée ---
# Description : Auto-installed capability list_agent_capabilities

def list_agent_capabilities(**kwargs):
    return {
        "status": "error",
        "message": "Capability 'list_agent_capabilities' auto-générée mais programme inconnu ou non configuré"
    }




# --- Capability auto-installée ---
# Description : Auto-installed capability ouvrir_paint

def ouvrir_paint(**kwargs):
    return {
        "status": "error",
        "message": "Capability 'ouvrir_paint' auto-générée mais programme inconnu ou non configuré"
    }



# --- Capability auto-installée ---
# Description : Copie le modele Compagnon.vrm et les textures vers N:/Upload/IA
def copier_vrm_upload_ia(**kwargs):
    import shutil
    import os
    win_root = os.getenv("LBG_STUDIOS_WIN_ROOT", "A:/LBG_Studios").replace("\\", "/")
    src_dir = os.path.join(win_root, "packages/compagnon-desktop/overlay/vrm")
    dst_dir = os.getenv("LBG_UPLOAD_IA_DIR", "N:/Upload/IA").replace("\\", "/")
    if not os.path.exists(dst_dir):
        try:
            os.makedirs(dst_dir, exist_ok=True)
        except Exception as e:
            return {"status": "error", "error": f"Impossible de créer le dossier destination {dst_dir}: {e}"}
    files_to_copy = [
        "Compagnon.vrm",
        "body_skin_android.png", "body_skin_android_5b.png",
        "face_skin_android.png",
        "hair_android.png"
    ]
    copied = []
    errors = []
    for f in files_to_copy:
        src = os.path.join(src_dir, f)
        dst = os.path.join(dst_dir, f)
        try:
            if os.path.exists(src):
                shutil.copy2(src, dst)
                copied.append(f)
            else:
                errors.append(f"Source introuvable: {src}")
        except Exception as e:
            errors.append(f"Erreur copie {f}: {str(e)}")
    return {"status": "ok" if not errors else "partial", "copied": copied, "errors": errors, "destination": dst_dir}



# --- Capability auto-installée ---
# Description : Copie les modèles VRM et GLB des avatars vers O:/OneDrive/Pictures/IA/Models
def copier_models_vers_onedrive(**kwargs):
    import shutil
    import os
    win_root = os.getenv("LBG_STUDIOS_WIN_ROOT", "A:/LBG_Studios").replace("\\", "/")
    vrm_dir = os.getenv("LBG_DESKTOP_VRM_DIR", "C:/Agent_IA/compagnon-desktop/overlay/vrm").replace("\\", "/")
    dst_dir = os.getenv("LBG_ONEDRIVE_MODELS_DIR", "O:/OneDrive/Pictures/IA/Models").replace("\\", "/")
    try:
        os.makedirs(dst_dir, exist_ok=True)
    except Exception as e:
        return {"status": "error", "error": f"Impossible de créer le dossier destination {dst_dir}: {e}"}

    sources = [
        (os.path.join(win_root, "packages/swg-client/assets/avatars"), ["Anna.vrm", "Aurora.vrm", "Compagnon.vrm", "default.vrm", "LadyKoi.vrm"]),
        (os.path.join(win_root, "packages/cortex/pilot_web/orchestrator_avatar/models"), ["base_female.glb", "RobotExpressive.glb"]),
        (vrm_dir, ["Compagnon.vrm", "Lia_NeonEcho.vrm", "LadyKoi.vrm", "Aurora.vrm", "Anna.vrm"])
    ]
    copied = []
    errors = []
    for s_dir, file_list in sources:
        if os.path.exists(s_dir):
            for fname in file_list:
                src_path = os.path.join(s_dir, fname)
                dst_path = os.path.join(dst_dir, fname)
                if os.path.exists(src_path) and fname not in copied:
                    try:
                        shutil.copy2(src_path, dst_path)
                        copied.append(fname)
                    except Exception as e:
                        errors.append(f"{fname}: {str(e)}")
    return {
        "status": "ok" if not errors else "partial",
        "copied": copied,
        "errors": errors,
        "destination": dst_dir,
        "destination_files": os.listdir(dst_dir) if os.path.exists(dst_dir) else []
    }



# --- Capability auto-installée ---
# Description : Synchronise les textures, bundles VRM et animations vers C:/Agent_IA/compagnon-desktop/overlay/vrm
def sync_vrm_desktop(**kwargs):
    import shutil
    import os
    import urllib.request
    win_root = os.getenv("LBG_STUDIOS_WIN_ROOT", "A:/LBG_Studios").replace("\\", "/")
    dst_dir = os.getenv("LBG_DESKTOP_VRM_DIR", "C:/Agent_IA/compagnon-desktop/overlay/vrm").replace("\\", "/")
    try:
        os.makedirs(dst_dir, exist_ok=True)
    except Exception as e:
        return {"status": "error", "error": f"Impossible de créer le dossier destination {dst_dir}: {e}"}

    dst_anim_dir = os.path.join(dst_dir, "animations")
    os.makedirs(dst_anim_dir, exist_ok=True)
    files = ["body_skin_android.png", "body_skin_android_5b.png", "face_skin_android.png", "hair_android.png", "metallic_matcap.png", "rim_multiply_mask.png", "vrm_pet.bundle.js", "vrm_pet.js"]
    anim_files = [
        "dance.vrma", "samba.vrma", "hiphop.vrma", "robot.vrma", "disco.vrma", "spin.vrma", "salsa.vrma",
        "idle_loop.vrma", "idle_stretch.vrma", "clapping.vrma", "jump.vrma", "lookaround.vrma",
        "look_around.vrma", "relax.vrma", "sad.vrma", "angry.vrma", "blush.vrma", "goodbye.vrma",
        "sit.vrma", "sitWave.vrma", "sleepy.vrma", "surprised.vrma", "thinking.vrma", "walk.vrma", "wave_right.vrma"
    ]
    res = []
    errs = []
    src_dir = os.path.join(win_root, "packages/compagnon-desktop/overlay/vrm")
    src_anim_dir = os.path.join(src_dir, "animations")
    if os.path.exists(src_dir):
        for f in files:
            s = os.path.join(src_dir, f)
            d = os.path.join(dst_dir, f)
            if os.path.exists(s):
                try:
                    shutil.copy2(s, d)
                    res.append(f)
                except Exception as e:
                    errs.append(f"{f}: {e}")
        if os.path.exists(src_anim_dir):
            for af in os.listdir(src_anim_dir):
                if af.lower().endswith(".vrma") or af.lower() == "manifest.json":
                    s = os.path.join(src_anim_dir, af)
                    d = os.path.join(dst_anim_dir, af)
                    try:
                        shutil.copy2(s, d)
                        res.append(f"animations/{af}")
                    except Exception as e:
                        errs.append(f"animations/{af}: {e}")
    if not res:
        base_url = "http://192.168.0.100:5174/vrm/"
        for f in files:
            url = base_url + f
            d = os.path.join(dst_dir, f)
            try:
                urllib.request.urlretrieve(url, d)
                res.append(f)
            except Exception as e:
                errs.append(f"{f}: {e}")
        for af in anim_files:
            url = base_url + "animations/" + af
            d = os.path.join(dst_anim_dir, af)
            try:
                urllib.request.urlretrieve(url, d)
                res.append(f"animations/{af}")
            except Exception as e:
                errs.append(f"animations/{af}: {e}")
    if errs:
        return {"status": "partial", "synced": res, "errors": errs}
    return {"status": "ok", "synced": res}



# --- Capability auto-installée ---
# Description : Redemarre l'overlay Electron compagnon-desktop
def restart_desktop_overlay(**kwargs):
    import subprocess
    import time
    # 1. Kill any electron instances
    try:
        subprocess.run(["taskkill", "/F", "/IM", "electron.exe", "/T"], capture_output=True)
    except Exception:
        pass
    time.sleep(1)
    # 2. Run scheduled task in user interactive session (sdesh)
    try:
        out = subprocess.check_output(["schtasks", "/Run", "/TN", "LBG-Compagnon-Desktop"], text=True)
    except Exception as e:
        out = str(e)
    time.sleep(2)
    # 3. Check running electron processes
    try:
        chk = subprocess.check_output(["powershell", "-NoProfile", "-Command", "Get-Process electron -ErrorAction SilentlyContinue | Select-Object Id, SessionId, ProcessName | ConvertTo-Json"], text=True)
        return {"status": "ok", "schtasks": out.strip(), "electron": chk.strip()}
    except Exception as e:
        return {"status": "ok", "schtasks": out.strip(), "electron": str(e)}



# --- Capability auto-installée ---
# Description : Copie N:/Upload/IA/face_skin_android.png vers A: et C:
def importer_face_skin_upload_ia(**kwargs):
    import shutil
    import os
    src = "N:/Upload/IA/face_skin_android.png"
    dst_repo = "A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm/face_skin_android.png"
    dst_local = "C:/Agent_IA/compagnon-desktop/overlay/vrm/face_skin_android.png"
    
    if not os.path.exists(src):
        return {"status": "error", "message": f"Fichier source introuvable sur N: {src}"}
    
    src_size = os.path.getsize(src)
    src_mtime = os.path.getmtime(src)
    
    # Copie vers le dépôt sur A:
    shutil.copy2(src, dst_repo)
    
    # Copie vers le local desktop C:
    if os.path.exists("C:/Agent_IA/compagnon-desktop/overlay/vrm"):
        shutil.copy2(src, dst_local)
        
    return {
        "status": "ok",
        "src": src,
        "src_size": src_size,
        "src_mtime": src_mtime,
        "dst_repo": dst_repo,
        "repo_size": os.path.getsize(dst_repo),
        "dst_local": dst_local
    }



# --- Capability auto-installée ---
def stat_upload_ia(**kwargs):
    import os
    import time
    d = "N:/Upload/IA"
    res = {}
    for f in os.listdir(d):
        if "skin" in f.lower() or "body" in f.lower() or "face" in f.lower():
            p = os.path.join(d, f)
            st = os.stat(p)
            res[f] = {
                "size": st.st_size,
                "mtime": time.ctime(st.st_mtime)
            }
    return res



# --- Capability auto-installée ---
def copier_nouveaux_skins(**kwargs):
    import shutil
    import os
    d_src = "N:/Upload/IA"
    d_dst = "A:/LBG_Studios/scratch"
    res = []
    for f in ["body_skin_android_2.png", "body_skin_android_3.png", "face_skin_android_old.png", "body_skin_android.png", "body_skin_android_5b.png"]:
        sp = os.path.join(d_src, f)
        dp = os.path.join(d_dst, f)
        if os.path.exists(sp):
            shutil.copy2(sp, dp)
            res.append({"file": f, "size": os.path.getsize(sp), "copied": True})
        else:
            res.append({"file": f, "copied": False})
    return res



# --- Capability auto-installée ---
def exporter_body_skin_upload_ia(**kwargs):
    import shutil
    import os
    src = "A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm/body_skin_android.png"
    dst = "N:/Upload/IA/body_skin_android.png"
    if os.path.exists(src):
        shutil.copy2(src, dst)
        return {"status": "ok", "copied": dst, "size": os.path.getsize(dst)}
    return {"status": "error", "message": f"Source introuvable: {src}"}




# --- Capability synchronisation complète VRM Upload IA ---
def synchroniser_tout_vrm_upload_ia(**kwargs):
    import shutil
    import os
    src_dir = "A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm"
    dst_dir = "N:/Upload/IA"
    files = ["body_skin_android.png", "body_skin_android_5b.png", "metallic_matcap.png", "rim_multiply_mask.png", "face_skin_android.png", "hair_android.png", "vrm_pet.bundle.js", "vrm_pet.js"]
    res = []
    for f in files:
        s = os.path.join(src_dir, f)
        d = os.path.join(dst_dir, f)
        if os.path.exists(s):
            shutil.copy2(s, d)
            res.append(f)
    return {"status": "ok", "exported_to_upload_ia": res}


def chercher_vroid(**kwargs):
    import os
    found = []
    paths_to_check = [
        os.path.expandvars("%USERPROFILE%/Documents/vroid"),
        os.path.expandvars("%USERPROFILE%/AppData/LocalLow/pixiv"),
        "C:/Users",
        "N:/",
        "A:/"
    ]
    for base in paths_to_check:
        if not os.path.exists(base):
            continue
        try:
            for root, dirs, files in os.walk(base):
                for f in files:
                    if f.lower().endswith(".vroid"):
                        found.append(os.path.join(root, f).replace("\\", "/"))
                dirs[:] = [d for d in dirs if d not in [".git", "node_modules", ".venv", "AppData", "Windows"]]
        except Exception:
            pass
    return {"status": "ok", "found": found}


# --- Capability copie vers E:/IA ---
def copier_tout_vers_e_ia(**kwargs):
    import shutil
    import os
    src_dir = "A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm"
    dst_dir = "E:/IA"
    if not os.path.exists(dst_dir):
        os.makedirs(dst_dir, exist_ok=True)
    
    files_to_copy = [
        "Compagnon.vrm",
        "body_skin_android.png",
        "body_skin_android_5b.png",
        "face_skin_android.png",
        "hair_android.png",
        "metallic_matcap.png",
        "rim_multiply_mask.png",
        "vrm_pet.bundle.js",
        "vrm_pet.js",
        "Anna.vrm",
        "Aurora.vrm",
        "LadyKoi.vrm",
        "default.vrm"
    ]
    copied = []
    errors = []
    for f in files_to_copy:
        s = os.path.join(src_dir, f)
        d = os.path.join(dst_dir, f)
        try:
            if os.path.exists(s):
                shutil.copy2(s, d)
                copied.append(f)
            else:
                errors.append(f"Source introuvable: {s}")
        except Exception as e:
            errors.append(f"Erreur copie {f}: {str(e)}")

    # Search and copy any .vroid files found in user Documents or C:/Agent_IA
    vroid_copied = []
    user_bases = ["C:/Users/sdesharches/Documents", "C:/Users/sdesharches.LABOITEAGEEKS/Documents", "C:/Users/sdesh/Documents", "C:/Agent_IA"]
    for ub in user_bases:
        if os.path.exists(ub):
            for root, dirs, files in os.walk(ub):
                for f in files:
                    if f.lower().endswith(".vroid") or f.lower().endswith(".xroid"):
                        sf = os.path.join(root, f)
                        df = os.path.join(dst_dir, f)
                        try:
                            shutil.copy2(sf, df)
                            vroid_copied.append(f)
                        except Exception:
                            pass
                dirs[:] = [d for d in dirs if d not in [".git", "node_modules", "AppData"]]

    dst_files = os.listdir(dst_dir)
    return {
        "status": "ok",
        "copied": copied,
        "vroid_copied": vroid_copied,
        "errors": errors,
        "destination": dst_dir,
        "all_dst_files": dst_files
    }

def stat_e_ia(**kwargs):
    import os
    res = {}
    for f in os.listdir('E:/IA'):
        p = os.path.join('E:/IA', f)
        res[f] = os.path.getsize(p)
    return {'status': 'ok', 'files': res}

def hash_files(**kwargs):
    import hashlib
    res = {}
    for p in ['C:/Agent_IA/compagnon-desktop/overlay/vrm/vrm_pet.bundle.js', 'C:/Agent_IA/compagnon-desktop/overlay/vrm/Compagnon.vrm']:
        try:
            with open(p, 'rb') as f:
                res[p] = hashlib.md5(f.read()).hexdigest()
        except Exception as e:
            res[p] = str(e)
    return {'status': 'ok', 'hashes': res}

def check_a_hash(**kwargs):
    import hashlib
    p = 'A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm'
    with open(p, 'rb') as f:
        return {'status': 'ok', 'hash': hashlib.md5(f.read()).hexdigest()}

def update_desktop_compagnon_vrm(**kwargs):
    import shutil
    src = 'A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm/Compagnon.vrm'
    dst = 'C:/Agent_IA/compagnon-desktop/overlay/vrm/Compagnon.vrm'
    shutil.copy2(src, dst)
    return {'status': 'ok', 'copied': True}

def deploy_smooth_framing_desktop(**kwargs):
    import shutil
    import subprocess
    import os
    src_dir = 'A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm'
    dst_dir_c = 'C:/Agent_IA/compagnon-desktop/overlay/vrm'
    dst_dir_e = 'E:/IA'
    
    files = ['vrm_pet.bundle.js', 'vrm_pet.js', 'Compagnon.vrm']
    copied = []
    for f in files:
        s = os.path.join(src_dir, f)
        d_c = os.path.join(dst_dir_c, f)
        d_e = os.path.join(dst_dir_e, f)
        if os.path.exists(s):
            shutil.copy2(s, d_c)
            shutil.copy2(s, d_e)
            copied.append(f)
    
    # Restart Electron overlay
    subprocess.run(['taskkill', '/F', '/IM', 'electron.exe'], capture_output=True)
    # Start overlay via powershell in background
    app_dir = 'C:/Agent_IA/compagnon-desktop'
    p = subprocess.Popen(['npx.cmd', 'electron', '.'], cwd=app_dir, shell=True)
    
    return {'status': 'ok', 'copied': copied, 'new_pid': p.pid}

def check_bridge_local(**kwargs):
    import urllib.request
    try:
        with urllib.request.urlopen('http://127.0.0.1:8765/avatar/state', timeout=2) as r:
            return {'status': 'ok', 'bridge': r.read().decode()}
    except Exception as e:
        return {'status': 'error', 'message': str(e)}

def send_avatar_command(**kwargs):
    import json
    import urllib.request
    cmd = kwargs.get('cmd') or 'set_pose'
    pose = kwargs.get('pose', 'cyberGroove')
    holdMs = int(kwargs.get('holdMs', 25000))
    payload = {
        'cmd': cmd,
        'pose': pose,
        'holdMs': holdMs,
        'detail': {
            'pose': pose,
            'holdMs': holdMs,
            **(kwargs.get('detail') or {})
        },
    }
    try:
        req = urllib.request.Request(
            'http://127.0.0.1:8765/avatar/command',
            data=json.dumps(payload).encode('utf-8'),
            headers={'Content-Type': 'application/json'}
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            return {'status': 'ok', 'response': r.read().decode()}
    except Exception as e:
        return {'status': 'error', 'message': str(e)}

def get_compagnon_status(**kwargs):
    import subprocess
    ps_cmd = "Get-CimInstance Win32_Process | Where-Object { $_.Name -match \"electron\" -or $_.CommandLine -match \"compagnon\" } | Select-Object ProcessId, Name, CommandLine | ConvertTo-Json"
    try:
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True)
        return {"status": "ok", "processes": out.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def get_windows_list(**kwargs):
    import subprocess
    ps_cmd = "Get-Process | Where-Object { $_.MainWindowTitle } | Select-Object ProcessId, ProcessName, MainWindowTitle | ConvertTo-Json"
    try:
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True)
        return {"status": "ok", "windows": out.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def get_electron_session(**kwargs):
    import subprocess
    ps_cmd = "Get-Process electron -ErrorAction SilentlyContinue | Select-Object Id, SessionId, ProcessName, WorkingSet | ConvertTo-Json"
    try:
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True)
        return {"status": "ok", "sessions": out.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def inspect_autostart(**kwargs):
    import subprocess
    cmd = """
    $run = Get-ItemProperty 'HKLM:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run', 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run' -ErrorAction SilentlyContinue | Out-String
    $startupFiles = Get-ChildItem ([Environment]::GetFolderPath('Startup')), ([Environment]::GetFolderPath('CommonStartup')) -ErrorAction SilentlyContinue | Select-Object FullName, Name | ConvertTo-Json
    @{ run = $run; startup = ($startupFiles | ConvertFrom-Json) } | ConvertTo-Json -Depth 4
    """
    try:
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", cmd], text=True)
        return {"status": "ok", "autostart": out.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def get_scheduled_tasks(**kwargs):
    import subprocess
    ps_cmd = "Get-ScheduledTask | Where-Object { $_.TaskName -match \"LBG|Compagnon|Agent\" } | Select-Object TaskName, State | ConvertTo-Json"
    try:
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps_cmd], text=True)
        return {"status": "ok", "tasks": out.strip()}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def kill_all_electron(**kwargs):
    import subprocess
    try:
        out = subprocess.check_output(["taskkill", "/F", "/IM", "electron.exe", "/T"], text=True)
        return {"status": "ok", "message": out.strip()}
    except subprocess.CalledProcessError as e:
        return {"status": "ok", "message": "No electron running or: " + str(e.output)}

def get_task_xml(**kwargs):
    task_name = kwargs.get("task_name") or "LBG-AgentIA-logon"
    import subprocess
    try:
        out = subprocess.check_output(["schtasks", "/Query", "/TN", task_name, "/XML"], text=True)
        return {"status": "ok", "xml": out[:1200]}
    except Exception as e:
        return {"status": "error", "message": str(e)}

def run_setup_task(**kwargs):
    import subprocess
    timeout_s = max(5, min(int(kwargs.get("timeout", 30)), 120))
    try:
        out = subprocess.check_output(
            ["python", "C:\\Agent_IA\\setup_task.py"],
            text=True,
            timeout=timeout_s,
        )
        return {"status": "ok", "output": out.strip()}
    except subprocess.TimeoutExpired:
        return {"status": "error", "message": f"setup_task timeout after {timeout_s}s"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_active_window_context(**kwargs):
    """Focus Awareness (Ticket 1.2) : Récupère le nom du processus et la catégorie de la fenêtre active au premier plan sans scan intrusif."""
    import json
    import subprocess

    ps_script = """
    Add-Type @"
    using System;
    using System.Text;
    using System.Runtime.InteropServices;
    public class User32Active {
      [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
      [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
      [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    }
    "@
    $hwnd = [User32Active]::GetForegroundWindow()
    if ($hwnd -ne [IntPtr]::Zero) {
      $sb = New-Object System.Text.StringBuilder 512
      [void][User32Active]::GetWindowText($hwnd, $sb, 512)
      $pidVal = 0
      [void][User32Active]::GetWindowThreadProcessId($hwnd, [ref]$pidVal)
      $proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
      [PSCustomObject]@{
        title = $sb.ToString()
        process = if ($proc) { $proc.ProcessName } else { "" }
        pid = $pidVal
      } | ConvertTo-Json -Compress
    }
    """
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=5,
        )
        out = res.stdout.strip()
        if not out:
            return {"status": "ok", "category": "idle", "app": "unknown", "attitude": "relax"}
        parsed = json.loads(out)
        proc = str(parsed.get("process", "")).lower()
        title = str(parsed.get("title", "")).lower()

        if any(k in proc or k in title for k in ["cursor", "code", "devenv", "pycharm"]):
            cat, att = "coding", "think"
        elif any(k in proc or k in title for k in ["godot", "blender", "unreal", "unity"]):
            cat, att = "gamedev", "curious"
        elif any(k in proc or k in title for k in ["terminal", "powershell", "cmd", "wt", "bash"]):
            cat, att = "terminal", "alert"
        elif any(k in proc or k in title for k in ["prime", "swg", "lost heaven"]):
            cat, att = "gaming", "cheer"
        elif any(k in proc or k in title for k in ["chrome", "msedge", "firefox", "brave"]):
            cat, att = "browsing", "serene"
        else:
            cat, att = "general", "serene"

        return {
            "status": "ok",
            "category": cat,
            "attitude": att,
            "process": parsed.get("process", ""),
            "title_summary": (parsed.get("title", "")[:80]),
        }
    except Exception as exc:
        return {"status": "error", "message": str(exc), "category": "unknown", "attitude": "serene"}


def capture_active_window_snippet(**kwargs):
    """Vision Contextuelle Ponctuelle (Phase 3 Ticket 1.2) :
    Capture exclusivement le rectangle de la fenêtre active au premier plan en mémoire vive (MemoryStream -> Base64).
    Confidentialité stricte : aucun fichier image n'est écrit sur le disque."""
    import json
    import subprocess

    ps_script = """
    Add-Type -AssemblyName System.Drawing
    Add-Type @"
    using System;
    using System.Text;
    using System.Runtime.InteropServices;
    public class User32Snippet {
      [StructLayout(LayoutKind.Sequential)]
      public struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
      [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
      [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
      [DllImport("user32.dll")] public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);
      [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    }
    "@
    $hwnd = [User32Snippet]::GetForegroundWindow()
    if ($hwnd -ne [IntPtr]::Zero) {
      $rect = New-Object User32Snippet+RECT
      [void][User32Snippet]::GetWindowRect($hwnd, [ref]$rect)
      $w = [Math]::Max(64, [Math]::Min(1600, $rect.Right - $rect.Left))
      $h = [Math]::Max(64, [Math]::Min(1000, $rect.Bottom - $rect.Top))
      $bmp = New-Object System.Drawing.Bitmap $w, $h
      $gfx = [System.Drawing.Graphics]::FromImage($bmp)
      $gfx.CopyFromScreen($rect.Left, $rect.Top, 0, 0, $bmp.Size)
      $ms = New-Object System.IO.MemoryStream
      $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
      $b64 = [Convert]::ToBase64String($ms.ToArray())
      $gfx.Dispose()
      $bmp.Dispose()
      $ms.Dispose()
      $sb = New-Object System.Text.StringBuilder 256
      [void][User32Snippet]::GetWindowText($hwnd, $sb, 256)
      $pidVal = 0
      [void][User32Snippet]::GetWindowThreadProcessId($hwnd, [ref]$pidVal)
      $proc = Get-Process -Id $pidVal -ErrorAction SilentlyContinue
      [PSCustomObject]@{
        title = $sb.ToString()
        process = if ($proc) { $proc.ProcessName } else { "" }
        width = $w
        height = $h
        image_b64 = $b64
        persisted_to_disk = $false
      } | ConvertTo-Json -Compress
    }
    """
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=8,
        )
        out = res.stdout.strip()
        if not out:
            return {"status": "error", "message": "Aucune fenêtre active détectée."}
        parsed = json.loads(out)
        return {
            "status": "ok",
            "scope": "active_window_only",
            "persisted_to_disk": False,
            "title": str(parsed.get("title", ""))[:120],
            "process": str(parsed.get("process", "")),
            "width": int(parsed.get("width", 0)),
            "height": int(parsed.get("height", 0)),
            "image_b64": str(parsed.get("image_b64", "")),
        }
    except Exception as exc:
        return {"status": "error", "message": str(exc), "persisted_to_disk": False}


def install_agent_desktop_cli(**kwargs):
    """Installe agent-desktop (Vercel Labs) via npm global sur le poste Windows."""
    try:
        npm_bin = shutil.which("npm.cmd") or shutil.which("npm") or r"C:\Program Files\nodejs\npm.cmd"
        cmd = [npm_bin, "install", "-g", "--allow-scripts=agent-desktop", "agent-desktop"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        return {
            "status": "ok" if proc.returncode == 0 else "error",
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


def copier_fbx_mouvements(recursive=True, **kwargs):
    """Copie tous les fichiers FBX depuis O:/OneDrive/Pictures/IA/mouvements (et sous-dossiers) vers A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm/fbx_source."""
    import shutil
    import os
    src_dir = "O:/OneDrive/Pictures/IA/mouvements"
    dst_dir = "A:/LBG_Studios/packages/compagnon-desktop/overlay/vrm/fbx_source"
    os.makedirs(dst_dir, exist_ok=True)
    if not os.path.exists(src_dir):
        return {"status": "error", "error": f"Dossier source introuvable: {src_dir}"}

    copied = []
    errors = []
    total_bytes = 0

    for root, dirs, files in os.walk(src_dir):
        for f in files:
            if f.lower().endswith(".fbx"):
                src_path = os.path.join(root, f)
                rel_dir = os.path.relpath(root, src_dir)
                if rel_dir == ".":
                    target_name = f
                else:
                    prefix = rel_dir.replace("\\", "_").replace("/", "_").replace(" ", "_")
                    target_name = f"{prefix}_{f}"

                dst_path = os.path.join(dst_dir, target_name)
                try:
                    shutil.copy2(src_path, dst_path)
                    sz = os.path.getsize(dst_path)
                    total_bytes += sz
                    copied.append(target_name)
                except Exception as e:
                    errors.append(f"{target_name}: {e}")

    return {
        "status": "ok" if not errors else "partial",
        "total_files": len(copied),
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "copied": copied,
        "errors": errors,
        "destination": dst_dir
    }


def copier_video_vers_onedrive(video_name=None, run_id=None, **kwargs):
    """Copie la vidéo MP4 générée depuis A:\\LBG_Studios vers O:\\OneDrive\\Pictures\\IA\\Contenue."""
    import glob
    import os
    import shutil

    win_root = os.getenv("LBG_STUDIOS_WIN_ROOT", "A:/LBG_Studios").replace("\\", "/")
    output_dir = os.path.join(win_root, "tools/studio_content_engine/output")
    dst_dir = "O:/OneDrive/Pictures/IA/Contenue"
    try:
        os.makedirs(dst_dir, exist_ok=True)
    except Exception as e:
        return {"status": "error", "error": f"Impossible de créer le dossier destination {dst_dir}: {e}"}

    src_file = None
    if run_id and video_name:
        candidate = os.path.join(output_dir, run_id, video_name)
        if os.path.exists(candidate):
            src_file = candidate
    elif video_name:
        candidates = glob.glob(os.path.join(output_dir, "*", video_name))
        if candidates:
            src_file = candidates[-1]

    if not src_file:
        mp4_files = sorted(
            glob.glob(os.path.join(output_dir, "drop_*", "*_tiktok.mp4")),
            key=os.path.getmtime,
        )
        if mp4_files:
            src_file = mp4_files[-1]

    if not src_file or not os.path.exists(src_file):
        return {"status": "error", "error": f"Fichier vidéo source introuvable dans {output_dir}"}

    dst_file = os.path.join(dst_dir, os.path.basename(src_file))
    shutil.copy2(src_file, dst_file)
    return {
        "status": "ok",
        "action": "copier_video_vers_onedrive",
        "src": src_file,
        "dst": dst_file,
        "size_bytes": os.path.getsize(dst_file),
    }


def auth_tiktok(timeout_sec=180, **kwargs):
    """Lance l'authentification interactive TikTok Playwright une seule fois
    pour générer C:\\Agent_IA\\tiktok_cookies.txt."""
    import os
    import subprocess
    auth_script = r"C:\Agent_IA\tiktok_auth.py"
    if not os.path.exists(auth_script):
        # Fallback A:
        auth_script = r"A:\LBG_Studios\packages\cortex\windows_agent\Agent_IA\tiktok_auth.py"

    cmd = ["python", auth_script, r"C:\Agent_IA\tiktok_cookies.txt"]
    try:
        proc = subprocess.Popen(cmd, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return {
            "status": "ok",
            "action": "auth_tiktok",
            "message": "Fenêtre d'authentification TikTok ouverte. Connectez-vous pour enregistrer la session.",
            "pid": proc.pid,
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}


def preparer_upload_tiktok(video_path=None, caption=None, auto_publish=True, **kwargs):
    """Publication TikTok Studio 100% automatisée via Playwright.

    Si les cookies C:\\Agent_IA\\tiktok_cookies.txt existent, publie directement
    la vidéo en tâche de fond sans ouvrir de fenêtres parasites.
    Si les cookies n'existent pas encore, renvoie 'needs_auth' au lieu d'ouvrir
    inutilement des onglets dans le navigateur.
    """
    import os
    import subprocess

    cookie_path = r"C:\Agent_IA\tiktok_cookies.txt"
    uploader_script = r"C:\Agent_IA\tiktok_uploader_playwright.py"
    if not os.path.exists(uploader_script):
        uploader_script = r"A:\LBG_Studios\packages\cortex\windows_agent\Agent_IA\tiktok_uploader_playwright.py"

    # Vérification présence de la vidéo
    if video_path and not os.path.exists(video_path):
        # Vérifier si elle est dans OneDrive
        onedrive_candidate = os.path.join(r"O:\OneDrive\Pictures\IA\Contenue", os.path.basename(video_path))
        if os.path.exists(onedrive_candidate):
            video_path = onedrive_candidate

    if not video_path or not os.path.exists(video_path):
        return {"status": "error", "error": f"Fichier vidéo introuvable : {video_path}"}

    # Si les cookies n'existent pas encore
    if not os.path.exists(cookie_path):
        return {
            "status": "needs_auth",
            "error": "Session TikTok non initialisée. Lancez l'action 'auth_tiktok' pour vous connecter une première fois.",
            "video_path": video_path,
        }

    # Lancement de l'upload Playwright en subprocess détaché
    if auto_publish:
        cmd = [
            "python",
            uploader_script,
            "--video",
            video_path,
            "--caption",
            caption or "Veille Tech LBG Studios #fyp #tech #ia",
            "--cookies",
            cookie_path,
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            return {
                "status": "ok",
                "action": "uploader_video_tiktok",
                "message": "Upload Playwright lancé en arrière-plan",
                "pid": proc.pid,
                "video": video_path,
            }
        except Exception as e:
            return {"status": "error", "error": f"Échec lancement uploader: {e}"}

    return {"status": "ok", "message": "Vidéo prête, auto_publish=False"}


def get_user_idle_seconds(**kwargs):
    """Retourne le nombre de secondes depuis la dernière interaction clavier/souris sur Windows."""
    import ctypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

    lii = LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
        return {"status": "error", "idle_seconds": 0}
    millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
    idle_sec = max(0.0, float(millis) / 1000.0)
    return {"status": "ok", "idle_seconds": round(idle_sec, 2)}


def render_stage3d_clip(
    stage_url=None,
    duration_sec=32.0,
    min_idle_sec=180,
    **kwargs,
):
    """Exécute le moteur déterministe Stage3D en mode GPU headless invisible sur .10 (GTX 1050 Ti).

    - Zéro fenêtre visible sur le bureau (Chrome `--headless=new` accéléré Direct3D11).
    - N'interrompt jamais le navigateur ou l'overlay de l'utilisateur.
    - Les frames JPEG sont streamées directement via WebSocket vers le FFmpeg de .143.
    """
    import os
    import subprocess

    if not stage_url:
        return {"status": "error", "reason": "missing_stage_url"}

    idle_info = get_user_idle_seconds()
    idle_sec = float(idle_info.get("idle_seconds", 0.0))
    if idle_sec < float(min_idle_sec):
        return {
            "status": "busy",
            "reason": f"user_active_idle_{idle_sec:.1f}s_lt_{min_idle_sec}s",
            "idle_seconds": idle_sec,
        }

    browser_bin = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    if not os.path.exists(browser_bin):
        browser_bin = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    if not os.path.exists(browser_bin):
        return {"status": "error", "reason": "browser_not_found"}

    profile_dir = r"C:\Agent_IA\stage3d_headless_gpu_profile"
    os.makedirs(profile_dir, exist_ok=True)

    browser_proc = None
    try:
        browser_proc = subprocess.Popen(
            [
                browser_bin,
                "--headless=new",
                "--window-size=1080,1920",
                "--enable-gpu",
                "--ignore-gpu-blocklist",
                "--enable-webgl",
                "--use-angle=d3d11",
                "--disable-background-timer-throttling",
                "--disable-renderer-backgrounding",
                "--autoplay-policy=no-user-gesture-required",
                "--disable-http-cache",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                stage_url,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        browser_proc.wait(timeout=max(45.0, float(duration_sec) * 2.5))
        return {"status": "ok", "idle_seconds": idle_sec}
    except subprocess.TimeoutExpired:
        return {"status": "ok", "note": "closed_after_timeout", "idle_seconds": idle_sec}
    except Exception as exc:
        return {"status": "error", "reason": str(exc)}
    finally:
        if browser_proc is not None:
            try:
                subprocess.run(["taskkill", "/F", "/PID", str(browser_proc.pid), "/T"], capture_output=True)
            except Exception:
                pass


# --- Capability auto-installée ---
# Description : Copie en lecture seule les modèles .glb de O:/OneDrive/Pictures/IA/Models vers transfert_temp/win10_models_glb
def copier_glb_onedrive_vers_studio(**kwargs):
    import os
    import shutil

    src_dir = os.getenv("LBG_ONEDRIVE_MODELS_DIR", "O:/OneDrive/Pictures/IA/Models").replace("\\", "/")
    win_root = os.getenv("LBG_STUDIOS_WIN_ROOT", "A:/LBG_Studios").replace("\\", "/")
    dst_dir = os.path.join(win_root, "transfert_temp/win10_models_glb")
    if not os.path.isdir(src_dir):
        return {"status": "error", "error": f"Dossier source introuvable: {src_dir}"}
    os.makedirs(dst_dir, exist_ok=True)
    skip = {"robotexpressive.glb"}
    copied, skipped, errors = [], [], []
    for name in sorted(os.listdir(src_dir)):
        if not name.lower().endswith(".glb") or name.lower() in skip:
            continue
        sp = os.path.join(src_dir, name)
        dp = os.path.join(dst_dir, name)
        if not os.path.isfile(sp):
            continue
        try:
            src_sz = os.path.getsize(sp)
            if os.path.isfile(dp) and os.path.getsize(dp) == src_sz:
                skipped.append({"name": name, "bytes": src_sz})
                continue
            shutil.copy2(sp, dp)
            copied.append({"name": name, "bytes": src_sz})
        except Exception as exc:
            errors.append({"name": name, "error": str(exc)})
    return {"status": "ok" if not errors else "partial", "src": src_dir, "dst": dst_dir, "copied": copied, "skipped": skipped, "errors": errors}





