#!/usr/bin/env python3
"""impl-task-exec の事前チェック(preflight)と事後検証(verify)を行う。

使い方:
  preflight-and-verify.py preflight <プロジェクトDir> <タスクID> --repo <対象MS>
  preflight-and-verify.py verify    <プロジェクトDir> <タスクID> --repo <対象MS> --cmd "<検証コマンド>"
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def split_row(line: str) -> list[str]:
    cells = re.split(r"(?<!\\)\|", line.strip().strip("|"))
    return [c.replace("\\|", "|").strip() for c in cells]


def is_sep(line: str) -> bool:
    return bool(line.strip()) and set(line.strip()) <= set("|-: ")


def section_table(text: str, heading: str):
    """`## {heading}` 見出し直下の最初の表を (ヘッダ, 行リスト) で返す。なければ None。"""
    lines = text.splitlines()
    start = next(
        (i for i, l in enumerate(lines) if re.match(rf"^##\s+{re.escape(heading)}\s*$", l)),
        None,
    )
    if start is None:
        return None
    header, rows = None, []
    for line in lines[start + 1:]:
        s = line.strip()
        if re.match(r"^#{1,6}\s", s):
            break
        if not s.startswith("|"):
            if header:
                break
            continue
        if is_sep(s):
            continue
        cells = split_row(s)
        if header is None:
            header = cells
        else:
            rows.append(cells)
    return (header, rows) if header else None


def is_work(path: str) -> bool:
    return "_work/" in path


def find_task(proj_dir: Path, task_id: str):
    readme = proj_dir / "README.md"
    if not readme.exists():
        raise SystemExit(f"NG: README.md がありません: {proj_dir}")
    text = read(readme)
    status_m = re.search(r"^- ステータス:\s*(\S+)", text, re.M)
    proj_status = status_m.group(1) if status_m else ""

    table = section_table(text, "タスク")
    if not table:
        raise SystemExit("NG: README.md にタスク表がありません")
    header, rows = table
    idx = {n: header.index(n) for n in ("ID", "依存", "詳細", "状態") if n in header}
    if "ID" not in idx or "詳細" not in idx:
        raise SystemExit("NG: タスク表に ID / 詳細 列がありません")

    for r in rows:
        if r[idx["ID"]] == task_id:
            link_m = re.search(r"\]\(<?([^)>]+)>?\)", r[idx["詳細"]])
            rel = Path(link_m.group(1)) if link_m else None
            state = r[idx["状態"]] if "状態" in idx and idx["状態"] < len(r) else "active"
            deps = r[idx["依存"]] if "依存" in idx and idx["依存"] < len(r) else "-"
            return proj_status, state, deps, (proj_dir / rel).resolve() if rel else None
    raise SystemExit(f"NG: タスク {task_id} が README.md に見つかりません")


def run_git(repo: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def cmd_preflight(proj_dir: Path, task_id: str, repo: Path):
    errors, warnings = [], []
    proj_status, state, deps, task_path = find_task(proj_dir, task_id)

    if proj_status != "approved":
        errors.append(f"README.md のステータスが approved ではありません（現在: {proj_status or '不明'}）")
    if state != "active":
        errors.append(f"タスク {task_id} の状態が active ではありません（現在: {state}）")
    if not task_path or not task_path.exists():
        errors.append(f"タスク詳細が存在しません: {task_path}")
    else:
        undecided = section_table(read(task_path), "未確定事項")
        if undecided:
            filled = [r for r in undecided[1] if any(c.strip() for c in r)]
            if filled:
                warnings.append(f"task.md に未確定事項が {len(filled)} 件残っています（手順3で解消が必要）")

    if deps not in ("", "-"):
        warnings.append(f"先行タスクへの依存があります: {deps}（完了済みか確認してください）")

    st = run_git(repo, ["status", "--porcelain"])
    if st.returncode != 0:
        errors.append(f"git status に失敗しました: {st.stderr.strip()}")
    else:
        dirty = [l for l in st.stdout.splitlines() if not is_work(l)]
        if dirty:
            errors.append("対象MSの git 作業ツリーがクリーンではありません:\n  " + "\n  ".join(dirty[:10]))

    for w in warnings:
        print(f"WARN: {w}")
    if errors:
        for e in errors:
            print(f"NG: {e}", file=sys.stderr)
        raise SystemExit(1)
    print(f"OK: {task_id} のプリフライトチェックを通過しました（{task_path}）")


def cmd_verify(proj_dir: Path, task_id: str, repo: Path, verify_cmd: str):
    _, _, _, task_path = find_task(proj_dir, task_id)
    work_dir = proj_dir / "_work" / f"impl-{task_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    # 1. diff.patch 生成（変更済み + 未追跡ファイル。_work 配下は除外）
    diff_res = run_git(repo, ["diff", "HEAD", "--", ".", ":(exclude)**/_work/**"])
    untracked = [
        u for u in run_git(repo, ["ls-files", "--others", "--exclude-standard"]).stdout.splitlines()
        if not is_work(u)
    ]
    patch_parts = [diff_res.stdout]
    for u in untracked:
        p = repo / u
        if not p.is_file():
            continue
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        patch_parts.append(
            f"\ndiff --git a/{u} b/{u}\nnew file\n--- /dev/null\n+++ b/{u}\n"
            f"@@ -0,0 +1,{len(lines)} @@\n" + "".join(f"+{l}\n" for l in lines)
        )
    patch_path = work_dir / "diff.patch"
    patch_path.write_text("".join(patch_parts), encoding="utf-8")

    # 2. 変更ファイルと task.md「対象箇所」の突合
    tracked = run_git(repo, ["diff", "--name-only", "HEAD"]).stdout.splitlines()
    changed = sorted({c for c in [*tracked, *untracked] if not is_work(c)})
    hints = []
    if task_path and task_path.exists():
        tbl = section_table(read(task_path), "対象箇所")
        if tbl:
            hints = [r[1].strip("` ") for r in tbl[1] if len(r) >= 2 and r[1].strip("` ")]
    unexpected = [c for c in changed if hints and not any(h in c or c in h for h in hints)]

    # 3. ビルド・テスト・Lint コマンド実行
    cmd_res = subprocess.run(verify_cmd, shell=True, cwd=str(repo), capture_output=True, text=True)

    # 4. 結果保存
    report = [
        f"# Verify Result: {task_id}",
        f"Command: {verify_cmd}",
        f"ExitCode: {cmd_res.returncode}",
        "",
        "## Changed Files",
        *(f"- {c}" for c in changed),
        "",
        "## Unexpected Files (task.md 対象箇所と部分一致しないもの)",
        *([f"- {u}" for u in unexpected] or ["- なし"]),
        "",
        "## STDOUT",
        cmd_res.stdout,
        "",
        "## STDERR",
        cmd_res.stderr,
    ]
    result_path = work_dir / "verify-result.txt"
    result_path.write_text("\n".join(report), encoding="utf-8")

    if unexpected:
        print("WARN: 対象箇所に記載のないファイルが変更されています:", ", ".join(unexpected))
    if cmd_res.returncode != 0:
        print(f"NG: 検証コマンドが失敗しました（exit={cmd_res.returncode}）。詳細: {result_path}", file=sys.stderr)
        raise SystemExit(1)
    print(f"OK: 検証コマンド通過。結果: {result_path} / 差分: {patch_path}")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)

    p1 = sub.add_parser("preflight")
    p1.add_argument("proj_dir", type=Path)
    p1.add_argument("task_id")
    p1.add_argument("--repo", type=Path, required=True)

    p2 = sub.add_parser("verify")
    p2.add_argument("proj_dir", type=Path)
    p2.add_argument("task_id")
    p2.add_argument("--repo", type=Path, required=True)
    p2.add_argument("--cmd", required=True)

    args = p.parse_args()
    if args.action == "preflight":
        cmd_preflight(args.proj_dir.resolve(), args.task_id, args.repo.resolve())
    else:
        cmd_verify(args.proj_dir.resolve(), args.task_id, args.repo.resolve(), args.cmd)


if __name__ == "__main__":
    main()
