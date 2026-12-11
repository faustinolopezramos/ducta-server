"""The phase's acceptance: a person uploads a CSV and an Excel file, sees their data and
brings them into DUCTA — with Spark impossible to import, and without writing code.

Runs in a child process where ``import pyspark`` (and Delta, py4j) fails.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

SCRIPT = r"""
import sys
for name in ("pyspark", "py4j", "delta"):
    sys.modules[name] = None  # `import name` now raises ImportError

import io, os
from pathlib import Path
import pandas as pd
from cryptography.fernet import Fernet

work = Path(sys.argv[1])
os.chdir(work)
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{work / 'server.db'}"
os.environ["DUCTA_SECRETS_KEY"] = Fernet.generate_key().decode()

from ducta.console.cli import UnifiedCLI
assert UnifiedCLI().run(["init", "project", "--name", "proj", "--path", str(work / "proj")]) == 0

from fastapi.testclient import TestClient
from ducta_server.server.dependencies import get_current_user
from ducta_server.server.main import create_app
from ducta_server.server.models.auth import User

app = create_app()
app.dependency_overrides[get_current_user] = lambda: User(
    id="u1", username="ana", email="ana@example.com", roles=["developer"])
src = {"source": str(work / "proj")}
base = "/api/projects/proj/sources"

book = io.BytesIO()
with pd.ExcelWriter(book) as writer:
    pd.DataFrame({"store": ["A", "B", "C"], "total": [2.5, 4.0, 1.0]}).to_excel(
        writer, sheet_name="Ventas", index=False)
csv = b"id,customer,amount\n1,Ana,10.5\n2,Luis,7\n"

with TestClient(app) as client:
    for name, data, rows in (("clientes.csv", csv, 2), ("ventas.xlsx", book.getvalue(), 3)):
        up = client.post(f"{base}/uploads", params={**src, "filename": name}, content=data)
        assert up.status_code == 201, up.text
        assert up.json()["preview"]["total_rows"] == rows
        done = client.post(f"{base}/uploads/{up.json()['upload_id']}/import", params=src,
                           json={"name": name.split(".")[0]})
        source = client.get(f"{base}/{done.json()['id']}", params=src).json()
        assert source["status"] == "ready", source
        dataset = source["details"]["datasets"][0]
        seen = client.get(f"/api/projects/proj/datasets/{dataset}/preview", params=src).json()
        assert seen["available"] and seen["total_rows"] == rows, seen

assert "pyspark" not in {m.split(".")[0] for m in sys.modules if sys.modules[m] is not None}
print("OK without Spark")
"""


def test_a_csv_and_an_excel_file_come_in_without_spark(tmp_path: Path):
    done = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(SCRIPT), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert done.returncode == 0, done.stderr[-3000:]
    assert "OK without Spark" in done.stdout
