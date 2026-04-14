from __future__ import annotations
import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from intelligence_pipeline.pipeline_paths import get_pipeline_paths
except ImportError:
    from pipeline_paths import get_pipeline_paths


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bulk replace old email with new email in selected workspace files")
    parser.add_argument("--old-email", type=str, default="mk.knight970@gmail.com")
    parser.add_argument("--new-email", type=str, default="musharraf@mkazi.live")
    parser.add_argument(
        "--include-env",
        action="store_true",
        help="Also apply replacement inside .env",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    paths = get_pipeline_paths()

    files_to_scan: list[Path] = [
        paths.pipeline_dir / "outreach_template.md",
        paths.pipeline_dir / "professional_profile.md",
    ]

    files_to_scan.extend(sorted(paths.outreach_dir.glob("*.md")))

    if args.include_env:
        files_to_scan.append(paths.base_dir / ".env")

    updated = 0
    scanned = 0

    for file_path in files_to_scan:
        if not file_path.exists() or not file_path.is_file():
            continue

        scanned += 1
        try:
            content = file_path.read_text(encoding="utf-8")
        except Exception as error:
            print(f"Error reading {file_path}: {error}")
            continue

        if args.old_email not in content:
            continue

        new_content = content.replace(args.old_email, args.new_email)
        try:
            file_path.write_text(new_content, encoding="utf-8")
            updated += 1
            print(f"Updated {file_path}")
        except Exception as error:
            print(f"Error writing {file_path}: {error}")

    print(f"Email update complete. Scanned={scanned}, Updated={updated}")


if __name__ == "__main__":
    main()
