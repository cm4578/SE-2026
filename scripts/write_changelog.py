import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile


def main():
    branch = subprocess.check_output(
        ["git", "branch", "--show-current"], encoding="utf-8"
    ).strip()
    release = re.fullmatch(r"release/(v[0-9]+\.[0-9]+\.[0-9]+)-.+", branch)
    if not release:
        raise SystemExit("請在 release/v版本號-描述 分支執行 changelog:write。")

    version = release[1]
    draft = subprocess.check_output(
        ["git-cliff", "--offline", "--unreleased", "--tag", version], encoding="utf-8"
    )
    heading = f"## {version}\n"
    _, separator, notes = draft.partition(heading)
    if not separator:
        raise SystemExit("目前沒有可寫入這個版本的提交。")

    path = Path("CHANGELOG.md")
    if path.exists():
        # 保留人工審閱過的舊版本及文件開頭。重跑時只取代本版的草稿。
        existing = path.read_text(encoding="utf-8")
        sections = re.split(r"(?=^## v[0-9]+\.[0-9]+\.[0-9]+\b)", existing, flags=re.M)
        header = sections.pop(0)
        if sections and sections[0].splitlines()[0] == heading.rstrip():
            sections.pop(0)
        draft = header.rstrip() + "\n\n" + heading + notes.rstrip() + "\n"
        if sections:
            draft += "\n" + "".join(sections)

    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temporary_path = Path(temp.name)
    try:
        temporary_path.write_text(draft, encoding="utf-8", newline="\n")
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
