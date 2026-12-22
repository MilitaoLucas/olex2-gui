#!/usr/bin/env python3
"""
download_gh_artifacts.py

Downloads GitHub Actions artifacts for a repo, either from a specific
workflow run or the latest run of a given workflow (optionally filtered
by branch).

Requirements: requests  (pip install requests --break-system-packages)

Auth: export a GitHub token with `repo` (or `actions:read`) scope:
    export GITHUB_TOKEN=ghp_xxxxxxxxxxxx

Usage:
    python download_gh_artifacts.py -r owner/repo -o ./artifacts [options]

Defaults fetch the binaries of the latest AK-Kleemiss/NoSpherA2 release (what
Olex2 ships; --release v1.3.0 pins one, --release '' takes the latest green
c-cpp_all.yml run on master instead), and ptb from the latest AK-Kleemiss/ptb
release into hart-win64/ptb.exe, hart-lin64/ptb and hart-mac64/ptb beside
--out-dir, and occ's share/ data (pinned by the build's occ submodule) into
hart-*/occ/share. Then nsf-distr.py builds the hart-*.zip:
    python get-github-artifact-claude.py

Examples:
    python download_gh_artifacts.py -r acme/widgets -R 123456789
    python download_gh_artifacts.py -r acme/widgets -w ci.yml -b main
    python download_gh_artifacts.py -r acme/widgets -w ci.yml -b main -n "build-*"
"""

import argparse
import fnmatch
import hashlib
import os
import shutil
import sys
import tarfile
import zipfile
from io import BytesIO

import requests

TAR_MODES = {
    ".tar": "r:",
    ".tar.gz": "r:gz",
    ".tgz": "r:gz",
    ".tar.bz2": "r:bz2",
    ".tar.xz": "r:xz",
}


def _tar_mode_for(filename: str) -> str | None:
    lower = filename.lower()
    for ext, mode in TAR_MODES.items():
        if lower.endswith(ext):
            return mode
    return None


def extract_nested_archives(directory: str):
    """Find zip/tar archives inside an extracted artifact and extract those too."""
    for entry in os.listdir(directory):
        path = os.path.join(directory, entry)
        if not os.path.isfile(path):
            continue

        tar_mode = _tar_mode_for(entry)
        if tar_mode:
            dest = os.path.join(directory, entry.split(".tar")[0] + "_tar")
            os.makedirs(dest, exist_ok=True)
            try:
                with tarfile.open(path, tar_mode) as tf:
                    tf.extractall(dest)
                print(f"    Extracted nested tarball '{entry}' -> {dest}")
            except tarfile.TarError as e:
                print(f"    Warning: failed to extract '{entry}': {e}")
        elif entry.lower().endswith(".zip"):
            dest = os.path.join(directory, entry[:-4] + "_zip")
            os.makedirs(dest, exist_ok=True)
            try:
                with zipfile.ZipFile(path) as zf:
                    zf.extractall(dest)
                print(f"    Extracted nested zip '{entry}' -> {dest}")
            except zipfile.BadZipFile as e:
                print(f"    Warning: failed to extract '{entry}': {e}")

API = "https://api.github.com"


def gh_session(token: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    return s


def resolve_run_id(session: requests.Session, repo: str, workflow: str, branch: str | None) -> int:
    print(f"Looking up latest successful run for workflow '{workflow}'"
          + (f" on branch '{branch}'" if branch else "") + "...")
    params = {"per_page": 1, "status": "success"}
    if branch:
        params["branch"] = branch

    resp = session.get(f"{API}/repos/{repo}/actions/workflows/{workflow}/runs", params=params)
    resp.raise_for_status()
    runs = resp.json().get("workflow_runs", [])
    if not runs:
        print("Error: no matching workflow run found", file=sys.stderr)
        sys.exit(1)

    run_id = runs[0]["id"]
    print(f"Resolved run ID: {run_id}")
    return run_id


def resolve_latest_run_repo_wide(session: requests.Session, repo: str, branch: str | None) -> int:
    """Find the most recent successful run across ALL workflows in the repo."""
    print("Looking up latest successful run across all workflows"
          + (f" on branch '{branch}'" if branch else "") + "...")
    params = {"per_page": 1, "status": "success"}
    if branch:
        params["branch"] = branch

    resp = session.get(f"{API}/repos/{repo}/actions/runs", params=params)
    resp.raise_for_status()
    runs = resp.json().get("workflow_runs", [])
    if not runs:
        print("Error: no successful workflow runs found for this repo", file=sys.stderr)
        sys.exit(1)

    run_id = runs[0]["id"]
    print(f"Resolved run ID: {run_id} (workflow: {runs[0].get('name', 'unknown')})")
    return run_id


def download_artifacts(
    session: requests.Session,
    repo: str,
    run_id: int,
    out_dir: str,
    name_filter: str | None,
):
    print(f"Fetching artifact list for run {run_id}...")
    resp = session.get(
        f"{API}/repos/{repo}/actions/runs/{run_id}/artifacts", params={"per_page": 100}
    )
    resp.raise_for_status()
    artifacts = resp.json().get("artifacts", [])

    if not artifacts:
        print(f"No artifacts found for run {run_id}.")
        return

    print(f"Found {len(artifacts)} artifact(s).")
    os.makedirs(out_dir, exist_ok=True)

    for artifact in artifacts:
        name = artifact["name"]
        artifact_id = artifact["id"]
        expired = artifact["expired"]
        size = artifact["size_in_bytes"]

        if name_filter and not fnmatch.fnmatch(name, name_filter):
            print(f"Skipping '{name}' (doesn't match filter '{name_filter}')")
            continue

        if expired:
            print(f"Skipping '{name}' (expired, no longer downloadable)")
            continue

        print(f"Downloading '{name}' ({size} bytes)...")
        dl_resp = session.get(
            f"{API}/repos/{repo}/actions/artifacts/{artifact_id}/zip", stream=True
        )
        dl_resp.raise_for_status()

        zip_path = os.path.join(out_dir, f"{name}.zip")
        with open(zip_path, "wb") as f:
            for chunk in dl_resp.iter_content(chunk_size=8192):
                f.write(chunk)
        print(f"  Saved zip -> {zip_path}")

        extract_dir = os.path.join(out_dir, name)
        os.makedirs(extract_dir, exist_ok=True)
        try:
            with zipfile.ZipFile(zip_path) as zf:
                zf.extractall(extract_dir)
            print(f"  Extracted to {extract_dir}")
            extract_nested_archives(extract_dir)
        except zipfile.BadZipFile:
            print(f"  Warning: '{zip_path}' is not a valid zip, left as-is")

    print(f"Done. Artifacts saved under: {out_dir}")


# release asset -> (extras dir, file name) as nsf-distr.py and Olex2 expect them
PTB_ASSETS = {
    "ptb.exe": ("hart-win64", "ptb.exe"),
    "ptb_linux_static": ("hart-lin64", "ptb"),
    "ptb_macos": ("hart-mac64", "ptb"),
}


def get_release(session: requests.Session, repo: str, tag: str):
    resp = session.get(f"{API}/repos/{repo}/releases/" + ("latest" if tag == "latest" else f"tags/{tag}"))
    resp.raise_for_status()
    rel = resp.json()
    assets = {a["name"]: a for a in rel["assets"]}
    sums = {}
    if "SHA256SUMS" in assets:
        txt = session.get(assets["SHA256SUMS"]["url"], headers={"Accept": "application/octet-stream"})
        txt.raise_for_status()
        for line in txt.text.splitlines():
            parts = line.split()
            if len(parts) == 2:
                sums[parts[1].lstrip("*")] = parts[0]
    return rel, assets, sums


def get_asset(session: requests.Session, assets: dict, sums: dict, name: str) -> bytes:
    if name not in assets:
        print(f"Error: release has no asset '{name}'", file=sys.stderr)
        sys.exit(1)
    dl = session.get(assets[name]["url"], headers={"Accept": "application/octet-stream"})
    dl.raise_for_status()
    if name in sums and hashlib.sha256(dl.content).hexdigest() != sums[name]:
        print(f"Error: SHA256 mismatch for '{name}'", file=sys.stderr)
        sys.exit(1)
    return dl.content


def download_release(session: requests.Session, repo: str, tag: str, out_dir: str, name_filter: str | None) -> str:
    """NoSpherA2-* assets of a release into <out_dir>/<asset stem>/, the layout of
    download_artifacts, so nsf-distr.py finds them; returns the tag"""
    rel, assets, sums = get_release(session, repo, tag)
    print(f"Release '{rel['tag_name']}' from {repo}")
    for name in assets:
        stem = name.split(".tar")[0] if _tar_mode_for(name) else name.removesuffix(".zip")
        if stem == name or not stem.startswith("NoSpherA2-"):
            continue
        if name_filter and not fnmatch.fnmatch(stem, name_filter):
            continue
        dest = os.path.join(out_dir, stem)
        os.makedirs(dest, exist_ok=True)
        with open(os.path.join(dest, name), "wb") as f:
            f.write(get_asset(session, assets, sums, name))
        print(f"  {name} -> {dest}" + (" (sha256 ok)" if name in sums else ""))
        extract_nested_archives(dest)
    return rel["tag_name"]


def fetch_ptb(session: requests.Session, repo: str, extras_dir: str):
    rel, assets, sums = get_release(session, repo, "latest")
    print(f"pTB release '{rel['tag_name']}' from {repo}")
    for name, (sub, fname) in PTB_ASSETS.items():
        data = get_asset(session, assets, sums, name)
        dest = os.path.join(extras_dir, sub)
        os.makedirs(dest, exist_ok=True)
        path = os.path.join(dest, fname)
        with open(path, "wb") as f:
            f.write(data)
        os.chmod(path, 0o755)
        print(f"  {name} -> {path}" + (" (sha256 ok)" if name in sums else ""))


def fetch_occ_share(session: requests.Session, repo: str, head: str, extras_dir: str):
    """occ data (basis sets incl. ECPs, methods, dftd3/4, solvent, xtb) from the occ
    submodule commit of head (a sha or tag), into hart-*/occ/share where NoSpherA2 and Olex2 look"""
    resp = session.get(f"{API}/repos/{repo}/contents/occ", params={"ref": head})
    resp.raise_for_status()
    sub = resp.json()
    occ_repo = sub["submodule_git_url"].split("github.com/")[1].removesuffix(".git")
    print(f"occ data from {occ_repo}@{sub['sha'][:9]} (submodule of {repo}@{head[:9]})")
    tb = session.get(f"{API}/repos/{occ_repo}/tarball/{sub['sha']}")
    tb.raise_for_status()
    with tarfile.open(fileobj=BytesIO(tb.content), mode="r:gz") as tf:
        members = [(m, m.name.split("/", 2)) for m in tf.getmembers() if m.isfile()]
        files = {p[2]: tf.extractfile(m).read() for m, p in members if len(p) == 3 and p[1] == "share"}
    if not any(f.startswith("basis/") for f in files) or not any(f.startswith("methods/") for f in files):
        print("Error: occ share/ lacks basis/ or methods/", file=sys.stderr)
        sys.exit(1)
    for sub_dir in sorted({d for d, _ in PTB_ASSETS.values()}):
        dest = os.path.join(extras_dir, sub_dir, "occ", "share")
        shutil.rmtree(dest, ignore_errors=True)
        for rel, data in files.items():
            path = os.path.join(dest, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(data)
        print(f"  {len(files)} files -> {dest}")


def main():
    parser = argparse.ArgumentParser(description="Download GitHub Actions artifacts")
    parser.add_argument("-r", "--repo", default="AK-Kleemiss/NoSpherA2", help="owner/repo")
    parser.add_argument("-o", "--out-dir", default="./artifacts", help="output directory")
    parser.add_argument("--release", default="latest",
                        help="release tag whose binaries to fetch (default the latest release; "
                             "pass '' or -R for CI artifacts instead)")
    parser.add_argument("-R", "--run-id", type=int, help="specific workflow run ID")
    parser.add_argument(
        "-w", "--workflow", default="c-cpp_all.yml",
        help="workflow file or ID (default c-cpp_all.yml; pass -w '' for the "
             "most recent successful run across ALL workflows in the repo)",
    )
    parser.add_argument("-b", "--branch", default="master", help="filter latest run by branch")
    parser.add_argument("-n", "--name-filter", help="glob filter for artifact names, e.g. 'build-*'")
    parser.add_argument("--ptb-repo", default="AK-Kleemiss/ptb",
                        help="repo whose latest release supplies ptb (pass '' to skip)")
    parser.add_argument("--extras-dir", default=None,
                        help="where hart-win64/lin64/mac64 live (default: parent of --out-dir, "
                             "as in nsf-distr.py)")
    parser.add_argument("--no-occ", action="store_true",
                        help="skip copying occ's share/ data into hart-*/occ/share")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        print("Error: set GITHUB_TOKEN env var", file=sys.stderr)
        sys.exit(1)

    session = gh_session(token)

    run_id = args.run_id
    if args.release and not run_id:
        head = download_release(session, args.repo, args.release, args.out_dir, args.name_filter)
    else:
        if not run_id:
            if args.workflow:
                run_id = resolve_run_id(session, args.repo, args.workflow, args.branch)
            else:
                run_id = resolve_latest_run_repo_wide(session, args.repo, args.branch)
        download_artifacts(session, args.repo, run_id, args.out_dir, args.name_filter)
        resp = session.get(f"{API}/repos/{args.repo}/actions/runs/{run_id}")
        resp.raise_for_status()
        head = resp.json()["head_sha"]

    extras = args.extras_dir or os.path.dirname(os.path.abspath(args.out_dir))
    if not args.no_occ:
        fetch_occ_share(session, args.repo, head, extras)
    if args.ptb_repo:
        fetch_ptb(session, args.ptb_repo, extras)


if __name__ == "__main__":
    main()