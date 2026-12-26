"""Check that the weekly report distinguishes runner failures from survivors."""

import subprocess
from pathlib import Path


def test_mutation_pipeline_preserves_exit_status(tmp_path):
    workflow = (Path(__file__).parents[1] / ".github/workflows/mutation-testing.yml").read_text()
    step = workflow.split("- name: Run mutmut", 1)[1].split("- name:", 1)[0]
    assert "continue-on-error" not in step
    assert "shell: bash" in step
    pipeline = next(line for line in step.splitlines() if "make mutate-py" in line)
    for status in (0, 2):
        script = f'make() {{ echo "survived" >&2; return {status}; }}\n{pipeline}'
        result = subprocess.run(["bash", "-eo", "pipefail", "-c", script], cwd=tmp_path)
        assert result.returncode == status
        assert (tmp_path / "mutmut-report.txt").read_text() == "survived\n"
