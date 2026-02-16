"""
Compile all project source files into a single text document.
Run: python compile_project.py
Output: FULL_PROJECT_CODE.txt
"""
import os

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# All files to include, in logical order
FILES = [
    # Root config & entry
    ".env",
    "requirements.txt",
    "config.py",
    "run.py",
    "create_admin.py",
    "seed_db.py",
    # App core
    "app/__init__.py",
    "app/models/user.py",
    # Routes
    "app/routes/main.py",
    "app/routes/admin.py",
    "app/routes/attendance.py",
    # Templates
    "app/templates/_base.html",
    "app/templates/index.html",
    "app/templates/admin_login.html",
    "app/templates/admin_dashboard.html",
    "app/templates/admin_settings.html",
    "app/templates/admin_reports.html",
    "app/templates/manage_holidays.html",
    "app/templates/manual_attendance.html",
    "app/templates/staff_login.html",
    "app/templates/staff_dashboard.html",
    "app/templates/kiosk.html",
    # Partials
    "app/templates/partials/reports_partial.html",
    "app/templates/partials/settings_partial.html",
    # Static JS
    "app/static/js/kiosk.js",
]

SEPARATOR = "=" * 80

def main():
    output_path = os.path.join(PROJECT_ROOT, "FULL_PROJECT_CODE.txt")
    total_lines = 0

    with open(output_path, "w", encoding="utf-8") as out:
        out.write(SEPARATOR + "\n")
        out.write("  FACE RECOGNITION ATTENDANCE SYSTEM — COMPLETE SOURCE CODE\n")
        out.write(SEPARATOR + "\n")
        out.write(f"  Generated from: {PROJECT_ROOT}\n")
        out.write(f"  Total files: {len(FILES)}\n")
        out.write(SEPARATOR + "\n\n")

        # Directory tree
        out.write("PROJECT STRUCTURE:\n")
        out.write("-" * 40 + "\n")
        for f in FILES:
            out.write(f"  {f}\n")
        out.write("-" * 40 + "\n\n\n")

        for filepath in FILES:
            full_path = os.path.join(PROJECT_ROOT, filepath)
            if not os.path.exists(full_path):
                out.write(f"\n{'#' * 80}\n")
                out.write(f"# FILE: {filepath}  [NOT FOUND]\n")
                out.write(f"{'#' * 80}\n\n")
                continue

            with open(full_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

            line_count = content.count("\n") + 1
            total_lines += line_count

            out.write(f"\n{'#' * 80}\n")
            out.write(f"# FILE: {filepath}\n")
            out.write(f"# LINES: {line_count}\n")
            out.write(f"{'#' * 80}\n\n")
            out.write(content)
            if not content.endswith("\n"):
                out.write("\n")
            out.write("\n")

        out.write(f"\n{SEPARATOR}\n")
        out.write(f"  END OF PROJECT — {len(FILES)} files, ~{total_lines} total lines\n")
        out.write(f"{SEPARATOR}\n")

    print(f"Done! Written to: {output_path}")
    print(f"Total files: {len(FILES)}")
    print(f"Total lines: ~{total_lines}")

if __name__ == "__main__":
    main()
