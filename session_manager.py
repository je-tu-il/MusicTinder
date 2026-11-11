# -*- coding: utf-8 -*-
"""Session persistence, JSON export/import, and missing-file conflict handling for MusicTinder."""

from datetime import datetime, timezone
import json
import os
import pickle
import shutil
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_SESSION_FILE = os.path.join(os.path.expanduser("~"), "music_tinder_session.json")
LEGACY_SESSION_FILE = os.path.join(os.path.expanduser("~"), "music_tinder_session.pkl")
VALID_AUDIO_EXTENSIONS = (".mp3", ".wav", ".ogg")


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    result = []
    for item in items:
        if isinstance(item, str) and item and item not in seen:
            seen.add(item)
            result.append(item)
    return result


def build_session_state(
    folder_path: str,
    music_files: List[str],
    current_index: int,
    keep_list: List[str],
    delete_list: List[str],
    completed: Optional[bool] = None,
) -> Dict[str, Any]:
    total = len(music_files)
    idx = max(0, min(int(current_index), total))
    is_completed = (idx >= total) if completed is None else bool(completed)
    return {
        "version": 1,
        "folder_path": str(folder_path or ""),
        "music_files": list(music_files),
        "current_index": idx,
        "keep_list": list(keep_list),
        "delete_list": list(delete_list),
        "completed": is_completed,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }


def normalize_session_state(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("Le fichier de sauvegarde doit contenir un objet JSON valide.")

    required = ("folder_path", "music_files", "current_index", "keep_list", "delete_list")
    for key in required:
        if key not in raw:
            raise ValueError(f"Champ manquant dans la sauvegarde : '{key}'.")

    folder_path = raw["folder_path"]
    if not isinstance(folder_path, str):
        raise ValueError("Le champ 'folder_path' doit être une chaîne de caractères.")

    for list_key in ("music_files", "keep_list", "delete_list"):
        val = raw[list_key]
        if not isinstance(val, list) or not all(isinstance(p, str) for p in val):
            raise ValueError(f"Le champ '{list_key}' doit être une liste de chemins.")

    try:
        idx = int(raw["current_index"])
    except (TypeError, ValueError) as exc:
        raise ValueError("Le champ 'current_index' doit être un entier.") from exc

    return build_session_state(
        folder_path=folder_path,
        music_files=raw["music_files"],
        current_index=idx,
        keep_list=raw["keep_list"],
        delete_list=raw["delete_list"],
        completed=raw.get("completed"),
    )


def reconcile_session_files(state: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Filters out tracks that no longer exist on disk from music_files, keep_list, and delete_list.
    Adjusts current_index so already-sorted missing files do not shift the active position.
    """
    normalized = normalize_session_state(state)
    files = normalized["music_files"]
    idx = normalized["current_index"]

    past_files = files[:idx]
    remaining_files = files[idx:]

    existing_past: List[str] = []
    missing_past: List[str] = []
    for path in past_files:
        if os.path.isfile(path):
            existing_past.append(path)
        else:
            missing_past.append(path)

    existing_remaining: List[str] = []
    missing_remaining: List[str] = []
    for path in remaining_files:
        if os.path.isfile(path):
            existing_remaining.append(path)
        else:
            missing_remaining.append(path)

    existing_keep: List[str] = []
    missing_keep: List[str] = []
    for path in _dedupe_preserve_order(normalized["keep_list"]):
        if os.path.isfile(path):
            existing_keep.append(path)
        else:
            missing_keep.append(path)

    existing_delete: List[str] = []
    missing_delete: List[str] = []
    for path in _dedupe_preserve_order(normalized["delete_list"]):
        if os.path.isfile(path):
            existing_delete.append(path)
        else:
            missing_delete.append(path)

    new_music_files = existing_past + existing_remaining
    new_index = len(existing_past)

    all_missing = _dedupe_preserve_order(
        missing_keep + missing_delete + missing_remaining + missing_past
    )
    has_pending_review = bool(existing_keep or existing_delete)
    is_empty_session = (len(existing_remaining) == 0 and not has_pending_review) or (
        len(new_music_files) == 0 and not has_pending_review
    )
    completed = len(existing_remaining) == 0 and has_pending_review

    cleaned = build_session_state(
        folder_path=normalized["folder_path"],
        music_files=new_music_files,
        current_index=new_index,
        keep_list=existing_keep,
        delete_list=existing_delete,
        completed=completed,
    )

    report = {
        "missing_keep": missing_keep,
        "missing_delete": missing_delete,
        "missing_remaining": missing_remaining,
        "missing_past": missing_past,
        "all_missing": all_missing,
        "total_missing": len(all_missing),
        "has_conflicts": len(all_missing) > 0,
        "is_empty_session": is_empty_session,
    }
    return cleaned, report


def format_conflict_warning(report: Dict[str, Any]) -> str:
    parts = []
    if report["missing_keep"]:
        parts.append(f"{len(report['missing_keep'])} piste(s) marquée(s) à garder")
    if report["missing_delete"]:
        parts.append(f"{len(report['missing_delete'])} piste(s) marquée(s) à supprimer")
    if report["missing_remaining"]:
        parts.append(f"{len(report['missing_remaining'])} piste(s) restante(s) dans la file")
    if report["missing_past"] and not parts:
        parts.append(f"{len(report['missing_past'])} piste(s) déjà traitée(s)")

    detail = ", ".join(parts) if parts else f"{report['total_missing']} fichier(s)"
    return (
        f"Conflit détecté : {detail} introuvable(s) sur le disque.\n"
        "Ces fichiers ont été ignorés automatiquement sans interrompre votre progression."
    )


def save_session_json(state: Dict[str, Any], path: str = DEFAULT_SESSION_FILE) -> None:
    normalized = normalize_session_state(state)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as handle:
        json.dump(normalized, handle, indent=2, ensure_ascii=False)
    os.replace(tmp_path, path)


def load_session_file(
    json_path: str = DEFAULT_SESSION_FILE,
    legacy_pkl_path: str = LEGACY_SESSION_FILE,
) -> Optional[Dict[str, Any]]:
    if os.path.exists(json_path):
        try:
            with open(json_path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
            return normalize_session_state(raw)
        except Exception:
            return None

    if legacy_pkl_path and os.path.exists(legacy_pkl_path):
        try:
            with open(legacy_pkl_path, "rb") as handle:
                raw = pickle.load(handle)
            state = normalize_session_state(raw)
            save_session_json(state, json_path)
            try:
                os.remove(legacy_pkl_path)
            except OSError:
                pass
            return state
        except Exception:
            return None

    return None


def export_session_json(state: Dict[str, Any], export_path: str) -> None:
    save_session_json(state, export_path)


def import_session_json(import_path: str) -> Dict[str, Any]:
    with open(import_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    return normalize_session_state(raw)


def clear_saved_session(
    json_path: str = DEFAULT_SESSION_FILE,
    legacy_pkl_path: str = LEGACY_SESSION_FILE,
) -> None:
    for path in (json_path, legacy_pkl_path):
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


def _unique_destination(dest_dir: str, filename: str) -> str:
    candidate = os.path.join(dest_dir, filename)
    if not os.path.exists(candidate):
        return candidate
    stem, ext = os.path.splitext(filename)
    counter = 1
    while True:
        candidate = os.path.join(dest_dir, f"{stem}_{counter}{ext}")
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def safe_move_to_trash(delete_list: List[str], folder_path: str) -> Dict[str, Any]:
    base_dir = folder_path if folder_path and os.path.isdir(folder_path) else None
    moved: List[str] = []
    missing: List[str] = []
    errors: List[Tuple[str, str]] = []
    trash_dirs_used: List[str] = []

    for file_path in list(delete_list):
        if not os.path.isfile(file_path):
            missing.append(file_path)
            continue

        target_root = base_dir or os.path.dirname(file_path)
        trash_dir = os.path.join(target_root, "_Corbeille_MusicTinder")
        try:
            os.makedirs(trash_dir, exist_ok=True)
            if trash_dir not in trash_dirs_used:
                trash_dirs_used.append(trash_dir)
            dst = _unique_destination(trash_dir, os.path.basename(file_path))
            shutil.move(file_path, dst)
            moved.append(file_path)
        except Exception as exc:
            errors.append((file_path, str(exc)))

    return {
        "moved": moved,
        "missing": missing,
        "errors": errors,
        "trash_dir": trash_dirs_used[0] if trash_dirs_used else (
            os.path.join(base_dir, "_Corbeille_MusicTinder") if base_dir else ""
        ),
    }


def safe_delete_permanently(delete_list: List[str]) -> Dict[str, Any]:
    deleted: List[str] = []
    missing: List[str] = []
    errors: List[Tuple[str, str]] = []

    for file_path in list(delete_list):
        if not os.path.isfile(file_path):
            missing.append(file_path)
            continue
        try:
            os.remove(file_path)
            deleted.append(file_path)
        except Exception as exc:
            errors.append((file_path, str(exc)))

    return {
        "deleted": deleted,
        "missing": missing,
        "errors": errors,
    }
