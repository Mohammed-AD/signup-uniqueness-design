from pathlib import Path

root = Path("signup-uniqueness-design")
files = [
    "README.md", "design.md", ".gitignore",
    "prototype/app.py", "prototype/schema.sql",
    "prototype/test_race.py", "prototype/requirements.txt",
    "prototype/docker-compose.yml",
]

for name in files:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()

print("Done")