"""Check the installed smog-lean wheel against the workshop fixture."""

import shutil
from importlib.resources import files
from pathlib import Path
from tempfile import TemporaryDirectory

from smog import Codebase
from smog_lean import lean


def main() -> None:
    assert files("smog_lean").joinpath("py.typed").is_file()
    fixture = Path(__file__).resolve().parent / "fixtures" / "workshop"
    with TemporaryDirectory() as temp:
        project = Path(temp, "workshop")
        shutil.copytree(fixture, project, ignore=shutil.ignore_patterns(".lake"))
        model = lean(Codebase(project), bodies=True)
        assert {module.name for module in model.modules} == {"Demo", "Demo.Model", "Main"}
        proof = next(theorem for theorem in model.theorems if theorem.name == "implicitProof")
        assert proof.elaborated_body and "Probe.unwrap" in proof.elaborated_body.used_constants()


if __name__ == "__main__":
    main()
